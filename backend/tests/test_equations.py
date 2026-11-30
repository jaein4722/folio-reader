"""Display-equation regions found from the PDF's fonts (equations.detect) and their cache."""
import pymupdf

from snowlit import equations as E, service
from snowlit.storage import Library

PROSE = "Body text of the paper continues here with ordinary words in it."


def pdf(path, draw):
    """Prose in Times; "math" text is set in Helvetica and the font is renamed CMMI10 afterwards."""
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    draw(page)
    doc.save(path)
    doc.close()
    doc = pymupdf.open(path)
    for xref in range(1, doc.xref_length()):
        if doc.xref_get_key(xref, "BaseFont") == ("name", "/Helvetica"):
            doc.xref_set_key(xref, "BaseFont", "/CMMI10")
    doc.save(path, incremental=True, encryption=0)
    return path


def prose(page, y0, n=6, x=72):
    for i in range(n):
        page.insert_text((x, y0 + i * 12), PROSE, fontsize=10, fontname="tiro")
    return y0 + n * 12


def math(page, x, y, text, size=10):
    page.insert_text((x, y), text, fontsize=size, fontname="helv")


def test_numbered_display_equation(tmp_path):
    def draw(page):
        y = prose(page, 100)
        math(page, 230, y + 18, "L = E[x] + log p(y|x)")
        page.insert_text((520, y + 18), "(3)", fontsize=10, fontname="tiro")
        prose(page, y + 40)
    res = E.detect(pdf(tmp_path / "a.pdf", draw))
    assert res["version"] == E.VERSION
    eqs = res["pages"]["1"]
    assert len(eqs) == 1
    eq = eqs[0]
    assert eq["number"] == "3"
    x, y, w, h = eq["rect"]
    assert 0.35 < x < 0.38 and 0 < w < 0.35 and 0 < h < 0.05  # the formula, not the number or the prose


def test_fraction_rows_merge_into_one_block(tmp_path):
    def draw(page):
        y = prose(page, 100)
        math(page, 250, y + 14, "a + b")
        page.draw_line((240, y + 17), (300, y + 17), width=0.4)  # fraction bar
        math(page, 255, y + 27, "c d")
        math(page, 205, y + 21, "f(x) =")
        prose(page, y + 50)
    eqs = E.detect(pdf(tmp_path / "f.pdf", draw))["pages"]["1"]
    assert len(eqs) == 1
    assert eqs[0]["rect"][3] * 792 > 18  # numerator and denominator in one box


def test_inline_math_and_paragraph_end_are_not_displays(tmp_path):
    def draw(page):
        page.insert_text((72, 100), "We define the loss as", fontsize=10, fontname="tiro")
        math(page, 180, 100, "L = x + y")
        page.insert_text((230, 100), "and minimise it over the data.", fontsize=10, fontname="tiro")
        y = prose(page, 112, 3)
        math(page, 72, y, "d = 2048.")  # last line of a paragraph, at the margin
        prose(page, y + 24)
    assert E.detect(pdf(tmp_path / "i.pdf", draw))["pages"] == {}


def test_figure_labels_tables_and_algorithms_are_skipped(tmp_path):
    def draw(page):
        y = prose(page, 100)
        for i in range(6):  # a plot: frame and ticks around a label
            page.draw_line((200 + i * 30, y + 40), (200 + i * 30, y + 44), width=0.5)
        page.draw_rect(pymupdf.Rect(200, y - 20, 350, y + 40), width=0.5)
        math(page, 250, y + 56, "x / t")
        y = prose(page, y + 90)
        page.draw_line((150, y + 4), (460, y + 4), width=0.8)  # table rule
        math(page, 160, y + 16, "a b c")
        math(page, 300, y + 16, "x y z")
        page.draw_line((150, y + 20), (460, y + 20), width=0.8)
        y = prose(page, y + 40)
        math(page, 120, y + 16, "3: x = y + 1")  # numbered algorithm step
        prose(page, y + 40)
    assert E.detect(pdf(tmp_path / "g.pdf", draw))["pages"] == {}


def test_segments_split_number_from_formula():
    spans = [{"text": "x = 1", "bbox": (100, 0, 140, 10), "size": 10},
             {"text": " ", "bbox": (140, 0, 143, 10), "size": 10},
             {"text": "(2)", "bbox": (146, 0, 158, 10), "size": 10}]
    assert [len(s) for s in E._segments(spans)] == [1, 1]
    spans[2]["text"] = "y)"
    assert [len(s) for s in E._segments(spans)] == [2]


def test_service_caches_by_version(tmp_path, monkeypatch):
    lib = Library(tmp_path / "lib")
    meta = lib.create_paper({"title": "T"}, b"%PDF-1.4")
    pid = meta["id"]
    calls = []
    monkeypatch.setattr(E, "detect", lambda path: calls.append(path) or {"version": E.VERSION, "pages": {"1": []}})
    assert service.equations(lib, pid)["pages"] == {"1": []}
    service.equations(lib, pid)
    assert len(calls) == 1
    lib.write_blob(pid, "equations", {"version": E.VERSION - 1, "pages": {}})
    service.equations(lib, pid)
    assert len(calls) == 2
