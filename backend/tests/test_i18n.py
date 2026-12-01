"""User-facing text lives in locale files (AGENTS.md principle 3), not in code."""
import json
import re
from pathlib import Path

import pytest

from snowlit import i18n

BACKEND = Path(__file__).resolve().parents[1] / "snowlit"
ROOT = BACKEND.parents[1]
HANGUL = re.compile(r"[가-힣]")

# Korean that is logic, not UI text: AI prompts and the query vocabulary (ai/features.py), the default
# answer/translation language passed to prompts, the Korean "References" heading the PDF reader detects,
# and the Layer 0 patterns that recognise a request to change bibliographic data.
ALLOWED = {
    "ai/features.py": re.compile(r'^\s*"[가-힣]+": "|문제 설정 / 핵심 아이디어|Under \'(방법|실험과 결과)\'|'
                                 r'or "한국어"|양자화\(quantization\)'),
    "config.py": re.compile(r'"(translate_to|answer_language)": "한국어"'),
    "references.py": re.compile(r"참고\\s\*문헌"),
    "paragraphs.py": re.compile(r"참고\\s\*문헌|\[가-힣\]"),  # patterns: the Korean references heading, Hangul as prose
    "ai/guard.py": re.compile(r'^\s*(_TARGET|_VERB_KO|_VERB_EN)\s*=|^\s*r"'),  # patterns that detect requests
}


def test_backend_has_no_hard_coded_korean():
    found = []
    for path in BACKEND.rglob("*.py"):
        rel = path.relative_to(BACKEND).as_posix()
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if HANGUL.search(line) and not (rel in ALLOWED and ALLOWED[rel].search(line)):
                found.append(f"{rel}:{n}: {line.strip()}")
    assert not found, "move these to snowlit/locales/ko.json:\n" + "\n".join(found)


def test_backend_keys_exist_and_are_used():
    ko = i18n.strings("ko")
    code = "\n".join(p.read_text(encoding="utf-8") for p in BACKEND.rglob("*.py"))
    assert set(re.findall(r'\btr\(\s*"([\w.]+)"', code)) - ko.keys() == set()
    assert [k for k in ko if f'"{k}"' not in code] == []  # every key is used somewhere


def test_t_fills_placeholders_and_falls_back():
    assert i18n.t("fetch.noHost", host="example.org") == "example.org 를 찾을 수 없습니다."
    assert i18n.t("bib.keyTaken", key="he2016deep") == "'he2016deep' 키는 다른 논문이 이미 쓰고 있습니다."
    assert i18n.t("no.such.key") == "no.such.key"
    assert i18n.t("fetch.noHost") == "{host} 를 찾을 수 없습니다."  # missing value: placeholder kept


@pytest.mark.skipif(not (ROOT / "frontend" / "src").exists(), reason="frontend sources not present")
def test_frontend_has_no_hard_coded_korean_and_no_unused_keys():
    src = ROOT / "frontend" / "src"
    files = [p for p in src.rglob("*") if p.suffix in {".ts", ".tsx"}]
    found = [f"{p.name}:{n}" for p in files for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
             if HANGUL.search(line)]
    assert not found, "move these to frontend/src/locales/ko.json: " + ", ".join(found)
    ko = json.loads((src / "locales" / "ko.json").read_text(encoding="utf-8"))
    code = "\n".join(p.read_text(encoding="utf-8") for p in files)
    unused = [k for k in ko if f'"{k}"' not in code]
    assert not unused, f"unused keys in ko.json: {unused}"


@pytest.mark.skipif(not (ROOT / "extension").exists(), reason="extension not present")
def test_extension_uses_chrome_i18n():
    ext = ROOT / "extension"
    found = [f"{p.name}:{n}" for p in ext.iterdir() if p.suffix in {".js", ".html", ".json"}
             for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if HANGUL.search(line)]
    assert not found, found
    messages = json.loads((ext / "_locales" / "ko" / "messages.json").read_text(encoding="utf-8"))
    code = "\n".join(p.read_text(encoding="utf-8") for p in ext.iterdir() if p.suffix in {".js", ".html", ".json"})
    used = set(re.findall(r'__MSG_(\w+)__|getMessage\(\s*"(\w+)"|data-i18n="(\w+)"', code))
    used = {x for tup in used for x in tup if x} | set(re.findall(r'"(popup(?:Duplicate|Done))"', code))
    assert used - messages.keys() == set()
    assert messages.keys() - used == set()
