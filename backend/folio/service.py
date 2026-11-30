"""Import papers and manage their verbatim BibTeX."""
from __future__ import annotations

import re
import time

import httpx

from .ai import jev
from .bib.bibtex import make_key, norm_title, parse_entry, protect_title, set_key, strip_latex
from .bib.resolver import UA, Resolved, Resolver, find_arxiv_id, find_doi
from .pdftext import sniff
from .storage import Library


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=30, follow_redirects=True, headers={"User-Agent": UA})


def make_resolver(cfg: dict, client: httpx.AsyncClient) -> Resolver:
    verify = None
    j = cfg.get("jev", {})
    if j.get("enabled") and j.get("verify_bib"):
        async def verify(ours, hit):
            return await jev.same_paper(cfg, ours, hit)
    return Resolver(client, verify=verify, verify_threshold=float(j.get("accept_threshold", 0.9)))


def unique_key(lib: Library, key: str, pid: str) -> str:
    taken = {(parse_entry(p["bib"]["raw"]).key if p.get("bib", {}).get("raw") and parse_entry(p["bib"]["raw"]) else "")
             for p in lib.papers() if p["id"] != pid}
    if key not in taken:
        return key
    for suf in "bcdefghijklmnopqrstuvwxyz":
        if key + suf not in taken:
            return key + suf
    return key + pid[-4:]


def apply_bib(lib: Library, cfg: dict, meta: dict, raw: str, status: str, source_url: str = "",
              is_preprint: bool = False, keep_key: bool = False) -> dict:
    """Store `raw` verbatim (key + title braces are the only edits) and refresh display fields."""
    e = parse_entry(raw)
    if not e:
        raise ValueError("BibTeX를 해석할 수 없습니다.")
    if cfg.get("protect_title", True) and status != "manual":
        raw = protect_title(raw)
    if not keep_key:
        raw = set_key(raw, unique_key(lib, make_key(e, cfg.get("citekey_pattern") or "{auth}{year}{title}"), meta["id"]))
    e = parse_entry(raw)
    f = e.fields
    meta["title"] = strip_latex(f.get("title", "")) or meta.get("title", "")
    if f.get("author"):
        meta["authors"] = [strip_latex(a).strip() for a in re.split(r"\s+and\s+", f["author"]) if a.strip()]
    meta["year"] = f.get("year", meta.get("year", ""))
    venue = f.get("booktitle") or f.get("journal") or ("arXiv" if is_preprint else "")
    meta["venue"] = strip_latex(venue)
    if f.get("doi") and not meta.get("doi"):
        meta["doi"] = f["doi"]
    meta["bib"] = {"raw": raw, "status": status, "source_url": source_url, "is_preprint": is_preprint,
                   "checked_at": time.time(), "candidate": None, "upgrade": None, "key": e.key}
    return meta


async def resolve_bib(lib: Library, cfg: dict, pid: str, client: httpx.AsyncClient | None = None) -> dict:
    meta = lib.get(pid)
    own = client is None
    client = client or _client()
    try:
        r = make_resolver(cfg, client)
        res: Resolved | None = await r.resolve(title=meta.get("title", ""), doi=meta.get("doi", ""),
                                               arxiv_id=meta.get("arxiv_id", ""), authors=meta.get("authors"),
                                               year=meta.get("year", ""))
    finally:
        if own:
            await client.aclose()
    if res:
        apply_bib(lib, cfg, meta, res.bibtex, res.status, res.source_url, res.is_preprint)
        if r.candidate and res.is_preprint:
            meta["bib"]["candidate"] = r.candidate
    else:
        meta.setdefault("bib", {})
        meta["bib"].update({"status": "unresolved", "checked_at": time.time(), "candidate": r.candidate})
    return lib.save_meta(meta)


async def check_upgrade(lib: Library, cfg: dict, pid: str, client=None) -> dict:
    meta = lib.get(pid)
    if not meta.get("bib", {}).get("is_preprint"):
        return meta
    own = client is None
    client = client or _client()
    try:
        hit = await make_resolver(cfg, client).find_published(meta.get("title", ""))
    finally:
        if own:
            await client.aclose()
    meta["bib"]["upgrade"] = hit
    meta["bib"]["upgrade_checked_at"] = time.time()
    return lib.save_meta(meta)


