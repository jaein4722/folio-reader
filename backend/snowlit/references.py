"""The paper's own reference list, read from the PDF (no network), and lookups for single entries.

`extract()` finds the last "References" heading, reads the lines that follow (two-column aware,
stopping at the next larger heading such as an appendix) and splits them into entries:
numbered lists ("[12]", "12.") by their numbers; author-year lists by hanging indent, or by
vertical gaps when there is no indent. Positions are kept as page fractions so the reader can
match a link target (page, y) to an entry.
"""
# Adapted from a colleague's private project (used with permission).
from __future__ import annotations

import re
import statistics
import unicodedata
from pathlib import Path

import pymupdf

HEAD_RE = re.compile(r"(?i)^(?:[\dIVX]+\.?\s+)?(?:references|bibliography|literature cited|works cited|참고\s*문헌)\.?$")
NUM_RE = re.compile(r"^\s*(?:\[(\d{1,4})\]|(\d{1,4})\.)\s+")
APPENDIX_RE = re.compile(r"(?i)^(?:appendix|appendices|supplementary|[A-H](?:\.\d*)?\s+[A-Z][a-z])")
VERSION = 4
_COMPOUND = {"self", "multi", "cross", "semi", "pre", "post", "non", "co", "sub", "inter", "intra", "fine", "large",
             "small", "high", "low", "end", "state", "real", "open", "zero", "few", "one", "two", "long", "short",
             "deep", "data", "image", "text", "task", "model", "object", "video", "language", "vision", "sequence",
             "domain", "class", "instance", "label", "graph", "time", "world", "human", "single", "weakly", "top"}
# "Surname, I. J., Other, K., and Last, M." — the author block of ICML/APA-like styles
# (surnames of up to three words: "Van Der Maaten", "de la Torre")
_SURNAME_INITIALS = re.compile(
    r"^(?:(?:and\s+)?(?:[a-z]{1,3}\s)?[A-Z][\w'´`¨˜\u0300-\u036f\-]*(?:\s(?:[a-z]{1,3}|[A-Z][\w'´\-]+)){0,2},\s"
    r"(?:[A-Z][a-z]?\.(?:\s?-?[A-Z]\.)*)(?:,\s|\s(?=and\s))?)+")
# ICML style with given names: "Sutskever, Ilya, Martens, James, ... and Hinton, Geoffrey E. Title."
_SUR = r"(?:[a-z]{1,3}\s)?[A-Z][\w'´`¨˜\u0300-\u036f\-]*"  # one word: "Yacine Jernite, Samuel R." is First Last
_GIVEN = r"(?:[A-Z][\w'’\u0300-\u036f\-]+|[A-Z]\.?)(?:\s(?:[A-Z]\.?|[A-Z][a-z]+))*"
_PAIR = rf"(?:and\s+)?{_SUR},\s{_GIVEN}"
_SURNAME_GIVEN = re.compile(rf"^{_PAIR}(?:(?:,\s(?:and\s+)?|\s(?=and\s)){_PAIR})*\.\s")


def _lines(doc: pymupdf.Document):
    for pno, page in enumerate(doc, 1):
        W, H = page.rect.width, page.rect.height
        for b in page.get_text("dict")["blocks"]:
            for l in b.get("lines", []):
                spans = [s for s in l["spans"] if s["text"].strip()]
                if not spans:
                    continue
                # NFKC turns typographic ligatures (ﬁ, ﬂ, ﬀ) back into letters: "Tensorﬂow" -> "Tensorflow"
                text = unicodedata.normalize("NFKC", "".join(s["text"] for s in l["spans"])).strip()
                size = max(s["size"] for s in spans)
                bold = any("bold" in s["font"].lower() or "medi" in s["font"].lower() or s["flags"] & 16 for s in spans)
                x0, y0, x1, y1 = l["bbox"]
                yield {"page": pno, "x0": x0, "y0": y0, "x1": x1, "y1": y1, "W": W, "H": H,
                       "text": text, "size": size, "bold": bold}


def _clean(text: str, vocab: set[str] | None = None) -> str:
    """Join lines; a word broken across lines ("occlu- sion") is re-joined, but a real hyphen
    ("self- attention") is kept: decided by which form the document itself uses elsewhere."""
    def fix(m: re.Match) -> str:
        left, right = m.group(1), m.group(2)
        joined, hyph = (left + right).lower(), f"{left}-{right}".lower()
        if vocab is not None and joined in vocab:
            return left + right
        if (vocab is not None and hyph in vocab) or left.lower() in _COMPOUND:
            return f"{left}-{right}"
        return left + right
    text = re.sub(r"(\w+)-\s+([a-z]\w*)", fix, text)
    return re.sub(r"\s+", " ", text).strip()


