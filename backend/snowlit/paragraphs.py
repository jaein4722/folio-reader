"""The text paragraphs of a PDF page, for translation (code only, no AI).

A paragraph keeps everything needed to put its translation back into the page natively: the original lines
(left/right edge, baseline, size, colour) to lay the new text onto, the inline math runs (sent to the model as
opaque markers ⟦1⟧, ⟦2⟧ and drawn back from the original page), and the link annotations inside it (sent as
<a1>…</a1> tags so the link can be placed over its translated words).

Lines are grouped into paragraphs at first-line indents after a finished sentence, short last lines, a change of
font size and wide gaps; a paragraph that runs on into the next column or past a display equation, and a title
wrapped over two lines, are joined. Running headers, page numbers, margin stamps, figure labels, display maths
and the reference list are left out.
"""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from pathlib import Path

import pymupdf

from .equations import _ALWAYS_MATH, _font

_END = re.compile(r"[.!?:;。．)\]\"”’]$")          # a line that can end a paragraph
_STOP = re.compile(r"[.!?:;。．][\"”’)\]]*$")      # a paragraph that ends a sentence ("[4, 38, 64]" does not)
_PROSE = re.compile(r"(?!(?:ln|lg|dx|dy|dz|dt)\b)[a-z]{2,}|[가-힣]|[\u3040-\u30ff\u3400-\u9fff]")  # a word, not a formula
_PUNCT = set(".,;:")
_REFS = re.compile(r"^\s*(?:\d+\.?\s*)?(references|bibliography|참고\s*문헌)\s*$", re.I)
_NUMBERED = re.compile(r"^(?:\d+(?:\.\d+)*\.?|[A-Z]\.(?:\d+\.?)*)\s+\S")
_BOLD = 16  # PyMuPDF span flag
# The glyphs on the page, not a PDF's /ActualText (some PDFs carry each formula's LaTeX source there); exact glyph
# boxes, so a hat or a big operator does not get the font's full height and swallow the lines around it.
DICT = pymupdf.TEXTFLAGS_DICT | pymupdf.TEXT_IGNORE_ACTUALTEXT
RAWDICT = pymupdf.TEXTFLAGS_RAWDICT | pymupdf.TEXT_ACCURATE_BBOXES | pymupdf.TEXT_IGNORE_ACTUALTEXT
_MATH_EXT = re.compile(r"(?i)^(cmex|txex|pxex|ntxex|euex|lmex|esint)")   # TeX math extension fonts
_SECTION = re.compile(r"^(?:\d+(?:\.\d+)*\.?|[A-Z]\.(?:\d+\.?)*)\s+[A-Za-z]")   # "3.1 Method", not "0 10 20 …"
_SUBCAPTION = re.compile(r"^\s*\([a-z]\)\s+\S")     # "(a) Success plot." under a part of a figure
_CAPTION = re.compile(r"^\s*(?:Figure|Fig\.|Table|Algorithm|Listing)\s*[A-Z]?\d", re.I)
_ALGO = re.compile(r"^\s*(?:\d{1,2}:|input:|output:|require:|ensure:|procedure\b|function\b|end\s+(?:for|while|if)\b)", re.I)


_MATHY = re.compile(r"[\s=+\-−–×·∗*/<>≤≥≈≡∼∝∈∉⊂⊆∪∩→←↦∞∑∏√()\[\]{}|‖0-9]")


# Accents set as separate characters, as old TeX output has them ("G¨ulc¸ehre"): before the letter, except the
# cedilla and ogonek, which come after it.
_ACCENT_BEFORE = {"¨": "\u0308", "´": "\u0301", "ˆ": "\u0302", "˜": "\u0303", "¯": "\u0304",
                  "˘": "\u0306", "˙": "\u0307", "˚": "\u030a", "ˇ": "\u030c", "˝": "\u030b"}
_ACCENT_AFTER = {"¸": "\u0327", "˛": "\u0328"}


def _accents(text: str) -> str:
    """Join spacing accents to their letters: "G¨ulc¸ehre" -> "Gülçehre"."""
    if not any(c in _ACCENT_BEFORE or c in _ACCENT_AFTER for c in text):
        return text
    def one(letter, mark, whole):   # only where the accented letter exists ("´" is also used as an apostrophe)
        c = unicodedata.normalize("NFC", letter + mark)
        return c if len(c) == 1 else whole
    text = re.sub("([" + "".join(_ACCENT_BEFORE) + "])([A-Za-z\u0131])",
                  lambda m: one(m.group(2).replace("\u0131", "i"), _ACCENT_BEFORE[m.group(1)], m.group(0)), text)
    return re.sub("([A-Za-z])([" + "".join(_ACCENT_AFTER) + "])",
                  lambda m: one(m.group(1), _ACCENT_AFTER[m.group(2)], m.group(0)), text)


