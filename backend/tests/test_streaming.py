"""Streaming + CLI customization tests. Fake `codex` / `claude` executables emit the
JSONL event formats of the real CLIs so parsing can be tested without logins."""
import asyncio
import json
import os
import stat
import sys

import httpx
import pytest

from folio.ai import providers as P
from folio.ai.providers import Msg, ProviderError, make_provider, preview

FAKE_CODEX = r'''#!PYTHON
import json, os, sys
args = sys.argv[1:]
prompt = sys.stdin.read()
assert "--json" in args and args[args.index("-") - 0] == "-"
open(os.environ["ARGS_LOG"], "w").write(json.dumps(args))
mode = os.environ.get("FAKE_MODE", "incremental")
def ev(o): print(json.dumps(o), flush=True)
ev({"type": "thread.started", "thread_id": "t1"})
ev({"type": "turn.started"})
if mode == "fail":
    ev({"type": "turn.failed", "error": {"message": "usage limit reached"}}); sys.exit(1)
ev({"type": "error", "message": "Reconnecting... 1/5"})  # transient, must not abort
ev({"type": "item.started", "item": {"id": "r1", "type": "reasoning", "text": ""}})
ev({"type": "item.completed", "item": {"id": "r1", "type": "reasoning", "text": "thinking"}})
if mode == "incremental":
    ev({"type": "item.updated", "item": {"id": "m1", "type": "agent_message", "text": "Hel"}})
    ev({"type": "item.updated", "item": {"id": "m1", "type": "agent_message", "text": "Hello wor"}})
ev({"type": "item.completed", "item": {"id": "m1", "type": "agent_message", "text": "Hello world"}})
last = args[args.index("--output-last-message") + 1]
open(last, "w").write("Hello world")
ev({"type": "turn.completed", "usage": {}})
'''

FAKE_CLAUDE = r'''#!PYTHON
import json, os, sys
args = sys.argv[1:]
sys.stdin.read()
open(os.environ["ARGS_LOG"], "w").write(json.dumps(args))
def ev(o): print(json.dumps(o), flush=True)
ev({"type": "system", "subtype": "init"})
if os.environ.get("FAKE_MODE") == "error":
    ev({"type": "result", "is_error": True, "result": "Not logged in"}); sys.exit(1)
ev({"type": "stream_event", "event": {"type": "content_block_start", "content_block": {"type": "thinking"}}})
for t in ["안녕", "하세요", " [p.2]"]:
    ev({"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": t}}})
ev({"type": "assistant", "message": {"content": [{"type": "text", "text": "안녕하세요 [p.2]"}]}})
ev({"type": "result", "is_error": False, "result": "안녕하세요 [p.2]"})
'''


