"""PDF text extraction and first-page metadata sniffing (PyMuPDF)."""
from __future__ import annotations

import re
from pathlib import Path

import pymupdf

from .bib.resolver import find_arxiv_id, find_doi


def extract_pages(path: Path) -> list[str]:
    with pymupdf.open(path) as doc:
        pages = []
        for page in doc:
            t = page.get_text("text", sort=True)
            t = re.sub(r"-\n(?=[a-z])", "", t)  # de-hyphenate line breaks
            pages.append(t)
        return pages


def sniff(path: Path) -> dict:
    """Guess title / arXiv id / DOI from an arbitrary paper PDF."""
    out = {"title": "", "arxiv_id": "", "doi": ""}
    with pymupdf.open(path) as doc:
        if doc.page_count == 0:
            return out
        meta = doc.metadata or {}
        first = doc[0]
        text = first.get_text("text")
        # arXiv stamps "arXiv:2304.02643v1 [cs.CV] ..." on the left margin of page 1
        out["arxiv_id"] = find_arxiv_id(text[:4000]) or ""
        out["doi"] = find_doi(text[:6000]) or find_doi(meta.get("subject", "") or "") or ""
        # Title: the largest-font text block in the top half of page 1
        best_size, lines = 0.0, {}
        h = first.rect.height
        for b in first.get_text("dict").get("blocks", []):
            for ln in b.get("lines", []):
                for sp in ln.get("spans", []):
                    txt = sp.get("text", "").strip()
                    if len(txt) < 2 or sp["bbox"][1] > h * 0.5:
                        continue
                    size = round(sp.get("size", 0), 1)
                    lines.setdefault(size, []).append(txt)
                    best_size = max(best_size, size)
        cand = " ".join(lines.get(best_size, [])).strip()
        mt = (meta.get("title") or "").strip()
        if 10 <= len(cand) <= 300 and not re.match(r"(?i)^arxiv", cand):
            out["title"] = re.sub(r"\s+", " ", cand)
        elif len(mt) > 10 and not mt.lower().endswith((".pdf", ".dvi", ".tex")):
            out["title"] = mt
    return out
