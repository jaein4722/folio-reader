"""Check a built sidecar (desktop/out/sidecar) without the app: it starts on a free port with a scratch config
and library, serves /api/health and the UI, and exits once its stdin closes.

    python3 desktop/scripts/smoke_sidecar.py
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

DESKTOP = Path(__file__).resolve().parents[1]
EXE = DESKTOP / "out" / "sidecar" / "snowlit-server" / ("snowlit-server.exe" if os.name == "nt" else "snowlit-server")


def get(url: str) -> tuple[int, bytes]:
    with urllib.request.urlopen(url, timeout=2) as r:
        return r.status, r.read()


def main() -> None:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, SNOWLIT_CONFIG=str(Path(tmp) / "config.json"), SNOWLIT_LIBRARY=str(Path(tmp) / "lib"))
        t0 = time.time()
        p = subprocess.Popen([str(EXE), "--port", str(port)], env=env, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, text=True)
        try:
            msg = json.loads(p.stdout.readline())
            assert msg["event"] == "starting", msg
            while True:
                try:
                    status, body = get(msg["url"] + "/api/health")
                    if status == 200 and json.loads(body)["ok"]:
                        break
                except OSError:
                    pass
                if time.time() - t0 > 120 or p.poll() is not None:
                    sys.exit("sidecar never answered /api/health")
                time.sleep(0.2)
            print(f"healthy after {time.time() - t0:.1f} s")
            status, body = get(msg["url"] + "/")
            assert status == 200 and b'id="root"' in body, "built UI not served"
            p.stdin.close()
            code = p.wait(timeout=15)
            assert code == 0, f"exit code {code}"
            print("stopped on stdin EOF")
        finally:
            if p.poll() is None:
                p.kill()


if __name__ == "__main__":
    main()
