"""AI backends behind one interface.

Every provider implements `stream()`, an async iterator of events:
    {"t": "delta", "text": "..."}   a piece of the answer
    {"t": "status", "text": "..."}  progress (e.g. "생각 중…"), not part of the answer
`complete()` collects the deltas into one string.

CLI providers (Codex, Claude Code, any custom command) are configured in
settings, including extra command-line arguments, so users can tune speed
without touching code. `preview_command()` shows the exact argv.
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import shlex
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import AsyncIterator

import httpx

from ..config import secret

Event = dict


@dataclass
class Msg:
    role: str  # "user" | "assistant"
    content: str


class ProviderError(RuntimeError):
    pass


LEAN_SYSTEM = ("You are a research-paper reading assistant inside a PDF reader. Answer the user's request "
               "directly in text. Do not edit files or run commands.")


def _flatten(system: str, messages: list[Msg]) -> str:
    parts = [system.strip(), ""]
    if len(messages) == 1:
        parts.append(messages[0].content)
    else:
        for m in messages:
            who = "USER" if m.role == "user" else "ASSISTANT"
            parts.append(f"### {who}\n{m.content}\n")
        parts.append("### ASSISTANT (reply to the last USER message)")
    return "\n".join(parts)


def _split(s: str | None) -> list[str]:
    try:
        return shlex.split(s or "")
    except ValueError as e:
        raise ProviderError(f"명령 인자를 해석할 수 없습니다: {e}")


class Provider:
    kind = "base"

    def __init__(self, conf: dict):
        self.conf = conf

    async def stream(self, system: str, messages: list[Msg], images: list[bytes] | None = None,
                     max_tokens: int = 4000) -> AsyncIterator[Event]:
        raise NotImplementedError
        yield {}  # pragma: no cover

    async def complete(self, system, messages, images=None, max_tokens=4000) -> str:
        out = []
        async for ev in self.stream(system, messages, images, max_tokens):
            if ev.get("t") == "delta":
                out.append(ev["text"])
        text = "".join(out).strip()
        if not text:
            raise ProviderError(f"{self.kind}: 빈 응답")
        return text


# ---------------------------------------------------------------- CLI base
class CLIProvider(Provider):
    timeout = 900

    def build(self, workdir: Path, image_paths: list[str]) -> list[str]:
        raise NotImplementedError

    def preview_command(self) -> list[str]:
        return self.build(Path("<임시폴더>"), ["<이미지.png>"] if self.conf.get("_preview_images") else [])

    async def _spawn(self, cmd: list[str], cwd: Path):
        exe = shutil.which(cmd[0])
        if not exe:
            raise ProviderError(f"'{cmd[0]}' 명령을 찾을 수 없습니다. 설치 후 PATH에 있는지 확인하세요.")
        return await asyncio.create_subprocess_exec(
            exe, *cmd[1:], cwd=str(cwd), stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            env={**os.environ, "NO_COLOR": "1"}, limit=16 * 1024 * 1024)

    async def _lines(self, cmd: list[str], cwd: Path, stdin: str) -> AsyncIterator[str]:
        """Run cmd, feed stdin, yield stdout lines as they arrive. Raises on non-zero exit."""
        proc = await self._spawn(cmd, cwd)
        assert proc.stdin and proc.stdout and proc.stderr

        async def feed():
            try:
                proc.stdin.write(stdin.encode())
                await proc.stdin.drain()
            finally:
                proc.stdin.close()

        feeder = asyncio.create_task(feed())
        err_task = asyncio.create_task(proc.stderr.read())
        try:
            while True:
                line = await asyncio.wait_for(proc.stdout.readline(), self.timeout)
                if not line:
                    break
                yield line.decode(errors="replace")
            await asyncio.wait_for(proc.wait(), 30)
        except asyncio.TimeoutError:
            proc.kill()
            raise ProviderError(f"{cmd[0]} 응답 시간 초과")
        finally:
            if proc.returncode is None:
                proc.kill()
            await asyncio.gather(feeder, return_exceptions=True)
        self.stderr = (await err_task).decode(errors="replace")
        self.returncode = proc.returncode

    def _write_images(self, td: Path, images: list[bytes] | None) -> list[str]:
        paths = []
        for i, img in enumerate(images or []):
            p = td / f"img{i}.png"
            p.write_bytes(img)
            paths.append(str(p))
        return paths


# ---------------------------------------------------------------- Codex
class CodexCLI(CLIProvider):
    """`codex exec --json`: JSONL events thread.started / item.* / turn.completed."""
    kind = "codex_cli"

    def build(self, workdir, image_paths):
        c = self.conf
        cmd = _split(c.get("command") or "codex") + [
            "exec", "--skip-git-repo-check", "--sandbox", "read-only", "--json",
            "--output-last-message", str(Path(workdir) / "last.txt")]
        if c.get("model"):
            cmd += ["-m", c["model"]]
        if c.get("effort"):
            cmd += ["-c", f"model_reasoning_effort={c['effort']}"]
        cmd += _split(c.get("extra_args"))
        cmd.append("-")  # prompt from stdin
        for p in image_paths:  # last: -i takes several values and would swallow "-"
            cmd += ["-i", p]
        return cmd

    async def stream(self, system, messages, images=None, max_tokens=4000):
        with tempfile.TemporaryDirectory(prefix="folio-codex-") as td:
            td = Path(td)
            cmd = self.build(td, self._write_images(td, images))
            emitted: dict[str, str] = {}
            got_any = False
            raw: list[str] = []
            last_err = ""
            async for line in self._lines(cmd, td, _flatten(system, messages)):
                line = line.strip()
                if not line:
                    continue
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    raw.append(line)
                    continue
                typ = ev.get("type", "")
                item = ev.get("item") or {}
                itype = item.get("type") or item.get("item_type") or ""
                if typ in ("item.started", "item.updated", "item.completed"):
                    if itype in ("agent_message", "assistant_message"):
                        iid = item.get("id", "msg")
                        text = item.get("text") or ""
                        prev = emitted.get(iid, "")
                        if text.startswith(prev) and len(text) > len(prev):
                            if prev == "" and got_any:
                                yield {"t": "delta", "text": "\n\n"}
                            yield {"t": "delta", "text": text[len(prev):]}
                            emitted[iid] = text
                            got_any = True
                    elif itype == "reasoning" and typ == "item.started":
                        yield {"t": "status", "text": "생각 중…"}
                    elif itype and typ == "item.started":
                        yield {"t": "status", "text": f"{itype} 실행 중…"}
                elif typ == "turn.failed":
                    msg = (ev.get("error") or {}).get("message") if isinstance(ev.get("error"), dict) else ev.get("message")
                    raise ProviderError(f"codex 오류: {msg or last_err or line[:300]}")
                elif typ == "error":
                    # also used for transient notices such as "Reconnecting... 2/5": report, keep going
                    last_err = ev.get("message") or str(ev.get("error") or "")
                    yield {"t": "status", "text": f"codex: {last_err[:120]}"}
            if not got_any:
                last = td / "last.txt"
                text = last.read_text(errors="replace").strip() if last.exists() else ""
                text = text or "\n".join(raw).strip()
                if text:
                    yield {"t": "delta", "text": text}
                    return
                raise ProviderError(f"codex 실패 (exit {getattr(self, 'returncode', '?')}): "
                                    f"{last_err or (getattr(self, 'stderr', '') or '')[-800:]}")


# ---------------------------------------------------------------- Claude Code
class ClaudeCLI(CLIProvider):
    """`claude -p --output-format stream-json --verbose --include-partial-messages`.

    lean=True: replace Claude Code's agent system prompt with a short one, expose no
    tools (only Read when an image is attached), skip non-explicit MCP servers and
    don't save the session. Uses your normal login (unlike --bare, which needs an API key).
    """
    kind = "claude_cli"

    def build(self, workdir, image_paths):
        c = self.conf
        cmd = _split(c.get("command") or "claude") + [
            "-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages"]
        if c.get("model"):
            cmd += ["--model", c["model"]]
        if c.get("lean"):
            cmd += ["--system-prompt", LEAN_SYSTEM, "--strict-mcp-config", "--no-session-persistence",
                    "--tools", "Read" if image_paths else ""]
        elif image_paths:
            cmd += ["--allowedTools", "Read"]
        cmd += _split(c.get("extra_args"))
        return cmd

    async def stream(self, system, messages, images=None, max_tokens=4000):
        with tempfile.TemporaryDirectory(prefix="folio-claude-") as td:
            td = Path(td)
            paths = self._write_images(td, images)
            prompt = _flatten(system, messages)
            if paths:
                prompt += "\n\nAttached image file(s) — read them before answering:\n" + "\n".join(paths)
            got_any = False
            final = ""
            async for line in self._lines(self.build(td, paths), td, prompt):
                line = line.strip()
                if not line:
                    continue
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    continue
                typ = ev.get("type")
                if typ == "stream_event":
                    e = ev.get("event") or {}
                    d = e.get("delta") or {}
                    if e.get("type") == "content_block_delta" and d.get("type") == "text_delta" and d.get("text"):
                        got_any = True
                        yield {"t": "delta", "text": d["text"]}
                    elif e.get("type") == "content_block_start" and (e.get("content_block") or {}).get("type") == "thinking":
                        yield {"t": "status", "text": "생각 중…"}
                elif typ == "assistant" and not got_any:
                    blocks = (ev.get("message") or {}).get("content") or []
                    final = "".join(b.get("text", "") for b in blocks if b.get("type") == "text") or final
                elif typ == "result":
                    if ev.get("is_error"):
                        raise ProviderError(f"claude 오류: {str(ev.get('result') or ev)[:500]}")
                    final = ev.get("result") or final
            if not got_any:
                if final.strip():
                    yield {"t": "delta", "text": final.strip()}
                    return
                raise ProviderError(f"claude 실패 (exit {getattr(self, 'returncode', '?')}): "
                                    f"{(getattr(self, 'stderr', '') or '')[-800:]}")


# ---------------------------------------------------------------- custom CLI
class CustomCLI(CLIProvider):
    """Any command that reads the prompt on stdin and prints the answer on stdout.
    `command` may contain {model}. Example: `ollama run {model}` or `llm -m {model}`."""
    kind = "custom_cli"

    def build(self, workdir, image_paths):
        tmpl = self.conf.get("command") or ""
        if not tmpl.strip():
            raise ProviderError("사용자 정의 명령이 비어 있습니다.")
        return _split(tmpl.replace("{model}", self.conf.get("model") or ""))

    async def stream(self, system, messages, images=None, max_tokens=4000):
        if images:
            yield {"t": "status", "text": "이 명령은 이미지를 받지 않아 텍스트만 보냅니다."}
        with tempfile.TemporaryDirectory(prefix="folio-cli-") as td:
            got = False
            async for line in self._lines(self.build(Path(td), []), Path(td), _flatten(system, messages)):
                got = got or bool(line.strip())
                yield {"t": "delta", "text": line}
            if getattr(self, "returncode", 0) not in (0, None) and not got:
                raise ProviderError(f"명령 실패 (exit {self.returncode}): {(self.stderr or '')[-800:]}")


# ---------------------------------------------------------------- HTTP APIs
async def _sse(resp: httpx.Response) -> AsyncIterator[dict]:
    async for line in resp.aiter_lines():
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if not data or data == "[DONE]":
            continue
        try:
            yield json.loads(data)
        except json.JSONDecodeError:
            continue


class AnthropicAPI(Provider):
    kind = "anthropic"

    async def stream(self, system, messages, images=None, max_tokens=4000):
        key = secret(self.conf.get("api_key"))
        if not key:
            raise ProviderError("Anthropic API 키가 없습니다 (설정 또는 ANTHROPIC_API_KEY).")
        msgs: list[dict] = [{"role": m.role, "content": m.content} for m in messages]
        if images:
            blocks = [{"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                   "data": base64.b64encode(b).decode()}} for b in images]
            msgs[-1] = {"role": "user", "content": blocks + [{"type": "text", "text": messages[-1].content}]}
        base = (self.conf.get("base_url") or "https://api.anthropic.com").rstrip("/")
        body = {"model": self.conf.get("model") or "claude-sonnet-5-5", "max_tokens": max_tokens,
                "system": system, "messages": msgs, "stream": True}
        headers = {"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"}
        async with httpx.AsyncClient(timeout=httpx.Timeout(300, connect=20)) as c:
            async with c.stream("POST", f"{base}/v1/messages", headers=headers, json=body) as r:
                if r.status_code >= 400:
                    raise ProviderError(f"Anthropic API {r.status_code}: {(await r.aread()).decode()[:500]}")
                async for ev in _sse(r):
                    if ev.get("type") == "content_block_delta" and (ev.get("delta") or {}).get("type") == "text_delta":
                        yield {"t": "delta", "text": ev["delta"]["text"]}
                    elif ev.get("type") == "error":
                        raise ProviderError(f"Anthropic API 오류: {ev.get('error')}")


class OpenAICompat(Provider):
    """OpenAI, OpenRouter, vLLM, Ollama, LM Studio — anything with /chat/completions."""
    kind = "openai"

    async def stream(self, system, messages, images=None, max_tokens=4000):
        base = (self.conf.get("base_url") or "https://api.openai.com/v1").rstrip("/")
        key = secret(self.conf.get("api_key"))
        headers = {"content-type": "application/json"}
        if key:
            headers["authorization"] = f"Bearer {key}"
        if "openrouter.ai" in base:
            headers["HTTP-Referer"] = "http://localhost/folio"
            headers["X-Title"] = "Folio"
            if not key:
                raise ProviderError("OpenRouter API 키가 없습니다 (설정 또는 OPENROUTER_API_KEY).")
        msgs: list[dict] = [{"role": "system", "content": system}]
        msgs += [{"role": m.role, "content": m.content} for m in messages]
        if images:
            content = [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(b).decode()}}
                       for b in images]
            msgs[-1] = {"role": "user", "content": content + [{"type": "text", "text": messages[-1].content}]}
        body = {"model": self.conf.get("model"), "messages": msgs, "max_tokens": max_tokens, "stream": True}
        async with httpx.AsyncClient(timeout=httpx.Timeout(300, connect=20)) as c:
            async with c.stream("POST", f"{base}/chat/completions", headers=headers, json=body) as r:
                if r.status_code >= 400:
                    raise ProviderError(f"API {r.status_code}: {(await r.aread()).decode()[:500]}")
                async for ev in _sse(r):
                    if ev.get("error"):
                        raise ProviderError(f"API 오류: {ev['error']}")
                    for ch in ev.get("choices") or []:
                        t = (ch.get("delta") or {}).get("content")
                        if t:
                            yield {"t": "delta", "text": t}


class EchoProvider(Provider):
    """Offline test provider: streams the prompt back word by word."""
    kind = "echo"

    async def stream(self, system, messages, images=None, max_tokens=4000):
        if '"highlights"' in system:
            yield {"t": "delta", "text": '{"highlights": []}'}
            return
        yield {"t": "status", "text": "생각 중…"}
        for w in f"[echo] {messages[-1].content[:200]}".split(" "):
            await asyncio.sleep(float(self.conf.get("delay", 0)))
            yield {"t": "delta", "text": w + " "}


TYPES = {"codex_cli": CodexCLI, "claude_cli": ClaudeCLI, "custom_cli": CustomCLI,
         "anthropic": AnthropicAPI, "openai": OpenAICompat, "echo": EchoProvider}


def make_provider(conf: dict) -> Provider:
    cls = TYPES.get(conf.get("type", ""))
    if not cls:
        raise ProviderError(f"지원하지 않는 provider type: {conf.get('type')}")
    return cls(conf)


def get_provider(cfg: dict, name: str) -> Provider:
    conf = cfg["providers"].get(name)
    if not conf:
        raise ProviderError(f"알 수 없는 provider: {name}")
    return make_provider(conf)


def preview(conf: dict) -> str | None:
    """Shell-quoted command line a CLI provider would run (None for HTTP providers)."""
    p = make_provider(conf)
    if not isinstance(p, CLIProvider):
        return None
    argv = p.preview_command()
    shown = []
    for a in argv:
        if a == LEAN_SYSTEM:
            shown.append("'<짧은 시스템 프롬프트>'")
        else:
            shown.append(shlex.quote(a))
    return " ".join(shown) + "  < (프롬프트는 표준입력으로 전달)"
