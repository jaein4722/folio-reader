"""Bibliography lookup against responses recorded from the real services on 2026-11-30
(dblp SPARQL, Crossref, arXiv, and dblp.org's anti-bot page). See tests/fixtures/bib_live.json."""
import asyncio

import httpx
import pytest

from folio import service
from folio.bib.bibtex import parse_entry
from folio.bib.dblp import SourceUnavailable
from folio.bib.render import render
from folio.bib.resolver import Resolver
from folio.storage import Library
from tests.dblp_fake import FakeDblp, client, replay

CFG = {"citekey_pattern": "{auth}{year}{title}", "protect_title": True, "jev": {"enabled": False}}
CHALLENGE = httpx.Response(202, text="<!doctype html><html><head><title>Making sure you&#39;re not a bot!</title>",
                           headers={"content-type": "text/html; charset=utf-8"})


def run(c):
    return asyncio.run(c)


def resolve(**kw):
    async def go():
        async with replay() as c:
            r = Resolver(c)
            return await r.resolve(**kw), r
    return run(go())


def test_attention_resolves_to_neurips_2017():
    res, r = resolve(title="Attention Is All You Need", arxiv_id="1706.03762")
    assert res.status == "dblp" and not res.is_preprint and r.notes == []
    assert res.source_url == "https://dblp.org/rec/conf/nips/VaswaniSPUJGKP17"
    rec = res.record
    assert rec["authors"][:2] == ["Ashish Vaswani", "Noam Shazeer"] and len(rec["authors"]) == 8
    assert rec["pages"] == "5998-6008" and rec["year"] == "2017"
    assert rec["booktitle"].startswith("Advances in Neural Information Processing Systems 30")
    assert render(rec, "vaswani2017attention") == (
        "@inproceedings{vaswani2017attention,\n"
        "  author    = {Ashish Vaswani and Noam Shazeer and Niki Parmar and Jakob Uszkoreit and Llion Jones and "
        "Aidan N. Gomez and Lukasz Kaiser and Illia Polosukhin},\n"
        "  title     = {Attention is All you Need},\n"
        "  booktitle = {Advances in Neural Information Processing Systems 30: Annual Conference on Neural "
        "Information Processing Systems 2017, December 4-9, 2017, Long Beach, CA, USA},\n"
        "  pages     = {5998--6008},\n"
        "  year      = {2017},\n"
        "  url       = {https://proceedings.neurips.cc/paper/2017/hash/3f5ee243547dee91fbd053c1c4a845aa-Abstract.html}\n"
        "}")


def test_sam2_resolves_to_iclr_2025():
    res, _ = resolve(title="SAM 2: Segment Anything in Images and Videos", arxiv_id="2408.00714")
    assert res.status == "dblp" and not res.is_preprint
    assert res.record["booktitle"].startswith("The Thirteenth International Conference on Learning Representations")
    assert len(res.record["authors"]) == 18 and "Roman Rädle" in res.record["authors"]


def test_mitracker_by_doi_and_homonym_suffixes_removed():
    res, _ = resolve(title="MITracker: Multi-View Integration for Visual Object Tracking", arxiv_id="2502.20111",
                     doi="10.1109/CVPR52734.2025.02531")
    assert res.source_url.endswith("conf/cvpr/XuZJLSWHW0YW25") and res.record["doi"] == "10.1109/CVPR52734.2025.02531"
    assert "Jiaming Li" in res.record["authors"] and not any(a[-1].isdigit() for a in res.record["authors"])
    e = parse_entry(render(res.record, "k"))
    assert e.fields["pages"] == "27176--27185" and e.fields["booktitle"].startswith("IEEE/CVF Conference")


def test_conference_first_and_alternates(tmp_path):
    res, _ = resolve(title="Spatial Pyramid Pooling in Deep Convolutional Networks for Visual Recognition",
                     arxiv_id="1406.4729")
    assert res.source_url.endswith("conf/eccv/HeZR014")
    assert [a["key"] for a in res.alternates] == ["journals/pami/HeZR015"]
    L = Library(tmp_path)
    p = L.create_paper({"title": "SPP"}, None)
    service.apply_resolved(L, CFG, p, res); L.save_meta(p)
    key = p["bib"]["key"]
    async def switch():
        async with replay() as c:
            return await service.apply_dblp_key(L, CFG, p["id"], "journals/pami/HeZR015", client=c)
    m = run(switch())
    e = parse_entry(m["bib"]["raw"])
    assert e.type == "article" and e.fields["journal"] == "IEEE Trans. Pattern Anal. Mach. Intell."
    assert e.fields["volume"] == "37" and e.fields["number"] == "9" and m["bib"]["key"] == key
    assert [a["key"] for a in m["bib"]["alternates"]] == ["conf/eccv/HeZR014"]  # can switch back


