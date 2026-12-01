"""Per-machine settings (provider keys, which library folder to use).

Stored outside the library on purpose: API keys never travel through your
synced folder. Location: $SNOWLIT_CONFIG or ~/.config/snowlit/config.json
"""
from __future__ import annotations

import copy
import os
from pathlib import Path
from typing import Any

from .storage import atomic_write_json, read_json

DEFAULT: dict[str, Any] = {
    "library_dir": "~/SnowlitLibrary",
    "server": {"host": "127.0.0.1", "port": 8765, "token": ""},
    "citekey_pattern": "{auth}{year}{title}",
    "protect_title": True,
    # BibTeX output (docs/CITATION_ENGINE.md §7): preset compact | standard | extended | custom;
    # bib_fields = groups for "custom"; bib_unicode = "latex" (Classic BibTeX accents) | "utf8"
    "bib_preset": "standard",
    "bib_fields": ["pages", "volume", "doi", "series"],
    "bib_unicode": "latex",
    # house style: venue "dblp" | "full" | "short"; authors "first_last" | "last_first" (only names a source split)
    "bib_venue": "dblp",
    "bib_authors": "first_last",
    "bib_arxiv": "none",            # a published paper's arXiv id: "none" | "eprint" | "note"
    # bib.json / identity.json written read-only (a bonus guard; turn off if a sync client cannot update them)
    "bib_readonly_files": True,
    # desktop app: look for a new version at start and once a day (GitHub's latest release), download it,
    # and offer to restart into it. The browser UI ignores it.
    "update_check": True,
    "translate_to": "한국어",
    "translate_terms": "natural",   # "natural": translate, English in parentheses once; "english": keep terms in English
    "translate_glossary": [],       # lines: "term" (keep as is) or "term = rendering"
    "answer_language": "한국어",
    "providers": {
        # ChatGPT sign-in (OAuth); tokens live in auth_dir(), not in this file
        "codex": {"type": "chatgpt", "model": "", "effort": "medium"},
        # small jobs (equation -> LaTeX): the lightest current ChatGPT model, low effort
        "codex-light": {"type": "chatgpt", "model": "@light", "effort": "low"},
        # lean: short system prompt, no tools, no MCP, no saved session -> much faster for reading
        "claude": {"type": "claude_cli", "model": "", "command": "claude", "lean": True, "extra_args": ""},
        "anthropic": {"type": "anthropic", "model": "claude-sonnet-5-5", "api_key": "env:ANTHROPIC_API_KEY",
                      "base_url": "https://api.anthropic.com"},
        # typesafe/jev-router: OpenRouter model that picks a model + effort per request
        "openrouter": {"type": "openai", "model": "typesafe/jev-router",
                       "api_key": "env:OPENROUTER_API_KEY", "base_url": "https://openrouter.ai/api/v1"},
        "openai": {"type": "openai", "model": "", "api_key": "env:OPENAI_API_KEY",
                   "base_url": "https://api.openai.com/v1"},
    },
    "features": {
        "summary": "codex", "explain": "codex", "translate": "codex",
        "chat": "codex", "highlights": "codex", "equation": "codex-light",
    },
    "jev": {
        "enabled": False,
        "api_key": "env:OPENROUTER_API_KEY",
        "model": "~typesafe/jev-latest",
        "verify_bib": True,      # ask Jev when a DBLP title match is ambiguous
        "accept_threshold": 0.9,  # P(same paper) needed to auto-accept
        "route_chat": False,     # pick light/strong provider per chat question
        "light": "openrouter",
        "strong": "codex",
    },
}


def env(name: str) -> str:
    """SNOWLIT_<name>, or FOLIO_<name> from before the rename."""
    return os.environ.get("SNOWLIT_" + name) or os.environ.get("FOLIO_" + name) or ""


OLD_DIR = "~/.config/folio"  # the app was called Folio until 0.1.0


def config_path() -> Path:
    if env("CONFIG"):
        return Path(env("CONFIG")).expanduser()
    path = Path("~/.config/snowlit/config.json").expanduser()
    _adopt_old_config(path.parent)
    return path


