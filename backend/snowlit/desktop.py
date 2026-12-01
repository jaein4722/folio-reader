"""Server mode for the desktop app (desktop/): start the Snowlit server, or find the one already running.

The packaged app runs this instead of `snowlit`. It reports what happened as one JSON line on stdout, so the
app never has to parse localized text:

  {"event": "starting", "url": ..., "port": ...}   this process now serves; the app waits for /api/health
  {"event": "running", "url": ...}                 a Snowlit server already answers there: use it, exit 0
  {"event": "busy", "port": ..., "config": ...}    something else holds the port, exit 3
  {"event": "error", "reason": ...}                settings that can't be served (e.g. remote host, no token)

A server this process starts stops when stdin closes. The app holds the other end of that pipe, so the server
goes away with the app, even when the app is force-quit or crashes (the OS closes the pipe). Waiting on the
pipe is a blocking read: no polling, no CPU while idle.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

LOCAL = ("127.0.0.1", "localhost", "0.0.0.0")
_MARK = "__SNOWLIT_PATH__"


def _say(**msg) -> None:
    print(json.dumps(msg), flush=True)


def login_path(shell: str | None = None, timeout: float = 5.0) -> str:
    """PATH as the user's login shell sets it ("" if unknown). Apps opened from Finder or the Dock get a bare
    PATH (/usr/bin:/bin:...), which would hide CLI providers such as `claude` installed under the home folder
    or Homebrew. Not needed on Windows, where GUI apps get the user's PATH."""
    if os.name == "nt":
        return ""
    shell = shell or os.environ.get("SHELL") or "/bin/sh"
    try:
        out = subprocess.run([shell, "-ilc", f'printf "{_MARK}%s{_MARK}" "$PATH"'], stdin=subprocess.DEVNULL,
                             capture_output=True, text=True, encoding="utf-8", errors="replace",
                             timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    parts = out.split(_MARK)  # shell start-up files may print around it
    return parts[1].strip() if len(parts) >= 3 else ""


def merge_path(first: str, then: str) -> str:
    """Join two PATH values, dropping empty and repeated entries, keeping the first occurrence."""
    seen: list[str] = []
    for p in (first.split(os.pathsep) + then.split(os.pathsep)):
        if p and p not in seen:
            seen.append(p)
    return os.pathsep.join(seen)


def exit_on_eof(stop) -> threading.Thread | None:
    """Call stop() once stdin reaches end of file (the parent closed the pipe or died)."""
    stream = getattr(sys.stdin, "buffer", sys.stdin)
    if stream is None:
        return None

    def wait():
        try:
            while stream.read(4096):
                pass
        except (OSError, ValueError):
            pass
        stop()

    t = threading.Thread(target=wait, name="snowlit-stdin", daemon=True)
    t.start()
    return t


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="snowlit-desktop", description="Snowlit server for the desktop app")
    ap.add_argument("--port", type=int, help="override the configured port")
    ap.add_argument("--login-path", action="store_true", help="take PATH from the user's login shell")
    a = ap.parse_args(argv)
    if a.login_path:
        extra = login_path()
        if extra:
            os.environ["PATH"] = merge_path(extra, os.environ.get("PATH", ""))

    from . import config, server
    c = server.cfg()
    host = c["server"]["host"]
    port = a.port or c["server"]["port"]
    token = c["server"].get("token") or ""
    if host not in ("127.0.0.1", "localhost") and not token:  # same rule as `snowlit`
        _say(event="error", reason="hostNeedsToken", host=host)
        return 2
    near = "127.0.0.1" if host in LOCAL else host
    url = f"http://{near}:{port}"
    extra = {"token": token} if token else {}
    running = server._running(url)
    if running:
        _say(event="running", url=url, **extra)
        return 0
    if running is False:
        _say(event="busy", port=port, config=str(config.config_path()))
        return 3

    import uvicorn

    class QuietServer(uvicorn.Server):
        """uvicorn wakes every 0.1 s to look at should_exit; this one sleeps until told to stop (stdin EOF or a
        signal), so an idle server takes no CPU. No Date header, which that tick would otherwise refresh."""
        _loop: asyncio.AbstractEventLoop | None = None
        _stop: asyncio.Event | None = None

        async def main_loop(self) -> None:
            self._stop = asyncio.Event()
            self._loop = asyncio.get_running_loop()
            await self.on_tick(0)  # default headers
            if not self.should_exit:
                await self._stop.wait()

        def stop(self) -> None:
            self.should_exit = True
            if self._loop and self._stop:
                self._loop.call_soon_threadsafe(self._stop.set)

        def handle_exit(self, sig, frame) -> None:
            super().handle_exit(sig, frame)
            self.stop()

    srv = QuietServer(uvicorn.Config(server.app, host=host, port=port, log_level="warning",
                                     timeout_graceful_shutdown=3, date_header=False))
    exit_on_eof(srv.stop)
    _say(event="starting", url=url, port=port, pid=os.getpid(),
         library=str(Path(c["library_dir"]).expanduser()), **extra)
    srv.run()
    return 0 if srv.started else 1


if __name__ == "__main__":
    sys.exit(main())
