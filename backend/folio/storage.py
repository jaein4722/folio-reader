"""File-based library that syncs cleanly through Google Drive / Dropbox / Syncthing.

Layout (all plain JSON + PDF, one directory per paper so that two devices
editing different papers never touch the same file):

    <library>/
      folders.json
      papers/<paper_id>/meta.json        bibliographic record + verbatim BibTeX
      papers/<paper_id>/paper.pdf
      papers/<paper_id>/annotations.json user highlights & notes
      papers/<paper_id>/ai/<name>.json    cached AI outputs (summaries, chats, ...)
      papers/<paper_id>/text.json         extracted text (derived, rebuildable)
"""
from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from .i18n import t as tr

_lock = threading.RLock()


def _now() -> float:
    return round(time.time(), 3)


RETRY_DELAYS = (0.05, 0.1, 0.2, 0.4, 0.8)  # seconds; ~1.5 s in all


def atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    _replace(tmp, path)


def _replace(tmp: Path, path: Path) -> None:
    """Swap the temporary file in. A sync app (or antivirus) briefly holding the target makes the swap
    fail with PermissionError, mostly on Windows: wait a little and try again (docs/STORAGE_SYNC.md)."""
    for delay in (*RETRY_DELAYS, None):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if delay is None:
                tmp.unlink(missing_ok=True)
                raise
            time.sleep(delay)


def read_json(path: Path, default: Any = None) -> Any:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


_SAFE_ID = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")


def check_id(pid: str) -> str:
    if not _SAFE_ID.match(pid or ""):
        raise KeyError(pid)
    return pid


class Library:
    def __init__(self, root: str | Path):
        self.root = Path(root).expanduser()
        (self.root / "papers").mkdir(parents=True, exist_ok=True)
        if not (self.root / "folders.json").exists():
            atomic_write_json(self.root / "folders.json", {"folders": []})
        self._cache: dict[str, tuple[float, dict]] = {}

    # ---------------- folders ----------------
    def folders(self) -> list[dict]:
        return read_json(self.root / "folders.json", {"folders": []}).get("folders", [])

    def _save_folders(self, folders: list[dict]) -> None:
        atomic_write_json(self.root / "folders.json", {"folders": folders})

    def create_folder(self, name: str, parent: str | None = None) -> dict:
        with _lock:
            fs = self.folders()
            if parent and not any(f["id"] == parent for f in fs):
                raise KeyError(parent)
            f = {"id": "f_" + uuid.uuid4().hex[:10], "name": name.strip() or tr("library.newFolder"),
                 "parent": parent, "created_at": _now()}
            fs.append(f)
            self._save_folders(fs)
            return f

    def update_folder(self, fid: str, *, name: str | None = None, parent: str | None | object = ...) -> dict:
        with _lock:
            fs = self.folders()
            f = next((x for x in fs if x["id"] == fid), None)
            if not f:
                raise KeyError(fid)
            if name is not None:
                f["name"] = name.strip() or f["name"]
            if parent is not ...:
                # forbid cycles
                p = parent
                while p:
                    if p == fid:
                        raise ValueError(tr("library.folderIntoItself"))
                    p = next((x.get("parent") for x in fs if x["id"] == p), None)
                f["parent"] = parent
            self._save_folders(fs)
            return f

    def descendants(self, fid: str) -> set[str]:
        fs = self.folders()
        out, stack = {fid}, [fid]
        while stack:
            cur = stack.pop()
            for f in fs:
                if f.get("parent") == cur and f["id"] not in out:
                    out.add(f["id"])
                    stack.append(f["id"])
        return out

    def delete_folder(self, fid: str) -> None:
        """Delete a folder and its subfolders. Papers are kept (just unfiled from them)."""
        with _lock:
            gone = self.descendants(fid)
            self._save_folders([f for f in self.folders() if f["id"] not in gone])
            for p in self.papers():
                if set(p.get("folders", [])) & gone:
                    p["folders"] = [x for x in p["folders"] if x not in gone]
                    self.save_meta(p)

    # ---------------- papers ----------------
    def pdir(self, pid: str) -> Path:
        return self.root / "papers" / check_id(pid)

    def papers(self) -> list[dict]:
        out = []
        for d in (self.root / "papers").iterdir():
            if not d.is_dir():
                continue
            m = d / "meta.json"
            try:
                mt = m.stat().st_mtime
            except FileNotFoundError:
                continue
            c = self._cache.get(d.name)
            if c and c[0] == mt:
                out.append(c[1])
                continue
            meta = read_json(m)
            if meta:
                self._cache[d.name] = (mt, meta)
                out.append(meta)
        out.sort(key=lambda p: -p.get("added_at", 0))
        return out

    def get(self, pid: str) -> dict:
        meta = read_json(self.pdir(pid) / "meta.json")
        if not meta:
            raise KeyError(pid)
        return meta

    def save_meta(self, meta: dict) -> dict:
        meta["updated_at"] = _now()
        atomic_write_json(self.pdir(meta["id"]) / "meta.json", meta)
        return meta

    def create_paper(self, meta: dict, pdf: bytes | None) -> dict:
        pid = "p_" + uuid.uuid4().hex[:12]
        base = {
            "id": pid, "title": "", "authors": [], "year": "", "venue": "", "abstract": "",
            "arxiv_id": "", "doi": "", "url": "", "folders": [], "tags": [],
            "added_at": _now(), "has_pdf": pdf is not None,
            "bib": {"raw": "", "status": "unresolved", "source_url": "", "is_preprint": False,
                    "checked_at": 0, "candidate": None},
        }
        base.update({k: v for k, v in meta.items() if k in base and v not in (None, "")})
        d = self.pdir(pid)
        d.mkdir(parents=True)
        if pdf is not None:
            (d / "paper.pdf").write_bytes(pdf)
        return self.save_meta(base)

    def attach_pdf(self, pid: str, pdf: bytes) -> dict:
        (self.pdir(pid) / "paper.pdf").write_bytes(pdf)
        (self.pdir(pid) / "text.json").unlink(missing_ok=True)
        meta = self.get(pid)
        meta["has_pdf"] = True
        return self.save_meta(meta)

    def delete_paper(self, pid: str) -> None:
        shutil.rmtree(self.pdir(pid), ignore_errors=True)
        self._cache.pop(pid, None)

    def pdf_path(self, pid: str) -> Path:
        return self.pdir(pid) / "paper.pdf"

    # ---------------- per-paper JSON blobs ----------------
    def read_blob(self, pid: str, name: str, default: Any = None) -> Any:
        return read_json(self._blob_path(pid, name), default)

    def write_blob(self, pid: str, name: str, data: Any) -> None:
        atomic_write_json(self._blob_path(pid, name), data)

    def _blob_path(self, pid: str, name: str) -> Path:
        if not re.match(r"^[a-z0-9_\-/]{1,80}$", name) or ".." in name:
            raise ValueError(name)
        return self.pdir(pid) / f"{name}.json"

    def find_duplicate(self, *, arxiv_id: str = "", doi: str = "", norm: str = "") -> dict | None:
        from .bib.bibtex import norm_title
        for p in self.papers():
            if arxiv_id and p.get("arxiv_id") == arxiv_id:
                return p
            if doi and p.get("doi", "").lower() == doi.lower():
                return p
            if norm and len(norm) > 20 and norm_title(p.get("title", "")) == norm:
                return p
        return None
