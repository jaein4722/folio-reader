"""Mach-O helpers for the macOS build: find the native files in a folder and the macOS version each needs.

    python3 desktop/scripts/macho.py <folder> [--max 14.0]

The app supports Apple silicon on macOS 14 and later, so every native file must have an arm64 slice whose
minimum macOS (LC_BUILD_VERSION minos, or LC_VERSION_MIN_MACOSX on old files) is at most 14.0. A Python from
Homebrew fails this: it is built for the macOS it was installed on.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

MIN_MACOS = "14.0"
_MAGIC = {b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xfe\xed\xfa\xcf", b"\xfe\xed\xfa\xce",
          b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca"}  # thin 64/32-bit (both byte orders), universal


def is_macho(path: Path) -> bool:
    if path.is_symlink() or not path.is_file():
        return False
    with path.open("rb") as f:
        head = f.read(8)
    if head[:4] not in _MAGIC:
        return False
    # 0xcafebabe is also a Java class file: a universal header has a small architecture count after it
    return head[:4] not in (b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca") or int.from_bytes(head[4:8], "big") < 20


def macho_files(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*") if is_macho(p))


def arm64_minos(path: Path) -> str | None:
    """Minimum macOS of the file's arm64 code, or None when it has no arm64 slice."""
    out = subprocess.run(["otool", "-arch", "arm64", "-l", str(path)], capture_output=True, text=True)
    if out.returncode != 0:
        return None
    m = re.search(r"cmd LC_BUILD_VERSION.*?\n\s*minos (\S+)", out.stdout, re.S) \
        or re.search(r"cmd LC_VERSION_MIN_MACOSX.*?\n\s*version (\S+)", out.stdout, re.S)
    return m.group(1) if m else "?"


def _ver(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", v)) or (99,)


def problems(root: Path, max_minos: str = MIN_MACOS) -> list[str]:
    bad = []
    for p in macho_files(root):
        v = arm64_minos(p)
        if v is None:
            bad.append(f"{p.relative_to(root)}: no arm64 code")
        elif _ver(v) > _ver(max_minos):
            bad.append(f"{p.relative_to(root)}: needs macOS {v}")
    return bad


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--max", default=MIN_MACOS, help="highest allowed minimum macOS")
    a = ap.parse_args()
    files = macho_files(a.folder)
    bad = problems(a.folder, a.max)
    print(f"{len(files)} Mach-O files; {len(bad)} need more than macOS {a.max} or lack arm64")
    for line in bad:
        print("  " + line)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
