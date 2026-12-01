import asyncio

import pymupdf

from snowlit import references as R, service
from snowlit.storage import Library
from tests.dblp_fake import FakeDblp, client

CFG = {"citekey_pattern": "{auth}{year}{title}", "protect_title": True, "jev": {"enabled": False}}


def pdf(path, pages):
    """pages: list of [(x, y, text, size, bold)]"""
    doc = pymupdf.open()
    for lines in pages:
        p = doc.new_page(width=612, height=792)
        for x, y, text, size, bold in lines:
            p.insert_text((x, y), text, fontsize=size, fontname="hebo" if bold else "helv")
    doc.save(path)
    return path


def body(y0=80):
    return [(72, y0 + i * 14, f"Body text line {i} with words.", 10, False) for i in range(5)]


def test_two_column_numbered_with_year_lines_and_appendix(tmp_path):
    left = [(50, 160 + i * 12, t, 9, False) for i, t in enumerate([
        "[1] Ashish Vaswani, Noam Shazeer, and Niki Parmar. Attention", "is all you need. In NeurIPS,",
        "2017. 2, 3", "[2] Kaiming He, Xiangyu Zhang, Shaoqing Ren, and Jian Sun.",
        "Deep residual learning for image recognition. In CVPR, 2016.", "[3] Jimmy Lei Ba, Jamie Ryan Kiros, and Geoffrey E Hinton.",
        "Layer normalization. arXiv preprint arXiv:1607.06450, 2016."])]
    right = [(320, 160 + i * 12, t, 9, False) for i, t in enumerate([
        "[4] Ilya Loshchilov and Frank Hutter. Decoupled weight", "decay regularization. In ICLR, 2019.",
        "[5] Some Author. A paper with a DOI. Journal of Things,", "12(3):1-10, 2020. doi:10.1234/abc.5678."])]
    pages = [body() + [(50, 140, "References", 12, True)] + left + right,
             [(72, 80, "A Appendix Details", 12, True), (72, 100, "[9] Not a reference in the appendix.", 9, False)]]
    r = R.extract(pdf(tmp_path / "a.pdf", pages))
    assert r["style"] == "numbered" and [e["number"] for e in r["entries"]] == [1, 2, 3, 4, 5]
    e0 = r["entries"][0]["text"]
    assert e0.endswith("2017. 2, 3") and "Attention is all you need" in e0       # year line stays in entry 1
    assert R.title_guess(e0) == "Attention is all you need"
    assert R.authors_guess(e0) == ["Ashish Vaswani", "Noam Shazeer", "Niki Parmar"]
    assert R.identifiers(r["entries"][2]["text"])["arxiv"] == "1607.06450"
    assert R.identifiers(r["entries"][4]["text"])["doi"] == "10.1234/abc.5678"
    assert R.title_guess(r["entries"][3]["text"]) == "Decoupled weight decay regularization"
    assert r["entries"][3]["rect"][0] > 0.5                                      # right column kept its position


def test_author_year_hanging_indent(tmp_path):
    lines = [(72, 140, "References", 12, True)]
    y = 160
    for first, rest in [("Max Allan, Satoshi Kondo, and Felix Fuentes. 2018 robotic scene", "segmentation challenge. arXiv:2001.11190, 2020."),
                        ("Xue Bai and Guillermo Sapiro. A geodesic framework for fast", "interactive image and video segmentation. In ICCV, 2007."),
                        ("Bolei Zhou, Hang Zhao, and Antonio Torralba. Semantic understanding of", "scenes through the ADE20K dataset. IJCV, 2019.")]:
        lines += [(72, y, first, 9, False), (82, y + 11, rest, 9, False)]
        y += 26
    r = R.extract(pdf(tmp_path / "b.pdf", [body() + lines]))
    assert r["style"] == "hanging" and len(r["entries"]) == 3
    assert r["entries"][1]["marker"] == {"surname": "Bai", "year": "2007"}
    assert R.title_guess(r["entries"][0]["text"]) == "2018 robotic scene segmentation challenge"
    assert R.title_guess(r["entries"][2]["text"]) == "Semantic understanding of scenes through the ADE20K dataset"


