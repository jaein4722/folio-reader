"""Import papers and manage their BibTeX.

BibTeX is rendered by code (bib/render.py) from a structured record taken from
dblp / Crossref / arXiv; the record and where it came from are stored next to
the rendered text. A manually pasted entry is stored as pasted.
"""
from __future__ import annotations

import re
import time

import httpx

from .ai import jev
from .bib.bibtex import make_key, norm_title, parse_entry, protect_title, set_key, strip_latex
from .bib.dblp import SourceUnavailable
from .bib.render import DEFAULT_FIELDS, PRESETS, render, render_full
from .bib.resolver import UA, Resolved, Resolver, find_arxiv_id, find_doi
from .pdftext import sniff
from .netfetch import fetch_pdf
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


def _trust(status: str, preprint: bool) -> int:
    """How much a source's record is trusted (higher wins)."""
    if status == "dblp":
        return 1 if preprint else 3
    return {"doi": 2, "arxiv": 1}.get(status, 0)


STYLE_KEYS = ("bib_preset", "bib_fields", "bib_unicode", "protect_title")


def bib_style(cfg: dict, preset: str | None = None) -> dict:
    """Arguments for render(): the saved preset unless one is asked for (e.g. a copy as Compact)."""
    p = preset if preset in PRESETS else cfg.get("bib_preset") or "standard"
    custom = cfg.get("bib_fields")
    return {"preset": p, "custom": list(DEFAULT_FIELDS) if custom is None else list(custom),
            "unicode": cfg.get("bib_unicode") or "latex", "protect": bool(cfg.get("protect_title", True))}


def render_entry_full(cfg: dict, meta: dict, preset: str | None = None) -> tuple[str, list[str]]:
    """(the paper's BibTeX in a given preset, characters left as Unicode); pasted entries come back as pasted."""
    b = meta.get("bib") or {}
    if not b.get("record") or not b.get("raw"):
        return b.get("raw", ""), []
    raw, warn = render_full(b["record"], b.get("key") or "folio", **bib_style(cfg, preset))
    return set_key(raw, b.get("key") or "folio"), warn


def render_entry(cfg: dict, meta: dict, preset: str | None = None) -> str:
    return render_entry_full(cfg, meta, preset)[0]


def apply_resolved(lib: Library, cfg: dict, meta: dict, res: Resolved, notes: list[str] | None = None) -> dict:
    """Render a resolved record in the house style and store it (key policy as in apply_bib)."""
    raw, warn = render_full(res.record, "folio", **bib_style(cfg))
    meta = apply_bib(lib, cfg, meta, raw, res.status, res.source_url, res.is_preprint, record=res.record)
    meta["bib"]["alternates"] = res.alternates or []
    meta["bib"]["lookup_error"] = "; ".join(notes) if notes else None
    meta["bib"]["render_warnings"] = warn
    return meta


