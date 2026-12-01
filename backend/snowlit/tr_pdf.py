"""The translated PDF: each translated paragraph is set into the page itself, as real text (code only, no AI).

For a page, the original text of every paragraph that fits is removed (images, drawings and display maths stay)
and the translation flows into the paragraph's own area: a plain Korean UI face at about the original size,
generous line spacing, left-aligned, bold where the original was bold, growing into empty space below the
paragraph before getting smaller. Inline formulas are drawn back from the original page as vector pieces (a
fraction or a sum with limits gets a taller line), and every link is put back: links inside a paragraph over
their translated words, the others where they were. A paragraph that cannot be set readably keeps its original.
"""
from __future__ import annotations

import os
import re
import sys
from functools import lru_cache

import pymupdf

from .paragraphs import DICT, RAWDICT

_TOKEN = re.compile(r"⟦(\d+)⟧|<(/?)a(\d+)>|<(/?)b>|(\s+)|([^\s⟦<]+|<)")
_CJK = re.compile(r"[\u1100-\u11ff\u3000-\u9fff\uac00-\ud7af\uff00-\uffef]")  # Hangul, CJK, full-width
SERIF = re.compile(r"(?i)times|nimbus.?rom|roman|cmr|lmroman|serif|minion|palatino|garamond|charter|georgia|cambria")
SCALES = (1.0, 0.95, 0.9, 0.85, 0.8, 0.76)      # of the original size; below this the text is too small to read
LEADINGS = (1.45, 1.36, 1.27)                    # line spacing, in font sizes


# Punctuation that may not start a line (it stays with the character before it) and brackets that may not end one
# (they stay with the character after it). The lists are BabelDOC's (rust/pipeline_stages/src/stages/typesetting.rs,
# hung punctuation and "cannot appear at line end"; BabelDOC © the BabelDOC authors (funstory.ai), AGPL-3.0).
NO_START = ",.:;?!，。．、：；！‼？⁇\"'”’」』)]}）〕〉】〗］｝》～·・‧/／⁄–—"
NO_END = "\"'“‘「『([{（〔〈《〖〘〚"
_IDEO = "\u3400-\u9fff\u3040-\u30ff\uf900-\ufaff"
_WIDE_PUNCT = "".join(c for c in NO_START + NO_END if ord(c) >= 0x2000)  # ASCII "." "/" stay inside "95.3%", a URL
_CJK_PIECE = re.compile(
    f"[{re.escape(NO_END)}]*(?:[{_IDEO}]|[^{_IDEO}{re.escape(_WIDE_PUNCT)}]+)[{re.escape(NO_START)}]*"
    f"|[{re.escape(NO_START + NO_END)}]+")
_HANG = set(NO_START) - set("/／⁄–—")   # may hang past the right edge instead of being pushed to the next line


_HANGUL = re.compile(r"[\u1100-\u11ff\u3130-\u318f\uac00-\ud7af]")
_KANA = re.compile(r"[\u3040-\u30ff]")
_HAN = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")


def _system_faces(script: str) -> tuple[str | None, str | None]:
    """A UI face from the operating system for a script ("ko", "ja", "zh"): (regular, bold) font files, or
    (None, None) to use the built-in CJK face."""
    win = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    noto = [("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"),
            ("/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc", "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc"),
            ("/usr/share/fonts/google-noto-cjk/NotoSansCJK-Regular.ttc",
             "/usr/share/fonts/google-noto-cjk/NotoSansCJK-Bold.ttc")]
    table = {
        "ko": {"darwin": [("/System/Library/Fonts/AppleSDGothicNeo.ttc", None)],
               "win32": [(os.path.join(win, "malgun.ttf"), os.path.join(win, "malgunbd.ttf"))],
               "linux": noto + [("/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
                                 "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf")]},
        "ja": {"darwin": [("/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc", "/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc")],
               "win32": [(os.path.join(win, "YuGothR.ttc"), os.path.join(win, "YuGothB.ttc")),
                         (os.path.join(win, "meiryo.ttc"), os.path.join(win, "meiryob.ttc"))],
               "linux": noto},
        "zh": {"darwin": [("/System/Library/Fonts/Hiragino Sans GB.ttc", None), ("/System/Library/Fonts/STHeiti Light.ttc",
                                                                                 "/System/Library/Fonts/STHeiti Medium.ttc")],
               "win32": [(os.path.join(win, "msyh.ttc"), os.path.join(win, "msyhbd.ttc"))],
               "linux": noto},
    }[script]
    for regular, bold in table.get(sys.platform if sys.platform in ("darwin", "win32") else "linux", []):
        if os.path.exists(regular):
            return regular, bold if bold and os.path.exists(bold) else None
    return None, None


