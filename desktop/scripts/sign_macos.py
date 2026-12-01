"""Sign the packaged server (desktop/out/sidecar/snowlit-server) for the hardened runtime, inside out.

    python3 desktop/scripts/sign_macos.py [--identity "Developer ID Application: …"]   (default $APPLE_SIGNING_IDENTITY)
    python3 desktop/scripts/sign_macos.py --identity -                                  (ad-hoc, for a local test)

Tauri signs the app's own executable and seals the bundle, but not the native files of the server copied into
Contents/Resources. Notarization requires every one of them to be signed with the Developer ID, the hardened
runtime and a secure timestamp, so this runs before `tauri build`. Libraries are signed first, then
framework bundles, then the server's executable with desktop/src-tauri/entitlements/sidecar.plist.
"""
from __future__ import annotations

import argparse
import os
import plistlib
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import macho  # noqa: E402

DESKTOP = Path(__file__).resolve().parents[1]
SIDECAR = DESKTOP / "out" / "sidecar" / "snowlit-server"
ENTITLEMENTS = DESKTOP / "src-tauri" / "entitlements" / "sidecar.plist"


def codesign(target: Path, identity: str, entitlements: Path | None = None) -> None:
    cmd = ["codesign", "--force", "--sign", identity, "--options", "runtime"]
    if identity != "-":
        cmd.append("--timestamp")  # Apple's timestamp server; notarization requires it
    if entitlements:
        cmd += ["--entitlements", str(entitlements)]
    subprocess.run(cmd + [str(target)], check=True, capture_output=True, text=True)


def sign(root: Path, identity: str, entitlements: Path = ENTITLEMENTS) -> int:
    exe = root / "snowlit-server"
    files = [p for p in macho.macho_files(root) if p != exe]
    files.sort(key=lambda p: len(p.parts), reverse=True)  # deepest first
    for p in files:
        codesign(p, identity)
    for fw in sorted(root.rglob("*.framework"), key=lambda p: len(p.parts), reverse=True):
        for version in (fw / "Versions").glob("*"):
            if version.is_dir() and not version.is_symlink():
                codesign(version, identity)
    if identity == "-":
        # Ad-hoc signatures carry no Team ID, so library validation would refuse every bundled library. A
        # Developer ID build signs them all with one Team ID and needs no such exception; only this local test
        # gets it, so the remaining hardened-runtime limits are still exercised.
        ents = plistlib.loads(entitlements.read_bytes())
        ents["com.apple.security.cs.disable-library-validation"] = True
        with tempfile.NamedTemporaryFile(suffix=".plist", delete=False) as f:
            f.write(plistlib.dumps(ents))
        try:
            codesign(exe, identity, Path(f.name))
        finally:
            os.unlink(f.name)
    else:
        codesign(exe, identity, entitlements)
    return len(files) + 1


def verify(root: Path) -> list[str]:
    bad = []
    for p in macho.macho_files(root):
        r = subprocess.run(["codesign", "--verify", "--strict", str(p)], capture_output=True, text=True)
        if r.returncode:
            bad.append(f"{p.relative_to(root)}: {r.stderr.strip()}")
    return bad


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--identity", default=os.environ.get("APPLE_SIGNING_IDENTITY", ""),
                    help='signing identity, or "-" for ad-hoc')
    ap.add_argument("folder", nargs="?", type=Path, default=SIDECAR)
    a = ap.parse_args()
    if not a.identity:
        sys.exit("no identity: pass --identity or set APPLE_SIGNING_IDENTITY")
    n = sign(a.folder, a.identity)
    bad = verify(a.folder)
    print(f"signed {n} files ({'ad-hoc' if a.identity == '-' else 'Developer ID'}, hardened runtime)")
    for line in bad:
        print("  " + line)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