def test_dotted_numbers_and_no_references(tmp_path):
    lines = [(72, 140, "REFERENCES", 12, True)] + [(72, 160 + i * 12, t, 9, False) for i, t in enumerate([
        "1. A. Author and B. Author. First paper title here. In Conf,", "2019. 4, 5",
        "2. C. Author. Second paper title here. Journal, 2020.", "3. D. Author. Third paper title here. Venue, 2021."])]
    r = R.extract(pdf(tmp_path / "c.pdf", [body() + lines]))
    assert [e["number"] for e in r["entries"]] == [1, 2, 3] and r["entries"][0]["text"].endswith("2019. 4, 5")
    assert R.extract(pdf(tmp_path / "d.pdf", [body()]))["entries"] == []


def test_lookup_and_add_reference(tmp_path):
    lines = [(72, 140, "References", 12, True), (72, 160, "[1] Alexander Kirillov and Eric Mintun. Segment anything. In ICCV, 2023.", 9, False),
             (72, 172, "[2] Jimmy Lei Ba and Jamie Ryan Kiros. Layer normalization. arXiv preprint arXiv:1607.06450, 2016.", 9, False),
             (72, 184, "[3] Nobody Known. A title no database has heard of. Somewhere, 2001.", 9, False)]
    L = Library(tmp_path / "lib")
    f = L.create_folder("Reading")
    src = pdf(tmp_path / "p.pdf", [body() + lines]).read_bytes()
    p = L.create_paper({"title": "Citing paper", "folders": [f["id"]]}, src)
    fake = FakeDblp({"conf/iccv/KirillovMRMRGXW23": {
        "title": "Segment Anything", "type": "Inproceedings", "year": "2023", "venue": "ICCV", "pages": "3992-4003",
        "authors": ["Alexander Kirillov", "Eric Mintun", "Nikhila Ravi"], "procTitle": "ICCV 2023", "doi": "10.1109/ICCV51070.2023.00371"}})
    assert len(service.references(L, p["id"])["entries"]) == 3
    look = asyncio.run(service.lookup_reference(L, CFG, p["id"], 0, client=client(fake, {"api.crossref.org": {"message": {"items": []}}})))
    assert look["found"] and look["status"] == "dblp" and not look["is_preprint"]
    assert look["bibtex"].startswith("@inproceedings{kirillov2023segment,") and look["in_library"] is None
    # not in any source: reported, never invented
    none = asyncio.run(service.lookup_reference(L, CFG, p["id"], 2, client=client(FakeDblp({}), {"api.crossref.org": {"message": {"items": []}}})))
    assert none["found"] is False and "record" not in none
    # add: has a DOI -> normal import path, filed with the citing paper, then seen as in-library
    routes = {"api.crossref.org": {"message": {"items": []}}}
    added = asyncio.run(service.add_reference(L, CFG, p["id"], 0, client=client(fake, routes)))
    assert added["bib"]["status"] == "dblp" and added["folders"] == [f["id"]] and added["title"] == "Segment Anything"
    again = asyncio.run(service.lookup_reference(L, CFG, p["id"], 0, client=client(fake, routes)))
    assert again["in_library"] == added["id"]


def test_surname_initials_style_running_header_and_table_float(tmp_path):
    header = (72, 40, "A Very Long Running Title Of This Paper That Repeats On Every Page Here", 9, False)
    p1 = body() + [header, (72, 140, "References", 12, True)] + [(82 if t.startswith("   ") else 72, 160 + i * 12, t.strip(), 9, False) for i, t in enumerate([
        "Abadi, M., Barham, P., Chen, J., and Zheng, X. Tensorflow: A system for", "   large-scale machine learning. In OSDI, 2016.",
        "Alcorn, M. A., Li, Q., Ku, W.- S., and Nguyen, A. Strike (with) a", "   pose: Neural networks are easily fooled. In CVPR, 2019.",
        "Ha, D., Dai, A., and Le, Q. V. Hypernetworks. arXiv preprint", "   arXiv:1609.09106, 2016.",
        "Sohn, K. Improved deep metric learning with multi-class n-pair loss", "   objective. In NeurIPS, 2016."])]
    p2 = [header, (72, 90, "Base LR LR decay Weight decay Dropout", 9, False),   # a table float before the appendix
          (72, 102, "8 10 linear 0.1 0.0", 9, False), (72, 140, "A Appendix", 12, True)]
    p2 = [(x, y, t, s, b) for x, y, t, s, b in p2]
    r = R.extract(pdf(tmp_path / "e.pdf", [p1, p2]))
    titles = [R.title_guess(e["text"]) for e in r["entries"]]
    assert titles == ["Tensorflow: A system for large-scale machine learning",
                      "Strike (with) a pose: Neural networks are easily fooled", "Hypernetworks",
                      "Improved deep metric learning with multi-class n-pair loss objective"]
    assert R.authors_guess(r["entries"][1]["text"])[:3] == ["M. A. Alcorn", "Q. Li", "W.-S. Ku"]
    assert not any("Running Title" in e["text"] or "decay" in e["text"] for e in r["entries"])