@lru_cache(maxsize=1)
def _fonts() -> dict[str, pymupdf.Font | None]:
    out: dict[str, pymupdf.Font | None] = {
        "cjk": pymupdf.Font("cjk"), "serif": pymupdf.Font("tiro"), "sans": pymupdf.Font("helv"),
        "serif-bold": pymupdf.Font("tibo"), "sans-bold": pymupdf.Font("hebo")}
    for script in ("ko", "ja", "zh"):
        regular, bold = _system_faces(script)
        try:
            out[script] = pymupdf.Font(fontfile=regular) if regular else out["cjk"]
            out[script + "-bold"] = pymupdf.Font(fontfile=bold) if bold else None
        except Exception:  # an unreadable font file: the built-in face still covers every CJK script
            out[script], out[script + "-bold"] = out["cjk"], None
    return out


def tokens(text: str) -> list[tuple]:
    """("w", word) | ("s",) a space | ("m", k) a formula | ("o", n) / ("c", n) link tag open / close |
    ("B",) / ("b",) bold on / off."""
    out: list[tuple] = []
    for m in _TOKEN.finditer(text):
        if m.group(1):
            out.append(("m", int(m.group(1))))
        elif m.group(3):
            out.append(("c" if m.group(2) else "o", int(m.group(3))))
        elif m.group(4) is not None:
            out.append(("b",) if m.group(4) else ("B",))
        elif m.group(5):
            out.append(("s",))
        else:
            word = m.group(6)
            if _HAN.search(word) or _KANA.search(word):
                # Chinese and Japanese have no spaces between words: each character may start a line, except
                # that closing punctuation stays with the character before it and opening brackets with the one
                # after it (kinsoku)
                for piece in _CJK_PIECE.findall(word):
                    if out and out[-1][0] == "w" and not (out[-1][1] and out[-1][1][-1].isspace()):
                        out.append(("g",))  # glued: no space before it
                    out.append(("w", piece))
            else:
                out.append(("w", word))
    return out


def _face(text: str, latin: str) -> str:
    """One face for the paragraph, by the script of the translation: Korean, Japanese or Chinese UI face (they have
    Latin too, so English terms inside don't switch fonts); the paper's own kind of Latin face otherwise."""
    if _HANGUL.search(text):
        return "ko"
    if _KANA.search(text):
        return "ja"
    if _HAN.search(text):
        return "zh"
    return latin


def _font(F, face: str, bold: bool, ch: str) -> tuple[pymupdf.Font, bool]:
    """(font, fake_bold): the bold face when there is one, else the regular face drawn twice."""
    f = F.get(face + "-bold") if bold else None
    if f is None:
        f = F[face]
    if not all(f.has_glyph(ord(c)) for c in ch):
        f = F["cjk"]
    return f, bold and F.get(face + "-bold") is None


def _regions(p: dict) -> list[tuple[float, float, float, float]]:
    """Where the translation may go: each of the paragraph's boxes, down to its floor (the lowest the letters may
    reach, see _floors); a one-box paragraph may use its column's full width."""
    out = []
    floors = p.get("floors") or []
    for i, (x0, y0, x1, y1) in enumerate(p["boxes"]):
        if len(p["boxes"]) == 1 and not p.get("centered"):
            x1 = max(x1, p.get("col_x1") or x1)
        out.append((x0, y0, x1, floors[i] if i < len(floors) else y1 + 0.35 * p["size"]))
    return out


def _run_extent(p: dict, k: int) -> tuple[float, float, float]:
    """(width, height above the baseline, depth below it) of formula k."""
    if not 0 < k <= len(p["runs"]):
        return 0.0, 0.0, 0.0
    r = p["runs"][k - 1]
    x0, y0, x1, y1 = r["rect"]
    return x1 - x0, r["base"] - y0, y1 - r["base"]


# BabelDOC measures a run of units that may not be broken before deciding to wrap (typesetting.rs, width_before;
# BabelDOC © the BabelDOC authors (funstory.ai), AGPL-3.0); here a unit is everything written without a space between.
def _unit_width(toks: list[tuple], j: int, p: dict, F, face: str, bold: bool, size: float) -> tuple[float, float]:
    """(width, may hang) of the tokens from j up to the next space or CJK break."""
    w, hang = 0.0, 0.0
    for t in toks[j:]:
        if t[0] in ("s", "g"):
            break
        if t[0] in ("B", "b"):
            bold = t[0] == "B"
        elif t[0] == "m":
            w += _run_extent(p, t[1])[0]
            hang = 0.0
        elif t[0] == "w":
            f, _fake = _font(F, face, bold, t[1])
            w += f.text_length(t[1], size)
            tail = len(t[1]) - len(t[1].rstrip("".join(_HANG)))
            hang = min(f.text_length(t[1][-tail:], size), 0.6 * size) if tail else 0.0
    return w, hang


