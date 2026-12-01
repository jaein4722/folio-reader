"""Build the desktop app's server (desktop/out/sidecar/snowlit-server/) with PyInstaller.

    python3 desktop/scripts/build_sidecar.py [--python /path/to/python3] [--fresh]

Uses its own virtual environment (desktop/.venv) with only the backend's runtime dependencies, so the bundle
carries no test or dev packages. The built UI in backend/snowlit/web is included as it is: run
`npm run build` in frontend/ first if the sources changed.

macOS: the app runs on Apple silicon with macOS 14 or later, so the interpreter must be built for an older
macOS: python.org's installer or a python-build-standalone build (`uv python install 3.15`), not Homebrew's,
which only runs on the macOS it was built on. The build checks every native file: a warning for a local
build, a failure with --check-macos (the release script and CI).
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

DESKTOP = Path(__file__).resolve().parents[1]
ROOT = DESKTOP.parent
VENV = DESKTOP / ".venv"
OUT = DESKTOP / "out"
PYINSTALLER = "pyinstaller>=6.20,<7"


def run(*cmd, **kw):
    print("+", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run([str(c) for c in cmd], check=True, **kw)


def venv_python() -> Path:
    return VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--python", default=sys.executable, help="interpreter for the build venv")
    ap.add_argument("--fresh", action="store_true", help="recreate desktop/.venv")
    ap.add_argument("--check-macos", action="store_true", help="macOS: fail unless it runs on macOS 14 (arm64)")
    a = ap.parse_args()
    if sys.platform == "darwin":  # anything compiled from source during pip install targets macOS 14 too
        os.environ.setdefault("MACOSX_DEPLOYMENT_TARGET", macho.MIN_MACOS)
    if VENV.resolve() in Path(a.python).absolute().parents:
        sys.exit(f"--python points inside {VENV}; give the interpreter the venv is made from")
    if a.fresh and VENV.exists():
        shutil.rmtree(VENV)
    if not venv_python().exists():
        run(a.python, "-m", "venv", VENV)
    py = venv_python()
    run(py, "-m", "pip", "install", "--quiet", "--upgrade", "pip")
    # A regular (not editable) install, so PyInstaller sees the package data (web/, locales/, templates/).
    run(py, "-m", "pip", "install", "--quiet", "--upgrade", "--force-reinstall", "--no-deps", ROOT / "backend")
    run(py, "-m", "pip", "install", "--quiet", ROOT / "backend", PYINSTALLER)
    run(py, "-m", "PyInstaller", "--noconfirm", "--clean",
        "--distpath", OUT / "sidecar", "--workpath", OUT / "pyinstaller",
        DESKTOP / "sidecar" / "snowlit-server.spec", cwd=DESKTOP / "sidecar")
    exe = OUT / "sidecar" / "snowlit-server" / ("snowlit-server.exe" if os.name == "nt" else "snowlit-server")
    print(f"built {exe}")
    if sys.platform == "darwin":
        bad = macho.problems(exe.parent)
        if bad:
            print(f"{len(bad)} native files need more than macOS {macho.MIN_MACOS} or lack arm64, e.g.:")
            for line in bad[:5]:
                print("  " + line)
            if a.check_macos:
                sys.exit("use a Python built for older macOS (see the top of this script)")
            print("fine on this Mac, not for release (see the top of this script)")
        else:
            print(f"every native file runs on macOS {macho.MIN_MACOS} (arm64)")


if __name__ == "__main__":
    main()
