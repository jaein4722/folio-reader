"""Find the authoritative record for a paper and render it as BibTeX.

Order of trust:
  1. dblp (curated; the reference for CS / ML / vision venues), via its SPARQL service
  2. Crossref metadata for a DOI (publisher-registered) when dblp has no record
  3. dblp's CoRR record, then arXiv's own metadata, for genuine preprints

Records are structured fields from those sources; `render.render()` turns them
into BibTeX in one house style. No LLM anywhere in this path. A source that
cannot be reached is reported in `notes`, never treated as "not found".
"""
from __future__ import annotations

import difflib
import re
from collections import Counter
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

import httpx

from .bibtex import norm_title, strip_latex
from .dblp import Dblp, SourceUnavailable, is_corr
from .render import render
from ..i18n import Text, t as tr

UA = "Snowlit/0.1 (personal paper reader)"
ATOM = "{http://www.w3.org/2005/Atom}"
ARXIV_NS = "{http://arxiv.org/schemas/atom}"

ARXIV_RE = re.compile(r"(?:arxiv[:/\s]*|abs/|pdf/)?(\d{4}\.\d{4,5})(v\d+)?", re.I)
OLD_ARXIV_RE = re.compile(r"(?:arxiv[:/\s]*|abs/|pdf/)([a-z\-]+(?:\.[A-Z]{2})?/\d{7})(v\d+)?", re.I)
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>]+)", re.I)


def _thesis_type(degree) -> str:
    """Crossref's free-text degree -> @phdthesis / @mastersthesis; "misc" when it doesn't say."""
    d = " ".join(degree or []).lower() if isinstance(degree, list) else str(degree or "").lower()
    if re.search(r"\b(ph\.? ?d|d\.? ?phil|doctor|doctorat|dr\.)", d):
        return "phdthesis"
    if re.search(r"\b(master|m\.? ?sc|m\.? ?phil|m\.?s|m\.?a)(?![a-z])", d):
        return "mastersthesis"
    return "misc"



def _why(e: Exception) -> object:
    """An exception's message, as the translatable text it was raised with when it was one."""
    return e.args[0] if e.args and isinstance(e.args[0], Text) else str(e)

@dataclass
class Resolved:
    record: dict
    status: str  # dblp | doi | arxiv
    source_url: str
    is_preprint: bool = False
    alternates: list = field(default_factory=list)  # other published versions (e.g. journal extension)

    @property
    def venue(self) -> str:
        return self.record.get("booktitle") or self.record.get("journal") or ""

    @property
    def bibtex(self) -> str:
        return render(self.record)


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


def _surname(name: str) -> str:
    from .bibtex import _ascii
    name = name.strip()
    last = name.split(",")[0] if "," in name else (name.split()[-1] if name.split() else "")
    return re.sub(r"[^a-z]", "", _ascii(last).lower())


def _is_arxiv_doi(doi: str) -> bool:
    return doi.lower().startswith("10.48550/")


