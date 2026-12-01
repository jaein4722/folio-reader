"""Server mode for the desktop app: one JSON status line, reuse/busy detection, stop on stdin EOF, login PATH."""
import json
import os
import socket
import stat
import subprocess
import sys
import time

import httpx
import pytest

from snowlit import desktop, server


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SNOWLIT_CONFIG", str(tmp_path / "cfg" / "config.json"))
    monkeypatch.setenv("SNOWLIT_LIBRARY", str(tmp_path / "lib"))
    monkeypatch.setattr(server, "_state", {})
    return tmp_path


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _lines(capsys):
    return [json.loads(x) for x in capsys.readouterr().out.splitlines() if x.startswith("{")]


def test_reuses_a_running_server(home, monkeypatch, capsys):
    monkeypatch.setattr(server, "_running", lambda base: True)
    assert desktop.main(["--port", "9911"]) == 0
    assert _lines(capsys) == [{"event": "running", "url": "http://127.0.0.1:9911"}]


def test_port_held_by_another_program(home, monkeypatch, capsys):
    monkeypatch.setattr(server, "_running", lambda base: False)
    assert desktop.main(["--port", "9911"]) == 3
    [msg] = _lines(capsys)
    assert msg["event"] == "busy" and msg["port"] == 9911 and msg["config"].endswith("config.json")


def test_remote_host_without_token_is_refused(home, monkeypatch, capsys):
    monkeypatch.setattr(server, "cfg", lambda: {"server": {"host": "0.0.0.0", "port": 9911, "token": ""},
                                                "library_dir": str(home / "lib")})
    assert desktop.main([]) == 2
    assert _lines(capsys)[0] == {"event": "error", "reason": "hostNeedsToken", "host": "0.0.0.0"}


def test_token_is_handed_to_the_app(home, monkeypatch, capsys):
    monkeypatch.setenv("SNOWLIT_TOKEN", "s3cret")
    monkeypatch.setattr(server, "_running", lambda base: True)
    desktop.main(["--port", "9911"])
    assert _lines(capsys)[0]["token"] == "s3cret"


def test_serves_until_stdin_closes(home):
    port = _free_port()
    env = dict(os.environ)
    p = subprocess.Popen([sys.executable, "-m", "snowlit.desktop", "--port", str(port)], env=env,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
    try:
        first = json.loads(p.stdout.readline())
        assert first["event"] == "starting" and first["url"] == f"http://127.0.0.1:{port}"
        # a venv's python.exe on Windows is a launcher that runs the real interpreter as its child
        assert (first["pid"] == p.pid or os.name == "nt") and first["library"] == str(home / "lib")
        deadline = time.time() + 30
        while True:
            try:
                r = httpx.get(first["url"] + "/api/health", timeout=1)
                if r.status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            assert time.time() < deadline, "server never answered"
            time.sleep(0.1)
        assert r.json()["ok"] is True
        p.stdin.close()  # what the OS does when the app quits or crashes
        assert p.wait(timeout=10) == 0
    finally:
        if p.poll() is None:
            p.kill()


def _start(port):
    p = subprocess.Popen([sys.executable, "-m", "snowlit.desktop", "--port", str(port)],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
    url = json.loads(p.stdout.readline())["url"]
    deadline = time.time() + 30
    while True:
        try:
            if httpx.get(url + "/api/health", timeout=1).status_code == 200:
                return p
        except httpx.HTTPError:
            pass
        assert time.time() < deadline, "server never answered"
        time.sleep(0.1)


@pytest.mark.skipif(os.name == "nt", reason="POSIX signal")
def test_a_signal_still_stops_the_quiet_server(home):
    import signal
    p = _start(_free_port())
    try:
        p.send_signal(signal.SIGTERM)
        assert p.wait(timeout=10) in (0, -signal.SIGTERM)  # uvicorn re-raises the signal after a clean stop
    finally:
        if p.poll() is None:
            p.kill()


@pytest.mark.skipif(os.name == "nt", reason="login shells are a macOS/Linux matter")
def test_login_path_ignores_shell_noise(tmp_path):
    sh = tmp_path / "fakesh"
    sh.write_text('#!/bin/sh\necho "welcome back"\nPATH=/opt/x/bin:/usr/bin\neval "$2"\necho bye\n', encoding="utf-8")
    sh.chmod(sh.stat().st_mode | stat.S_IEXEC)
    assert desktop.login_path(str(sh)) == "/opt/x/bin:/usr/bin"
    assert desktop.login_path(str(tmp_path / "missing")) == ""


def test_merge_path_keeps_order_without_repeats():
    sep = os.pathsep
    assert desktop.merge_path(sep.join(["/a", "/b", ""]), sep.join(["/b", "/c"])) == sep.join(["/a", "/b", "/c"])


def test_update_check_is_a_setting_on_by_default(home):
    from fastapi.testclient import TestClient
    with TestClient(server.app, base_url="http://localhost") as tc:
        assert tc.get("/api/settings").json()["update_check"] is True  # the desktop app checks unless told not to
        assert tc.put("/api/settings", json={"update_check": False}).json()["update_check"] is False
    server._state.clear()
    with TestClient(server.app, base_url="http://localhost") as tc:
        assert tc.get("/api/settings").json()["update_check"] is False  # kept in config.json