def apply_bib(lib: Library, cfg: dict, meta: dict, raw: str, status: str, source_url: str = "",
              is_preprint: bool = False, key_from_raw: bool = False, record: dict | None = None) -> dict:
    """Store an entry (rendered from `record`, or pasted) and refresh display fields.

    Citation-key policy (protects existing LaTeX manuscripts):
      * a paper that already has a key KEEPS it on every refresh / upgrade / re-resolve;
      * a new paper gets a key from the pattern (made unique);
      * key_from_raw=True uses the key written in `raw` (manual paste, user's choice).
    Keys only ever change through rename_key().
    """
    e = parse_entry(raw)
    if not e:
        raise ValueError("BibTeX를 해석할 수 없습니다.")
    validate_entry(e)
    if record is None and cfg.get("protect_title", True) and status != "manual":
        raw = protect_title(raw)  # rendered entries were protected on the Unicode title already
    # Display fields and a new key come from the Unicode record when there is one, never from the
    # LaTeX-escaped text (Garc{\'{\i}}a must stay García, and its key garcia..., not garca...).
    src = parse_entry(render(record, "x", "extended", unicode="utf8")) if record is not None else e
    old = meta.get("bib") or {}
    current = old.get("key", "")
    if key_from_raw:
        key = unique_key(lib, e.key, meta["id"]) if e.key else current
    elif current:
        key = current
    else:
        key = unique_key(lib, make_key(src, cfg.get("citekey_pattern") or "{auth}{year}{title}"), meta["id"])
    raw = set_key(raw, key)
    e = parse_entry(raw)
    f = e.fields
    if record is not None:
        meta["title"] = record.get("title") or meta.get("title", "")
        if record.get("authors"):
            meta["authors"] = list(record["authors"])
        meta["year"] = record.get("year") or meta.get("year", "")
        meta["venue"] = record.get("booktitle") or record.get("journal") or ("arXiv" if is_preprint else "")
        if record.get("doi") and not meta.get("doi"):
            meta["doi"] = record["doi"]
    else:
        meta["title"] = strip_latex(f.get("title", "")) or meta.get("title", "")
        if f.get("author"):
            meta["authors"] = [strip_latex(a).strip() for a in re.split(r"\s+and\s+", f["author"]) if a.strip()]
        meta["year"] = f.get("year", meta.get("year", ""))
        venue = f.get("booktitle") or f.get("journal") or ("arXiv" if is_preprint else "")
        meta["venue"] = strip_latex(venue)
        if f.get("doi") and not meta.get("doi"):
            meta["doi"] = f["doi"]
    # keep every previous record (e.g. the arXiv version after upgrading to the published one)
    history = list(old.get("history") or [])
    if old.get("raw") and old.get("raw") != raw:
        history.append({k: old.get(k) for k in ("raw", "status", "source_url", "is_preprint", "checked_at")}
                       | {"replaced_at": time.time()})
    meta["bib"] = {"raw": raw, "status": status, "source_url": source_url, "is_preprint": is_preprint,
                   "checked_at": time.time(), "candidate": None, "upgrade": None, "key": e.key,
                   "record": record, "generated": record is not None, "alternates": [], "lookup_error": None,
                   "key_history": old.get("key_history") or [], "history": history[-10:]}
    return meta


def rerender(cfg: dict, meta: dict) -> bool:
    """Re-render a generated entry with the current field settings (key and record unchanged)."""
    b = meta.get("bib") or {}
    if not b.get("record") or not b.get("raw"):
        return False
    raw, warn = render_entry_full(cfg, meta)
    if raw == b["raw"] and b.get("render_warnings") == warn:
        return False
    b["raw"], b["render_warnings"] = raw, warn
    return True


def rerender_all(lib: Library, cfg: dict) -> int:
    n = 0
    for m in lib.papers():
        if rerender(cfg, m):
            lib.save_meta(m)
            n += 1
    return n


REQUIRED = {
    "article": ["author", "title", "journal", "year"],
    "inproceedings": ["author", "title", "booktitle", "year"],
    "incollection": ["author", "title", "booktitle", "year"],
    "book": ["title", "year"],
    "misc": ["title"],
}


def validate_entry(e) -> None:
    """Code-level checks; raises ValueError so nothing broken is stored."""
    missing = [f for f in REQUIRED.get(e.type, ["title"]) if not e.fields.get(f, "").strip()]
    if e.type == "book" and not (e.fields.get("author") or e.fields.get("editor")):
        missing.append("author/editor")
    if missing:
        raise ValueError(f"@{e.type} 항목에 필수 필드가 없습니다: {', '.join(missing)}")


_KEY_RE = re.compile(r"^[A-Za-z0-9_:\-./+]+$")


