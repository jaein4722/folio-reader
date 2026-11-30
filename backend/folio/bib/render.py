"""Render a structured bibliographic record as BibTeX in one consistent house style.

Records come from authoritative sources (dblp, Crossref, arXiv) and are built
by code only. The same record always renders to the same text; which optional
fields appear is a user setting (`bib_fields`).

TODO (owner to decide, see ROADMAP): venue-name style (dblp's full proceedings
title vs. "Full Name (ABBR)" vs. abbreviation) and author format ("First Last"
vs. "Last, First"). Today: dblp's full title and "First Last", as dblp did.
"""
from __future__ import annotations

import re

# user-selectable groups -> BibTeX fields
OPTIONAL_FIELDS = {
    "pages": ["pages"],
    "volume": ["volume", "number"],
    "doi": ["doi"],
    "publisher": ["publisher"],
    "url": ["url"],
}
DEFAULT_FIELDS = ["pages", "volume", "doi", "url"]
ORDER = ["author", "title", "booktitle", "journal", "volume", "number", "pages", "publisher", "year",
         "doi", "url", "eprint", "archiveprefix", "primaryclass"]
_ALWAYS = {"author", "title", "booktitle", "journal", "year", "eprint", "archiveprefix", "primaryclass"}
_NAMES = {"archiveprefix": "archivePrefix", "primaryclass": "primaryClass"}


_IDENTIFIERS = {"doi", "url", "eprint", "archiveprefix", "primaryclass"}


def _escape_text(v: str) -> str:
    """Escape LaTeX specials (& % # _) outside $...$ math; already-escaped ones are left alone."""
    parts = re.split(r"(\$[^$]*\$)", v)
    return "".join(p if p.startswith("$") and p.endswith("$") and len(p) > 1
                   else re.sub(r"(?<!\\)([&%#_])", r"\\\1", p) for p in parts)


def _clean(v: str, field: str = "") -> str:
    v = re.sub(r"\s+", " ", str(v or "")).strip()
    if field in _IDENTIFIERS:
        return v.replace("{", "%7B").replace("}", "%7D")  # identifiers verbatim; braces would break BibTeX
    v = _escape_text(v)
    depth = 0
    for ch in v:  # keep braces only if balanced
        depth += (ch == "{") - (ch == "}")
        if depth < 0:
            break
    if depth != 0:
        v = v.replace("{", "").replace("}", "")
    return v


def pages(v: str) -> str:
    return re.sub(r"\s*[-–—]+\s*", "--", v.strip()) if v else ""


def record_fields(rec: dict, enabled: list[str] | None = None) -> tuple[str, dict]:
    """(entry type, {field: value}) for a record, honouring the enabled optional groups."""
    enabled = DEFAULT_FIELDS if enabled is None else enabled
    allowed = set(_ALWAYS)
    for g in enabled:
        allowed.update(OPTIONAL_FIELDS.get(g, []))
    etype = rec.get("type") or "misc"
    f: dict[str, str] = {
        "author": " and ".join(a for a in rec.get("authors") or [] if a),
        "title": rec.get("title", ""),
        "booktitle": rec.get("booktitle", ""),
        "journal": rec.get("journal", ""),
        "volume": rec.get("volume", ""),
        "number": rec.get("number", ""),
        "pages": pages(rec.get("pages", "")),
        "publisher": rec.get("publisher", ""),
        "year": rec.get("year", ""),
        "doi": rec.get("doi", ""),
        "url": rec.get("url", ""),
    }
    if rec.get("eprint") and (etype == "misc" or rec.get("journal") == "CoRR"):
        f.update({"eprint": rec["eprint"], "archiveprefix": "arXiv", "primaryclass": rec.get("primaryclass", "")})
        if rec.get("journal") == "CoRR":
            allowed.add("volume")  # "abs/2408.00714" is how CoRR entries are cited
    return etype, {k: _clean(v, k) for k, v in f.items() if v and k in allowed}


def render(rec: dict, key: str = "folio", enabled: list[str] | None = None) -> str:
    etype, f = record_fields(rec, enabled)
    width = max(len(_NAMES.get(k, k)) for k in f) if f else 0
    lines = [f"@{etype}{{{key},"]
    names = [k for k in ORDER if k in f]
    for i, k in enumerate(names):
        comma = "," if i < len(names) - 1 else ""
        lines.append(f"  {_NAMES.get(k, k).ljust(width)} = {{{f[k]}}}{comma}")
    lines.append("}")
    return "\n".join(lines)