def test_doi_outside_dblp_uses_crossref():
    res, _ = resolve(doi="10.1103/PhysRevLett.116.061102")
    assert res.status == "doi" and res.record["type"] == "article"
    assert res.record["journal"] == "Physical Review Letters" and res.record["volume"] == "116"


def test_dblp_wall_falls_back_to_arxiv_and_never_stores_the_page(tmp_path):
    async def go():
        async with replay(overrides={"sparql.dblp.org": CHALLENGE}) as c:
            r = Resolver(c)
            return await r.resolve(title="SAM 2: Segment Anything in Images and Videos", arxiv_id="2408.00714"), r
    res, r = run(go())
    assert res.status == "arxiv" and res.is_preprint
    assert any("HTTP 202" in n for n in r.notes)
    L = Library(tmp_path)
    p = L.create_paper({"title": "SAM 2"}, None)
    service.apply_resolved(L, CFG, p, res, r.notes)
    assert "not a bot" not in p["bib"]["raw"] and p["bib"]["raw"].startswith("@misc{ravi2024sam,")
    assert "eprint" in p["bib"]["raw"] and "HTTP 202" in p["bib"]["lookup_error"]


def test_everything_down_reports_why(tmp_path):
    def boom(req):
        raise httpx.ConnectError("offline", request=req)
    L = Library(tmp_path)
    p = L.create_paper({"title": "Attention Is All You Need", "arxiv_id": "1706.03762"}, None)
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(boom)) as c:
            return await service.resolve_bib(L, CFG, p["id"], client=c)
    m = run(go())
    assert m["bib"]["status"] == "unresolved" and m["bib"]["checked_at"] > 0
    assert "DBLP 연결 실패" in m["bib"]["lookup_error"] and "arXiv 연결 실패" in m["bib"]["lookup_error"]


def test_upgrade_check_unavailable_is_not_no(tmp_path):
    L = Library(tmp_path)
    p = L.create_paper({"title": "SAM 2: Segment Anything in Images and Videos"}, None)
    p["bib"] = {"raw": "@misc{x, title={SAM 2}}", "is_preprint": True, "status": "arxiv"}
    L.save_meta(p)
    async def go():
        async with client(FakeDblp(down=True)) as c:
            return await service.check_upgrade(L, CFG, p["id"], client=c)
    m = run(go())
    assert m["bib"].get("upgrade") is None and "HTTP 202" in m["bib"]["upgrade_error"]
    with pytest.raises(SourceUnavailable):
        async def direct():
            async with client(FakeDblp(down=True)) as c:
                return await Resolver(c).find_published("SAM 2")
        run(direct())


def test_field_options_and_rerender_on_settings(tmp_path, monkeypatch):
    res, _ = resolve(title="MITracker: Multi-View Integration for Visual Object Tracking", arxiv_id="2502.20111",
                     doi="10.1109/CVPR52734.2025.02531")
    bare = parse_entry(render(res.record, "k", []))
    assert set(bare.fields) == {"author", "title", "booktitle", "year"}
    full = parse_entry(render(res.record, "k", ["pages", "volume", "doi", "publisher", "url"]))
    assert {"pages", "doi", "publisher", "url"} <= set(full.fields)

    monkeypatch.setenv("FOLIO_CONFIG", str(tmp_path / "cfg.json"))
    monkeypatch.setenv("FOLIO_LIBRARY", str(tmp_path / "lib"))
    from fastapi.testclient import TestClient
    from folio import server
    server._state.clear()
    L = server.lib()
    p = L.create_paper({"title": "MITracker"}, None)
    service.apply_resolved(L, server.cfg(), p, res); L.save_meta(p)
    assert "doi" in parse_entry(L.get(p["id"])["bib"]["raw"]).fields
    manual = L.create_paper({"title": "m"}, None)
    service.apply_bib(L, server.cfg(), manual, "@misc{mine, title={Mine}, doi={10.1/x}}", "manual"); L.save_meta(manual)
    tc = TestClient(server.app, base_url="http://localhost")
    s = tc.get("/api/settings").json()
    s["bib_fields"] = ["pages"]
    tc.put("/api/settings", json=s)
    after = L.get(p["id"])["bib"]
    assert "doi" not in parse_entry(after["raw"]).fields and after["key"] == p["bib"]["key"]
    assert "doi" in L.get(manual["id"])["bib"]["raw"]  # pasted entries are never rewritten
    server._state.clear()


