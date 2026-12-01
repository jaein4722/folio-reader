"""Run the installed desktop app the way a user would and check that it works, on macOS, Windows or Linux:

    python desktop/scripts/smoke_app.py <path to the app's executable> [--screenshot shot.png] [--offline]

With a scratch config (a free port) and library, it checks that the app starts its packaged server, that the
server imports an arXiv paper (network, TLS certificates, PyMuPDF and the bibliography lookup inside the bundle)
and reads its first page, takes a screenshot of the window, then ends the app and checks that the server ends
with it. --offline skips the import. Needs a display (Linux: run it under xvfb-run).
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ARXIV = "1706.03762"  # Attention Is All You Need: in dblp, Crossref and arXiv


def call(url: str, body: dict | None = None, timeout: float = 5) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"} if data else {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def healthy(base: str) -> bool:
    try:
        return call(base + "/api/health", timeout=2).get("ok") is True
    except OSError:
        return False


def screenshot(path: str) -> None:
    try:
        import mss  # optional: pip install mss
        import mss.tools
    except ImportError:
        print("no screenshot (pip install mss)")
        return
    with (mss.MSS() if hasattr(mss, "MSS") else mss.mss()) as m:
        img = m.grab(m.monitors[0])
        mss.tools.to_png(img.rgb, img.size, output=path)
    print(f"screenshot: {path}")


def force_quit(app: subprocess.Popen) -> None:
    """End the app as a force-quit would, but not its server: that must notice by itself (it holds the app's
    stdin pipe). With psutil, launchers are followed: an AppImage runs the app as its own child."""
    procs = []
    try:
        import psutil  # optional: pip install psutil
        procs = [p for p in psutil.Process(app.pid).children(recursive=True) if "snowlit-server" not in p.name()]
    except Exception:
        pass
    app.terminate()
    for p in procs:
        try:
            p.terminate()
        except Exception:
            pass
    try:
        app.wait(timeout=15)
    except subprocess.TimeoutExpired:
        app.kill()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("exe")
    ap.add_argument("--screenshot")
    ap.add_argument("--offline", action="store_true")
    a = ap.parse_args()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryDirectory() as tmp:
        cfg = Path(tmp) / "config.json"
        cfg.write_text(json.dumps({"server": {"host": "127.0.0.1", "port": port}}))
        env = dict(os.environ, SNOWLIT_CONFIG=str(cfg), SNOWLIT_LIBRARY=str(Path(tmp) / "lib"))
        t0 = time.time()
        app = subprocess.Popen([a.exe], env=env)
        try:
            while not healthy(base):
                if app.poll() is not None:
                    sys.exit(f"the app exited ({app.returncode}) before its server answered")
                if time.time() - t0 > 180:
                    sys.exit("the server never answered /api/health")
                time.sleep(0.5)
            print(f"server up after {time.time() - t0:.1f} s on {base}")

            if not a.offline:
                paper = call(base + "/api/import", {"query": ARXIV}, timeout=120)
                pid, bib = paper["id"], paper.get("bib") or {}
                print(f"imported {pid}: {paper.get('title')!r}, bib from {bib.get('status')} {bib.get('source_url')}")
                assert bib.get("status") in ("dblp", "doi", "arxiv"), bib  # found by a source, not "unresolved"
                blocks = call(f"{base}/api/papers/{pid}/blocks/1", timeout=60)["blocks"]
                assert blocks and any("attention" in (b.get("text") or "").lower() for b in blocks), blocks[:2]
                print(f"page 1: {len(blocks)} paragraphs")
                with urllib.request.urlopen(base + "/api/export.bib", timeout=10) as r:
                    bibtex = r.read().decode()
                assert "@" in bibtex and "Attention" in bibtex, bibtex[:200]
                print(bibtex.strip().splitlines()[0])

            time.sleep(4)  # let the window draw the library
            if a.screenshot:
                screenshot(a.screenshot)
            assert app.poll() is None, "the app quit by itself"
        finally:
            if app.poll() is None:
                force_quit(app)
        deadline = time.time() + 15
        while healthy(base):
            if time.time() > deadline:
                sys.exit("the server kept running after the app ended")
            time.sleep(0.5)
        print("server stopped with the app")
        time.sleep(1)  # let the server release the library folder before it is removed (Windows)


if __name__ == "__main__":
    main()
