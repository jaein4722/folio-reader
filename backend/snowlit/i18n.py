"""User-facing text: one JSON file per language in snowlit/locales, looked up by key.

Keys are "area.name". Write whole sentences with {name} placeholders; never glue translated pieces
together in code. ko.json is the reference language and the fallback for missing keys. AI prompts
are not UI text and stay in ai/features.py.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

DIR = Path(__file__).parent / "locales"
_lang = "ko"


@lru_cache(maxsize=None)
def strings(lang: str = "ko") -> dict[str, str]:
    path = DIR / f"{lang}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def set_language(lang: str) -> None:
    global _lang
    if strings(lang):
        _lang = lang


class _Keep(dict):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def t(key: str, /, **values: object) -> str:
    """The text for `key` in the current language, with {name} placeholders filled from `values`."""
    text = strings(_lang).get(key) or strings("ko").get(key) or key
    return text.format_map(_Keep(values)) if values else text