def marker(text: str) -> dict | None:
    """How the paper cites an entry: {"number": 12} or {"surname": "Vaswani", "year": "2017"}."""
    m = NUM_RE.match(text)
    if m:
        return {"number": int(m.group(1) or m.group(2))}
    first = re.split(r",|\sand\s|&", text)[0].strip().split()
    surname = first[-1] if first else ""
    year = re.search(r"\b(?:19|20)\d{2}[a-z]?\b", text)
    if year and re.fullmatch(r"[A-ZÀ-Ý][\w'’\-]+", surname):
        return {"surname": surname, "year": year.group(0)}
    return None


def _running(lines: list[dict]) -> set[str]:
    """Lines repeated at the top or bottom of several pages: running titles, footers."""
    seen: dict[str, set[int]] = {}
    for l in lines:
        if l["y0"] < l["H"] * 0.1 or l["y1"] > l["H"] * 0.9:
            seen.setdefault(re.sub(r"\d+", "#", l["text"]), set()).add(l["page"])
    return {t for t, pages in seen.items() if len(pages) >= 2}


def _looks_like_reference(text: str) -> bool:
    """Drop table rows and other floats that sit between the references and the next section."""
    if re.search(r"\b(?:19|20)\d{2}[a-z]?\b", text) or re.search(r"(?i)arxiv|doi|https?://", text):
        return True
    return len(re.findall(r"[A-Za-z]{2,}", text)) >= 6 and "," in text