def _split_edges(spans: list[dict]) -> list[dict]:
    """A text-font span next to a math span often starts or ends with part of the formula ("= 1, and …"): split
    those symbol/digit characters off into their own span (by character boxes) so they can join the formula."""
    font_math = [bool(_ALWAYS_MATH.match(_font(s["font"]))) for s in spans]
    out: list[dict] = []
    for i, s in enumerate(spans):
        chars = s.get("chars") or []
        if font_math[i] or not chars:
            out.append(s)
            continue
        a, b = 0, len(chars)
        if i > 0 and font_math[i - 1]:
            while a < b and _MATHY.match(chars[a]["c"]):
                a += 1
        if i + 1 < len(spans) and font_math[i + 1]:
            while b > a and _MATHY.match(chars[b - 1]["c"]):
                b -= 1
        for lo, hi in ((0, a), (a, b), (b, len(chars))):
            if hi > lo:
                part = chars[lo:hi]
                r = pymupdf.Rect(part[0]["bbox"])
                for c in part[1:]:
                    r |= pymupdf.Rect(c["bbox"])
                out.append({**s, "chars": part, "text": "".join(c["c"] for c in part), "bbox": tuple(r),
                            "origin": part[0]["origin"]})
    return out


def _split_links(spans: list[dict], links: list[dict]) -> list[dict]:
    """Cut spans where a link starts or ends (by character), so a link covers exactly its own words."""
    if not links:
        return spans
    out: list[dict] = []
    for s in spans:
        chars = s.get("chars") or []
        sb = pymupdf.Rect(s["bbox"])
        if not chars or not any(lk["from"].intersects(sb) for lk in links):   # most text has no link on it
            out.append(s)
            continue
        def owner(c):
            x0, y0, x1, y1 = c["bbox"]
            p = pymupdf.Point((x0 + x1) / 2, (y0 + y1) / 2)
            return next((i for i, lk in enumerate(links) if lk["from"].contains(p)), None)
        groups: list[list[dict]] = []
        last = object()
        for c in chars:
            o = owner(c)
            if o != last:
                groups.append([])
                last = o
            groups[-1].append(c)
        for part in groups:
            r = pymupdf.Rect(part[0]["bbox"])
            for c in part[1:]:
                r |= pymupdf.Rect(c["bbox"])
            out.append({**s, "chars": part, "text": "".join(c["c"] for c in part), "bbox": tuple(r), "origin": part[0]["origin"]})
    return out


def _symbols(text: str) -> bool:
    """Text made only of math symbols (=, +, <, ×, −, …) or Greek letters is math in any font: by Unicode
    category Sm and the Greek block, as in BabelDOC's is_formulas_start_char
    (babeldoc/format/pdf/document_il/utils/formular_helper.py; BabelDOC © the BabelDOC authors (funstory.ai),
    AGPL-3.0)."""
    t = text.strip()
    return bool(t) and all(unicodedata.category(c) == "Sm" or 0x370 <= ord(c) < 0x400 for c in t)


def _squeezed(span: dict) -> bool:
    """Many characters in a box far too narrow for them: the hidden text a PDF gives for a formula (its LaTeX
    source as /ActualText), not words on the page."""
    t, bb = span["text"].strip(), span.get("bbox")
    return bool(bb) and len(t) >= 6 and (bb[2] - bb[0]) < 0.2 * span["size"] * len(t)


def _joins(spans: list[dict], i: int, body: float) -> bool:
    """Span i is a short piece without words (a digit, a bracket) that joins a formula next to it."""
    if not 0 <= i < len(spans):
        return False
    t = spans[i]["text"].strip()
    return bool(t) and t not in _PUNCT and len(t) <= 12 and (not _PROSE.search(t) or spans[i]["size"] < body * 0.85)


def _math_marks(spans: list[dict], body: float) -> list[bool]:
    """Which spans of one line belong to inline math: math fonts, and the symbols, digits, sub/superscripts and
    short operator names next to them (Σ, E[x], Var, BN …), grown until nothing changes."""
    marks = [bool(_ALWAYS_MATH.match(_font(s["font"]))) or _symbols(s["text"]) or _squeezed(s) for s in spans]
    changed = True
    while changed:
        changed = False
        for i, s in enumerate(spans):
            if marks[i]:
                continue
            t = s["text"].strip()
            left, right = i > 0 and marks[i - 1], i + 1 < len(spans) and marks[i + 1]
            if not (left or right):
                continue
            if not t:
                # the space inside "x = y", also before or after a piece that is about to join ("= 0")
                ok = (left and right) or (left and _joins(spans, i + 1, body)) or (right and _joins(spans, i - 1, body))
            elif t in _PUNCT:
                ok = left and right                       # a comma after a formula stays text
            else:
                ok = len(t) <= 12 and (not _PROSE.search(t) or s["size"] < body * 0.85)
            if ok:
                marks[i] = changed = True
    return marks


def _prose(l: dict) -> int:
    return len(_PROSE.findall(l["text"]))


