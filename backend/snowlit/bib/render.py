"""Render a structured bibliographic record as Classic BibTeX.

Rules (docs/CITATION_ENGINE.md §7): one record always renders to the same text;
presets change only which verified fields appear, never their values.

  compact   title, author, booktitle/journal, year, pages, volume/number, arXiv ids;
            DOI (else URL) only when venue + pages/volume (or an arXiv id) don't identify the paper
  standard  compact + DOI; URL when there is no DOI; series (e.g. LNCS) when present   [default]
  extended  every verified field we have: + URL, publisher, series, editor, ISBN, ...
  custom    the core plus the groups the user ticked (`fields`)
  always    publisher for books/chapters (required by classic styles); a series whenever its volume is shown

Where a standard exists Snowlit follows it: arXiv's own export fields for preprints
(eprint/archivePrefix/primaryClass) and Classic BibTeX accent commands for
non-ASCII letters. Classic styles (plain, unsrt, plainnat, abbrvnat, IEEEtran)
ignore eprint, so an arXiv @misc also gets howpublished = {arXiv preprint
arXiv:ID}; compiled 2026-11-30: the ID prints exactly once in all five.
Venue names and author format are still dblp's (TODO: venue registry, "Last, First").
"""
from __future__ import annotations

import re
import unicodedata

PRESETS = ("compact", "standard", "extended", "custom")
# groups the user can tick in "custom" -> BibTeX fields
OPTIONAL_FIELDS = {
    "pages": ["pages"],
    "volume": ["volume", "number"],
    "doi": ["doi"],
    "url": ["url"],
    "series": ["series"],
    "publisher": ["publisher"],
    "editor": ["editor"],
    "isbn": ["isbn", "issn"],
}
DEFAULT_FIELDS = ["pages", "volume", "doi", "series"]  # custom starts as standard-like
CORE = {"title", "author", "booktitle", "journal", "howpublished", "year", "eprint", "archiveprefix",
        "primaryclass", "note"}
ORDER = ["title", "author", "booktitle", "journal", "howpublished", "year", "pages", "volume", "number",
         "doi", "url", "eprint", "archiveprefix", "primaryclass", "series", "publisher", "editor",
         "month", "address", "isbn", "issn", "note"]
_NAMES = {"archiveprefix": "archivePrefix", "primaryclass": "primaryClass"}
_IDENTIFIERS = {"doi", "url", "eprint", "archiveprefix", "primaryclass", "isbn", "issn"}
_TEXT = {"title", "author", "booktitle", "journal", "howpublished", "publisher", "series", "editor",
         "address", "note"}

# ---------------------------------------------------------------- Unicode -> Classic BibTeX
# combining mark -> LaTeX accent command (written as code points so the source stays readable)
_ACCENTS = {chr(cp): cmd for cp, cmd in [
    (0x0300, "`"), (0x0301, "'"), (0x0302, "^"), (0x0303, "~"), (0x0308, '"'), (0x030A, "r"),
    (0x0327, "c"), (0x030C, "v"), (0x0304, "="), (0x0307, "."), (0x0306, "u"), (0x030B, "H"),
    (0x0328, "k"), (0x0323, "d"), (0x0331, "b"),  # dot below (Vietnamese), macron below
]}
_LETTERS = {"ß": r"{\ss}", "ø": r"{\o}", "Ø": r"{\O}", "æ": r"{\ae}", "Æ": r"{\AE}", "œ": r"{\oe}",
            "Œ": r"{\OE}", "ł": r"{\l}", "Ł": r"{\L}", "ı": r"{\i}", "ȷ": r"{\j}", "å": r"{\aa}", "Å": r"{\AA}",
            "–": "--", "—": "---", "‘": "`", "’": "'", "“": "``", "”": "''", chr(0xA0): "~"}
_DOTLESS = {"i": r"\i", "j": r"\j"}
_BELOW = {"d", "c", "b", "k"}


def latexify(s: str) -> tuple[str, list[str]]:
    r"""Unicode -> Classic BibTeX accent commands, each wrapped in braces: {\"a}, {\'e}, {\c{c}},
    {\'\i}, and nested for stacked marks: {\~{\^{e}}} (Vietnamese ễ). Decomposed input is composed
    first. Returns (text, characters left as they were because Classic BibTeX has no form for them)."""
    out, bad = [], []
    for ch in unicodedata.normalize("NFC", s):
        if ord(ch) < 128:
            out.append(ch)
        elif ch in _LETTERS:
            out.append(_LETTERS[ch])
        else:
            d = unicodedata.normalize("NFD", ch)
            base, marks = d[0], d[1:]
            if ord(base) < 128 and marks and all(m in _ACCENTS for m in marks):
                t = _DOTLESS.get(base, base)
                # marks above the letter go innermost, marks below (dot, cedilla, ogonek, bar) outermost:
                # \d{\u{a}} sets Vietnamese ặ correctly, \u{\d{a}} leaves the breve floating
                for m in sorted(marks, key=lambda m: _ACCENTS[m] in _BELOW):
                    a = _ACCENTS[m]
                    if a.isalpha() or len(marks) > 1 or t.startswith("\\"):
                        t = "\\" + a + "{" + t + "}"
                    else:
                        t = "\\" + a + t
                out.append("{" + t + "}")
            else:
                out.append(ch)
                bad.append(ch)
    return "".join(out), bad


# ---------------------------------------------------------------- escaping
def _escape_text(v: str) -> str:
    """Escape LaTeX specials (& % # _) outside $...$ math; already-escaped ones are left alone."""
    parts = re.split(r"(\$[^$]*\$)", v)
    return "".join(p if p.startswith("$") and p.endswith("$") and len(p) > 1
                   else re.sub(r"(?<!\\)([&%#_])", r"\\\1", p) for p in parts)


