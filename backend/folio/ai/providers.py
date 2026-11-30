"""AI backends: local CLIs (Codex, Claude Code) and HTTP APIs (Anthropic, OpenAI-compatible
including OpenRouter and local servers). All expose the same `complete()` call."""
from __future__ import annotations

import asyncio
import base64
import os
import shlex
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

import httpx

from ..config import secret


@dataclass
class Msg:
    role: str  # "user" | "assistant"
    content: str


class ProviderError(RuntimeError):
    pass


class Provider:
    name = "base"

    def __init__(self, conf: dict):
        self.conf = conf

    async def complete(self, system: str, messages: list[Msg], images: list[bytes] | None = None,
                       max_tokens: int = 4000) -> str:
        raise NotImplementedError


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


async def _run(cmd: list[str], stdin: str, cwd: str, timeout: int = 600) -> tuple[int, str, str]:
    exe = shutil.which(cmd[0])
    if not exe:
        raise ProviderError(f"'{cmd[0]}' 명령을 찾을 수 없습니다. 설치 후 PATH에 있는지 확인하세요.")
    proc = await asyncio.create_subprocess_exec(
        exe, *cmd[1:], cwd=cwd, stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        env={**os.environ, "NO_COLOR": "1"},
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(stdin.encode()), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        raise ProviderError(f"{cmd[0]} 응답 시간 초과 ({timeout}s)")
    return proc.returncode or 0, out.decode(errors="replace"), err.decode(errors="replace")


class CodexCLI(Provider):
    """`codex exec` non-interactive mode. Uses your Codex/ChatGPT login."""
    name = "codex_cli"

    async def complete(self, system, messages, images=None, max_tokens=4000):
        with tempfile.TemporaryDirectory(prefix="folio-codex-") as td:
            last = Path(td) / "last.txt"
            cmd = shlex.split(self.conf.get("command") or "codex") + [
                "exec", "--skip-git-repo-check", "--sandbox", "read-only",
                "--output-last-message", str(last)]
            if self.conf.get("model"):
                cmd += ["-m", self.conf["model"]]
            if self.conf.get("effort"):
                cmd += ["-c", f"model_reasoning_effort={self.conf['effort']}"]
            cmd.append("-")  # read prompt from stdin
            # images go last: -i takes multiple values and would swallow a following "-"
            for i, img in enumerate(images or []):
                p = Path(td) / f"img{i}.png"
                p.write_bytes(img)
                cmd += ["-i", str(p)]
            code, out, err = await _run(cmd, _flatten(system, messages), td)
            text = last.read_text(errors="replace").strip() if last.exists() else ""
            if not text and code == 0:
                text = out.strip()
            if not text:
                raise ProviderError(f"codex 실패 (exit {code}): {(err or out)[-800:]}")
            return text


class ClaudeCLI(Provider):
    """`claude -p` print mode."""
    name = "claude_cli"

    async def complete(self, system, messages, images=None, max_tokens=4000):
        with tempfile.TemporaryDirectory(prefix="folio-claude-") as td:
            cmd = shlex.split(self.conf.get("command") or "claude") + ["-p", "--output-format", "text"]
            if self.conf.get("model"):
                cmd += ["--model", self.conf["model"]]
            prompt = _flatten(system, messages)
            if images:
                paths = []
                for i, img in enumerate(images):
                    p = Path(td) / f"img{i}.png"
                    p.write_bytes(img)
                    paths.append(str(p))
                prompt += "\n\nAttached image file(s) — read them before answering:\n" + "\n".join(paths)
                cmd += ["--allowedTools", "Read"]
            code, out, err = await _run(cmd, prompt, td)
            if code != 0 or not out.strip():
                raise ProviderError(f"claude 실패 (exit {code}): {(err or out)[-800:]}")
            return out.strip()


class AnthropicAPI(Provider):
    name = "anthropic"

    async def complete(self, system, messages, images=None, max_tokens=4000):
        key = secret(self.conf.get("api_key"))
        if not key:
            raise ProviderError("Anthropic API 키가 없습니다 (설정 또는 ANTHROPIC_API_KEY).")
        msgs = [{"role": m.role, "content": m.content} for m in messages]
        if images:
            blocks = [{"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                   "data": base64.b64encode(b).decode()}} for b in images]
            msgs[-1] = {"role": "user", "content": blocks + [{"type": "text", "text": messages[-1].content}]}
        base = (self.conf.get("base_url") or "https://api.anthropic.com").rstrip("/")
        async with httpx.AsyncClient(timeout=300) as c:
            r = await c.post(f"{base}/v1/messages", headers={
                "x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                json={"model": self.conf.get("model") or "claude-sonnet-5-5", "max_tokens": max_tokens,
                      "system": system, "messages": msgs})
        if r.status_code >= 400:
            raise ProviderError(f"Anthropic API {r.status_code}: {r.text[:500]}")
        return "".join(b.get("text", "") for b in r.json().get("content", []) if b.get("type") == "text").strip()


class OpenAICompat(Provider):
    """OpenAI, OpenRouter, vLLM, Ollama, LM Studio — anything with /chat/completions."""
    name = "openai"

    async def complete(self, system, messages, images=None, max_tokens=4000):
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
        body = {"model": self.conf.get("model"), "messages": msgs, "max_tokens": max_tokens}
        async with httpx.AsyncClient(timeout=300) as c:
            r = await c.post(f"{base}/chat/completions", headers=headers, json=body)
        if r.status_code >= 400:
            raise ProviderError(f"API {r.status_code}: {r.text[:500]}")
        data = r.json()
        try:
            return (data["choices"][0]["message"]["content"] or "").strip()
        except (KeyError, IndexError):
            raise ProviderError(f"예상치 못한 응답: {str(data)[:300]}")


class EchoProvider(Provider):
    """Offline test provider: returns canned JSON/text so the UI can be exercised without keys."""
    name = "echo"

    async def complete(self, system, messages, images=None, max_tokens=4000):
        last = messages[-1].content
        if '"highlights"' in system:
            return '{"highlights": []}'
        return f"[echo] {last[:200]}"


TYPES = {"codex_cli": CodexCLI, "claude_cli": ClaudeCLI, "anthropic": AnthropicAPI,
         "openai": OpenAICompat, "echo": EchoProvider}


def get_provider(cfg: dict, name: str) -> Provider:
    conf = cfg["providers"].get(name)
    if not conf:
        raise ProviderError(f"알 수 없는 provider: {name}")
    cls = TYPES.get(conf.get("type", ""))
    if not cls:
        raise ProviderError(f"지원하지 않는 provider type: {conf.get('type')}")
    return cls(conf)
