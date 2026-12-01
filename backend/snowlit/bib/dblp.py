"""DBLP through its public SPARQL query service (https://sparql.dblp.org).

dblp.org's search API and `.bib` record pages now answer programs with an
anti-bot challenge page; the SPARQL service is dblp's documented interface for
programmatic queries (blog.dblp.org, 2024-09-09: public service, rate limited,
"don't overload"). Snowlit sends one or two small queries per paper.

Everything here is deterministic retrieval. Matching thresholds stay in the
resolver; a response that is not HTTP 200 + SPARQL JSON is "unavailable", which
callers must keep apart from "not found".
"""
from __future__ import annotations

import asyncio
import re
import unicodedata
from urllib.parse import quote

import httpx

from ..i18n import t as tr

ENDPOINT = "https://sparql.dblp.org/sparql"
REC = "https://dblp.org/rec/"
PREFIX = ("PREFIX dblp: <https://dblp.org/rdf/schema#>\n"
          "PREFIX ql: <http://qlever.cs.uni-freiburg.de/builtin-functions/>\n")
BIBTEX_TYPE = "http://purl.org/net/nknouf/ns/bibtex#"
_HOMONYM = re.compile(r"\s+\d{4}$")  # dblp disambiguation suffix: "Qian Wang 0001"
_STOP = {"with", "from", "into", "over", "under", "using", "towards", "toward", "via", "their", "your", "that",
         "this", "what", "when", "where", "which", "while", "about", "through", "beyond", "without"}


class SourceUnavailable(RuntimeError):
    """A bibliographic source could not be queried (network, challenge page, bad response)."""


KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-./]{2,200}$")


def is_corr(key: str) -> bool:
    return key.startswith("journals/corr/")


def _preprint(key: str, informal_type: str, venue: str) -> bool:
    """dblp's own classification decides. Some early ICLR papers live under journals/corr/ keys yet are
    typed Inproceedings with venue ICLR, so the key prefix alone is not enough."""
    return bool(informal_type) or (is_corr(key) and venue in ("", "CoRR"))


def check_key(key: str) -> str:
    if not KEY_RE.match(key or "") or ".." in key:
        raise ValueError(tr("dblp.badKey", key=repr(key)))
    return key


