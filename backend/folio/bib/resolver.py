"""Find an authoritative BibTeX entry for a paper.

Order of trust:
  1. DBLP (curated; the reference for CS / ML / vision venues)
  2. Publisher BibTeX via DOI content negotiation (doi.org)
  3. arXiv's own BibTeX (for genuine preprints)

The returned BibTeX string is stored verbatim. Only whitespace may be
normalised (one-line Crossref output is split into one field per line).
"""
from __future__ import annotations

import difflib
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass

import httpx

from .bibtex import norm_title, parse_entry, strip_latex

UA = "Folio/0.1 (personal paper reader; mailto:folio@localhost)"
DBLP_SEARCH = "https://dblp.org/search/publ/api"
ATOM = "{http://www.w3.org/2005/Atom}"

ARXIV_RE = re.compile(r"(?:arxiv[:/\s]*|abs/|pdf/)?(\d{4}\.\d{4,5})(v\d+)?", re.I)
OLD_ARXIV_RE = re.compile(r"(?:arxiv[:/\s]*|abs/|pdf/)([a-z\-]+(?:\.[A-Z]{2})?/\d{7})(v\d+)?", re.I)
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>]+)", re.I)


@dataclass
class Resolved:
    bibtex: str
    status: str  # dblp | doi | arxiv
    source_url: str
    venue: str = ""
    is_preprint: bool = False


def find_arxiv_id(s: str) -> str | None:
    m = ARXIV_RE.search(s) or OLD_ARXIV_RE.search(s)
    return m.group(1) if m else None


def find_doi(s: str) -> str | None:
    m = DOI_RE.search(s)
    if not m:
        return None
    return m.group(1).rstrip(".,;)]}")


def pretty(raw: str) -> str:
    """Put each top-level field on its own line. Whitespace-only change."""
    if raw.count("\n") >= 2:
        return raw.strip()
    head_end = raw.find(",")
    if head_end < 0:
        return raw
    out = [raw[: head_end + 1]]
    depth, cur, quote = 0, "", False
    body = raw[head_end + 1 :].rstrip()
    if body.endswith("}") or body.endswith(")"):
        body, tail = body[:-1], body[-1]
    else:
        tail = "}"
    for ch in body:
        if ch == '"' and depth == 0:
            quote = not quote
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        if ch == "," and depth == 0 and not quote:
            if cur.strip():
                out.append("  " + cur.strip() + ",")
            cur = ""
        else:
            cur += ch
    if cur.strip():
        out.append("  " + cur.strip())
    if out[-1].endswith(","):
        out[-1] = out[-1][:-1]
    out.append(tail)
    return "\n".join(out)