def test_hyphens_ligatures_surnames_and_split_lines(tmp_path):
    vocab = {"occlusion", "self-attention"}
    assert R._clean("robust to occlu- sion and self- attention", vocab) == "robust to occlusion and self-attention"
    assert R._clean("multi- view tracking with discrimi- native models", set()) == "multi-view tracking with discriminative models"
    assert R.title_guess("Van Der Maaten, L., Jabri, A., and Vasilache, N. Learning visual features from large "
                         "weakly supervised data. In ECCV, 2016.") == "Learning visual features from large weakly supervised data"
    # a printed line that PyMuPDF returns as two pieces at slightly different heights stays in reading order,
    # and ligatures come back as letters
    lines = [(72, 140, "References", 12, True),
             (72, 160, "Ann Author and Bob Writer. 2015. Aligning books and movies: Towards", 9, False),
             (72, 172, "story-like explanations by watching movies and reading books.", 9, False),
             (330, 171.4, "In ICCV.", 9, False),
             (72, 196, "Cat Coder. 2016. Distributed systems for large-scale machine learning.", 9, False),
             (72, 208, "In OSDI.", 9, False)]
    r = R.extract(pdf(tmp_path / "f.pdf", [body() + lines]))
    texts = [e["text"] for e in r["entries"]]
    assert len(texts) == 2 and texts[0].endswith("reading books. In ICCV.")
    # ligatures (as PDFs set "fl") are normalised before searching dblp
    from snowlit.bib.dblp import Dblp
    fake = FakeDblp({})
    asyncio.run(Dblp(client(fake)).search("Tensorﬂow: A system for large-scale machine learning"))
    assert 'contains-word "tensorflow system for large scale machine learning"' in fake.queries[-1]


def test_titles_after_given_name_author_lists():
    """Reference lists of BatchNorm (ICML 2015) as extracted live; each guess used to be a publisher, a doi,
    a journal or nothing. The other cases are First Last lists that must keep working."""
    cases = {
        "Sutskever, Ilya, Martens, James, Dahl, George E., and Hinton, Geoffrey E. On the importance of initialization "
        "and momentum in deep learning. In ICML (3), volume 28 of JMLR Proceedings, pp. 1139–1147. JMLR.org, 2013.":
            "On the importance of initialization and momentum in deep learning",
        "Nair, Vinod and Hinton, Geoffrey E. Rectified linear units improve restricted boltzmann machines. "
        "In ICML, pp. 807–814. Omnipress, 2010.": "Rectified linear units improve restricted boltzmann machines",
        "Dean, Jeffrey, Corrado, Greg S., Ranzato, Marc'Aurelio, and Ng, Andrew Y. Large scale distributed deep "
        "networks. In NIPS, 2012.": "Large scale distributed deep networks",
        "Hyv ̈arinen, A. and Oja, E. Independent component analysis: Algorithms and applications. Neural Netw., "
        "13 (4-5):411–430, May 2000.": "Independent component analysis: Algorithms and applications",
        "Lyu, S and Simoncelli, E P. Nonlinear image representation using divisive normalization. In Proc. Computer "
        "Vision and Pattern Recognition, pp. 1–8. IEEE Computer Society, Jun 23-28 2008. doi: 10.1109/CVPR.2008.4587821.":
            "Nonlinear image representation using divisive normalization",
        "Yacine Jernite, Samuel R. Bowman, and David Sontag. Discourse-based objectives for fast unsupervised sentence "
        "representation learning. arXiv preprint arXiv:1705.00557, 2017.":
            "Discourse-based objectives for fast unsupervised sentence representation learning",
        "[2] Martin Arjovsky, Soumith Chintala, and L ́eon Bottou. Wasserstein gan, 2017. 3": "Wasserstein gan",
    }
    for text, title in cases.items():
        assert R.title_guess(text) == title, text
