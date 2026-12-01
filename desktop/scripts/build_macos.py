"""Release build of the macOS app: Apple silicon, macOS 14 and later.

    APPLE_SIGNING_IDENTITY="Developer ID Application: <name> (<team>)" \\
        python3 desktop/scripts/build_macos.py --python <python for macOS ≤14> [--notarize]

Steps: package the server (scripts/build_sidecar.py, which checks that every native file runs on macOS 14),
smoke-test it, sign it (scripts/sign_macos.py), build and sign the app with Tauri, verify the signatures and,
with --notarize, submit to Apple's notary service and staple the ticket. Last, the app goes into a disk image
(bundle/dmg/Snowlit-macos-arm64.dmg, with a link to /Applications), signed and, with --notarize,
notarized and stapled too. With TAURI_SIGNING_PRIVATE_KEY set (the updater key), the stapled app is also packed
as Snowlit.app.tar.gz and signed for the app's updater. Notarization reads the credentials
saved once with `xcrun notarytool store-credentials <profile>` (default profile "snowlit"); nothing secret
goes into this repository. Without APPLE_SIGNING_IDENTITY the app is built unsigned (local use only).
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import macho  # noqa: E402
import sign_macos  # noqa: E402

DESKTOP = Path(__file__).resolve().parents[1]
SCRIPTS = DESKTOP / "scripts"
APP = DESKTOP / "src-tauri" / "target" / "release" / "bundle" / "macos" / "Snowlit.app"
DMG_DIR = APP.parents[1] / "dmg"


def run(*cmd, **kw):
    print("+", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run([str(c) for c in cmd], check=True, **kw)


def main() -> None:
    if sys.platform != "darwin":
        sys.exit("macOS only")
    ap = argparse.ArgumentParser()
    ap.add_argument("--python", required=True, help="interpreter for the server build (built for macOS ≤14)")
    ap.add_argument("--notarize", action="store_true", help="submit to Apple and staple (needs a signed build)")
    ap.add_argument("--profile", default="snowlit", help="notarytool keychain profile")
    a = ap.parse_args()
    identity = os.environ.get("APPLE_SIGNING_IDENTITY", "")
    if a.notarize and (not identity or identity == "-"):
        sys.exit("notarization needs APPLE_SIGNING_IDENTITY set to a Developer ID Application identity")

    run(sys.executable, SCRIPTS / "build_sidecar.py", "--python", a.python, "--fresh", "--check-macos")
    run(sys.executable, SCRIPTS / "smoke_sidecar.py")
    if identity:
        run(sys.executable, SCRIPTS / "sign_macos.py", "--identity", identity)
        run(sys.executable, SCRIPTS / "smoke_sidecar.py")  # still starts under the hardened runtime
    shutil.rmtree(APP, ignore_errors=True)
    run("npx", "tauri", "build", cwd=DESKTOP)  # Tauri signs the app itself when APPLE_SIGNING_IDENTITY is set

    bad = macho.problems(APP)
    if bad:
        sys.exit("native files that need newer macOS or lack arm64:\n  " + "\n  ".join(bad))
    if identity:
        run("codesign", "--verify", "--deep", "--strict", "--verbose=2", APP)
        unsigned = sign_macos.verify(APP / "Contents" / "Resources" / "snowlit-server")
        if unsigned:
            sys.exit("unsigned server files:\n  " + "\n  ".join(unsigned))
    if a.notarize:
        zip_path = APP.with_suffix(".zip")
        run("ditto", "-c", "-k", "--keepParent", APP, zip_path)
        run("xcrun", "notarytool", "submit", zip_path, "--keychain-profile", a.profile, "--wait")
        run("xcrun", "stapler", "staple", APP)
        run("spctl", "--assess", "--type", "execute", "--verbose=2", APP)
        zip_path.unlink()
    if os.environ.get("TAURI_SIGNING_PRIVATE_KEY"):
        make_update()
    dmg = make_dmg(identity, a.profile if a.notarize else None)
    state = "notarized" if a.notarize else "signed" if identity else "unsigned"
    for path in (APP, dmg):
        size = subprocess.run(["du", "-sh", str(path)], capture_output=True, text=True).stdout.split()[0]
        print(f"{path} ({size}, {state})")


def make_update() -> Path:
    """The (stapled) app as the updater's archive, signed with the updater key from the environment."""
    tgz = APP.with_name(APP.name + ".tar.gz")
    tgz.unlink(missing_ok=True)
    run("tar", "-czf", tgz, "-C", APP.parent, APP.name, env={**os.environ, "COPYFILE_DISABLE": "1"})
    run("npx", "tauri", "signer", "sign", tgz, cwd=DESKTOP)  # reads TAURI_SIGNING_PRIVATE_KEY(_PASSWORD)
    return tgz


def make_dmg(identity: str, profile: str | None) -> Path:
    """The app in a compressed disk image with a link to /Applications, signed, and notarized when a notary
    profile is given (the app inside is already stapled)."""
    import tempfile
    dmg = DMG_DIR / "Snowlit-macos-arm64.dmg"  # no version: releases/latest/download/ links stay the same
    DMG_DIR.mkdir(parents=True, exist_ok=True)
    dmg.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / "Snowlit"
        stage.mkdir()
        run("ditto", APP, stage / APP.name)
        (stage / "Applications").symlink_to("/Applications")
        run("hdiutil", "create", "-volname", "Snowlit", "-srcfolder", stage, "-fs", "HFS+",
            "-format", "UDZO", "-imagekey", "zlib-level=9", "-ov", dmg)
    if identity:
        run("codesign", "--force", "--sign", identity, "--timestamp", dmg)
        run("codesign", "--verify", "--verbose=2", dmg)
    if profile:
        run("xcrun", "notarytool", "submit", dmg, "--keychain-profile", profile, "--wait")
        run("xcrun", "stapler", "staple", dmg)
        run("spctl", "--assess", "--type", "open", "--context", "context:primary-signature", "--verbose=2", dmg)
    return dmg


if __name__ == "__main__":
    if sys.argv[1:] == ["--dmg-only"]:  # package an app that is already built (and signed, if it should be)
        print(make_dmg(os.environ.get("APPLE_SIGNING_IDENTITY", ""), None))
    else:
        main()