def rename_key(lib: Library, pid: str, new_key: str) -> dict:
    new_key = new_key.strip()
    if not _KEY_RE.match(new_key):
        raise ValueError("인용 키에는 영문, 숫자, _ : - . / + 만 쓸 수 있습니다.")
    if unique_key(lib, new_key, pid) != new_key:
        raise ValueError(f"'{new_key}' 키는 다른 논문이 이미 쓰고 있습니다.")
    meta = lib.get(pid)
    b = meta.get("bib") or {}
    if not b.get("raw"):
        raise ValueError("BibTeX가 없는 논문입니다.")
    old_key = b.get("key", "")
    b["raw"] = set_key(b["raw"], new_key)
    b["key"] = new_key
    b.setdefault("key_history", []).append({"from": old_key, "to": new_key, "at": time.time()})
    meta["bib"] = b
    return lib.save_meta(meta)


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
    old = meta.get("bib") or {}
    if res and old.get("raw") and old.get("status") != "manual" and r.notes and \
            _trust(res.status, res.is_preprint) < _trust(old.get("status", ""), old.get("is_preprint", False)):
        # a better source was unreachable: don't replace a published entry with a preprint
        old.update({"checked_at": time.time(), "lookup_error": "; ".join(r.notes) + " (기존 항목을 유지했어요)"})
        meta["bib"] = old
        return lib.save_meta(meta)
    if res:
        try:
            apply_resolved(lib, cfg, meta, res, r.notes)
        except ValueError as e:  # incomplete record (e.g. no authors): keep what we had, say why
            old.update({"checked_at": time.time(), "lookup_error": f"가져온 정보가 불완전해 저장하지 않았어요: {e}"})
            meta["bib"] = old
            return lib.save_meta(meta)
        if r.candidate and res.is_preprint:
            meta["bib"]["candidate"] = r.candidate
    else:
        meta.setdefault("bib", {})
        meta["bib"].update({"checked_at": time.time(), "candidate": r.candidate,
                            "lookup_error": "; ".join(r.notes) or "어느 출처에서도 이 논문을 찾지 못했습니다."})
        meta["bib"].setdefault("status", "unresolved")
    return lib.save_meta(meta)


async def check_upgrade(lib: Library, cfg: dict, pid: str, client=None) -> dict:
    meta = lib.get(pid)
    if not meta.get("bib", {}).get("is_preprint"):
        return meta
    own = client is None
    client = client or _client()
    try:
        hit = await make_resolver(cfg, client).find_published(meta.get("title", ""))
        meta["bib"]["upgrade"] = hit
        meta["bib"]["upgrade_error"] = None
    except SourceUnavailable as e:  # "couldn't ask" is not "no published version"
        meta["bib"]["upgrade_error"] = str(e)
    finally:
        if own:
            await client.aclose()
    meta["bib"]["upgrade_checked_at"] = time.time()
    return lib.save_meta(meta)


async def apply_dblp_key(lib: Library, cfg: dict, pid: str, dblp_key: str, client=None) -> dict:
    """Accept a DBLP record (an upgrade or a reviewed candidate)."""
    meta = lib.get(pid)
    own = client is None
    client = client or _client()
    try:
        res = await Resolver(client)._dblp_resolved(dblp_key, dblp_key.startswith("journals/corr/"))
    finally:
        if own:
            await client.aclose()
    old = meta.get("bib") or {}
    old_alts = [a for a in old.get("alternates") or [] if a.get("key") != dblp_key]
    prev = old.get("record") or {}
    if prev.get("dblp_key") and prev["dblp_key"] != dblp_key and not prev["dblp_key"].startswith("journals/corr/"):
        old_alts.insert(0, {"key": prev["dblp_key"], "title": prev.get("title", ""), "year": prev.get("year", ""),
                            "venue": prev.get("venue_short", ""), "type": prev.get("type", "")})
    apply_resolved(lib, cfg, meta, res)
    meta["bib"]["alternates"] = old_alts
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
        elif q.startswith("http"):
            final_url, pdf = await fetch_pdf(client, q)  # public addresses only, size-capped, must be a PDF
            return await import_pdf(lib, cfg, pdf, folder, url=final_url, client=client)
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