def flow(text: str, p: dict, size: float, lead: float, face: str):
    """Lay the translation into the paragraph's regions: [(baseline, [(x, kind, value, width, bold)])], or None
    when it does not fit. Left-aligned (centred for a centred title); a line holding a tall formula is taller."""
    F = _fonts()
    toks = tokens(text)
    regions = _regions(p)
    if not regions:
        return None
    asc, desc = 0.88 * size, 0.26 * size
    space = F[face].text_length(" ", size)
    first_indent = max(0.0, p["lines"][0]["bbox"][0] - p["boxes"][0][0]) if p["lines"] else 0.0
    out: list[tuple[float, list]] = []
    ri, i, bold = 0, 0, bool(p["lines"]) and all(l["bold"] for l in p["lines"])
    top = regions[0][1]
    first_base = p["lines"][0]["base"] if p["lines"] else None   # the first line sits where the original did
    first_up = (first_base - p["lines"][0]["bbox"][1]) if p["lines"] else 0.0
    prev_base, prev_ink = None, 0.0     # the line above: baseline, how far its ink goes below it

    while i < len(toks):
        x0, ry0, x1, ry1 = regions[ri]
        start = x0 + (first_indent if not out else 0.0)
        width = x1 - start
        # fill one line
        items: list[list] = []
        x, j, pending, b, fresh = 0.0, i, False, bold, True
        hi, lo = asc, desc
        while j < len(toks):
            t = toks[j]
            if t[0] == "s":
                pending = bool(items)
                fresh = True
                j += 1
                continue
            if t[0] == "g":
                fresh = True
                j += 1
                continue
            if t[0] in ("B", "b"):
                b = t[0] == "B"
                j += 1
                continue
            if t[0] in ("o", "c"):
                items.append([x + (space if pending else 0.0), t[0], t[1], 0.0, b])
                j += 1
                continue
            if t[0] == "m":
                w, up, down = _run_extent(p, t[1])
            else:
                f, _fake = _font(F, face, b, t[1])
                w, up, down = f.text_length(t[1], size), 0.0, 0.0
            gap = space if pending and items else 0.0
            hang = 0.0
            if t[0] == "w" and t[1][-1:] in _HANG:              # a full stop or comma may hang in the margin
                tail = len(t[1]) - len(t[1].rstrip("".join(_HANG)))
                hang = min(f.text_length(t[1][-tail:], size), 0.6 * size)
            if items and x + gap + w - hang > width + 0.3:
                break
            if items and fresh:
                # words and formulas written together (a formula and the particle after it, "(⟦1⟧)") go to
                # the next line together
                uw, uh = _unit_width(toks, j, p, F, face, b, size)
                if uw <= width and x + gap + uw - uh > width + 0.3:
                    break
            if t[0] == "w" and not items and w > width + 0.3:          # a single word wider than the line
                cut = len(t[1])
                f, _fake = _font(F, face, b, t[1])
                while cut > 1 and f.text_length(t[1][:cut], size) > width:
                    cut -= 1
                items.append([0.0, "w", t[1][:cut], f.text_length(t[1][:cut], size), b])
                toks = toks[:j] + [("w", t[1][cut:])] + toks[j + 1:]
                j += 1
                break
            x += gap
            items.append([x, t[0], t[1], w, b])
            x += w
            hi, lo = max(hi, up), max(lo, down)
            pending = fresh = False
            j += 1
        if not items:
            i = j
            continue
        extra_up = hi - asc
        if prev_base is None:
            # the first line keeps the original baseline unless a formula on it is taller than anything the
            # original first line had
            if ri == 0 and first_base is not None:
                base = first_base + max(0.0, hi - max(asc, first_up))
            else:
                base = top + hi
        else:
            # a formula taller than the line may use the room the letters above leave (they reach ~0.15em
            # below their baseline), as TeX sets it, rather than push the line down by a full descent
            base = prev_base + max(lead * size, prev_ink + hi + 0.08 * size)
        if base + lo > ry1:                           # no room left in this region: go on in the next one
            ri += 1
            if ri >= len(regions):
                return None
            top = regions[ri][1]
            first_base = None
            prev_base, prev_ink = None, 0.0
            continue
        if p.get("centered"):
            shift = (x1 - start - x) / 2
            for it in items:
                it[0] += shift
        out.append((base, [(start + it[0], it[1], it[2], it[3], it[4]) for it in items]))
        prev_base, prev_ink = base, max(0.15 * size, lo if lo > desc else 0.0)
        bold = b
        i = j
        del extra_up
    return out