# ---------------- guards (synthetic dblp) ----------------
PUB = {"title": "Segment Anything", "type": "Inproceedings", "year": "2023", "venue": "ICCV",
       "authors": ["Alexander Kirillov", "Eric Mintun"], "procTitle": "ICCV 2023"}


def _resolved_paper(tmp_path):
    L = Library(tmp_path)
    p = L.create_paper({"title": "Segment Anything", "authors": ["Alexander Kirillov"], "arxiv_id": "2304.02643"}, None)
    m = run(service.resolve_bib(L, CFG, p["id"], client=client(FakeDblp({"conf/iccv/K23": PUB}))))
    assert m["bib"]["status"] == "dblp" and not m["bib"]["is_preprint"]
    return L, m


def test_outage_never_downgrades_a_published_entry(tmp_path):
    from tests.test_core import ARXIV_ATOM
    L, m = _resolved_paper(tmp_path)
    raw = m["bib"]["raw"]
    m2 = run(service.resolve_bib(L, CFG, m["id"], client=client(FakeDblp(down=True), {"export.arxiv.org": ARXIV_ATOM})))
    assert m2["bib"]["raw"] == raw and m2["bib"]["status"] == "dblp"
    assert "HTTP 202" in m2["bib"]["lookup_error"] and "기존 항목" in m2["bib"]["lookup_error"]


def test_incomplete_record_is_reported_not_silent(tmp_path):
    L, m = _resolved_paper(tmp_path)
    raw = m["bib"]["raw"]
    broken = {**PUB, "type": "Article", "venue": "", "procTitle": ""}  # @article without a journal fails validation
    m2 = run(service.resolve_bib(L, CFG, m["id"], client=client(FakeDblp({"conf/iccv/K23": broken}))))
    assert m2["bib"]["raw"] == raw and "불완전" in m2["bib"]["lookup_error"]


def test_same_title_other_authors_is_not_picked():
    other = {**PUB, "title": "Deep Learning", "authors": ["Somebody Else"]}
    mine = {**PUB, "title": "Deep Learning", "type": "Article", "journal": "Nature", "authors": ["Yann LeCun", "Yoshua Bengio"]}
    f = FakeDblp({"conf/x/Else20": other, "journals/nature/LeCunBH15": mine})
    res = run(Resolver(client(f)).resolve(title="Deep learning", authors=["Yann LeCun", "Yoshua Bengio", "Geoffrey Hinton"]))
    assert res.source_url.endswith("journals/nature/LeCunBH15") and res.alternates == []
    r = Resolver(client(FakeDblp({"conf/x/Else20": other})))
    assert run(r.resolve(title="Deep learning", authors=["Yann LeCun"])) is None
    assert r.candidate["reason"] == "author_mismatch"
    # no author list and ties by different people: don't guess
    assert run(Resolver(client(f)).resolve(title="Deep learning")) is None


def test_informal_non_corr_is_a_preprint():
    f = FakeDblp({"journals/tbd/X24": {**PUB, "type": "Article", "journal": "TechRxiv", "informal": True}})
    res = run(Resolver(client(f)).resolve(title="Segment Anything", authors=["Alexander Kirillov"]))
    assert res.status == "dblp" and res.is_preprint


def test_dblp_key_is_validated(tmp_path):
    L = Library(tmp_path)
    p = L.create_paper({"title": "x"}, None)
    with pytest.raises(ValueError, match="dblp 키"):
        run(service.apply_dblp_key(L, CFG, p["id"], "x> } . ?s ?p ?o", client=client(FakeDblp({}))))


def test_escaping_text_but_not_identifiers():
    out = parse_entry(render({"type": "misc", "title": "R&D for x_1 in $a_b$", "authors": ["A B"], "year": "2020",
                              "url": "https://e.com/?a=1&b=2#f", "doi": "10.1/a_b"}, "k", ["url", "doi"]))
    assert out.fields["title"] == r"R\&D for x\_1 in $a_b$"
    assert out.fields["url"] == "https://e.com/?a=1&b=2#f" and out.fields["doi"] == "10.1/a_b"