def _adopt_old_config(new_dir: Path) -> None:
    """First run after the rename: copy ~/.config/folio (settings and sign-ins) to the new place, once.
    The old folder is left as it was."""
    old = Path(OLD_DIR).expanduser()
    if new_dir.exists() or not (old / "config.json").exists():
        return
    import shutil
    try:
        shutil.copytree(old, new_dir, copy_function=shutil.copy2)  # keeps 0600 on the token files
    except OSError:
        pass


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict) and k != "providers":
            out[k] = _merge(out[k], v)
        elif k == "providers" and isinstance(v, dict) and v:
            out[k] = copy.deepcopy(v)  # the saved provider list is authoritative (lets users delete defaults)
        else:
            out[k] = v
    return out


def auth_dir() -> Path:
    """Per-machine login tokens (ChatGPT OAuth). Next to config.json, never in the library."""
    return config_path().parent / "auth"


def _migrate(cfg: dict) -> dict:
    # v0.1 ran Codex through the `codex` CLI; it now signs in to ChatGPT directly.
    # The CLI's model IDs come from a different catalog, so the model is reset to
    # the account's default; the reasoning effort carries over.
    for conf in (cfg.get("providers") or {}).values():
        if isinstance(conf, dict) and conf.get("type") == "codex_cli":
            effort = conf.get("effort") or "medium"
            conf.clear()
            conf.update({"type": "chatgpt", "model": "", "effort": effort})
    return cfg


def load() -> dict:
    saved = read_json(config_path(), {}) or {}
    cfg = _migrate(_merge(DEFAULT, saved))
    # A feature the saved settings never assigned gets its default connection; when the saved provider list
    # predates that connection (e.g. "codex-light"), add the default definition so the feature still runs.
    for feature, name in DEFAULT["features"].items():
        if feature not in (saved.get("features") or {}) and name not in cfg["providers"]:
            cfg["providers"][name] = copy.deepcopy(DEFAULT["providers"][name])
    # Before presets existed, bib_fields alone chose the fields. A customised list means "custom".
    if "bib_fields" in saved and "bib_preset" not in saved and saved["bib_fields"] != ["pages", "volume", "doi", "url"]:
        cfg["bib_preset"] = "custom"
    if env("LIBRARY"):
        cfg["library_dir"] = env("LIBRARY")
    if env("TOKEN"):
        cfg["server"]["token"] = env("TOKEN")
    return cfg


def save(cfg: dict) -> None:
    atomic_write_json(config_path(), cfg)


def secret(value: str | None) -> str:
    """Resolve 'env:NAME' references."""
    if not value:
        return ""
    if value.startswith("env:"):
        return os.environ.get(value[4:], "")
    return value


SECRET_KEYS = {"api_key", "token"}


def masked(cfg: dict) -> dict:
    def walk(x):
        if isinstance(x, dict):
            return {k: (_mask(v) if k in SECRET_KEYS and isinstance(v, str) else walk(v)) for k, v in x.items()}
        return x
    return walk(cfg)


def _mask(v: str) -> str:
    if not v or v.startswith("env:"):
        return v
    return "••••" + v[-4:] if len(v) > 8 else "••••"


def apply_update(cfg: dict, update: dict) -> dict:
    """Merge a settings update from the UI, keeping secrets that come back masked."""
    def walk(old, new, replace=False):
        if isinstance(new, dict):
            res = {} if replace else (dict(old) if isinstance(old, dict) else {})
            old = old if isinstance(old, dict) else {}
            for k, v in new.items():
                if k == "providers" and isinstance(v, dict):
                    res[k] = walk(old.get(k), v, replace=True)
                    continue
                if replace:
                    res[k] = walk(old.get(k), v)
                    continue
                if k in SECRET_KEYS and isinstance(v, str) and v.startswith("••••"):
                    continue
                res[k] = walk(res.get(k), v)
            return res
        return new
    return walk(cfg, update)