def fit(text: str, p: dict, latin: str, max_scale: float = 1.0):
    """The largest readable setting not above max_scale: (size, layout) or None."""
    face = _face(text, latin)
    for scale in SCALES:
        if scale > max_scale + 1e-6:
            continue
        for lead in LEADINGS:
            lay = flow(text, p, p["size"] * scale, lead, face)
            if lay is not None:
                return p["size"] * scale, lay
    return None


def _color(c: int) -> tuple[float, float, float]:
    return ((c >> 16) & 255) / 255, ((c >> 8) & 255) / 255, (c & 255) / 255


def _vector_copy(doc: pymupdf.Document, pno: int, runs: list[pymupdf.Rect],
                 around: list[pymupdf.Rect] | None = None) -> pymupdf.Document:
    """The page drawn as paths only (no text objects, no pictures). Formula pieces are cut out of it with their
    exact glyph boxes, so they look like the original and add no stray text to the page's text layer. A letter of
    the text around a formula whose ink reaches into the formula's box, or into the strip just above or below it
    (`around`), is taken out first: no edge of it comes along ("r" of "Var" before "[x]"), and the formula's own
    ink can be measured there (_grow_to_ink)."""
    zones = runs + (around or [])
    tmp = pymupdf.open()
    tmp.insert_pdf(doc, from_page=pno, to_page=pno)
    tp = tmp[0]
    near = []
    for b in tp.get_text("rawdict", flags=RAWDICT)["blocks"]:
        for ln in b.get("lines", []):
            for sp in ln["spans"]:
                for c in sp["chars"]:
                    r = pymupdf.Rect(c["bbox"])
                    mid = (r.tl + r.br) / 2
                    if (c["c"].strip() and any(q.intersects(r) for q in zones)
                            and not any(q.contains(mid) for q in runs)):
                        near.append(mid)
    for mid in near:  # a dot at the letter's centre removes that letter only, not a big symbol around it
        tp.add_redact_annot(pymupdf.Rect(mid.x - 0.2, mid.y - 0.2, mid.x + 0.2, mid.y + 0.2))
    if near:
        tp.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
    # pictures go (they would make the copy heavy); thin bars drawn as tiny images (a fraction bar in a
    # Ghostscript-made PDF) stay, they are part of the formulas
    pics = [pymupdf.Rect(i["bbox"]) for i in tp.get_image_info() if not _thin(pymupdf.Rect(i["bbox"]))]
    for r in pics:
        tp.add_redact_annot(r)
    if pics:
        tp.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_REMOVE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                            text=pymupdf.PDF_REDACT_TEXT_NONE)
    svg = tp.get_svg_image(text_as_path=True)
    return pymupdf.open("pdf", pymupdf.open("svg", svg.encode()).convert_to_pdf())


def _strip(run: dict, size: float) -> pymupdf.Rect:
    """Where a formula's ink may reach beyond its glyph boxes: an accent over it, a limit under it."""
    r = pymupdf.Rect(run["rect"])
    return pymupdf.Rect(r.x0, r.y0 - 0.5 * size, r.x1, r.y1 + 0.35 * size)


def _grow_to_ink(vec: pymupdf.Document, items: list[tuple[dict, dict]]) -> None:
    """Grow each formula's box over the ink that touches it. The glyph boxes PDF text gives are not always where
    the glyph is drawn: a wide hat from a math extension font is reported a line lower than its ink, and would be
    left behind. The ink is measured in the vector copy, where the letters of the lines around were taken out."""
    page = vec[0]
    for p, run in items:
        s = p["size"]
        r = pymupdf.Rect(run["rect"])
        win = _strip(run, s) & page.rect
        if win.is_empty or r.height <= 0:
            continue
        pix = page.get_pixmap(clip=win, dpi=216, colorspace=pymupdf.csGRAY)
        k = pix.height / win.height
        rows = [min(pix.samples[y * pix.stride:y * pix.stride + pix.width] or b"\xff") < 160
                for y in range(pix.height)]
        tol = max(1, int(0.15 * s * k))     # an accent sits a little apart from its letter
        lo = max(0, min(pix.height - 1, int((r.y0 - win.y0) * k)))
        hi = max(0, min(pix.height - 1, int((r.y1 - win.y0) * k)))
        top, gap = lo, 0
        for y in range(lo - 1, -1, -1):
            gap = 0 if rows[y] else gap + 1
            if gap > tol:
                break
            if rows[y]:
                top = y
        bottom, gap = hi, 0
        for y in range(hi + 1, pix.height):
            gap = 0 if rows[y] else gap + 1
            if gap > tol:
                break
            if rows[y]:
                bottom = y
        run["rect"] = (r.x0, min(r.y0, win.y0 + top / k), r.x1, max(r.y1, win.y0 + (bottom + 1) / k))