def _band(l: dict) -> tuple[float, float]:
    """Where a line's own letters are: from about the x-height above its baseline to the descenders."""
    return l["base"] - 0.75 * l["size"], l["base"] + 0.25 * l["size"]


def _v_overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    return min(a1, b1) - max(a0, b0)


# A printed row is the band its glyph boxes cover, as in BabelDOC's line splitting by vertical projection
# (rust/pipeline_stages/src/stages/paragraph_finder.rs, split_lines; BabelDOC © the BabelDOC authors
# (funstory.ai), AGPL-3.0):
# sub/superscripts, fraction parts and big operators whose glyphs reach into a row's band belong to that row.
# Unlike BabelDOC, a small formula-only row just above or below (the limits of a sum set apart by a hairline gap)
# also joins, since there is no layout model here to hold the formula together.
def _row_of(l: dict, host: dict) -> float | None:
    """How well line l belongs on host's printed row: the overlap of l's glyphs with host's letter band (> 0), a
    small negative number for a script-size formula row just outside it, or None."""
    a0, a1 = _band(host)
    ov = _v_overlap(l["bbox"][1], l["bbox"][3], a0, a1)
    if ov > 0.25 * min(l["bbox"][3] - l["bbox"][1], a1 - a0):
        return ov
    if not _prose(l) and l["size"] <= 0.85 * host["size"] and _prose(host):
        gap = max(host["bbox"][1] - l["bbox"][3], l["bbox"][1] - host["bbox"][3])
        if gap < 0.35 * host["size"]:
            return -max(gap, 0.0) - 0.01      # always below a real overlap with another row's letters
    return None


def _merge_fragments(blocks: list[list[dict]]) -> list[list[dict]]:
    """PyMuPDF often cuts one printed row into several blocks at a formula: the limits of a sum, the parts of a
    fraction and the rest of the row each become a block of their own. Blocks with a line on the same printed row
    as a line of another block, and inside that block's column span, are taken together."""
    n = len(blocks)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    span = [(min(l["bbox"][0] for l in b), min(l["bbox"][1] for l in b), max(l["bbox"][2] for l in b),
             max(l["bbox"][3] for l in b)) for b in blocks]
    for i in range(n):
        x0, y0, x1, y1 = span[i]
        for j in range(n):
            if i == j or find(i) == find(j):
                continue
            s = span[j]
            if s[0] < x0 - 2 or s[2] > x1 + 2 or s[3] < y0 - 10 or s[1] > y1 + 10:
                continue
            if any(_row_of(lb, la) is not None or _row_of(la, lb) is not None for lb in blocks[j] for la in blocks[i]):
                parent[find(j)] = find(i)
    groups: dict[int, list[dict]] = {}
    for i in range(n):
        groups.setdefault(find(i), []).extend(blocks[i])
    return list(groups.values())


def _rows(lines: list[dict]) -> list[dict]:
    """The printed rows of a block: lines with words on the same baseline are one row (the PDF splits a row in
    two at a formula); a formula-only or script-size line (a fraction's numerator and denominator, the limits of a
    sum, a radical) folds into the row it sits on, at its place from left to right, so the formula moves with the
    row's words. Rows come out top to bottom."""
    by_size: dict[float, int] = {}
    for l in lines:
        by_size[round(l["size"])] = by_size.get(round(l["size"]), 0) + len(l["text"])
    dominant = max(by_size, key=by_size.get)
    anchors = sorted((l for l in lines if _prose(l) and l["size"] >= 0.85 * dominant),
                     key=lambda l: (l["base"], l["bbox"][0]))
    rows: list[list[dict]] = []
    for l in anchors:
        row = next((r for r in rows if abs(r[0]["base"] - l["base"]) < 0.4 * min(l["size"], r[0]["size"])
                    # (pieces of one row may overlap a little: a hat over the next piece's letter)
                    and not any(_v_overlap(o["bbox"][0], o["bbox"][2], l["bbox"][0], l["bbox"][2]) > 1.5 * l["size"]
                                for o in r)),
                   None)
        if row is None:
            rows.append([l])
        else:
            row.append(l)
    loose: list[dict] = []
    parts: dict[int, list[dict]] = {}
    for l in lines:
        if any(l is a for a in anchors):
            continue
        best, score = None, None
        for k, r in enumerate(rows):
            rx0 = min(o["bbox"][0] for o in r) - r[0]["size"]
            rx1 = max(o["bbox"][2] for o in r) + r[0]["size"]
            level = (abs(l["base"] - r[0]["base"]) < 0.25 * r[0]["size"]
                     and abs(l["size"] - r[0]["size"]) < 0.1 * l["size"])
            if not level and (l["bbox"][2] < rx0 or l["bbox"][0] > rx1):   # (a table cell on the row may be far)
                continue
            host = {**r[0], "bbox": (rx0, min(o["bbox"][1] for o in r), rx1, max(o["bbox"][3] for o in r)),
                    "text": " ".join(o["text"] for o in r)}
            s = _row_of(l, host)
            if s is not None and (score is None or s > score):
                best, score = k, s
        if best is None:
            loose.append(l)
        else:
            parts.setdefault(best, []).append(l)
    out = [_merge_row(sorted(r, key=lambda o: o["bbox"][0]), parts.get(k, [])) for k, r in enumerate(rows)]
    return sorted(out + loose, key=lambda l: (round(l["base"]), l["bbox"][0]))