def extract(pdf_path: str | Path) -> dict:
    doc = pymupdf.open(str(pdf_path))
    lines = list(_lines(doc))
    running = _running(lines)
    heads = [i for i, l in enumerate(lines) if HEAD_RE.match(l["text"]) and len(l["text"]) < 40]
    if not heads:
        return {"version": VERSION, "entries": []}
    h = heads[-1]
    head = lines[h]
    after = lines[h + 1:]
    if not after:
        return {"version": VERSION, "entries": []}
    body = statistics.median(l["size"] for l in after[:80])
    region = []
    for l in after:
        if l["size"] >= max(body * 1.18, head["size"] * 0.95) and len(l["text"]) < 80 and not NUM_RE.match(l["text"]):
            break  # next section heading
        if APPENDIX_RE.match(l["text"]) and (l["bold"] or l["size"] > body * 1.05) and len(l["text"]) < 80:
            break
        if re.fullmatch(r"\d{1,4}", l["text"]) or re.sub(r"\d+", "#", l["text"]) in running or (
                (l["y0"] < l["H"] * 0.06 or l["y1"] > l["H"] * 0.94) and len(l["text"]) < 70):
            continue  # page numbers, running headers/footers
        region.append(l)
    if not region:
        return {"version": VERSION, "entries": []}

    vocab = {w.lower() for l in lines for w in re.findall(r"\w+(?:-\w+)*", l["text"])}

    # reading order: per page, left column then right column
    def col(l):
        two = sum(1 for m in region if m["page"] == l["page"] and m["x0"] > m["W"] * 0.48) > 3
        return 1 if two and l["x0"] > l["W"] * 0.48 else 0
    for l in region:
        l["col"] = col(l)
    # lines of one printed line can come back as pieces with slightly different heights: band them
    region.sort(key=lambda l: (l["page"], l["col"], (l["y0"] + l["y1"]) / 2))
    band, last = 0, None
    for l in region:
        mid = (l["y0"] + l["y1"]) / 2
        if last is None or (l["page"], l["col"]) != (last["page"], last["col"]) or \
                mid - (last["y0"] + last["y1"]) / 2 > max(2.0, (l["y1"] - l["y0"]) * 0.45):
            band += 1
        l["band"], last = band, l
    region.sort(key=lambda l: (l["band"], l["x0"]))

    bracket = sum(1 for l in region if re.match(r"^\s*\[\d{1,4}\]", l["text"]))
    dotted = sum(1 for l in region if re.match(r"^\s*\d{1,4}\.\s", l["text"]))
    numbered = max(bracket, dotted) >= max(3, len(region) // 12)
    use_brackets = bracket >= dotted
    margins: dict[tuple, float] = {}
    for l in region:
        k = (l["page"], l["col"])
        margins[k] = min(margins.get(k, 1e9), l["x0"])
    indented = sum(1 for l in region if l["x0"] > margins[(l["page"], l["col"])] + 3)
    hanging = not numbered and indented >= len(region) * 0.25
    # line pitch (top to top of consecutive bands); line boxes overlap, so box gaps are useless
    tops: dict[int, float] = {}
    for l in region:
        tops.setdefault(l["band"], l["y0"])
    pitches = [tops[b] - tops[a] for a, b in zip(sorted(tops), sorted(tops)[1:]) if 0 < tops[b] - tops[a] < 40]
    pitch = statistics.median(pitches) if pitches else 12.0

    entries: list[dict] = []
    prev = None
    expected = 1
    for l in region:
        at_margin = l["x0"] <= margins[(l["page"], l["col"])] + 2.5
        if numbered:
            m = re.match(r"^\s*\[(\d{1,4})\]" if use_brackets else r"^\s*(\d{1,4})\.\s", l["text"])
            # "2019. 2, 3" continuing an entry is a year, not entry 2019: dotted numbers must come in order
            start = bool(m) and (use_brackets or expected <= int(m.group(1)) <= expected + 3)
            if start:
                expected = int(m.group(1)) + 1
        elif hanging:
            start = at_margin
        else:
            same_band = prev is not None and prev["band"] == l["band"]
            step = l["y0"] - tops.get(prev["band"], l["y0"]) if prev is not None else 0
            start = prev is None or (not same_band and (
                ((prev["page"], prev["col"]) != (l["page"], l["col"]) and at_margin) or step > pitch * 1.3))
        if start or not entries:
            entries.append({"page": l["page"], "lines": [l]})
        else:
            entries[-1]["lines"].append(l)
        prev = l

    out = []
    for i, e in enumerate(entries):
        text = _clean(" ".join(l["text"] for l in e["lines"]), vocab)
        if len(text) < 15 or not _looks_like_reference(text):
            continue
        first = [l for l in e["lines"] if l["page"] == e["page"] and l["col"] == e["lines"][0]["col"]]
        x0, y0 = min(l["x0"] for l in first), min(l["y0"] for l in first)
        x1, y1 = max(l["x1"] for l in first), max(l["y1"] for l in first)
        W, H = first[0]["W"], first[0]["H"]
        mk = marker(text)
        out.append({"i": len(out), "page": e["page"], "rect": [x0 / W, y0 / H, (x1 - x0) / W, (y1 - y0) / H],
                    "text": text, "number": (mk or {}).get("number"), "marker": mk})
    return {"version": VERSION, "page": head["page"], "style": "numbered" if numbered else
            ("hanging" if hanging else "spaced"), "entries": out}


# ---------------------------------------------------------------- one entry -> identifiers, title, authors
_LEAD = re.compile(r"^\s*(?:\[\d{1,4}\]|\d{1,4}\.)\s*")
_NOT_A_BREAK = re.compile(r"(?:\b[A-Z]|\bet al|\bProc|\bConf|\bVol|\bpp|\bvs|\bInt|\bTrans|\bJ|\bNo|\bEd|\beds?)$")
_VENUE_START = re.compile(r"(?i)^(?:in\b|in:|proc\b|proc\.|proceedings\b|advances in\b|arxiv\b|corr\b|ieee\b|"
                          r"acm\b|journal\b|trans\.|transactions\b|conference\b|workshop\b|technical report\b|"
                          r"phd thesis\b|master'?s thesis\b|https?:|preprint\b|springer\b|elsevier\b|openreview\b)")


def identifiers(text: str) -> dict:
    """arXiv id and DOI printed in an entry (Snowlit's own finders from the bibliography resolver)."""
    from .bib.resolver import find_arxiv_id, find_doi
    arxiv = find_arxiv_id(text) if re.search(r"(?i)arxiv|abs/\d|\d{4}\.\d{4,5}", text) else None
    return {"arxiv": arxiv, "doi": find_doi(text)}


def _sentences(text: str) -> list[str]:
    """Split on ". " but not after initials (J.), "et al." and common abbreviations."""
    out, start = [], 0
    for m in re.finditer(r"[.?!]\s+", text):
        piece = text[start:m.start()]
        if _NOT_A_BREAK.search(piece.split()[-1] if piece.split() else ""):
            continue
        out.append(text[start:m.end()].strip())
        start = m.end()
    if start < len(text):
        out.append(text[start:].strip())
    return [p for p in out if p]


def _initials(text: str) -> str:
    """PDF text often splits hyphenated initials: "W.- S." -> "W.-S."."""
    return re.sub(r"\b([A-Z])\.\s*-\s*([A-Z])\.", r"\1.-\2.", text)


def title_guess(text: str) -> str | None:
    """The cited work's title: a quoted title if there is one, else the first sentence after the
    author list that does not start like a venue, a year or a link. None when unsure."""
    body = _joined(_initials(_LEAD.sub("", " ".join(text.split()))))
    q = re.search(r"[“\"]([^”\"]{12,300}?)[,.]?[”\"]", body)
    if q:
        return q.group(1).strip(" ,.")
    block = _SURNAME_INITIALS.match(body)
    if block and block.end() >= 6:  # ICML/APA style: the title starts right after the author block
        rest = re.sub(r"^(?:et al\.\s*)?(?:\(?(?:19|20)\d{2}[a-z]?\)?\.?\s*)?", "", body[block.end():].lstrip(" ,."))
        cand = _sentences(rest)[0].rstrip(" .") if rest else ""
        one_word = len(cand.split()) == 1 and len(cand) >= 5 and cand[:1].isupper()  # "Hypernetworks."
        if (len(cand.split()) >= 2 or one_word) and not _VENUE_START.match(cand):
            return cand[:300]
    given = _SURNAME_GIVEN.match(body)
    if given:  # the author list ends at the first ". " after a given name or initial
        rest = re.sub(r"^\(?(?:19|20)\d{2}[a-z]?\)?\.?\s*", "", body[given.end():])
        cand = _sentences(rest)[0].rstrip(" .") if rest else ""
        if len(cand.split()) >= 2 and not _VENUE_START.match(cand):
            return re.sub(r",\s*(?:19|20)\d{2}[a-z]?$", "", cand)[:300]
    parts = _sentences(body)
    for part in parts[1:]:
        cand = part.rstrip(" .")
        numbers_only = re.fullmatch(r"(?:pp?\.?\s*|vol\.?\s*)?[\d\s,.:;()–\-]+", cand, re.I)
        # "JMLR.org, 2013", "Omnipress, 2010", "doi: 10.1109/..." are a publisher or an identifier, not a title
        publisher = re.fullmatch(r"[\w.&'-]{2,40},\s*(?:[A-Z][a-z]{2}\s)?(?:19|20)\d{2}", cand)  # one word
        if len(cand.split()) < 2 or _VENUE_START.match(cand) or numbers_only or publisher or \
                re.match(r"(?i)doi:", cand):
            continue
        return re.sub(r",\s*(?:19|20)\d{2}[a-z]?$", "", cand)[:300]
    return None


def _joined(text: str) -> str:
    """PDF text can put a space before a combining accent ("Hyv \u0308arinen"): join it to its letter."""
    return re.sub(r"\s+([\u0300-\u036f])", r"\1", text)


def authors_guess(text: str) -> list[str]:
    """Names in the author part of an entry (the first sentence), best effort."""
    body = _joined(_initials(_LEAD.sub("", " ".join(text.split()))))
    block = _SURNAME_INITIALS.match(body)
    if block and block.end() >= 6:  # "Surname, I., Other, K." -> "I. Surname", "K. Other"
        pairs = re.findall(r"(?:and\s+)?([A-Z][^,]*?),\s((?:[A-Z][a-z]?\.\s?-?)+)", body[:block.end()])
        return [f"{ini.strip()} {sur.strip()}" for sur, ini in pairs][:30]
    parts = _sentences(body)
    head = parts[0] if parts else body
    head = re.sub(r"\(?\b(?:19|20)\d{2}[a-z]?\)?[.:]?\s*$", "", head).strip(" .,")
    head = re.sub(r",?\s+et al\.?$", "", head)
    names = [n.strip(" .") for n in re.split(r"\s*,\s*(?:and\s+)?|\s+and\s+|\s*&\s*", head)]
    # "Vaswani, A., Shazeer, N." gives surname and initials as separate items: drop bare initials
    return [n for n in names if n and not re.fullmatch(r"(?:[A-Z]\.\s?)+(?:-[A-Z]\.)?", n)][:30]