class Resolver:
    """`verify` (optional): async (ours: dict, hit: dict) -> P(same work). Used only for
    ambiguous title matches; anything below `verify_threshold` is left for manual review."""

    def __init__(self, client: httpx.AsyncClient | None = None, verify=None, verify_threshold: float = 0.9):
        self._client = client
        self._own = client is None
        self.verify = verify
        self.verify_threshold = verify_threshold
        self.candidate: dict | None = None  # ambiguous match the user should review
        self.notes: list[str] = []          # sources that could not be reached
        self.ours: dict = {}

    async def __aenter__(self):
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=30, follow_redirects=True, headers={"User-Agent": UA})
        return self

    async def __aexit__(self, *a):
        if self._own and self._client is not None:
            await self._client.aclose()

    @property
    def c(self) -> httpx.AsyncClient:
        assert self._client is not None
        return self._client

    @property
    def dblp(self) -> Dblp:
        return Dblp(self.c)

    # ---------------- dblp matching ----------------
    @staticmethod
    def _informal(h: dict) -> bool:
        return bool(h.get("informal"))

    async def _same_authors(self, hits: list[dict]) -> list[dict]:
        """Keep hits whose author list agrees with ours: same first author, and at least half of the
        shorter list in common (published versions may add authors). Same-title papers by other
        people (think "Deep Learning") must never be picked on the title alone."""
        ours_list = [_surname(a) for a in re.split(r",\s*|\s+and\s+", self.ours.get("authors") or "") if a.strip()]
        ours_list = [a for a in ours_list if a]
        if not hits:
            return hits
        theirs = {k: [_surname(n) for n in v] for k, v in (await self.dblp.authors_of([h["key"] for h in hits])).items()}
        if ours_list:
            def agrees(h):
                t = theirs.get(h["key"]) or []
                if not t or t[0] not in ours_list[:2]:  # first author (allow a swap with the second)
                    return False
                common = sum((Counter(t) & Counter(ours_list)).values())  # Kim, Kim, Lee: repeats count
                return common >= max(1, (min(len(t), len(ours_list)) + 1) // 2)
            return [h for h in hits if agrees(h)]
        # no author list to compare: accept only if every tie has the same first author
        names = {(theirs.get(h["key"]) or [""])[0] for h in hits}
        return hits if len(names) == 1 else []

    async def _pick(self, title: str, hits: list[dict], *, allow_preprint: bool = True,
                    min_score: float = 0.93) -> tuple[dict, bool, list[dict]] | None:
        """Best hit -> (hit, is_preprint, other published versions). Thresholds are code, not AI."""
        scored = sorted(((title_match(title, h["title"]), h) for h in hits), key=lambda x: -x[0])
        strong = [(s, h) for s, h in scored if s >= min_score]
        if strong:
            kept = await self._same_authors([h for _, h in strong][:20])
            if not kept and self.candidate is None:
                self.candidate = {**strong[0][1], "score": round(strong[0][0], 3), "reason": "author_mismatch"}
            strong = [(s, h) for s, h in strong if h in kept]
        if not strong:
            for s, h in [(s, h) for s, h in scored if 0.75 <= s < min_score][:2]:
                if self.verify is not None:
                    try:
                        p = await self.verify(self.ours or {"title": title}, h)
                    except Exception as e:  # couldn't ask: say so and leave the match to the user
                        note = tr("jev.verifyFailed", error=e)
                        if note not in self.notes:
                            self.notes.append(note)
                        if self.candidate is None:
                            self.candidate = {**h, "score": round(s, 3)}
                        continue
                    h = {**h, "jev_p": round(p, 3)}
                    if p >= self.verify_threshold and (allow_preprint or not self._informal(h)):
                        return h, self._informal(h), []
                if self.candidate is None:
                    self.candidate = {**h, "score": round(s, 3)}
            return None
        published = [h for s, h in strong if not self._informal(h) and h.get("type") != "proceedings"]
        if published:
            # same score: the conference version first (journal extensions come later)
            published.sort(key=lambda h: (-title_match(title, h["title"]), h.get("type") != "inproceedings",
                                          h.get("year") or "9999"))
            return published[0], False, published[1:]
        if allow_preprint:
            return strong[0][1], True, []
        return None

    async def _search(self, title: str) -> list[dict]:
        """Exact title first; then every word; then a looser prefix search, each only if needed."""
        hits = await self.dblp.search(title, exact=True)
        if not hits:
            hits = await self.dblp.search(title)
        if not any(title_match(title, h["title"]) >= 0.93 for h in hits):
            seen = {h["key"] for h in hits}
            hits += [h for h in await self.dblp.search(title, loose=True) if h["key"] not in seen]
        return hits

    def _agrees(self, res: Resolved, doi: str, arxiv_id: str) -> bool:
        """Roadmap 3: a record found by title must not contradict the paper's own identifiers. A different DOI
        (the paper is another version or another work) or a CoRR record of another arXiv id is not taken; it
        is left as a candidate for the user, and the paper's own DOI record is used when there is one."""
        rec_doi = (res.record.get("doi") or "").lower()
        base = lambda a: re.sub(r"v\d+$", "", (a or "").strip().lower())
        bad = None
        if doi and rec_doi and rec_doi != doi.lower() and not _is_arxiv_doi(rec_doi):
            bad = tr("bib.doiMismatch", ours=doi, theirs=res.record["doi"])
        elif arxiv_id and res.record.get("eprint") and base(res.record["eprint"]) != base(arxiv_id):
            bad = tr("bib.arxivMismatch", ours=arxiv_id, theirs=res.record["eprint"])
        if bad is None:
            return True
        self.notes.append(bad)
        if self.candidate is None:
            r = res.record
            self.candidate = {"key": r.get("dblp_key", ""), "title": r.get("title", ""), "year": r.get("year", ""),
                              "venue": r.get("venue_short", ""), "type": r.get("type", ""), "reason": "id_mismatch"}
        return False

    async def _dblp_resolved(self, key: str, pre: bool, alternates=()) -> Resolved:
        rec = await self.dblp.record(key)
        pre = bool(rec.get("informal"))  # the record's own classification wins over the caller's guess
        return Resolved(rec, "dblp", f"https://dblp.org/rec/{key}", pre,
                        [{k: a.get(k) for k in ("key", "title", "venue", "year", "type")} for a in alternates])

    # ---------------- Crossref ----------------
    async def crossref_record(self, doi: str) -> dict:
        try:
            r = await self.c.get(f"https://api.crossref.org/works/{doi}")
        except httpx.HTTPError as e:
            raise SourceUnavailable(tr("source.connectFailed", source="Crossref", error=type(e).__name__))
        if r.status_code == 404:
            raise LookupError(tr("source.noDoi", doi=doi))
        if r.status_code != 200 or "json" not in r.headers.get("content-type", ""):
            raise SourceUnavailable(tr("source.badStatus", source="Crossref", status=r.status_code))
        m = r.json().get("message", {})
        strip = lambda s: re.sub(r"<[^>]+>", "", re.sub(r"\s+", " ", s or "")).strip()
        # theses carry their date as "approved" and often an empty "issued" ([[None]])
        year = next((str(d["date-parts"][0][0]) for d in (m.get(k) or {} for k in
                     ("published-print", "published-online", "issued", "approved"))
                     if (d.get("date-parts") or [[None]])[0][0]), "")
        people = m.get("author") or []
        authors = [" ".join(x for x in (a.get("given"), a.get("family")) if x) or a.get("name", "") for a in people]
        ctype = {"proceedings-article": "inproceedings", "journal-article": "article",
                 "book-chapter": "incollection", "book": "book", "posted-content": "misc",
                 "dissertation": _thesis_type(m.get("degree"))}.get(m.get("type", ""), "misc")
        container = strip((m.get("container-title") or [""])[0])
        rec = {"type": ctype, "title": strip((m.get("title") or [""])[0]), "authors": [a for a in authors if a],
               "year": year, "pages": m.get("page", ""), "volume": m.get("volume", ""),
               "number": m.get("issue", ""), "publisher": m.get("publisher", ""), "doi": m.get("DOI", doi),
               "url": f"https://doi.org/{m.get('DOI', doi)}", "source": "crossref"}
        if people and all(a.get("family") for a in people):  # Crossref splits names: kept for "Last, First"
            rec["authors_split"] = [{"given": a.get("given", ""), "family": a["family"]} for a in people]
        if ctype in ("inproceedings", "incollection"):
            rec["booktitle"] = container
        elif ctype == "article":
            rec["journal"] = container
        if m.get("type") == "dissertation":
            school = strip(((m.get("institution") or [{}])[0]).get("name", ""))
            rec.pop("publisher")  # a thesis names its school; the DOI registrant (a library agency) is not it
            if ctype == "misc":  # degree not stated: say "thesis" without guessing PhD or master's
                rec["howpublished"] = ", ".join(x for x in ("Thesis", school) if x)
            else:
                rec["school"] = school
        return rec

    async def crossref_title_doi(self, title: str) -> str | None:
        try:
            r = await self.c.get("https://api.crossref.org/works",
                                 params={"query.bibliographic": strip_latex(title), "rows": 3})
        except httpx.HTTPError as e:
            raise SourceUnavailable(tr("source.connectFailed", source="Crossref", error=type(e).__name__))
        if r.status_code != 200 or "json" not in r.headers.get("content-type", ""):
            raise SourceUnavailable(tr("source.badStatus", source="Crossref", status=r.status_code))
        try:
            items = r.json().get("message", {}).get("items", [])
        except ValueError:
            raise SourceUnavailable(tr("source.unparsable", source="Crossref"))
        for it in items:
            t = (it.get("title") or [""])[0]
            if title_match(title, t) >= 0.95:
                return it.get("DOI")
        return None

    # ---------------- arXiv ----------------
    async def arxiv_meta(self, arxiv_id: str) -> dict:
        try:
            r = await self.c.get("https://export.arxiv.org/api/query", params={"id_list": arxiv_id})
        except httpx.HTTPError as e:
            raise SourceUnavailable(tr("source.connectFailed", source="arXiv", error=type(e).__name__))
        if r.status_code != 200:
            raise SourceUnavailable(tr("source.badStatus", source="arXiv", status=r.status_code))
        try:
            root = ET.fromstring(r.text)
        except ET.ParseError:
            raise SourceUnavailable(tr("source.unparsable", source="arXiv"))
        e = root.find(f"{ATOM}entry")
        if e is None or e.find(f"{ATOM}title") is None:
            raise ValueError(f"arXiv id not found: {arxiv_id}")
        g = lambda tag: re.sub(r"\s+", " ", (e.findtext(f"{ATOM}{tag}") or "")).strip()
        authors = [re.sub(r"\s+", " ", a.findtext(f"{ATOM}name") or "").strip() for a in e.findall(f"{ATOM}author")]
        doi = e.findtext(f"{ARXIV_NS}doi") or ""
        prim = e.find(f"{ARXIV_NS}primary_category")
        return {"title": g("title"), "abstract": g("summary"), "authors": authors,
                "year": g("published")[:4], "arxiv_id": arxiv_id, "doi": doi.strip(),
                "primary_class": prim.get("term", "") if prim is not None else ""}

    async def arxiv_record(self, arxiv_id: str, meta: dict | None = None) -> dict:
        meta = meta or await self.arxiv_meta(arxiv_id)
        return {"type": "misc", "title": meta["title"], "authors": meta["authors"], "year": meta["year"],
                "eprint": arxiv_id, "primaryclass": meta.get("primary_class", ""),
                "url": f"https://arxiv.org/abs/{arxiv_id}", "source": "arxiv"}

    # ---------------- orchestration ----------------
    async def resolve(self, *, title: str = "", doi: str = "", arxiv_id: str = "",
                      authors: list[str] | None = None, year: str = "") -> Resolved | None:
        """dblp published (by DOI, then title) -> Crossref (DOI) -> dblp CoRR -> arXiv."""
        self.ours = {"title": title, "authors": ", ".join(authors or []), "year": year,
                     "doi": doi, "arxiv_id": arxiv_id}
        self.notes, self.candidate = [], None
        arx_meta: dict | None = None
        if not title and arxiv_id:
            try:
                arx_meta = await self.arxiv_meta(arxiv_id)
                title = self.ours["title"] = arx_meta["title"]
            except (SourceUnavailable, ValueError) as e:
                self.notes.append(_why(e))
        pub_doi = doi if doi and not _is_arxiv_doi(doi) else ""
        pick = None
        try:
            if pub_doi:
                for k in await self.dblp.by_doi(pub_doi):
                    res = await self._dblp_resolved(k, False)
                    if not res.is_preprint:
                        return res
            if title:
                pick = await self._pick(title, await self._search(title))
                if pick and not pick[1]:
                    res = await self._dblp_resolved(pick[0]["key"], False, pick[2])
                    if self._agrees(res, pub_doi, arxiv_id):
                        return res
                    pick = None
        except (SourceUnavailable, LookupError) as e:
            self.notes.append(_why(e))
        if pub_doi:
            try:
                return Resolved(await self.crossref_record(pub_doi), "doi", f"https://doi.org/{pub_doi}")
            except (SourceUnavailable, LookupError) as e:
                self.notes.append(_why(e))
        if title and not arxiv_id and not pick:
            try:
                d = await self.crossref_title_doi(title)
                if d:
                    return Resolved(await self.crossref_record(d), "doi", f"https://doi.org/{d}")
            except (SourceUnavailable, LookupError) as e:  # couldn't ask is not "not found": say why
                self.notes.append(_why(e))
        if pick:
            try:
                res = await self._dblp_resolved(pick[0]["key"], True)
                if self._agrees(res, pub_doi, arxiv_id):
                    return res
            except (SourceUnavailable, LookupError) as e:
                self.notes.append(_why(e))
        if arxiv_id:
            try:
                return Resolved(await self.arxiv_record(arxiv_id, arx_meta), "arxiv",
                                f"https://arxiv.org/abs/{arxiv_id}", True)
            except (SourceUnavailable, ValueError) as e:
                self.notes.append(_why(e))
        return None

    async def find_published(self, title: str) -> dict | None:
        """For a preprint: is there a published (non-CoRR) version on dblp?
        Raises SourceUnavailable when dblp can't be asked (that is not "no")."""
        pick = await self._pick(title, await self._search(title), allow_preprint=False)
        return pick[0] if pick else None