def _merge_row(anchors: list[dict], extra: list[dict]) -> dict:
    """One line from the pieces of a printed row (see _rows): anchors left to right with a space where there is a
    gap, the extra formula pieces at their places; neighbouring formula pieces become one formula."""
    if len(anchors) == 1 and not extra:
        return anchors[0]
    main = max(anchors, key=lambda l: len(l["text"]))
    # a formula part: script size or set in maths; a full-size piece of plain text (a section number cut off
    # its heading) stays text, placed like the row's words
    parts = [l for l in extra if l["size"] < 0.85 * main["size"] or any(q[0] == "m" for q in l["pieces"])]
    words = sorted(anchors + [l for l in extra if not any(l is q for q in parts)], key=lambda l: l["bbox"][0])
    items: list[tuple[float, tuple]] = []
    prev = None
    gaps = sum(l.get("gaps", 0) for l in words)
    for l in words:
        if prev is not None and l["bbox"][0] - prev["bbox"][2] > 1.5 * l["size"]:
            gaps += 1
        if prev is not None and l["bbox"][0] - prev["bbox"][2] > 0.15 * l["size"] and not prev["text"].endswith(" "):
            items.append((prev["bbox"][2], ("t", " ", False, None)))
        items += list(zip(l["px"], l["pieces"]))
        prev = l
    for l in parts:
        # a formula part (a numerator, a limit) is formula as a whole, even a digit in a text font
        link = next((q[-1] for q in l["pieces"] if q[-1] is not None), None)
        items.append((l["bbox"][0], ("m", l["bbox"], l["text"], link)))
    items.sort(key=lambda t: t[0])
    pieces: list[tuple] = []
    px: list[float] = []
    for x, p in items:
        if p[0] == "m":
            # a formula next to another formula, with only spaces between, is one formula
            j = len(pieces)
            while j > 0 and pieces[j - 1][0] == "t" and not pieces[j - 1][1].strip():
                j -= 1
            if j > 0 and pieces[j - 1][0] == "m" and pieces[j - 1][3] == p[3]:
                q = pieces[j - 1]
                pieces[j - 1:] = [("m", tuple(pymupdf.Rect(q[1]) | pymupdf.Rect(p[1])), q[2] + p[2], q[3])]
                del px[j:]
                continue
        pieces.append(p)
        px.append(x)
    bb = [l["bbox"] for l in words + parts]
    box = (min(b[0] for b in bb), min(b[1] for b in bb), max(b[2] for b in bb), max(b[3] for b in bb))
    return {**main, "bbox": box,
            "bold": all(l["bold"] for l in words), "gaps": gaps,
            "text": "".join(p[1] if p[0] == "t" else p[2] for p in pieces), "pieces": pieces, "px": px}


def _join(parts: list[str]) -> str:
    out = ""
    for t in parts:
        t = t.strip()
        if out.endswith("-") and t[:1].islower():
            out = out[:-1] + t                            # a word broken over two lines
        else:
            out = (out + " " + t) if out else t
    return _accents(re.sub(r"[ \t]+", " ", out).strip())


