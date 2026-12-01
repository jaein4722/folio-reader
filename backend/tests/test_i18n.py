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
                                 r'양자화\(quantization\)'),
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


def test_every_language_has_every_key_with_the_same_placeholders():
    pairs = [(BACKEND / "locales" / "ko.json", BACKEND / "locales" / "en.json")]
    if (ROOT / "frontend" / "src").exists():
        pairs.append((ROOT / "frontend/src/locales/ko.json", ROOT / "frontend/src/locales/en.json"))
    if (ROOT / "desktop" / "ui").exists():
        pairs.append((ROOT / "desktop/ui/locales/ko.json", ROOT / "desktop/ui/locales/en.json"))
    for ko_path, en_path in pairs:
        ko, en = (json.loads(p.read_text(encoding="utf-8")) for p in (ko_path, en_path))
        assert set(en) == set(ko), f"{en_path.name} differs from {ko_path}: {set(ko) ^ set(en)}"
        holes = re.compile(r"\{(\w+)\}")
        bad = [k for k in ko if set(holes.findall(ko[k])) != set(holes.findall(en[k]))]
        assert not bad, f"placeholders differ in {en_path}: {bad}"
    ext = ROOT / "extension" / "_locales"
    if ext.exists():
        ko, en = (json.loads((ext / lang / "messages.json").read_text(encoding="utf-8")) for lang in ("ko", "en"))
        assert set(ko) == set(en)


def test_messages_follow_the_request_and_stored_ones_are_shown_in_the_readers_language():
    i18n.set_language("en")
    assert i18n.t("fetch.noHost", host="example.org") == "example.org could not be found."
    kept = i18n.stored(i18n.t("bib.keptExisting", notes=[i18n.t("source.connectFailed", source="DBLP", error="Timeout")]))
    assert kept == {"k": "bib.keptExisting", "v": {"notes": [{"k": "source.connectFailed",
                                                              "v": {"source": "DBLP", "error": "Timeout"}}]}}
    assert i18n.shown(kept) == "Couldn't reach DBLP: Timeout (the existing entry was kept)"
    i18n.set_language("ko")
    assert i18n.shown(kept) == "DBLP 연결 실패: Timeout (기존 항목을 유지했어요)"
    assert i18n.shown("an old message stored as text") == "an old message stored as text"
    assert i18n.pick("en-US,en;q=0.9,ko;q=0.8") == "en" and i18n.pick("fr-FR") is None


def test_the_server_answers_in_the_language_the_ui_asks_for(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from snowlit import server
    monkeypatch.setenv("SNOWLIT_CONFIG", str(tmp_path / "config.json"))
    monkeypatch.setenv("SNOWLIT_LIBRARY", str(tmp_path / "lib"))
    monkeypatch.setattr(server, "_state", {})
    with TestClient(server.app, base_url="http://localhost") as tc:
        assert tc.get("/api/papers/nope", headers={"x-snowlit-lang": "en"}).json()["detail"] == "Not found."
        assert tc.get("/api/papers/nope", headers={"accept-language": "ko-KR"}).json()["detail"] == "찾을 수 없습니다."
