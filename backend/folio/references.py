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
from pathlib import Path

import pymupdf

HEAD_RE = re.compile(r"(?i)^(?:[\dIVX]+\.?\s+)?(?:references|bibliography|literature cited|works cited|참고\s*문헌)\.?$")
NUM_RE = re.compile(r"^\s*(?:\[(\d{1,4})\]|(\d{1,4})\.)\s+")
APPENDIX_RE = re.compile(r"(?i)^(?:appendix|appendices|supplementary|[A-H](?:\.\d*)?\s+[A-Z][a-z])")
VERSION = 1


def _lines(doc: pymupdf.Document):
    for pno, page in enumerate(doc, 1):
        W, H = page.rect.width, page.rect.height
        for b in page.get_text("dict")["blocks"]:
            for l in b.get("lines", []):
                spans = [s for s in l["spans"] if s["text"].strip()]
                if not spans:
                    continue
                text = "".join(s["text"] for s in l["spans"]).strip()
                size = max(s["size"] for s in spans)
                bold = any("bold" in s["font"].lower() or "medi" in s["font"].lower() or s["flags"] & 16 for s in spans)
                x0, y0, x1, y1 = l["bbox"]
                yield {"page": pno, "x0": x0, "y0": y0, "x1": x1, "y1": y1, "W": W, "H": H,
                       "text": text, "size": size, "bold": bold}


def _clean(text: str) -> str:
    text = re.sub(r"(\w)-\s+(?=[a-z])", r"\1", text)  # re-join words hyphenated across lines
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


def extract(pdf_path: str | Path) -> dict:
    doc = pymupdf.open(str(pdf_path))
    lines = list(_lines(doc))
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
        if re.fullmatch(r"\d{1,4}", l["text"]) or (
                (l["y0"] < l["H"] * 0.06 or l["y1"] > l["H"] * 0.94) and len(l["text"]) < 70):
            continue  # page numbers, running headers/footers
        region.append(l)
    if not region:
        return {"version": VERSION, "entries": []}

    # reading order: per page, left column then right column
    def col(l):
        two = sum(1 for m in region if m["page"] == l["page"] and m["x0"] > m["W"] * 0.48) > 3
        return 1 if two and l["x0"] > l["W"] * 0.48 else 0
    for l in region:
        l["col"] = col(l)
    region.sort(key=lambda l: (l["page"], l["col"], round(l["y0"], 1), l["x0"]))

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
    gaps = [b["y0"] - a["y1"] for a, b in zip(region, region[1:])
            if a["page"] == b["page"] and a["col"] == b["col"] and 0 <= b["y0"] - a["y1"] < 20]
    gap = statistics.median(gaps) if gaps else 2.0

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
            start = prev is None or (prev["page"], prev["col"]) != (l["page"], l["col"]) and at_margin \
                or (l["y0"] - prev["y1"]) > gap * 1.8 + 1.5
        if start or not entries:
            entries.append({"page": l["page"], "lines": [l]})
        else:
            entries[-1]["lines"].append(l)
        prev = l

    out = []
    for i, e in enumerate(entries):
        text = _clean(" ".join(l["text"] for l in e["lines"]))
        if len(text) < 15:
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
    """arXiv id and DOI printed in an entry (Folio's own finders from the bibliography resolver)."""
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


def title_guess(text: str) -> str | None:
    """The cited work's title: a quoted title if there is one, else the first sentence after the
    author list that does not start like a venue, a year or a link. None when unsure."""
    body = _LEAD.sub("", " ".join(text.split()))
    q = re.search(r"[“\"]([^”\"]{12,300}?)[,.]?[”\"]", body)
    if q:
        return q.group(1).strip(" ,.")
    parts = _sentences(body)
    for part in parts[1:]:
        cand = part.rstrip(" .")
        numbers_only = re.fullmatch(r"(?:pp?\.?\s*|vol\.?\s*)?[\d\s,.:;()–\-]+", cand, re.I)
        if len(cand.split()) < 2 or _VENUE_START.match(cand) or numbers_only:
            continue
        return re.sub(r",\s*(?:19|20)\d{2}[a-z]?$", "", cand)[:300]
    return None


def authors_guess(text: str) -> list[str]:
    """Names in the author part of an entry (the first sentence), best effort."""
    body = _LEAD.sub("", " ".join(text.split()))
    parts = _sentences(body)
    head = parts[0] if parts else body
    head = re.sub(r"\(?\b(?:19|20)\d{2}[a-z]?\)?[.:]?\s*$", "", head).strip(" .,")
    head = re.sub(r",?\s+et al\.?$", "", head)
    names = [n.strip(" .") for n in re.split(r"\s*,\s*(?:and\s+)?|\s+and\s+|\s*&\s*", head)]
    # "Vaswani, A., Shazeer, N." gives surname and initials as separate items: drop bare initials
    return [n for n in names if n and not re.fullmatch(r"(?:[A-Z]\.\s?)+(?:-[A-Z]\.)?", n)][:30]