async def apply_dblp_key(lib: Library, cfg: dict, pid: str, dblp_key: str, client=None) -> dict:
    """Accept a DBLP record (an upgrade or a reviewed candidate)."""
    meta = lib.get(pid)
    own = client is None
    client = client or _client()
    try:
        r = Resolver(client)
        raw = await r.dblp_bib(dblp_key)
    finally:
        if own:
            await client.aclose()
    pre = dblp_key.startswith("journals/corr/")
    apply_bib(lib, cfg, meta, raw, "dblp", f"https://dblp.org/rec/{dblp_key}", pre)
    return lib.save_meta(meta)


# ---------------- import ----------------
async def import_query(lib: Library, cfg: dict, query: str, folder: str | None = None, client=None) -> dict:
    """Import from an arXiv id/URL, a DOI, or a direct PDF URL."""
    q = query.strip()
    own = client is None
    client = client or _client()
    try:
        arx = find_arxiv_id(q) if ("arxiv" in q.lower() or re.fullmatch(r"\d{4}\.\d{4,5}(v\d+)?", q)) else None
        doi = None if arx else find_doi(q)
        r = Resolver(client)
        if arx:
            dup = lib.find_duplicate(arxiv_id=arx)
            if dup:
                return _file_into(lib, dup, folder) | {"duplicate": True}
            m = await r.arxiv_meta(arx)
            pdf = (await client.get(f"https://arxiv.org/pdf/{arx}")).content
            meta = lib.create_paper({"title": m["title"], "authors": m["authors"], "year": m["year"],
                                     "abstract": m["abstract"], "arxiv_id": arx, "doi": m.get("doi", ""),
                                     "url": f"https://arxiv.org/abs/{arx}",
                                     "folders": [folder] if folder else []}, pdf if pdf[:4] == b"%PDF" else None)
        elif doi:
            dup = lib.find_duplicate(doi=doi)
            if dup:
                return _file_into(lib, dup, folder) | {"duplicate": True}
            meta = lib.create_paper({"doi": doi, "url": f"https://doi.org/{doi}",
                                     "folders": [folder] if folder else []}, None)
            try:
                raw = await r.doi_bib(doi)
                apply_bib(lib, cfg, meta, raw, "doi", f"https://doi.org/{doi}")
                lib.save_meta(meta)
            except Exception:
                pass
        elif q.startswith("http"):
            resp = await client.get(q)
            if resp.content[:4] != b"%PDF":
                raise ValueError("PDF가 아닌 URL입니다. arXiv 주소, DOI, 또는 PDF 직접 링크를 넣어 주세요.")
            return await import_pdf(lib, cfg, resp.content, folder, url=q, client=client)
        else:
            raise ValueError("arXiv ID/URL, DOI, 또는 PDF URL을 입력하세요.")
        return await resolve_bib(lib, cfg, meta["id"], client)
    finally:
        if own:
            await client.aclose()


async def import_pdf(lib: Library, cfg: dict, pdf: bytes, folder: str | None = None, url: str = "",
                     client=None) -> dict:
    if pdf[:4] != b"%PDF":
        raise ValueError("PDF 파일이 아닙니다.")
    meta = lib.create_paper({"url": url, "folders": [folder] if folder else []}, pdf)
    s = sniff(lib.pdf_path(meta["id"]))
    dup = lib.find_duplicate(arxiv_id=s["arxiv_id"], doi=s["doi"], norm=norm_title(s["title"]))
    if dup and dup["id"] != meta["id"]:
        lib.delete_paper(meta["id"])
        if not dup.get("has_pdf"):
            lib.attach_pdf(dup["id"], pdf)
        return _file_into(lib, lib.get(dup["id"]), folder) | {"duplicate": True}
    meta.update({k: v for k, v in s.items() if v})
    lib.save_meta(meta)
    try:
        return await resolve_bib(lib, cfg, meta["id"], client)
    except Exception:
        return meta


def _file_into(lib: Library, meta: dict, folder: str | None) -> dict:
    if folder and folder not in meta.get("folders", []):
        meta["folders"] = meta.get("folders", []) + [folder]
        lib.save_meta(meta)
    return meta


def export_bib(lib: Library, folder: str | None = None, include_sub: bool = True) -> str:
    ids = lib.descendants(folder) if (folder and include_sub) else ({folder} if folder else None)
    entries = []
    for p in lib.papers():
        raw = p.get("bib", {}).get("raw")
        if not raw:
            continue
        if ids is not None and not (set(p.get("folders", [])) & ids):
            continue
        entries.append((p["bib"].get("key", ""), raw.strip()))
    entries.sort()
    return "\n\n".join(r for _, r in entries) + ("\n" if entries else "")
