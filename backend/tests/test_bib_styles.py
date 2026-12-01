"""House style: how the venue and the authors are written. dblp records and their venue series as answered
live on 2026-12-01 (tests/fixtures/dblp_series_live.json)."""
import asyncio

import pytest

from snowlit.bib import bib_store
from snowlit.bib.dblp import Dblp
from snowlit.bib.render import render
from tests.dblp_fake import replay


def record(key):
    async def go():
        async with replay("dblp_series_live.json") as c:
            return await Dblp(c).record(key)
    return asyncio.run(go())


# key -> (short, full); None = the proceedings title as dblp gives it
VENUES = {
    "conf/cvpr/HeZRS16": ("CVPR", "IEEE/CVF Conference on Computer Vision and Pattern Recognition (CVPR)"),
    # the name the venue had that year, when dblp records it
    "conf/nips/VaswaniSPUJGKP17": ("NIPS", "Conference on Neural Information Processing Systems (NIPS)"),
    "conf/naacl/DevlinCLT19": ("NAACL-HLT", "North American Chapter of the Association for Computational Linguistics (NAACL)"),
    "journals/mia/MazurowskiDGYKZ23": ("Medical Image Anal.", "Medical Image Analysis"),
    # dblp files workshops and Findings under the main conference: never named as the main conference
    "conf/cvpr/00010V20": ("CVPR Workshops", None),
    "conf/acl/00010BL23": ("ACL (Findings)", None),
    # part 3 of the proceedings, in LNCS: the venue is the conference
    "conf/miccai/RonnebergerFB15": ("MICCAI", "International Conference on Medical Image Computing and Computer-Assisted Intervention (MICCAI)"),
    # dblp keeps early ICLR papers under a CoRR key
    "journals/corr/SimonyanZ14a": ("ICLR", "International Conference on Learning Representations (ICLR)"),
}


@pytest.mark.parametrize("key", VENUES)
def test_venue_styles(key):
    rec = record(key)
    field = "journal" if rec["type"] == "article" else "booktitle"
    given = rec[field]
    short, full = VENUES[key]
    out = {s: render(rec, "k", venue=s) for s in ("dblp", "full", "short")}
    assert out["dblp"] == render(rec, "k")                       # the default is what 0.1 wrote
    assert f"{{{given}}}" in out["dblp"].replace("--", "-") or given in out["dblp"]
    assert f"= {{{short}}}" in out["short"]
    assert f"= {{{full or given}}}" in out["full"]
    assert out["full"].count("@") == 1 and "year" in out["full"]   # only the venue changes


def test_records_without_series_keep_their_venue():
    rec = record("conf/cvpr/HeZRS16")
    rec.pop("venue_series")                                       # fetched before 0.2.0, or dblp couldn't say
    assert render(rec, "k", venue="full") == render(rec, "k")
    crossref = {"type": "article", "title": "T", "authors": ["Ann Lee"], "journal": "Some Journal", "year": "2020",
                "source": "crossref"}
    assert render(crossref, "k", venue="short") == render(crossref, "k")


def test_last_first_only_for_names_the_source_split():
    crossref = {"type": "article", "title": "T", "journal": "J", "year": "2020", "source": "crossref",
                "authors": ["Ludwig van Beethoven", "Ann Lee"],
                "authors_split": [{"given": "Ludwig", "family": "van Beethoven"}, {"given": "Ann", "family": "Lee"}]}
    assert "author  = {van Beethoven, Ludwig and Lee, Ann}" in render(crossref, "k", authors="last_first")
    assert "author  = {Ludwig van Beethoven and Ann Lee}" in render(crossref, "k")
    dblp = record("conf/cvpr/HeZRS16")                              # dblp names are one string each: unchanged
    assert render(dblp, "k", authors="last_first") == render(dblp, "k")


def test_style_settings_reach_the_stored_entry(tmp_path):
    from snowlit.storage import Library
    from snowlit.bib.resolver import Resolved
    lib = Library(tmp_path)
    meta = lib.create_paper({"title": "x"}, None)
    rec = record("conf/nips/VaswaniSPUJGKP17")
    cfg = {"citekey_pattern": "{auth}{year}{title}", "protect_title": True, "bib_venue": "short"}
    meta = bib_store.apply_resolved(lib, cfg, meta, Resolved(rec, "dblp", "https://dblp.org/rec/x"))
    assert "booktitle = {NIPS}" in meta["bib"]["raw"]
    cfg["bib_venue"] = "full"
    assert bib_store.rerender(lib, cfg, lib.get(meta["id"]))
    assert "{Conference on Neural Information Processing Systems (NIPS)}" in lib.get(meta["id"])["bib"]["raw"]
    assert lib.get(meta["id"])["bib"]["key"] == meta["bib"]["key"]   # the key never follows the style
