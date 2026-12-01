"""Release helpers for the desktop app (used by .github/workflows/release.yml).

    python desktop/scripts/release_files.py portable           Windows: bundle/portable/Snowlit-windows-x64-portable.zip
    python desktop/scripts/release_files.py latest DIST VERSION NOTES_FILE
                                                                write DIST/latest.json for the app's updater

The portable zip is the app and its server as `tauri build` leaves them in target/release, without the
installer. It can't update itself (the app knows: no uninstaller next to it) and needs WebView2 on the PC.

latest.json lists each platform's update file and its signature (the .sig made with the updater key). The URLs
point at the tagged release, so an app always fetches exactly the files the release published.
"""
from __future__ import annotations

import json
import sys
import time
import zipfile
from pathlib import Path

DESKTOP = Path(__file__).resolve().parents[1]
RELEASE = DESKTOP / "src-tauri" / "target" / "release"
REPO = "jaein4722/snowlit"
# platform key in latest.json -> update file name in the release (its .sig sits next to it)
UPDATES = {
    "darwin-aarch64": "Snowlit-macos-arm64.app.tar.gz",
    "windows-x86_64": "Snowlit-windows-x64-setup.exe",
    "linux-x86_64": "Snowlit-linux-x86_64.AppImage",
}


def portable() -> Path:
    exe = RELEASE / "snowlit-desktop.exe"
    server = RELEASE / "snowlit-server"
    if not exe.is_file() or not (server / "snowlit-server.exe").is_file():
        sys.exit(f"build the app first: {exe} and {server} are missing")
    out = RELEASE / "bundle" / "portable" / "Snowlit-windows-x64-portable.zip"
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(exe, "Snowlit/snowlit-desktop.exe")
        for f in sorted(server.rglob("*")):
            if f.is_file():
                z.write(f, "Snowlit/snowlit-server/" + f.relative_to(server).as_posix())
    print(out)
    return out


def latest(dist: Path, version: str, notes: Path) -> Path:
    platforms = {}
    for key, name in UPDATES.items():
        sig = dist / f"{name}.sig"
        if not (dist / name).is_file() or not sig.is_file():
            sys.exit(f"missing {name} or its signature in {dist}")
        platforms[key] = {"signature": sig.read_text(encoding="utf-8").strip(),
                          "url": f"https://github.com/{REPO}/releases/download/v{version}/{name}"}
    doc = {"version": version, "notes": notes.read_text(encoding="utf-8").strip(),
           "pub_date": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "platforms": platforms}
    out = dist / "latest.json"
    out.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(out)
    return out


if __name__ == "__main__":
    if sys.argv[1:2] == ["portable"]:
        portable()
    elif sys.argv[1:2] == ["latest"] and len(sys.argv) == 5:
        latest(Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4]))
    else:
        sys.exit(__doc__)