def _lit(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def _val(b: dict, k: str) -> str:
    return (b.get(k) or {}).get("value", "")


def _iri_doi(doi: str) -> str:
    return "https://doi.org/" + quote(doi.strip(), safe="/.:;()-_")


class Dblp:
    def __init__(self, client: httpx.AsyncClient):
        self.c = client

    async def query(self, sparql: str) -> list[dict]:
        try:
            r = await self.c.get(ENDPOINT, params={"query": PREFIX + sparql},
                                 headers={"Accept": "application/sparql-results+json"})
        except httpx.HTTPError as e:
            raise SourceUnavailable(tr("source.connectFailed", source="DBLP", error=type(e).__name__))
        ctype = r.headers.get("content-type", "")
        if r.status_code != 200 or "json" not in ctype:
            raise SourceUnavailable(tr("source.badStatusType", source="DBLP", status=r.status_code, type=ctype.split(";")[0] or tr("source.noType")))
        try:
            return r.json()["results"]["bindings"]
        except Exception:
            raise SourceUnavailable(tr("source.unparsable", source="DBLP"))

    async def search(self, title: str, limit: int = 300, loose: bool = False, exact: bool = False) -> list[dict]:
        """Records whose title contains every word of `title` (dblp's text index).
        exact=True: only titles equal to `title` ignoring case and a final period (finds "Deep Learning"
        even when thousands of titles contain those words). loose=True: only the distinctive words, as
        prefixes ("videos" -> "vide*"), so near-identical titles still come back for scoring."""
        title = unicodedata.normalize("NFKC", title)  # ligatures (ﬂ) would split words
        toks = re.findall(r"[a-z0-9]+", title.lower())
        if loose:
            # the three most distinctive words only, so one misquoted word in a citation still finds it
            toks = sorted({t for t in toks if len(t) >= 4 and t not in _STOP}, key=len, reverse=True)[:3]
            words = " ".join(t[:max(4, len(t) - 2)] + "*" for t in toks)
        else:
            words = " ".join(w for w in toks if len(w) >= 2)
        if not words:
            return []
        t = _lit(re.sub(r"\s+", " ", title.strip().lower()).rstrip("."))
        flt = f'FILTER(LCASE(STR(?title)) IN ("{t}", "{t}.")) ' if exact else ""
        rows = await self.query(
            f'SELECT ?publ ?title ?type ?year ?venue ?informal WHERE {{ ?publ dblp:title ?title . '
            f'?text ql:contains-entity ?title . ?text ql:contains-word "{words}" . {flt}'
            f'OPTIONAL {{ ?publ dblp:bibtexType ?type }} OPTIONAL {{ ?publ dblp:yearOfPublication ?year }} '
            f'OPTIONAL {{ ?publ dblp:publishedIn ?venue }} '
            f'OPTIONAL {{ ?publ a ?informal . FILTER(?informal = dblp:Informal) }} }} LIMIT {int(limit)}')
        out: dict[str, dict] = {}
        for b in rows:
            key = _val(b, "publ").removeprefix(REC)
            if key and key not in out:
                out[key] = {"key": key, "title": _val(b, "title").rstrip("."), "year": _val(b, "year"),
                            "venue": _val(b, "venue"), "type": _val(b, "type").removeprefix(BIBTEX_TYPE).lower(),
                            "informal": _preprint(key, _val(b, "informal"), _val(b, "venue"))}
        return list(out.values())

    async def authors_of(self, keys: list[str]) -> dict[str, list[str]]:
        """Ordered author names for several records in one query, to tell same-title papers apart."""
        keys = [check_key(k) for k in keys]
        if not keys:
            return {}
        values = " ".join(f"<{REC}{k}>" for k in keys)
        rows = await self.query(f"SELECT ?publ ?ord ?name WHERE {{ VALUES ?publ {{ {values} }} "
                                f"?publ dblp:hasSignature ?s . ?s dblp:signatureOrdinal ?ord ; dblp:signatureDblpName ?name }}")
        by: dict[str, dict[int, str]] = {}
        for b in rows:
            try:
                by.setdefault(_val(b, "publ").removeprefix(REC), {}).setdefault(
                    int(_val(b, "ord")), _HOMONYM.sub("", _val(b, "name")).strip())
            except ValueError:
                continue
        return {k: [v[i] for i in sorted(v)] for k, v in by.items()}

    async def by_doi(self, doi: str) -> list[str]:
        """dblp keys of records carrying this DOI (dblp keeps the DOI's original case)."""
        d = doi.strip()
        variants = list(dict.fromkeys([d, d.upper(), d.lower()]))  # fixed order: same query text every time
        values = " ".join(f"<{_iri_doi(d)}>" for d in variants)
        rows = await self.query(f"SELECT DISTINCT ?publ WHERE {{ VALUES ?doi {{ {values} }} ?publ dblp:doi ?doi }}")
        return [_val(b, "publ").removeprefix(REC) for b in rows if _val(b, "publ").startswith(REC)]

    async def record(self, key: str) -> dict:
        """Structured record for one dblp key: what Snowlit renders BibTeX from."""
        iri = f"<{REC}{check_key(key)}>"
        fields_q = self.query(
            f"SELECT ?title ?type ?year ?pages ?venue ?journal ?volume ?issue ?doi ?ee ?procTitle ?procPub ?pub ?informal "
            f"?series ?seriesVol ?isbn "
            f"WHERE {{ VALUES ?publ {{ {iri} }} ?publ dblp:title ?title . "
            f"OPTIONAL {{ ?publ dblp:bibtexType ?type }} OPTIONAL {{ ?publ dblp:yearOfPublication ?year }} "
            f"OPTIONAL {{ ?publ dblp:pagination ?pages }} OPTIONAL {{ ?publ dblp:publishedIn ?venue }} "
            f"OPTIONAL {{ ?publ dblp:publishedInJournal ?journal }} "
            f"OPTIONAL {{ ?publ dblp:publishedInJournalVolume ?volume }} "
            f"OPTIONAL {{ ?publ dblp:publishedInJournalVolumeIssue ?issue }} "
            f"OPTIONAL {{ ?publ dblp:doi ?doi }} OPTIONAL {{ ?publ dblp:primaryDocumentPage ?ee }} "
            f"OPTIONAL {{ ?publ dblp:publishedBy ?pub }} "
            f"OPTIONAL {{ ?publ a ?informal . FILTER(?informal = dblp:Informal) }} "
            f"OPTIONAL {{ ?publ dblp:publishedAsPartOf ?proc . OPTIONAL {{ ?proc dblp:title ?procTitle }} "
            f"OPTIONAL {{ ?proc dblp:publishedBy ?procPub }} OPTIONAL {{ ?proc dblp:publishedInSeries ?series }} "
            f"OPTIONAL {{ ?proc dblp:publishedInSeriesVolume ?seriesVol }} OPTIONAL {{ ?proc dblp:isbn ?isbn }} }} }}")
        authors_q = self.query(
            f"SELECT ?ord ?name WHERE {{ {iri} dblp:hasSignature ?s . ?s dblp:signatureOrdinal ?ord ; "
            f"dblp:signatureDblpName ?name }}")
        editors_q = self.query(
            f"SELECT ?ord ?name WHERE {{ {iri} dblp:publishedAsPartOf ?proc . ?proc dblp:hasSignature ?s . "
            f"?s dblp:signatureOrdinal ?ord ; dblp:signatureDblpName ?name }}")
        rows, arows, erows, series = await asyncio.gather(fields_q, authors_q, editors_q, self.series_of(key))
        if not rows:
            raise LookupError(tr("dblp.noRecord", key=key))
        first = lambda k: next((_val(b, k) for b in rows if _val(b, k)), "")
        def ordered(bindings) -> list[str]:
            seen: dict[int, str] = {}
            for b in bindings:
                try:
                    seen.setdefault(int(_val(b, "ord")), _HOMONYM.sub("", _val(b, "name")).strip())
                except ValueError:
                    continue
            return [seen[i] for i in sorted(seen)]
        btype = first("type").removeprefix(BIBTEX_TYPE).lower() or "misc"
        rec = {
            "type": btype, "title": first("title").rstrip("."),
            "authors": ordered(arows), "year": first("year"),
            "pages": first("pages"), "volume": first("volume"), "number": first("issue"),
            "doi": first("doi").removeprefix("https://doi.org/"), "url": first("ee"),
            "publisher": first("procPub") or first("pub"), "venue_short": first("venue"),
            "dblp_key": key, "source": "dblp", "informal": _preprint(key, first("informal"), first("venue")),
        }
        if btype in ("inproceedings", "incollection"):
            rec["booktitle"] = (first("procTitle") or first("venue")).rstrip(".")
            if first("series"):  # e.g. ECCV in Lecture Notes in Computer Science, volume 8691
                rec["series"] = first("series")
                rec["volume"] = rec["volume"] or first("seriesVol")
            rec["editors"] = ordered(erows)
            isbn = sorted({_val(b, "isbn").removeprefix("urn:isbn:") for b in rows if _val(b, "isbn")})
            if isbn:
                rec["isbn"] = isbn[0]
        elif btype == "article":
            rec["journal"] = first("journal") or first("venue")
        if is_corr(key):
            m = re.search(r"abs/([\w.\-/]+)", rec["volume"])
            if m:
                rec["eprint"] = m.group(1)
        if series:
            rec["venue_series"] = series
        return rec

    async def series_of(self, key: str) -> dict | None:
        """The venue series (dblp "stream") a record belongs to, as dblp names it: id, current title (with the
        acronym in parentheses), former titles and, for journals, the ISO 4 abbreviation. Used only to render
        the venue in another style; when it can't be fetched the record simply has none (rendered as before)."""
        try:
            rows = await self.query(
                f"SELECT ?st ?title ?former ?iso WHERE {{ VALUES ?publ {{ <{REC}{check_key(key)}> }} "
                f"?publ dblp:publishedInStream ?st . OPTIONAL {{ ?st dblp:primaryStreamTitle ?title }} "
                f"OPTIONAL {{ ?st dblp:formerStreamTitle ?former }} OPTIONAL {{ ?st dblp:iso4 ?iso }} }}")
        except SourceUnavailable:
            return None
        by: dict[str, dict] = {}
        for b in rows:
            sid = _val(b, "st").removeprefix("https://dblp.org/streams/")
            if not sid:
                continue
            s = by.setdefault(sid, {"id": sid, "title": "", "former": [], "iso4": ""})
            s["title"] = s["title"] or _val(b, "title")
            s["iso4"] = s["iso4"] or _val(b, "iso")
            if _val(b, "former") and _val(b, "former") not in s["former"]:
                s["former"].append(_val(b, "former"))
        # a paper in LNCS belongs to its conference and to the book series: the venue is the conference
        picks = sorted(by.values(), key=lambda s: (s["id"].startswith("series/"), s["id"]))
        return picks[0] if picks and picks[0]["title"] else None