@pytest.fixture
def fakebin(tmp_path, monkeypatch):
    d = tmp_path / "bin"
    d.mkdir()
    for name, src in [("codex", FAKE_CODEX), ("claude", FAKE_CLAUDE)]:
        p = d / name
        p.write_text(src.replace("#!PYTHON", "#!" + sys.executable))
        p.chmod(p.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{d}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("ARGS_LOG", str(tmp_path / "args.json"))
    return tmp_path


async def collect(p, images=None):
    evs = []
    async for e in p.stream("sys", [Msg("user", "hi")], images):
        evs.append(e)
    return evs


def deltas(evs):
    return "".join(e["text"] for e in evs if e["t"] == "delta")


def test_codex_incremental_and_args(fakebin):
    p = make_provider({"type": "codex_cli", "command": "codex", "model": "gpt-x", "effort": "low",
                       "extra_args": "-c foo=bar"})
    evs = asyncio.run(collect(p, images=[b"\x89PNG"]))
    assert deltas(evs) == "Hello world"
    assert [e["text"] for e in evs if e["t"] == "delta"] == ["Hel", "lo wor", "ld"]  # really incremental
    assert any(e["t"] == "status" and "Reconnecting" in e["text"] for e in evs)
    args = json.loads((fakebin / "args.json").read_text())
    assert args[:2] == ["exec", "--skip-git-repo-check"]
    assert ["-m", "gpt-x"] == args[args.index("-m"):args.index("-m") + 2]
    assert "model_reasoning_effort=low" in args and "foo=bar" in args
    assert args.index("-") < args.index("-i")  # images after the stdin marker


def test_codex_final_only_and_failure(fakebin, monkeypatch):
    monkeypatch.setenv("FAKE_MODE", "final")
    p = make_provider({"type": "codex_cli"})
    assert deltas(asyncio.run(collect(p))) == "Hello world"
    monkeypatch.setenv("FAKE_MODE", "fail")
    with pytest.raises(ProviderError, match="usage limit"):
        asyncio.run(collect(p))


def test_claude_stream_lean(fakebin, monkeypatch):
    p = make_provider({"type": "claude_cli", "lean": True, "model": "sonnet"})
    evs = asyncio.run(collect(p))
    assert deltas(evs) == "안녕하세요 [p.2]"
    args = json.loads((fakebin / "args.json").read_text())
    assert "--include-partial-messages" in args and "stream-json" in args
    assert "--strict-mcp-config" in args and "--no-session-persistence" in args
    assert args[args.index("--tools") + 1] == ""  # no tools without images
    asyncio.run(collect(p, images=[b"x"]))
    args = json.loads((fakebin / "args.json").read_text())
    assert args[args.index("--tools") + 1] == "Read"
    monkeypatch.setenv("FAKE_MODE", "error")
    with pytest.raises(ProviderError, match="Not logged in"):
        asyncio.run(collect(p))


def test_custom_cli_streams_stdout(tmp_path):
    p = make_provider({"type": "custom_cli", "command": f"{sys.executable} -c \"import sys; d=sys.stdin.read(); print('A'); print('B {{model}}'.format())\"",
                       "model": "m1"})
    assert deltas(asyncio.run(collect(p))) == "A\nB m1\n"  # {model} substituted
    p2 = make_provider({"type": "custom_cli", "command": "cat"})  # echoes the prompt back
    assert "hi" in deltas(asyncio.run(collect(p2)))


def test_missing_cli_message():
    p = make_provider({"type": "codex_cli", "command": "definitely-not-installed-xyz"})
    with pytest.raises(ProviderError, match="찾을 수 없습니다"):
        asyncio.run(collect(p))


def test_preview():
    s = preview({"type": "claude_cli", "lean": True, "extra_args": "--effort low"})
    assert s.startswith("claude -p --output-format stream-json") and "--effort low" in s and "<짧은 시스템 프롬프트>" in s
    assert preview({"type": "openai"}) is None
    with pytest.raises(ProviderError):
        preview({"type": "codex_cli", "extra_args": "'unclosed"})


def _mock_async_client(monkeypatch, handler):
    real = httpx.AsyncClient
    monkeypatch.setattr(P.httpx, "AsyncClient", lambda *a, **k: real(transport=httpx.MockTransport(handler)))


def test_openai_and_anthropic_sse(monkeypatch):
    def handler(req):
        body = json.loads(req.content)
        assert body["stream"] is True
        if "/chat/completions" in str(req.url):
            sse = "".join(f"data: {json.dumps({'choices': [{'delta': {'content': t}}]})}\n\n" for t in ["Op", "en"]) + "data: [DONE]\n\n"
        else:
            sse = (f"event: message_start\ndata: {json.dumps({'type': 'message_start'})}\n\n" +
                   "".join(f"data: {json.dumps({'type': 'content_block_delta', 'delta': {'type': 'text_delta', 'text': t}})}\n\n" for t in ["An", "th"]) +
                   f"data: {json.dumps({'type': 'message_stop'})}\n\n")
        return httpx.Response(200, text=sse, headers={"content-type": "text/event-stream"})
    _mock_async_client(monkeypatch, handler)
    assert deltas(asyncio.run(collect(make_provider({"type": "openai", "base_url": "http://x/v1", "model": "m"})))) == "Open"
    assert deltas(asyncio.run(collect(make_provider({"type": "anthropic", "api_key": "k"})))) == "Anth"


def test_stream_endpoints(tmp_path, monkeypatch):
    monkeypatch.setenv("FOLIO_CONFIG", str(tmp_path / "cfg.json"))
    monkeypatch.setenv("FOLIO_LIBRARY", str(tmp_path / "lib"))
    from fastapi.testclient import TestClient
    from folio import config, server
    from tests.test_core import make_pdf
    server._state.clear()
    c = config.load()
    c["providers"]["echo"] = {"type": "echo"}
    c["features"] = {k: "echo" for k in c["features"]}
    config.save(c)
    server._state.clear()
    tc = TestClient(server.app, base_url="http://localhost")
    p = server.lib().create_paper({"title": "T"}, make_pdf())

    def events(resp):
        return [json.loads(l) for l in resp.text.splitlines() if l.strip()]

    ev = events(tc.post(f"/api/papers/{p['id']}/stream/summary3"))
    assert ev[0]["t"] == "status" and any(e["t"] == "delta" for e in ev) and ev[-1]["t"] == "done"
    again = events(tc.post(f"/api/papers/{p['id']}/stream/summary3"))
    assert again == [{"t": "done", "result": ev[-1]["result"], "cached": True}]
    ev = events(tc.post(f"/api/papers/{p['id']}/stream/translate", json={"text": "hello", "page": 1}))
    assert ev[-1]["t"] == "done"
    ch = tc.post(f"/api/papers/{p['id']}/chats").json()
    ev = events(tc.post(f"/api/papers/{p['id']}/chats/{ch['id']}/stream", json={"message": "질문"}))
    assert ev[-1]["t"] == "done" and len(ev[-1]["result"]["messages"]) == 2
    # errors come back in-band
    c = config.load(); c["features"]["explain"] = "nope"; config.save(c); server._state.clear()
    ev = events(tc.post(f"/api/papers/{p['id']}/stream/explain", json={"text": "x"}))
    assert ev[-1]["t"] == "error" and "nope" in ev[-1]["message"]
    # preview + test endpoints
    assert "codex exec" in tc.post("/api/providers/preview", json={"type": "codex_cli"}).json()["command"]
    t = tc.post("/api/providers/test", json={"type": "echo"}).json()
    assert t["ok"] and t["first_token_seconds"] is not None
    server._state.clear()