def _thin(r: pymupdf.Rect) -> bool:
    return r.height <= 2 and r.width >= 1 and r.width > 2 * r.height


def _rules(page: pymupdf.Page) -> list[pymupdf.Rect]:
    """Thin horizontal strokes and bars, drawn as paths or as tiny images: fraction bars, the overline of a
    radical."""
    out = []
    for r, img in [(d.get("rect"), False) for d in page.get_drawings()] + [
            (pymupdf.Rect(i["bbox"]), True) for i in page.get_image_info()]:
        if r is not None and _thin(pymupdf.Rect(r)):
            q = pymupdf.Rect(r)
            q.img = img
            out.append(q)
    return out


# Adapted from BabelDOC's assignment of curves to formulas (rust/pipeline_stages/src/stages/styles_and_formulas.rs,
# assign_elements, flat curves; BabelDOC © the BabelDOC authors (funstory.ai), AGPL-3.0): a flat stroke at least
# 85% under a formula's width, within 4pt of its height, is part of that formula.
def _attach_rules(p: dict, rules: list[pymupdf.Rect]) -> None:
    """A fraction bar or radical overline belongs to the formula over and under it: it moves with the formula and
    is removed from its old place."""
    for run in p["runs"]:
        r = pymupdf.Rect(run["rect"])
        run["rules"] = []
        for q in rules:
            mid = (q.y0 + q.y1) / 2
            if (min(q.x1, r.x1) - max(q.x0, r.x0)) >= 0.85 * q.width and r.y0 - 4 <= mid <= r.y1 + 4 \
                    and q.width <= r.width + 6:
                r |= q
                run["rules"].append(q)
        run["rect"] = tuple(r)


def _ink(lay, size: float, p: dict) -> list[pymupdf.Rect]:
    """The area each laid-out line covers: its words and formulas, ascent to descent."""
    out = []
    for base, items in lay:
        vis = [it for it in items if it[1] in ("w", "m")]
        if not vis:
            continue
        up, down = 0.88 * size, 0.26 * size
        for it in vis:
            if it[1] == "m":
                _w, u, d = _run_extent(p, it[2])
                up, down = max(up, u), max(down, d)
        out.append(pymupdf.Rect(min(it[0] for it in vis), base - up, max(it[0] + it[3] for it in vis), base + down))
    return out


def _hits(a: pymupdf.Rect, b: pymupdf.Rect, tol: float = 0.4) -> bool:
    return min(a.x1, b.x1) - max(a.x0, b.x0) > tol and min(a.y1, b.y1) - max(a.y0, b.y0) > tol