def _line(ln: dict, links: list[dict]) -> dict | None:
    for s in ln["spans"]:
        if "chars" in s:
            s["text"] = "".join(c["c"] for c in s["chars"])
    spans = _split_edges(_split_links([s for s in ln["spans"] if s["text"]], links))
    if not any(s["text"].strip() for s in spans):
        return None
    texty = [s for s in spans if s["text"].strip()]
    # the line's size and baseline are those of most of its characters, not of a symbol or a superscript
    by_size: dict[float, int] = {}
    for sp in texty:
        by_size[round(sp["size"] * 2) / 2] = by_size.get(round(sp["size"] * 2) / 2, 0) + len(sp["text"].strip())
    common = max(by_size, key=by_size.get)
    main = max((sp for sp in texty if round(sp["size"] * 2) / 2 == common), key=lambda sp: len(sp["text"]))
    marks = _math_marks(spans, main["size"])
    base = main["origin"][1]
    pieces: list[tuple] = []  # ("t", text, bold, link) | ("m", rect, text, link)
    px: list[float] = []      # where each piece starts (x), to merge pieces of formulas set above/below the line
    i = 0
    while i < len(spans):
        link = _link_of(pymupdf.Rect(spans[i]["bbox"]), links)
        if marks[i]:
            j = i
            while j + 1 < len(spans) and marks[j + 1]:
                j += 1
            # the formula's own glyphs only: a space before it would widen the box, leave a gap where it is set
            # back and catch the edge of the word before
            boxes = [pymupdf.Rect(c["bbox"]) for k in range(i, j + 1) for c in spans[k].get("chars") or []
                     if c["c"].strip()] or [pymupdf.Rect(spans[k]["bbox"]) for k in range(i, j + 1)]
            # a wide hat or tilde from the math extension font is drawn above its origin, where its reported box
            # (the font's, hanging below) does not reach
            boxes += [pymupdf.Rect(c["bbox"][0], c["origin"][1] - 0.8 * spans[k]["size"], c["bbox"][2],
                                   c["origin"][1])
                      for k in range(i, j + 1) if _MATH_EXT.match(_font(spans[k]["font"]))
                      for c in spans[k].get("chars") or [] if c["c"] in "bcdefg"]
            r = boxes[0]
            for q in boxes[1:]:
                r |= q
            link = _link_of(r, links)
            pieces.append(("m", tuple(r), "".join(spans[k]["text"] for k in range(i, j + 1)), link))
            px.append(r.x0)
            i = j + 1
        else:
            pieces.append(("t", _accents(spans[i]["text"]), bool(spans[i]["flags"] & _BOLD), link))
            px.append(spans[i]["bbox"][0])
            i += 1
    x0, y0, x1, y1 = ln["bbox"]
    ink = [sp["bbox"] for sp in texty]
    gaps = sum(1 for a, b in zip(ink, ink[1:]) if b[0] - a[2] > 1.5 * main["size"])   # table cells on one row
    return {"bbox": (x0, y0, x1, y1), "size": main["size"], "base": base, "color": main.get("color", 0),
            "font": _font(main["font"]), "bold": bool(main["flags"] & _BOLD),
            "text": _accents("".join(s["text"] for s in spans)), "pieces": pieces, "px": px, "gaps": gaps}


def _link_of(r: pymupdf.Rect, links: list[dict]) -> tuple[int, ...] | None:
    """The links over this piece of text (a span such as "Smith et al., 2020" can carry two: name and year)."""
    hits = [i for i, lk in enumerate(links) if lk["from"].intersects(r)
            and (lk["from"] & r).get_area() > 0.4 * min(lk["from"].get_area(), r.get_area() or 1)]
    return tuple(sorted(hits, key=lambda i: (links[i]["from"].y0, links[i]["from"].x0))) or None


def _marked(lines: list[dict], runs: list[dict], tags: list, bold_tags: bool = True) -> str:
    """The paragraph's text with ⟦k⟧ for each math run, <aN>…</aN> around linked words and <b>…</b> around bold
    words (a run-in heading such as "Implementation details.")."""
    parts = []
    open_link = None
    bold = False
    for ln in lines:
        s = ""
        for p in ln["pieces"]:
            if bold_tags and p[0] == "t" and p[1].strip() and p[2] != bold:
                s += "<b>" if p[2] else "</b>"
                bold = p[2]
            link = p[-1]
            if link != open_link:
                if open_link is not None:
                    s += f"</a{tags.index(open_link) + 1}>"
                if link is not None:
                    if link not in tags:
                        tags.append(link)
                    s += f"<a{tags.index(link) + 1}>"
                open_link = link
            if p[0] == "t":
                s += p[1]
            else:
                runs.append({"rect": p[1], "base": ln["base"], "text": p[2]})
                s += f" ⟦{len(runs)}⟧ "
        parts.append(s)
    out = _join(parts)
    if open_link is not None:
        out += f"</a{tags.index(open_link) + 1}>"
    if bold:
        out += "</b>"
    return _accents(re.sub(r"\s+", " ", out).strip())     # (an accent may sit in a piece of its own)


@lru_cache(maxsize=4)
def _refs_ranges(path: str, mtime: float) -> dict[int, tuple[tuple | None, tuple | None]]:
    """Where the reference list is: {page (1-based): (start, end)}, each a place in reading order (_order) or None
    for the page's start or end. It starts at the References heading and ends at the next heading (an
    appendix), which may be further down the same page or on a later page."""
    out: dict[int, tuple[tuple | None, tuple | None]] = {}
    with pymupdf.open(path) as doc:
        start = None
        for i, pg in enumerate(doc):
            for b in pg.get_text("blocks", flags=pymupdf.TEXTFLAGS_BLOCKS | pymupdf.TEXT_IGNORE_ACTUALTEXT):
                if b[6] == 0 and _REFS.match(" ".join(b[4].split())):
                    start = (i + 1, _order(b[0], b[3], pg.rect.width))
                    break
            if start:
                break
        if not start:
            return out
        n, at = start
        for i in range(n - 1, doc.page_count):  # until an appendix heading
            W = doc[i].rect.width
            heads = [_order(b["bbox"][0], b["bbox"][1], W)
                     for b in doc[i].get_text("dict", flags=DICT)["blocks"] if b.get("type") == 0 and _heading_block(b)]
            begin = at if i == n - 1 else None
            end = min((h for h in heads if begin is None or h > begin), default=None)
            out[i + 1] = (begin, end)
            if end is not None:
                break
    return out