def _balanced(v: str) -> bool:
    depth = 0
    for ch in v:
        depth += (ch == "{") - (ch == "}")
        if depth < 0:
            return False
    return depth == 0


def _clean(v: str, field: str, unicode: str, warn: list[str]) -> str:
    v = re.sub(r"\s+", " ", str(v or "")).strip()
    if field in _IDENTIFIERS:
        return v.replace("{", "%7B").replace("}", "%7D")  # identifiers verbatim; braces would break BibTeX
    if not _balanced(v):  # checked before accents are added, so their braces survive
        v = v.replace("{", "").replace("}", "")
    v = _escape_text(v)
    if unicode == "latex" and field in _TEXT:
        v, bad = latexify(v)
        warn.extend(bad)
    return v


def _protect(title: str) -> str:
    """Brace acronyms/proper nouns on the Unicode title, before accents become LaTeX commands,
    so ÉCOLE ends up as {{\\'E}COLE} rather than {\\'E}{COLE}."""
    from .bibtex import parse_entry, protect_title
    if not _balanced(title):  # a stray brace from the source: drop braces, then protect
        title = title.replace("{", "").replace("}", "")
    e = parse_entry(protect_title("@misc{x, title = {" + title + "}}"))
    return e.fields.get("title", title) if e else title


def pages(v: str) -> str:
    return re.sub(r"\s*[-–—]+\s*", "--", v.strip()) if v else ""


# ---------------------------------------------------------------- preset logic
def _allowed(rec: dict, etype: str, preset: str, custom: list[str] | None) -> set[str]:
    allowed = set(CORE)
    groups = lambda *gs: {f for g in gs for f in OPTIONAL_FIELDS[g]}
    identified = (bool(rec.get("booktitle") or rec.get("journal")) and bool(rec.get("pages") or rec.get("volume"))) \
        or bool(rec.get("eprint"))
    if preset == "custom":
        allowed |= groups(*[g for g in (custom if custom is not None else DEFAULT_FIELDS) if g in OPTIONAL_FIELDS])
    elif preset == "extended":
        allowed |= groups(*OPTIONAL_FIELDS) | {"month", "address"}
    else:  # compact / standard
        allowed |= groups("pages", "volume")
        if preset == "standard":
            allowed |= groups("doi", "series")
            if not rec.get("doi"):
                allowed.add("url")
        elif not identified:  # venue + pages/volume (or an arXiv id) don't pin it down: keep a locator
            allowed.add("doi" if rec.get("doi") else "url")
    if etype in ("book", "incollection", "techreport"):
        allowed.add("publisher")  # required by classic styles
    if rec.get("series") and "volume" in allowed:
        allowed.add("series")  # an LNCS volume number means nothing without its series
    return allowed


def record_fields(rec: dict, preset: str = "standard", custom: list[str] | None = None,
                  unicode: str = "latex", protect: bool = False) -> tuple[str, dict, list[str]]:
    """(entry type, {field: value}, characters left as Unicode) for a record."""
    preset = preset if preset in PRESETS else "standard"
    etype = rec.get("type") or "misc"
    f: dict[str, str] = {
        "title": _protect(rec.get("title", "")) if protect else rec.get("title", ""),
        "author": " and ".join(a for a in rec.get("authors") or [] if a),
        "booktitle": rec.get("booktitle", ""),
        "journal": rec.get("journal", ""),
        "year": rec.get("year", ""),
        "pages": pages(rec.get("pages", "")),
        "volume": rec.get("volume", ""),
        "number": rec.get("number", ""),
        "doi": rec.get("doi", ""),
        "url": rec.get("url", ""),
        "series": rec.get("series", ""),
        "publisher": rec.get("publisher", ""),
        "editor": " and ".join(rec.get("editors") or []),
        "isbn": rec.get("isbn", ""),
        "issn": rec.get("issn", ""),
        "note": rec.get("note", ""),
    }
    allowed = _allowed(rec, etype, preset, custom)
    if rec.get("eprint") and (etype == "misc" or rec.get("journal") == "CoRR"):
        f.update({"eprint": rec["eprint"], "archiveprefix": "arXiv", "primaryclass": rec.get("primaryclass", "")})
        if etype == "misc":
            f["howpublished"] = f"arXiv preprint arXiv:{rec['eprint']}"
        if rec.get("journal") == "CoRR":
            allowed.add("volume")  # "abs/2408.00714" is how dblp cites CoRR
    warn: list[str] = []
    out = {k: _clean(v, k, unicode, warn) for k, v in f.items() if v and k in allowed}
    return etype, out, sorted(set(warn))


def render_full(rec: dict, key: str = "snowlit", preset: str = "standard", custom: list[str] | None = None,
                unicode: str = "latex", protect: bool = False) -> tuple[str, list[str]]:
    """(BibTeX text, characters left as Unicode because Classic BibTeX has no form for them)."""
    etype, f, warn = record_fields(rec, preset, custom, unicode, protect)
    width = max(len(_NAMES.get(k, k)) for k in f) if f else 0
    lines = [f"@{etype}{{{key},"]
    names = [k for k in ORDER if k in f]
    for i, k in enumerate(names):
        comma = "," if i < len(names) - 1 else ""
        lines.append(f"  {_NAMES.get(k, k).ljust(width)} = {{{f[k]}}}{comma}")
    lines.append("}")
    return "\n".join(lines), warn


def render(rec: dict, key: str = "snowlit", preset: str = "standard", custom: list[str] | None = None,
           unicode: str = "latex", protect: bool = False) -> str:
    return render_full(rec, key, preset, custom, unicode, protect)[0]