def set_page(doc: pymupdf.Document, pno: int, paras: list[dict], translations: dict[str, str]) -> dict:
    """Put the translations into page `pno` (0-based) of `doc`, in place. Returns {"set": [ids], "kept": [ids],
    "why": {id: reason} for the paragraphs that keep their original, "ink": {id: [rect]} what each set paragraph
    covers, line by line, "redrawn": the glyphs outside them that were drawn back as paths}."""
    page = doc[pno]
    why: dict[str, str] = {}
    lines = _page_lines(page)
    rules = _rules(page)
    _floors(page, paras, lines)
    todo = []
    for p in paras:
        if not translations.get(p["id"]):
            continue
        _attach_rules(p, rules)
        # text inside the paragraph that belongs to no line and no formula, or a formula part left on a row of
        # its own: too uncertain to move
        if not _attach_foreign(lines, p) or _orphan_formula_row(p):
            why[p["id"]] = "formula"
            continue
        todo.append(p)
    items = [(p, r) for p in todo for r in p["runs"]]
    vec = None
    if items:   # the formulas' ink, cut from the page as it is now, before its text is removed
        vec = _vector_copy(doc, pno, [pymupdf.Rect(r["rect"]) for _p, r in items],
                           [_strip(r, p["size"]) for p, r in items])
        _grow_to_ink(vec, items)
    cands = []
    for p in todo:
        tx = translations[p["id"]]
        latin = "serif" if SERIF.search(p["lines"][0]["font"]) else "sans"
        got = fit(tx, p, latin)
        if got is None:
            why[p["id"]] = "room"
            continue
        cands.append([p, tx, latin, got])
    # One size for the body text of the page, like a typeset page: as in BabelDOC's typesetting (most common
    # scale weighted by characters, smaller wins a tie; every paragraph capped there, typesetting.rs preprocess;
    # BabelDOC © the BabelDOC authors (funstory.ai), AGPL-3.0), here per page.
    votes: dict[float, int] = {}
    for p, tx, _l, got in cands:
        if not p["heading"]:
            sc = round(got[0] / p["size"], 2)
            votes[sc] = votes.get(sc, 0) + len(tx)
    if votes:
        limit = max(votes, key=lambda sc: (votes[sc], -sc))
        for c in cands:
            p, tx, latin, got = c
            if not p["heading"] and got[0] / p["size"] > limit + 1e-6:
                c[3] = fit(tx, p, latin, limit) or got

    # Nothing may overlap: each layout against the others, the text that stays and the pictures. A paragraph that
    # runs into something is set smaller, else it keeps its original (and its lines become obstacles in turn).
    pictures = [r for r in (pymupdf.Rect(i["bbox"]) for i in page.get_image_info()) if not _thin(r)]
    # (a paragraph dropped this round puts its original back, so the others are checked again against it)
    for _round in range(len(cands) + 4):
        boxes = [pymupdf.Rect(b) for p, *_ in cands for b in p["boxes"]]
        stay = [r for r in lines if not any(q.contains((r.tl + r.br) / 2) for q in boxes)] + pictures
        inks = [_ink(c[3][1], c[3][0], c[0]) for c in cands]
        bad = set()
        for i, ink in enumerate(inks):
            own = [pymupdf.Rect(b) for b in cands[i][0]["boxes"]]
            others = [r for j, o in enumerate(inks) if j != i for r in o]
            if any(_hits(a, r) for a in ink for r in others) or any(
                    _hits(a, r) and not any(q.contains((r.tl + r.br) / 2) for q in own) for a in ink for r in stay):
                bad.add(i)
        if not bad:
            break
        for i in sorted(bad, reverse=True):
            p, tx, latin, (size, _lay) = cands[i]
            smaller = fit(tx, p, latin, size / p["size"] - 0.04) if _round < 3 else None
            if smaller is None:
                why[p["id"]] = "overlap"
                del cands[i]
            else:
                cands[i][3] = smaller
    plans = [tuple(c) for c in cands]
    kept = [p["id"] for p in paras if p["id"] in why]
    if not plans:
        return {"set": [], "kept": kept, "why": why, "ink": {}, "redrawn": ""}

    runs = [pymupdf.Rect(r["rect"]) for p, *_ in plans for r in p["runs"]]
    boxes = [pymupdf.Rect(b) for p, *_ in plans for b in p["boxes"]]
    keep = _glyphs(page, boxes + runs)     # the text that must stay as it is
    snapshot = pymupdf.open()
    snapshot.insert_pdf(doc, from_page=pno, to_page=pno)
    links = page.get_links()
    moved = {id(lk) for p, *_ in plans for grp in p["links"] for lk in grp}
    # The bars of the formulas that move (a pass of its own: removing drawings is slow on a page with a big
    # vector figure, so it runs only when there are bars, and only over them).
    bars = [q for p, *_ in plans for r in p["runs"] for q in r.get("rules", [])]
    if bars:
        for q in bars:
            page.add_redact_annot(q + (-0.3, -0.3, 0.3, 0.3))
        page.apply_redactions(
            images=pymupdf.PDF_REDACT_IMAGE_PIXELS if any(q.img for q in bars) else pymupdf.PDF_REDACT_IMAGE_NONE,
            graphics=(pymupdf.PDF_REDACT_LINE_ART_NONE if all(q.img for q in bars)
                      else pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED),
            text=pymupdf.PDF_REDACT_TEXT_NONE)
    # Remove the original text: a thin band through the letters of every piece of text inside a translated
    # paragraph, at its own baseline (so glyphs of a formula just above or below, whose boxes reach into the line,
    # are not touched, and a tall symbol on the line does not move the band off the words), plus each inline
    # formula's own box.
    for r in runs:
        page.add_redact_annot(r + (-0.3, -0.3, 0.3, 0.3))
    for b in page.get_text("dict", flags=DICT)["blocks"]:
        for ln in b.get("lines", []):
            for sp in ln["spans"]:
                x0, _y0, x1, _y1 = sp["bbox"]
                base, size = sp["origin"][1], sp["size"]
                mid = pymupdf.Point((x0 + x1) / 2, base - 0.35 * size)
                if sp["text"].strip() and any(q.contains(mid) for q in boxes):
                    page.add_redact_annot(pymupdf.Rect(x0, base - 0.5 * size, x1, base - 0.2 * size))
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
    # Redaction goes by a glyph's font box, which for a big math symbol (a hat, a sum) reaches far beyond its ink:
    # a glyph outside the translated paragraphs that went with a neighbouring line is drawn back as it was.
    left = {(c, round(r.x0, 1), round(r.y0, 1)) for c, r in _glyphs(page, boxes + runs)}
    lost = [(c, r) for c, r in keep if (c, round(r.x0, 1), round(r.y0, 1)) not in left]
    # Formula pieces and glyphs drawn back go onto one overlay page, put on the page once: placing each piece on
    # the page itself makes PyMuPDF scan all of the page's resources every time (a minute on a page with a big
    # figure).
    overlay = pymupdf.open()
    ov = overlay.new_page(width=page.rect.width, height=page.rect.height)
    if lost:
        full = _vector_copy(snapshot, 0, [])
        for _c, r in lost:
            ov.show_pdf_page(r + (-0.2, -0.2, 0.2, 0.2), full, 0, clip=r + (-0.2, -0.2, 0.2, 0.2))
    for lk in page.get_links():
        page.delete_link(lk)

    F = _fonts()
    new_links: list[tuple[dict, pymupdf.Rect]] = []
    for p, tx, latin, (size, lay) in plans:
        face = _face(tx, latin)
        color = _color(p["lines"][0]["color"])
        writers: dict[int, pymupdf.TextWriter] = {}
        open_at: dict[int, tuple[int, float]] = {}
        for li, (base, items) in enumerate(lay):
            for x, kind, val, w, bold in items:
                if kind == "w":
                    f, fake = _font(F, face, bold, val)
                    tw = writers.setdefault(id(f), pymupdf.TextWriter(page.rect))
                    tw.append((x, base), val, font=f, fontsize=size)
                    if fake:
                        tw.append((x + size * 0.035, base), val, font=f, fontsize=size)
                elif kind == "m" and vec and 0 < val <= len(p["runs"]):
                    run = p["runs"][val - 1]
                    r = pymupdf.Rect(run["rect"])
                    dy = base - run["base"]
                    ov.show_pdf_page(pymupdf.Rect(x, r.y0 + dy, x + r.width, r.y1 + dy), vec, 0, clip=r)
                elif kind == "o":
                    open_at[val] = (li, x)
                elif kind == "c" and val in open_at:
                    new_links += _link_rects(p, val, open_at.pop(val), (li, x), lay, size)
        for tw in writers.values():
            tw.write_text(page, color=color)

    if lost or vec:
        page.show_pdf_page(page.rect, overlay, 0)
    for lk in links:  # links outside the translated paragraphs go back where they were
        if id(lk) not in moved and not any(_inside(lk["from"], p) for p, *_ in plans):
            page.insert_link(_clean(lk))
    for lk, r in new_links:
        page.insert_link(_clean({**lk, "from": r}))
    ink = {p["id"]: [tuple(r) for r in _ink(lay, size, p)] for p, _tx, _l, (size, lay) in plans}
    return {"set": [p["id"] for p, *_ in plans], "kept": kept, "why": why, "ink": ink,
            "redrawn": "".join(c for c, _r in lost)}