def _order(x0: float, y: float, W: float) -> tuple[int, float]:
    """A place in reading order on a page of one or two columns: (column, height)."""
    return (0 if x0 < 0.45 * W else 1, y)


def _heading_block(b: dict) -> bool:
    lines = b.get("lines", [])
    if len(lines) != 1:
        return False
    text = "".join(s["text"] for s in lines[0]["spans"]).strip()
    return bool(text) and len(text) < 80 and bool(re.match(r"^(?:[A-H](?:\.\d+)*\.?\s|appendix|supplementary)", text, re.I))


@lru_cache(maxsize=4)
def _equations(path: str, mtime: float) -> dict:
    from .equations import detect
    try:
        return detect(path).get("pages", {})
    except Exception:
        return {}


def _equation_regions(path: str, mtime: float, page: int, W: float, H: float) -> list[pymupdf.Rect]:
    """Display equations found by equations.py: labels under a brace or beside an equation are part of it."""
    return [pymupdf.Rect(x * W - 2, y * H - 2, (x + w) * W + 2, (y + h) * H + 2)
            for x, y, w, h in (e["rect"] for e in _equations(path, mtime).get(str(page), []))]


def _algorithm_frames(pg: pymupdf.Page) -> list[pymupdf.Rect]:
    """Regions of numbered pseudo-code (an algorithm box, a code listing), left as they are: the span from the
    first to the last such line in a column, plus the frame drawn around it when there is one."""
    lines = [(pymupdf.Rect(l["bbox"]), "".join(s["text"] for s in l["spans"]))
             for b in pg.get_text("dict", flags=DICT)["blocks"] for l in b.get("lines", [])]
    hits = [r for r, t in lines if _ALGO.match(t)]
    frames: list[pymupdf.Rect] = []
    for r in sorted(hits, key=lambda q: (round(q.x0 / 40), q.y0)):
        i = next((i for i, f in enumerate(frames) if abs(f.x0 - r.x0) < 40 and r.y0 - f.y1 < 60), None)
        if i is None:
            frames.append(pymupdf.Rect(r))
        else:
            frames[i] = frames[i] | r
    frames = [f for f in frames if sum(1 for h in hits if f.intersects(h)) >= 3]
    for d in pg.get_drawings():  # grow to the drawn box around the pseudo-code
        b = d.get("rect")
        if b and b.width > 80 and b.height > 40:
            for i, f in enumerate(frames):
                if b.contains(pymupdf.Point((f.x0 + f.x1) / 2, (f.y0 + f.y1) / 2)):
                    frames[i] = f | b
    return [pymupdf.Rect(f.x0 - 4, f.y0 - 4, f.x1 + 200, f.y1 + 4) & pg.rect for f in frames]


def _in_picture(p: dict, pictures: list[pymupdf.Rect], body: float) -> bool:
    """Text inside a figure (axis names, legends, labels): left as printed."""
    x0, y0, x1, y1 = p["boxes"][0]
    c = pymupdf.Point((x0 + x1) / 2, (y0 + y1) / 2)
    if any(r.contains(c) for r in pictures):
        return True
    return len(p["lines"]) <= 2 and p["size"] < 0.8 * body and len(p["text"].split()) < 8


def _without_figure_labels(paras: list[dict], body: float) -> list[dict]:
    """Labels of a figure drawn with lines rather than as a picture ("query", "key", "Linear Quantizer"): short
    text between a caption and the body text above it, in the caption's column span. Numbered headings and text
    in larger type (a title above a teaser figure) stay."""
    def short(q):   # a label, or labels scattered over a figure that were taken as one paragraph
        return len(q["text"].split()) < 15 or all(b[2] - b[0] < 140 for b in q["boxes"])
    caps = [q for q in paras if _CAPTION.match(q["text"])]
    bodies = [b for q in paras if not _CAPTION.match(q["text"]) and not short(q) for b in q["boxes"]
              if b[2] - b[0] >= 140]
    drop = set()
    for c in caps:
        cx0, cy0, cx1, _cy1 = c["boxes"][0]
        top = max([b[3] for b in bodies if b[3] <= cy0 + 1 and min(b[2], cx1) - max(b[0], cx0) > 0] + [0.0])
        area = pymupdf.Rect(cx0 - 5, top, cx1 + 5, cy0)
        for q in paras:
            x0, y0, x1, y1 = q["boxes"][0]
            if (q is not c and short(q) and not _SECTION.match(q["text"]) and not _REFS.match(q["text"])
                    and q["size"] <= max(body, c["size"]) + 0.8
                    and not _CAPTION.match(q["text"]) and not _SUBCAPTION.match(q["text"])
                    and area.contains(pymupdf.Point((x0 + x1) / 2, (y0 + y1) / 2))):
                drop.add(id(q))
    return [q for q in paras if id(q) not in drop]