# ---------------- the open paper's reference list (citation cards) ----------------
def references(lib: Library, pid: str) -> dict:
    """Entries of the paper's bibliography, read from its PDF once and cached."""
    from . import references as refs
    cached = lib.read_blob(pid, "references")
    if cached and cached.get("version") == refs.VERSION:
        return cached
    path = lib.pdf_path(pid)
    data = refs.extract(path) if path.exists() else {"version": refs.VERSION, "entries": []}
    lib.write_blob(pid, "references", data)
    return data


def equations(lib: Library, pid: str) -> dict:
    """Where the display equations are (for the reader's fx buttons), found from the PDF's fonts once and cached."""
    from . import equations as eq
    cached = lib.read_blob(pid, "equations")
    if cached and cached.get("version") == eq.VERSION:
        return cached
    path = lib.pdf_path(pid)
    data = eq.detect(path) if path.exists() else {"version": eq.VERSION, "pages": {}}
    lib.write_blob(pid, "equations", data)
    return data


def _in_library(lib: Library, record: dict | None, ids: dict, title: str | None) -> str | None:
    rec = record or {}
    dup = lib.find_duplicate(arxiv_id=rec.get("eprint") or ids.get("arxiv") or "", doi=rec.get("doi") or ids.get("doi") or "",
                             norm=norm_title(rec.get("title") or title or ""))
    return dup["id"] if dup else None


async def lookup_reference(lib: Library, cfg: dict, pid: str, i: int, client=None) -> dict:
    """Identify one bibliography entry with the same deterministic resolver as the library."""
    from . import references as refs
    entries = references(lib, pid)["entries"]
    if not 0 <= i < len(entries):
        raise KeyError(i)
    entry = entries[i]
    text = entry["text"]
    ids, title, authors = refs.identifiers(text), refs.title_guess(text), refs.authors_guess(text)
    own = client is None
    client = client or _client()
    try:
        r = make_resolver(cfg, client)
        res = await r.resolve(title=title or "", doi=ids["doi"] or "", arxiv_id=ids["arxiv"] or "", authors=authors)
    finally:
        if own:
            await client.aclose()
    out = {"i": i, "entry": entry, "title_guess": title, "ids": ids, "notes": r.notes,
           "candidate": r.candidate, "found": bool(res)}
    if res:
        raw, warn = render_full(res.record, "folio", **bib_style(cfg))
        rec = res.record
        out.update({"record": rec, "status": res.status, "is_preprint": res.is_preprint, "source_url": res.source_url,
                    "bibtex": set_key(raw, make_key(parse_entry(render(rec, "x", "extended", unicode="utf8")),
                                                     cfg.get("citekey_pattern") or "{auth}{year}{title}")),
                    "render_warnings": warn})
    out["in_library"] = _in_library(lib, res.record if res else None, ids, title)
    return out


async def add_reference(lib: Library, cfg: dict, pid: str, i: int, client=None) -> dict:
    """Put a cited work into the library, filed with the citing paper. arXiv/DOI entries come with
    their PDF through the normal import; otherwise the resolved record is stored without a PDF."""
    look = await lookup_reference(lib, cfg, pid, i, client)
    if look["in_library"]:
        return lib.get(look["in_library"]) | {"duplicate": True}
    folders = lib.get(pid).get("folders") or []
    rec = look.get("record") or {}
    arxiv = rec.get("eprint") or look["ids"].get("arxiv")
    doi = rec.get("doi") or look["ids"].get("doi")
    if arxiv or doi:
        meta = await import_query(lib, cfg, arxiv or doi, folders[0] if folders else None, client)
        if len(folders) > 1:
            meta["folders"] = sorted(set(meta.get("folders") or []) | set(folders))
            lib.save_meta(meta)
        return meta
    if not look["found"]:
        raise ValueError("이 참고문헌을 어느 출처에서도 확인하지 못해서 라이브러리에 넣지 않았어요.")
    meta = lib.create_paper({"title": rec.get("title", ""), "authors": rec.get("authors", []), "year": rec.get("year", ""),
                             "folders": folders}, None)
    res = Resolved(rec, look["status"], look["source_url"], look["is_preprint"])
    apply_resolved(lib, cfg, meta, res)
    return lib.save_meta(meta)
