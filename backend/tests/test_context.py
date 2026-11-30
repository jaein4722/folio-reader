import re

from snowlit.ai.features import paper_context
from snowlit.storage import Library


def paper(tmp_path, pages):
    L = Library(tmp_path)
    p = L.create_paper({"title": "T", "authors": ["A"]}, None)
    L.write_blob(p["id"], "text", {"pages": pages})
    return L, p["id"]


def shown(ctx):
    return [int(n) for n in re.findall(r"\[p\.(\d+)\]", ctx)]


def test_short_paper_is_sent_whole(tmp_path):
    L, pid = paper(tmp_path, ["intro text", "method text", "results text"])
    ctx = paper_context(L, pid, limit=10_000)
    assert shown(ctx) == [1, 2, 3] and "PARTIAL" not in ctx


def test_long_paper_question_picks_relevant_pages(tmp_path):
    filler = "lorem ipsum " * 400  # ~4800 chars per page
    pg = [f"Introduction. {filler}"] + [f"Section {i}. {filler}" for i in range(2, 30)]
    pg[24] = "Limitations. Our method fails on small objects and has drawbacks. " + filler
    L, pid = paper(tmp_path, pg)
    ctx = paper_context(L, pid, limit=20_000, query="이 방법의 한계는?", page=10)
    got = shown(ctx)
    assert got[:0] == [] and 25 in got and 10 in got        # the limitation page and the page being read
    assert got == sorted(got) and len(ctx) <= 20_000
    assert "PARTIAL TEXT: the paper has 29 pages" in ctx and "picked for the question" in ctx


def test_long_paper_summary_samples_every_page_and_keeps_the_conclusion(tmp_path):
    filler = "lorem ipsum " * 900  # ~10800 chars per page
    pg = [f"Page {i}. {filler}" for i in range(1, 41)]
    pg[30] = "Conclusion. We showed that X works. " + filler
    pg[38] = "Appendix. Extra tables. " + filler
    L, pid = paper(tmp_path, pg)
    ctx = paper_context(L, pid, limit=180_000)
    got = shown(ctx)
    assert got == list(range(1, 41))                        # every page is represented
    assert "Conclusion. We showed that X works." in ctx and len(ctx) <= 180_000
    tight = shown(paper_context(L, pid, limit=12_000))       # very small budget: opening + conclusion first
    assert tight[:3] == [1, 2, 3] and 31 in tight
