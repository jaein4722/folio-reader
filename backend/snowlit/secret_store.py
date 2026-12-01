"""Per-machine secrets (API keys, the server token, ChatGPT sign-in tokens) in the OS secret store.

macOS Keychain, Windows Credential Manager and the Secret Service on Linux, through the `keyring` package.
Where none works (a headless Linux server, a locked-down machine) they go to `secrets.json` next to
config.json, readable by the user only (0600; on Windows the profile folder is private to the user).

SNOWLIT_SECRET_STORE=file forces the file (tests use it); "keyring" forces the store (errors are not hidden).
Values are strings; Windows limits one credential to 2560 bytes, so long values are split into numbered parts.
Secrets never go into the library folder.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

SERVICE = "Snowlit"
CHUNK = 1000  # characters per stored part (Windows: 2560 bytes per credential, UTF-16)
_PARTS = "snowlit-parts:"  # marker of a value stored in parts (no NUL: the macOS Keychain drops it)

_backend: object | None = None  # the keyring backend in use, or False for the file


def _file() -> Path:
    from . import config
    return config.config_path().parent / "secrets.json"


def _read_file() -> dict:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (FileNotFoundError, ValueError):
        return {}


def _write_file(d: dict) -> None:
    p = _file()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=2, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, p)


def _keyring():
    """The OS store's keyring backend, or None when there is none that works."""
    global _backend
    mode = os.environ.get("SNOWLIT_SECRET_STORE", "auto")
    if mode == "file":
        return None
    if _backend is None:
        try:
            import keyring
            from keyring.backends import fail
            kr = keyring.get_keyring()
            usable = not isinstance(kr, fail.Keyring) and getattr(kr, "priority", 0) >= 1
            if usable and mode == "auto":
                kr.get_password(SERVICE, "probe")  # a store that can't be reached raises here
            _backend = kr if usable else False
        except Exception:
            if mode == "keyring":
                raise
            _backend = False
    return _backend or None


def where() -> str:
    """Where secrets are kept, for the settings screen: "keyring" or "file"."""
    return "keyring" if _keyring() else "file"


def get(name: str) -> str | None:
    kr = _keyring()
    if kr is None:
        return _read_file().get(name)
    try:
        v = kr.get_password(SERVICE, name)
        if v and v.startswith(_PARTS):
            n = int(v[len(_PARTS):])
            parts = [kr.get_password(SERVICE, f"{name}#{i}") for i in range(n)]
            return None if any(p is None for p in parts) else "".join(parts)
        return v
    except Exception:
        return _read_file().get(name)  # the store went away: the file may still hold it


def set(name: str, value: str) -> None:  # noqa: A001 (the module is used as secret_store.set)
    kr = _keyring()
    if kr is not None:
        try:
            _set_in(kr, name, value)
            return
        except Exception:
            if os.environ.get("SNOWLIT_SECRET_STORE") == "keyring":
                raise
            # the store refused (locked, gone): keep it in the file rather than lose it
    d = _read_file()
    if d.get(name) != value:
        d[name] = value
        _write_file(d)


def _set_in(kr, name: str, value: str) -> None:
    old_parts = _part_count(kr, name)
    if len(value) <= CHUNK:
        kr.set_password(SERVICE, name, value)
        n = 0
    else:
        chunks = [value[i:i + CHUNK] for i in range(0, len(value), CHUNK)]
        for i, c in enumerate(chunks):
            kr.set_password(SERVICE, f"{name}#{i}", c)
        kr.set_password(SERVICE, name, f"{_PARTS}{len(chunks)}")
        n = len(chunks)
    for i in range(n, old_parts):
        _delete_quietly(kr, f"{name}#{i}")
    d = _read_file()
    if name in d:  # moved into the store: drop the file copy
        del d[name]
        _write_file(d)


def delete(name: str) -> None:
    kr = _keyring()
    if kr is not None:
        for i in range(_part_count(kr, name)):
            _delete_quietly(kr, f"{name}#{i}")
        _delete_quietly(kr, name)
    d = _read_file()
    if name in d:
        del d[name]
        _write_file(d)


def _part_count(kr, name: str) -> int:
    try:
        v = kr.get_password(SERVICE, name)
    except Exception:
        return 0
    return int(v[len(_PARTS):]) if v and v.startswith(_PARTS) else 0


def _delete_quietly(kr, name: str) -> None:
    try:
        kr.delete_password(SERVICE, name)
    except Exception:
        pass


def _reset() -> None:
    """Forget the chosen backend (tests)."""
    global _backend
    _backend = None
