"""Linux part of .github/workflows/update-test.yml; run under Xvfb with xdotool and mss installed.

    python desktop/scripts/update_test_linux.py OLD.AppImage SERVED_DIR

Copies the old AppImage to ~/Applications, starts it with SNOWLIT_UPDATE_URL pointing at a local latest.json,
waits until the app has downloaded the update and shows its notice, clicks "restart" (found as the notice's one
filled button), and checks that the AppImage on disk is now the served one and that the new app answers.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

PRIMARY = (0x1B, 0x3C, 0x53)  # --primary in frontend/src/styles.css (light theme): the restart button


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def healthy(url: str) -> bool:
    try:
        with urllib.request.urlopen(url + "/api/health", timeout=2) as r:
            return json.loads(r.read()).get("ok") is True
    except OSError:
        return False


def shot(name: str):
    import mss
    import mss.tools
    with mss.mss() as m:
        img = m.grab(m.monitors[0])
        mss.tools.to_png(img.rgb, img.size, output=name)
        return img


def find_button(img, x0: int, y0: int, w: int, h: int) -> tuple[int, int] | None:
    """Centre of the PRIMARY-coloured pixels in the bottom-right corner of the window (where the notice sits),
    clipped to the screen."""
    xs, ys = [], []
    W, H = img.size
    for y in range(max(0, y0 + h - 120), min(H, y0 + h)):
        for x in range(max(0, x0 + w - 700), min(W, x0 + w)):
            r, g, b = img.pixel(x, y)
            if abs(r - PRIMARY[0]) < 12 and abs(g - PRIMARY[1]) < 12 and abs(b - PRIMARY[2]) < 12:
                xs.append(x)
                ys.append(y)
    if len(xs) < 200:
        return None
    return sum(xs) // len(xs), sum(ys) // len(ys)


def main() -> None:
    old, served = Path(sys.argv[1]), Path(sys.argv[2])
    new_file = next(served.glob("*.AppImage"))
    app = Path.home() / "Applications" / "Snowlit.AppImage"
    app.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(old, app)
    app.chmod(0o755)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    tmp = Path(tempfile.mkdtemp())
    (tmp / "config.json").write_text(json.dumps({"server": {"host": "127.0.0.1", "port": port}}), encoding="utf-8")
    env = dict(os.environ, SNOWLIT_UPDATE_URL="http://127.0.0.1:18765/latest.json",
               SNOWLIT_CONFIG=str(tmp / "config.json"), SNOWLIT_LIBRARY=str(tmp / "lib"),
               APPIMAGE_EXTRACT_AND_RUN="1", NO_AT_BRIDGE="1", WEBKIT_DISABLE_DMABUF_RENDERER="1")
    server = subprocess.Popen([sys.executable, "-m", "http.server", "18765", "--bind", "127.0.0.1"], cwd=served,
                              stderr=subprocess.PIPE, text=True, encoding="utf-8")
    proc = subprocess.Popen([str(app)], env=env)
    try:
        deadline = time.time() + 180
        while not healthy(f"http://127.0.0.1:{port}"):
            if time.time() > deadline:
                sys.exit("the old app's server never answered")
            time.sleep(1)
        print("old app up")
        spot = None
        while time.time() < deadline and spot is None:
            time.sleep(3)
            img = shot("shot-notice.png")
            for win in subprocess.run(["xdotool", "search", "--onlyvisible", "--name", "^Snowlit$"],
                                      capture_output=True, text=True).stdout.split():
                out = subprocess.run(["xdotool", "getwindowgeometry", "--shell", win], capture_output=True, text=True).stdout
                geo = dict(line.split("=", 1) for line in out.split() if "=" in line)
                if not all(k in geo for k in ("X", "Y", "WIDTH", "HEIGHT")):
                    continue
                if int(geo["X"]) + int(geo["WIDTH"]) > img.size[0] or int(geo["Y"]) + int(geo["HEIGHT"]) > img.size[1]:
                    subprocess.run(["xdotool", "windowmove", win, "0", "0"])  # Xvfb has no window manager to place it
                    continue
                print("window", win, geo)
                spot = find_button(img, int(geo["X"]), int(geo["Y"]), int(geo["WIDTH"]), int(geo["HEIGHT"]))
                if spot:
                    break
        if spot is None:
            sys.exit("no update notice with a restart button appeared")
        print(f"notice shown; clicking restart at {spot}")
        subprocess.run(["xdotool", "mousemove", str(spot[0]), str(spot[1]), "click", "1"], check=True)
        deadline = time.time() + 120
        while sha(app) != sha(new_file):
            if time.time() > deadline:
                sys.exit("the AppImage on disk was not replaced")
            time.sleep(1)
        print("the AppImage on disk is the new version")
        deadline = time.time() + 120
        while not healthy(f"http://127.0.0.1:{port}"):
            if time.time() > deadline:
                sys.exit("the updated app's server never answered")
            time.sleep(1)
        time.sleep(4)
        shot("shot-after.png")
        print("the updated app is up")
    finally:
        subprocess.run(["pkill", "-f", "snowlit-desktop"])
        subprocess.run(["pkill", "-f", "snowlit-server"])
        server.terminate()
        print((server.communicate(timeout=5)[1] or "")[-2000:])


if __name__ == "__main__":
    main()