def title_match(a: str, b: str) -> float:
    na, nb = norm_title(a), norm_title(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    return difflib.SequenceMatcher(None, na, nb).ratio()


class Resolver:
    """`verify` (optional): async (ours: dict, hit: dict) -> P(same work). Used only for
    ambiguous title matches; anything below `verify_threshold` is left for manual review."""

    def __init__(self, client: httpx.AsyncClient | None = None, verify=None, verify_threshold: float = 0.9):
        self._client = client
        self._own = client is None
        self.verify = verify
        self.verify_threshold = verify_threshold
        self.candidate: dict | None = None  # ambiguous match the user should review
        self.ours: dict = {}

    async def __aenter__(self):
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=20, follow_redirects=True, headers={"User-Agent": UA}
            )
        return self

    async def __aexit__(self, *a):
        if self._own and self._client is not None:
            await self._client.aclose()

    @property
    def c(self) -> httpx.AsyncClient:
        assert self._client is not None
        return self._client

    # ---------------- DBLP ----------------
    async def dblp_search(self, title: str, n: int = 8) -> list[dict]:
        q = strip_latex(title)
        r = await self.c.get(DBLP_SEARCH, params={"q": q, "format": "json", "h": n})
        r.raise_for_status()
        hits = r.json().get("result", {}).get("hits", {}).get("hit", []) or []
        out = []
        for h in hits:
            info = h.get("info", {})
            out.append({
                "key": info.get("key", ""),
                "title": info.get("title", ""),
                "venue": info.get("venue", "") if isinstance(info.get("venue"), str) else ", ".join(info.get("venue") or []),
                "year": info.get("year", ""),
                "type": info.get("type", ""),
                "doi": info.get("doi", ""),
                "url": info.get("url", ""),
            })
        return out

    @staticmethod
    def _is_corr(hit: dict) -> bool:
        return hit["key"].startswith("journals/corr/") or hit.get("type", "").startswith("Informal")

    async def dblp_bib(self, key: str) -> str:
        r = await self.c.get(f"https://dblp.org/rec/{key}.bib")
        r.raise_for_status()
        txt = r.text.strip()
        # dblp sometimes appends a crossref'd proceedings entry; keep the first one only
        e = parse_entry(txt)
        return e.raw if e else txt

    async def dblp_best(self, title: str, *, allow_preprint: bool = True, min_score: float = 0.93) -> tuple[dict, bool] | None:
        hits = await self.dblp_search(title)
        all_scored = [(title_match(title, h["title"]), h) for h in hits]
        scored = [(s, h) for s, h in all_scored if s >= min_score]
        if not scored:
            grey = sorted([(s, h) for s, h in all_scored if s >= 0.75], key=lambda x: -x[0])
            for s, h in grey[:2]:
                if self.verify is not None:
                    try:
                        p = await self.verify(self.ours or {"title": title}, h)
                    except Exception:
                        p = 0.0
                    h = {**h, "jev_p": round(p, 3)}
                    if p >= self.verify_threshold and (allow_preprint or not self._is_corr(h)):
                        return h, self._is_corr(h)
                if self.candidate is None:
                    self.candidate = {**h, "score": round(s, 3)}
            return None
        published = [(s, h) for s, h in scored if not self._is_corr(h)]
        if published:
            # highest score, then most recent (journal extensions come later; prefer
            # the conference version unless titles differ) -> keep first by score
            published.sort(key=lambda x: -x[0])
            return published[0][1], False
        if allow_preprint:
            scored.sort(key=lambda x: -x[0])
            return scored[0][1], True
        return None

    # ---------------- DOI ----------------
    async def doi_bib(self, doi: str) -> str:
        r = await self.c.get(f"https://doi.org/{doi}", headers={"Accept": "application/x-bibtex; charset=utf-8"})
        r.raise_for_status()
        txt = r.text.strip()
        if not txt.startswith("@"):
            raise ValueError("DOI did not return BibTeX")
        return pretty(txt)

    async def crossref_title_doi(self, title: str) -> str | None:
        r = await self.c.get("https://api.crossref.org/works",
                             params={"query.bibliographic": strip_latex(title), "rows": 3})
        r.raise_for_status()
        for it in r.json().get("message", {}).get("items", []):
            t = (it.get("title") or [""])[0]
            if title_match(title, t) >= 0.95:
                return it.get("DOI")
        return None

    # ---------------- arXiv ----------------
    async def arxiv_meta(self, arxiv_id: str) -> dict:
        r = await self.c.get("https://export.arxiv.org/api/query", params={"id_list": arxiv_id})
        r.raise_for_status()
        root = ET.fromstring(r.text)
        e = root.find(f"{ATOM}entry")
        if e is None or e.find(f"{ATOM}title") is None:
            raise ValueError(f"arXiv id not found: {arxiv_id}")
        g = lambda tag: re.sub(r"\s+", " ", (e.findtext(f"{ATOM}{tag}") or "")).strip()
        authors = [re.sub(r"\s+", " ", a.findtext(f"{ATOM}name") or "").strip() for a in e.findall(f"{ATOM}author")]
        doi = e.findtext("{http://arxiv.org/schemas/atom}doi") or ""
        return {"title": g("title"), "abstract": g("summary"), "authors": authors,
                "year": g("published")[:4], "arxiv_id": arxiv_id, "doi": doi.strip()}

    async def arxiv_bib(self, arxiv_id: str, meta: dict | None = None) -> str:
        try:
            r = await self.c.get(f"https://arxiv.org/bibtex/{arxiv_id}")
            if r.status_code == 200 and r.text.strip().startswith("@"):
                return pretty(r.text.strip())
        except httpx.HTTPError:
            pass
        meta = meta or await self.arxiv_meta(arxiv_id)
        # Fallback: construct a minimal @misc from arXiv's own metadata.
        authors = " and ".join(meta["authors"])
        return (f"@misc{{arxiv{arxiv_id.replace('.', '').replace('/', '')},\n"
                f"  title         = {{{meta['title']}}},\n"
                f"  author        = {{{authors}}},\n"
                f"  year          = {{{meta['year']}}},\n"
                f"  eprint        = {{{arxiv_id}}},\n"
                f"  archivePrefix = {{arXiv}},\n"
                f"  url           = {{https://arxiv.org/abs/{arxiv_id}}}\n}}")

    # ---------------- orchestration ----------------
    async def resolve(self, *, title: str = "", doi: str = "", arxiv_id: str = "",
                      authors: list[str] | None = None, year: str = "") -> Resolved | None:
        """Try DBLP (published first) -> DOI -> DBLP preprint -> arXiv."""
        self.ours = {"title": title, "authors": ", ".join(authors or []), "year": year,
                     "doi": doi, "arxiv_id": arxiv_id}
        if not title and arxiv_id:
            try:
                title = (await self.arxiv_meta(arxiv_id))["title"]
                self.ours["title"] = title
            except Exception:
                pass
        dblp_pre: dict | None = None
        if title:
            try:
                best = await self.dblp_best(title)
            except httpx.HTTPError:
                best = None
            if best:
                hit, pre = best
                if not pre:
                    return Resolved(await self.dblp_bib(hit["key"]), "dblp",
                                    f"https://dblp.org/rec/{hit['key']}", hit["venue"], False)
                dblp_pre = hit
        if doi and not doi.lower().startswith("10.48550/"):  # 10.48550 = arXiv DOIs
            try:
                return Resolved(await self.doi_bib(doi), "doi", f"https://doi.org/{doi}")
            except (httpx.HTTPError, ValueError):
                pass
        if title and not arxiv_id and not dblp_pre:
            try:
                d = await self.crossref_title_doi(title)
                if d:
                    return Resolved(await self.doi_bib(d), "doi", f"https://doi.org/{d}")
            except (httpx.HTTPError, ValueError):
                pass
        if dblp_pre:
            return Resolved(await self.dblp_bib(dblp_pre["key"]), "dblp",
                            f"https://dblp.org/rec/{dblp_pre['key']}", "CoRR", True)
        if arxiv_id:
            return Resolved(await self.arxiv_bib(arxiv_id), "arxiv",
                            f"https://arxiv.org/abs/{arxiv_id}", "arXiv", True)
        return None

    async def find_published(self, title: str) -> dict | None:
        """For a preprint: is there a published (non-CoRR) version on DBLP?"""
        best = await self.dblp_best(title, allow_preprint=False)
        return best[0] if best else None