def _glyphs(page: pymupdf.Page, away: list[pymupdf.Rect]) -> list[tuple[str, pymupdf.Rect]]:
    """The page's glyphs (character, exact box) whose centre is in none of the rects `away`."""
    out = []
    for b in page.get_text("rawdict", flags=RAWDICT)["blocks"]:
        for ln in b.get("lines", []):
            for sp in ln["spans"]:
                for c in sp["chars"]:
                    r = pymupdf.Rect(c["bbox"])
                    if c["c"].strip() and not r.is_empty and not any(q.contains((r.tl + r.br) / 2) for q in away):
                        out.append((c["c"], r))
    return out


def _orphan_formula_row(p: dict) -> bool:
    """A row of the paragraph that is only a small formula part (the limits of a sum that joined no row)."""
    return any(all(q[0] == "m" or not q[1].strip() for q in l["pieces"]) and l["size"] < 0.85 * p["size"]
               for l in p["lines"])


def _floors(page: pymupdf.Page, paras: list[dict], lines: list[pymupdf.Rect]) -> None:
    """For each box of each paragraph, the lowest its translation's letters may reach (p["floors"]): above the
    next text line, picture or drawing below it in its column, with a little air. Within its own box a
    paragraph may come close to what follows; past its box (growing into empty space) it keeps a line's gap."""
    H = page.rect.height
    things = [(r, min(r.y0, r.base - 0.88 * r.size)) for r in lines]
    things += [(pymupdf.Rect(i["bbox"]), i["bbox"][1]) for i in page.get_image_info()]
    things += [(pymupdf.Rect(d["rect"]), d["rect"].y0) for d in page.get_drawings()
               if d.get("rect") and d["rect"].width < 0.8 * page.rect.width]
    for p in paras:
        own = [pymupdf.Rect(b) for b in p["boxes"]]
        s = p["size"]
        p["floors"] = []
        for i, (x0, y0, x1, y1) in enumerate(p["boxes"]):
            if len(p["boxes"]) == 1:
                x1 = max(x1, p.get("col_x1") or x1)
            # what lies below: starts under the box's top (a figure beside it is not below it)
            below = [top for t, top in things if t.x0 < x1 - 1 and x0 + 1 < t.x1 and (t.y0 + t.y1) / 2 > y1
                     and t.y0 > y0 + 0.3 * s and not any(q.contains((t.tl + t.br) / 2) for q in own)]
            nxt = min(below + [H * 0.95])
            floor = min(nxt - 0.15 * s, max(y1 + 0.3 * s, min(nxt - 0.9 * s, H * 0.93)))
            # a line may always sit on the lowest baseline the original used in this box
            bases = [l["base"] for l in p["lines"] if y0 - 1 <= l["base"] <= y1 + 1 and x0 - 1 <= l["bbox"][0] <= x1]
            p["floors"].append(max([floor] + [b + 0.26 * s + 0.01 for b in bases]))