# Adapted from a colleague's private project (used with permission).
def _without_front_matter(paras: list[dict]) -> list[dict]:
    """On the first page, the author names, affiliations and e-mails between the title and the Abstract stay as
    printed. Only when both are clear: a title in the largest type at the top, and an Abstract heading below."""
    abstract = next((p for p in paras if re.match(r"(?i)^\s*abstract\b", p["text"]) and p["boxes"][0][1] < 500), None)
    if not abstract:
        return paras
    above = [p for p in paras if p["boxes"][0][3] <= abstract["boxes"][0][1] + 1 and p is not abstract]
    if not above:
        return paras
    largest = max(p["size"] for p in above)
    title = [p for p in above if p["size"] >= 0.9 * largest]
    if not title or len(title) > 3:
        return paras
    drop = {id(p) for p in above if p not in title}
    return [p for p in paras if id(p) not in drop]


def page_paragraphs(path: Path, page: int) -> tuple[list[dict], float, float]:
    """(paragraphs, page width, page height) in PDF points. See the module docstring."""
    with pymupdf.open(path) as doc:
        if not 1 <= page <= doc.page_count:
            raise ValueError(page)
        pg = doc[page - 1]
        W, H = pg.rect.width or 1, pg.rect.height or 1
        links = [lk for lk in pg.get_links() if lk.get("kind") in (pymupdf.LINK_GOTO, pymupdf.LINK_NAMED, pymupdf.LINK_URI,
                                                                    pymupdf.LINK_GOTOR)]
        raw: list[list[dict]] = []
        sizes: list[float] = []
        blocks: list[list[dict]] = []
        # exact glyph boxes: a hat or a big operator otherwise gets the font's full height and swallows the lines
        # around it
        for b in pg.get_text("rawdict", flags=RAWDICT)["blocks"]:
            if b.get("type") != 0:
                continue
            lines = []
            for ln in b["lines"]:
                if abs(ln["dir"][1]) > 0.2:                       # rotated text (the arXiv stamp)
                    continue
                d = _line(ln, links)
                if not d:
                    continue
                lines.append(d)
                sizes += [d["size"]] * len(d["text"])
            if lines:
                blocks.append(lines)
        for lines in _merge_fragments(blocks):
            lines = _rows(lines)
            bx0, bx1 = min(l["bbox"][0] for l in lines), max(l["bbox"][2] for l in lines)
            cur: list[dict] = []
            for ln in lines:
                if cur:
                    prev, em = cur[-1], ln["size"]
                    gap = ln["bbox"][1] - prev["bbox"][3]
                    # a change of size starts a new paragraph, unless the sentence simply goes on (a line of
                    # mostly typewriter-font words reads as another size)
                    resized = abs(ln["size"] - prev["size"]) > 0.8 and not (
                        not _STOP.search(prev["text"].strip()) and ln["text"].lstrip()[:1].islower())
                    if (resized or gap > 0.8 * em
                            or (_END.search(prev["text"].strip()) and (ln["bbox"][0] - bx0 > 0.8 * em
                                                                       or bx1 - prev["bbox"][2] > 2.5 * em))):
                        raw.append(cur)
                        cur = []
                cur.append(ln)
            raw.append(cur)
        body = sorted(sizes)[len(sizes) // 2] if sizes else 10
        refs = _refs_ranges(str(path), path.stat().st_mtime).get(page)
        frames = _algorithm_frames(pg) + _equation_regions(str(path), path.stat().st_mtime, page, W, H)

        paras: list[dict] = []
        for ls in raw:
            r = [min(l["bbox"][0] for l in ls), min(l["bbox"][1] for l in ls),
                 max(l["bbox"][2] for l in ls), max(l["bbox"][3] for l in ls)]
            text = _join([l["text"] for l in ls])
            size = ls[0]["size"]
            if len(ls) <= 2 and len(text) < 140 and (r[3] < 0.075 * H or r[1] > 0.93 * H):
                continue                                          # running header / footer
            if (refs is not None and not _REFS.match(text) and (refs[0] is None or _order(r[0], r[1] + 1, W) >= refs[0])
                    and (refs[1] is None or _order(r[0], r[1], W) < refs[1])):
                continue                                          # the reference list itself
            letters = sum(c.isalpha() for c in text)
            heading = (len(ls) <= 2 and len(text) < 100
                       and (size > body + 0.8 or all(l["bold"] for l in ls) or bool(_NUMBERED.match(text))))
            if letters < 0.5 * len(text) or (letters < 12 and not (heading and letters >= 3 and size >= body * 0.95)):
                continue                                          # numbers, labels, display math
            if len(ls) <= 3 and all(l.get("gaps", 0) >= 2 for l in ls):
                continue                                          # a table row: cells with wide gaps between
            big = max(l["size"] for l in ls)
            if all(not _PROSE.search("".join(q[1] for q in l["pieces"] if q[0] == "t")) or l["size"] < 0.85 * big
                   for l in ls):
                continue                                          # display math with small labels under its braces
            # pseudo-code in an algorithm box, a display equation (a frame that only touches the paragraph's edge,
            # padded as it is, does not count)
            if any(_ALGO.match(l["text"]) for l in ls) or any(
                    f.contains(pymupdf.Point((l["bbox"][0] + l["bbox"][2]) / 2, (l["bbox"][1] + l["bbox"][3]) / 2))
                    for f in frames for l in ls):
                continue
            prev = paras[-1] if paras else None
            # a paragraph that runs on into the next column may have footnotes, a figure's labels or its caption
            # between them in the PDF's order: look past those
            def aside(q):
                return q["size"] < size - 0.8 or bool(_CAPTION.match(q["text"]))
            back = len(paras) - 1
            while prev and back > 0 and len(paras) - back <= 6 and aside(prev):
                back -= 1
                prev = paras[back]
            if prev and aside(prev):
                prev = paras[-1]
            if prev:
                pr = prev["boxes"][-1]
                cont = (not prev["heading"] and not _STOP.search(prev["text"])
                        and (text[:1].islower() or prev["text"].endswith(("-", ",")) or text[:1] in ")]},.;:"
                             or (ls[0]["pieces"] and ls[0]["pieces"][0][0] == "m")))
                title = (size > body + 1.5 and abs(size - prev["size"]) < 0.5 and -0.5 * size <= r[1] - pr[3] < size)
                # a run-on into the next column joins; past a display equation in the same column it does not,
                # so each side of the equation is translated (and set) on its own side
                same_col = abs(r[0] - pr[0]) < 0.3 * max(1.0, pr[2] - pr[0])
                if cont and same_col and r[1] - pr[3] > 1.2 * size:
                    cont = False
                if (cont and prev["size"] - 0.8 <= size <= prev["size"] + 0.8) or title:
                    prev["text"] = _join([prev["text"], text])
                    prev["lines"] += ls
                    if r[0] >= pr[0] - 2 and r[2] <= pr[2] + 2 and -0.5 * size <= r[1] - pr[3] < size:
                        prev["boxes"][-1] = [min(pr[0], r[0]), pr[1], max(pr[2], r[2]), r[3]]
                    else:
                        prev["boxes"].append(r)
                    continue
            paras.append({"text": text, "boxes": [r], "size": size, "lines": list(ls), "heading": heading})

        # The right edge of each paragraph's column: the widest paragraph lying in the same column, but never into
        # text to its right on the same rows (the other column, a second author).
        def xo(a, b):
            return min(a[2], b[2]) - max(a[0], b[0])
        for p in paras:
            b0 = p["boxes"][0]
            w = b0[2] - b0[0]
            # paragraphs of the same column: they start where this one does, or overlap it and are not
            # page-wide (a title across both columns)
            same = [q["boxes"][0] for q in paras
                    if q["boxes"][0][2] - q["boxes"][0][0] < 0.6 * W
                    and (abs(q["boxes"][0][0] - b0[0]) < 3 * p["size"]
                         or xo(b0, q["boxes"][0]) > 0.5 * min(w, q["boxes"][0][2] - q["boxes"][0][0]))]
            right = max([q[2] for q in same] + [b0[2]])
            for q in paras:
                for qb in q["boxes"]:
                    if q is not p and qb[0] >= b0[2] - 1 and qb[1] < b0[3] and b0[1] < qb[3]:
                        right = min(right, qb[0] - 6)
            p["col_x1"] = max(right, b0[2])
            # centred lines (a title, an author block): set the translation centred as well
            cx = (b0[0] + b0[2]) / 2
            p["centered"] = (p["heading"] and len(p["boxes"]) == 1 and (
                (len(p["lines"]) > 1 and all(abs((l["bbox"][0] + l["bbox"][2]) / 2 - cx) < 3 for l in p["lines"])
                 and any(l["bbox"][0] - b0[0] > 3 for l in p["lines"]))
                or (len(p["lines"]) == 1 and abs(cx - W / 2) < 3)))
        pictures = [pymupdf.Rect(i["bbox"]) for i in pg.get_image_info()]
        paras = [p for p in paras if not _in_picture(p, pictures, body)]
        paras = _without_figure_labels(paras, body)
        if page == 1:
            paras = _without_front_matter(paras)
        out = []
        for p in paras:
            runs: list[dict] = []
            tags: list[int] = []
            marked = _marked(p["lines"], runs, tags, bold_tags=not p["heading"])
            words = _PROSE.findall(re.sub(r"⟦\d+⟧|</?a\d+>|</?b>", " ", marked))
            if len(words) < 2 and not p["heading"]:
                continue                                          # a display formula with its number: nothing to say
            out.append({"id": f"b{len(out)}", "text": p["text"], "marked": marked, "boxes": p["boxes"], "col_x1": p["col_x1"],
                        "centered": p["centered"],
                        "size": p["size"], "heading": p["heading"], "lines": p["lines"], "runs": runs,
                        "links": [[links[i] for i in t] for t in tags]})
        return out, W, H
