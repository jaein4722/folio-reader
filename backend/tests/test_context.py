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


def test_two_column_page_text_keeps_each_column_whole(tmp_path):
    """Seen live: sorting by position ran the columns together ("Normaliza-this, we jointly ...")."""
    import pymupdf
    from snowlit.pdftext import extract_pages
    doc = pymupdf.open()
    p = doc.new_page()  # 595 x 842; LaTeX writes the left column, then the right one
    left = ["The precise effect of Batch Normaliza-", "tion on gradient propagation remains", "an area of further study."]
    right = ["this, we jointly normalize all the", "activations in a mini-batch, by", "computing the statistics."]
    for i, line in enumerate(left):
        p.insert_text((60, 100 + 12 * i), line, fontsize=9)
    for i, line in enumerate(right):
        p.insert_text((320, 100 + 12 * i), line, fontsize=9)
    f = tmp_path / "two.pdf"
    f.write_bytes(doc.tobytes())
    text = " ".join(extract_pages(f)[0].split())
    assert "The precise effect of Batch Normalization on gradient propagation remains an area of further study." in text
    assert "this, we jointly normalize all the activations in a mini-batch" in text


def test_highlights_anchor_across_ligatures():
    from snowlit.ai.features import _anchor
    page = "We deﬁne Internal Covariate Shift as the change in the distribution of network activations."
    kept = _anchor([{"text": "We define Internal Covariate Shift as the change in the distribution", "category": "method"}], [page])
    assert len(kept) == 1 and kept[0]["page"] == 1


def test_summary_sections_are_named_in_the_answer_language(tmp_path):
    from snowlit import config, i18n
    from snowlit.ai.features import job_summary
    L, pid = paper(tmp_path, ["Intro text. " * 20])
    i18n.set_language("en")
    prompt = job_summary(L, config.DEFAULT, pid).messages[0].content
    assert "### headings written in English" in prompt and not re.search(r"[가-힣]", prompt.split("\n\n")[0])
    i18n.set_language("ko")
    assert "written in 한국어" in job_summary(L, config.DEFAULT, pid).messages[0].content