def _page_lines(page: pymupdf.Page) -> list[pymupdf.Rect]:
    """Every text line of the page (exact glyph boxes); each Rect carries its text, baseline and size as .text,
    .base and .size."""
    out = []
    for b in page.get_text("dict", flags=DICT | pymupdf.TEXT_ACCURATE_BBOXES)["blocks"]:
        for ln in b.get("lines", []):
            t = "".join(s["text"] for s in ln["spans"])
            if t.strip() and abs(ln["dir"][1]) < 0.2:
                r = pymupdf.Rect(ln["bbox"])
                main = max(ln["spans"], key=lambda s: len(s["text"].strip()))
                r.text, r.base, r.size = t, main["origin"][1], main["size"]
                out.append(r)
    return out


def _attach_foreign(lines: list[pymupdf.Rect], p: dict) -> bool:
    """Text inside the paragraph that is not on its own lines (the numerator and denominator of an inline
    fraction, the limits of a sum) joins the formula it sits over or under, which then makes its line taller.
    False when such text belongs to no formula: the paragraph keeps its original."""
    own = [pymupdf.Rect(l["bbox"]) for l in p["lines"]]
    boxes = [pymupdf.Rect(b) for b in p["boxes"]]
    for r in lines:
        c = pymupdf.Point((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)
        if not any(q.contains(c) for q in boxes) or any((o & r).get_area() > 0.5 * r.get_area() for o in own):
            continue
        if re.search(r"[a-z]{2,}", getattr(r, "text", "")):
            return False                      # words of the paragraph out of line: too uncertain to move
        near = [run for run in p["runs"] if run["rect"][0] - 2 <= c.x <= run["rect"][2] + 2
                and abs(c.y - run["base"]) < 1.8 * p["size"]]
        if not near:
            return False
        run = min(near, key=lambda q: abs(c.y - q["base"]))
        run["rect"] = tuple(pymupdf.Rect(run["rect"]) | r)
    return all(run["rect"][3] - run["rect"][1] < 3.2 * p["size"] for run in p["runs"])


def _inside(r: pymupdf.Rect, p: dict) -> bool:
    c = pymupdf.Point((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)
    return any(pymupdf.Rect(b).contains(c) for b in p["boxes"])


def _link_rects(p, n, start, end, lay, size):
    """Rectangles over the words between <aN> and </aN> (one per line). When the tag carries several links (name
    and year of a citation), they share the words in order, in proportion to their original widths."""
    if not 0 < n <= len(p["links"]):
        return []
    group = p["links"][n - 1]
    (l0, x0), (l1, x1) = start, end
    pieces = []
    for li, (base, items) in enumerate(lay):
        if li < l0 or li > l1:
            continue
        xs = [it[0] for it in items if it[1] in ("w", "m")] + [it[0] + it[3] for it in items if it[1] in ("w", "m")]
        a = x0 if li == l0 else min(xs or [x0])
        b = x1 if li == l1 else max(xs or [x1])
        if b - a > 0.5:
            pieces.append((a, b, base))
    total = sum(b - a for a, b, _ in pieces)
    if not pieces or total <= 0:
        return []
    widths = [max(1.0, lk["from"].width) for lk in group]
    bounds = [sum(widths[:i + 1]) / sum(widths) * total for i in range(len(group))]
    out, k, used = [], 0, 0.0
    for a, b, base in pieces:
        x = a
        while x < b - 0.01 and k < len(group):
            take = min(b, x + (bounds[k] - used))
            out.append((group[k], pymupdf.Rect(x, base - size * 0.85, take, base + size * 0.25)))
            used += take - x
            x = take
            if used >= bounds[k] - 0.01:
                k += 1
    return out


def _clean(lk: dict) -> dict:
    return {k: v for k, v in lk.items() if k not in ("xref", "id")}
