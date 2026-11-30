"""Reading features: 3-line summary, summary, explain, translate, chat, AI highlights."""
from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Awaitable, Callable

from ..pdftext import extract_pages
from ..storage import Library
from . import jev
from .providers import Msg, ProviderError, get_provider

MAX_CONTEXT_CHARS = 180_000
_locks: dict[str, asyncio.Lock] = {}


def _lock(key: str) -> asyncio.Lock:
    return _locks.setdefault(key, asyncio.Lock())


def pages(lib: Library, pid: str) -> list[str]:
    cached = lib.read_blob(pid, "text")
    if cached and cached.get("pages"):
        return cached["pages"]
    p = lib.pdf_path(pid)
    if not p.exists():
        return []
    pg = extract_pages(p)
    lib.write_blob(pid, "text", {"pages": pg, "at": time.time()})
    return pg


def paper_context(lib: Library, pid: str, limit: int = MAX_CONTEXT_CHARS) -> str:
    meta = lib.get(pid)
    head = f"TITLE: {meta.get('title','')}\nAUTHORS: {', '.join(meta.get('authors', []))}\nVENUE: {meta.get('venue','')} {meta.get('year','')}\n"
    body, total = [], len(head)
    for i, t in enumerate(pages(lib, pid), 1):
        chunk = f"\n[p.{i}]\n{t.strip()}\n"
        if total + len(chunk) > limit:
            body.append(f"\n[... truncated after p.{i-1} ...]\n")
            break
        body.append(chunk)
        total += len(chunk)
    if not body and meta.get("abstract"):
        body.append("\nABSTRACT:\n" + meta["abstract"])
    return head + "".join(body)


def _lang(cfg: dict) -> str:
    return cfg.get("answer_language") or "한국어"


def _sys(cfg: dict) -> str:
    return (f"You are a careful research colleague helping an AI/computer-vision researcher read a paper. "
            f"Answer in {_lang(cfg)}. Keep technical terms in English where natural (e.g. 'attention', "
            f"'quantization'), write math in LaTeX ($...$), and cite pages like [p.3] when you rely on "
            f"the text. Never invent numbers or claims that are not in the paper; say so if unsure.")


@dataclass
class Job:
    """One AI request: who answers, what we send, and what to do with the answer."""
    provider: str
    system: str
    messages: list[Msg]
    images: list[bytes] | None = None
    max_tokens: int = 4000
    finish: Callable[[str, str], Awaitable[Any] | Any] = lambda text, prov: {"text": text, "provider": prov}
    lock: str | None = None
    status: list[str] = field(default_factory=list)


def _provider_for(cfg: dict, feature: str, override: str | None = None) -> str:
    return override or cfg["features"].get(feature) or "codex"


async def _finish(job: Job, text: str) -> Any:
    r = job.finish(text, job.provider)
    return await r if asyncio.iscoroutine(r) else r


async def run_job(cfg: dict, job: Job) -> Any:
    async def go():
        text = await get_provider(cfg, job.provider).complete(job.system, job.messages, job.images, job.max_tokens)
        return await _finish(job, text)
    if job.lock:
        async with _lock(job.lock):
            return await go()
    return await go()


async def stream_job(cfg: dict, job: Job) -> AsyncIterator[dict]:
    """Yields {"t":"delta"|"status"}, then {"t":"done","result":...} (or {"t":"error"})."""
    lk = _lock(job.lock) if job.lock else None
    if lk:
        await lk.acquire()
    try:
        for s in job.status:
            yield {"t": "status", "text": s}
        parts: list[str] = []
        async for ev in get_provider(cfg, job.provider).stream(job.system, job.messages, job.images, job.max_tokens):
            if ev.get("t") == "delta":
                parts.append(ev["text"])
            yield ev
        text = "".join(parts).strip()
        if not text:
            raise ProviderError(f"{job.provider}: 빈 응답")
        yield {"t": "done", "result": await _finish(job, text)}
    finally:
        if lk:
            lk.release()


def _cache_finish(lib: Library, pid: str, name: str):
    def fin(text, prov):
        out = {"text": text, "provider": prov, "at": time.time()}
        lib.write_blob(pid, f"ai/{name}", out)
        return out
    return fin


def job_summary3(lib, cfg, pid) -> Job:
    return Job(_provider_for(cfg, "summary"), _sys(cfg), [Msg("user",
        "Write a 3-line summary so a researcher can decide whether to keep reading. Exactly three bullet "
        "lines starting with '- ', one sentence each:\n"
        "1) the research question or problem, 2) the approach, 3) the key conclusion or result (with the "
        "headline number if the paper gives one).\n"
        "If this is a survey/review or a purely theoretical paper, adapt the three lines to that kind of "
        "paper (e.g. scope / organizing framework / main takeaway). No preamble.\n\n" + paper_context(lib, pid))],
        finish=_cache_finish(lib, pid, "summary3"), lock=f"{pid}:summary3")


def job_summary(lib, cfg, pid) -> Job:
    return Job(_provider_for(cfg, "summary"), _sys(cfg), [Msg("user",
        "Write a structured summary of this paper in Markdown with these sections (use ### headings):\n"
        "문제 설정 / 핵심 아이디어 / 방법 / 실험과 결과 / 한계 / 기여.\n"
        "Explain what the paper claims and which analyses or experiments support each claim. Under '방법', "
        "explain the pipeline step by step and define important symbols. Under '실험과 결과', name datasets, "
        "baselines and the main numbers, and point to where they are shown (e.g. 'Table 2', 'Fig. 4', "
        "'§4.2') together with the page [p.N]. Be concrete and concise; skip filler.\n\n" + paper_context(lib, pid))],
        max_tokens=6000, finish=_cache_finish(lib, pid, "summary"), lock=f"{pid}:summary")


async def cached_or_run(lib, cfg, pid, name: str, force: bool, make_job) -> dict:
    if not force:
        c = lib.read_blob(pid, f"ai/{name}")
        if c:
            return c
    return await run_job(cfg, make_job(lib, cfg, pid))


async def summary3(lib, cfg, pid, force=False):
    return await cached_or_run(lib, cfg, pid, "summary3", force, job_summary3)


async def summary(lib, cfg, pid, force=False):
    return await cached_or_run(lib, cfg, pid, "summary", force, job_summary)


def _page_window(lib, pid, page: int | None, radius: int = 1) -> str:
    pg = pages(lib, pid)
    if not pg or not page:
        return ""
    lo, hi = max(1, page - radius), min(len(pg), page + radius)
    return "\n".join(f"[p.{i}]\n{pg[i-1]}" for i in range(lo, hi + 1))


def job_explain(lib, cfg, pid, text: str, page: int | None = None, image: bytes | None = None) -> Job:
    ctx = paper_context(lib, pid, limit=60_000)
    local = _page_window(lib, pid, page)
    prompt = (f"The reader selected this {'region (see image)' if image else 'passage'} on page {page or '?'}:\n"
              f"<<<\n{text}\n>>>\n\nExplain it so a researcher outside this sub-field understands it: what it "
              f"says, why it matters in this paper, and — if it is an equation, figure or table — what each "
              f"symbol/axis/column means. Be concise (under ~200 words unless an equation needs more).\n\n"
              f"NEARBY TEXT:\n{local}\n\nPAPER (for context):\n{ctx}")
    return Job(_provider_for(cfg, "explain"), _sys(cfg), [Msg("user", prompt)], images=[image] if image else None)


async def explain(lib, cfg, pid, text: str, page: int | None = None, image: bytes | None = None):
    return await run_job(cfg, job_explain(lib, cfg, pid, text, page, image))


def _translate_sys(cfg) -> str:
    target = cfg.get("translate_to") or "한국어"
    return (f"You are a professional translator of machine-learning papers into {target}. Translate faithfully, "
            f"keep established English terms in parentheses on first use (e.g. 양자화(quantization)), keep "
            f"LaTeX math, citation markers like [12] and model names unchanged. Output only the translation.")


def job_translate(lib, cfg, pid, text: str, page: int | None = None, finish=None) -> Job:
    local = _page_window(lib, pid, page, radius=0)
    prompt = f"Text to translate:\n<<<\n{text}\n>>>"
    if local:
        prompt += f"\n\n(Surrounding page text, for terminology only — do not translate it:)\n{local[:6000]}"
    j = Job(_provider_for(cfg, "translate"), _translate_sys(cfg), [Msg("user", prompt)])
    if finish:
        j.finish = finish
    return j


async def translate(lib, cfg, pid, text: str, page: int | None = None):
    return await run_job(cfg, job_translate(lib, cfg, pid, text, page))


def job_translate_page(lib, cfg, pid, page: int) -> Job:
    pg = pages(lib, pid)
    if not (1 <= page <= len(pg)):
        raise ValueError("페이지 범위를 벗어났습니다.")

    def fin(text, prov):
        store = lib.read_blob(pid, "ai/translate_pages", {}) or {}
        store[str(page)] = {"text": text, "provider": prov, "at": time.time()}
        lib.write_blob(pid, "ai/translate_pages", store)
        return store[str(page)]
    j = job_translate(lib, cfg, pid, pg[page - 1], None, fin)
    j.lock = f"{pid}:tp{page}"
    return j


def cached_page(lib, pid, page: int):
    return (lib.read_blob(pid, "ai/translate_pages", {}) or {}).get(str(page))


async def translate_page(lib, cfg, pid, page: int, force=False):
    if not force and (c := cached_page(lib, pid, page)):
        return c
    return await run_job(cfg, job_translate_page(lib, cfg, pid, page))


HL_CATS = ["contribution", "method", "result", "limitation"]


def job_highlights(lib, cfg, pid) -> Job:
    sys = ("You select key sentences from research papers. Respond with JSON only, shaped like "
           '{"highlights": [{"text": "...", "category": "contribution|method|result|limitation", "page": 3}]}.')
    prompt = ("Pick 8-14 sentences a researcher should not miss: main contributions, the core method, "
              "headline results, and stated limitations. Copy each sentence EXACTLY as it appears in the "
              "text below (same words and order; you may drop a trailing citation). Prefer sentences "
              "under 40 words. Include the page number from the [p.N] markers.\n\n" + paper_context(lib, pid))

    def fin(text, prov):
        out = {"items": _anchor(_parse_highlights(text), pages(lib, pid)), "provider": prov, "at": time.time()}
        lib.write_blob(pid, "ai/highlights", out)
        return out
    return Job(_provider_for(cfg, "highlights"), sys, [Msg("user", prompt)], finish=fin, lock=f"{pid}:highlights")


async def highlights(lib, cfg, pid, force=False):
    return await cached_or_run(lib, cfg, pid, "highlights", force, job_highlights)


def _parse_highlights(text: str) -> list[dict]:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return []
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return []
    out = []
    for h in data.get("highlights", []):
        t = str(h.get("text", "")).strip()
        if len(t) < 15:
            continue
        cat = h.get("category") if h.get("category") in HL_CATS else "method"
        out.append({"text": t, "category": cat, "page": h.get("page")})
    return out


def _squash(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _anchor(items: list[dict], pg: list[str]) -> list[dict]:
    """Keep only sentences that really occur in the paper; fix their page numbers."""
    sq = [_squash(p) for p in pg]
    out = []
    for h in items:
        key = _squash(h["text"])[:120]
        if len(key) < 12:
            continue
        hit = next((i + 1 for i, s in enumerate(sq) if key in s), None)
        if hit is None:  # try a shorter prefix (models sometimes trim the end)
            key2 = key[:60]
            hit = next((i + 1 for i, s in enumerate(sq) if key2 in s), None)
        if hit is not None:
            out.append({**h, "page": hit, "id": "h_" + uuid.uuid4().hex[:8]})
    return out


# ---------------- chat ----------------
def list_chats(lib, pid):
    return lib.read_blob(pid, "ai/chats", {"chats": []})["chats"]


def _save_chats(lib, pid, chats):
    lib.write_blob(pid, "ai/chats", {"chats": chats})


def new_chat(lib, pid, title="새 대화"):
    chats = list_chats(lib, pid)
    c = {"id": "c_" + uuid.uuid4().hex[:8], "title": title, "messages": [], "created_at": time.time()}
    chats.insert(0, c)
    _save_chats(lib, pid, chats)
    return c


def delete_chat(lib, pid, cid):
    _save_chats(lib, pid, [c for c in list_chats(lib, pid) if c["id"] != cid])


async def job_chat(lib, cfg, pid, cid: str, message: str, images: list[bytes] | None = None,
                   quote: str = "", page: int | None = None) -> Job:
    if not any(c["id"] == cid for c in list_chats(lib, pid)):
        raise KeyError(cid)
    meta = lib.get(pid)
    provider = _provider_for(cfg, "chat")
    routed = None
    j = cfg.get("jev", {})
    if j.get("enabled") and j.get("route_chat") and not images:
        try:
            routed = await jev.route(cfg, message, meta.get("title", ""))
            provider = j.get(routed) or provider
        except Exception:
            routed = None
    user_text = message
    if quote:
        user_text = f"(Selected text on p.{page or '?'}: \"{quote}\")\n\n{message}"
    history = [Msg(m["role"], m["content"]) for m in
               next(c for c in list_chats(lib, pid) if c["id"] == cid)["messages"][-12:]]
    system = _sys(cfg) + "\n\nThe full paper text follows. Use it to answer.\n\n" + paper_context(lib, pid)
    msgs = history + [Msg("user", user_text + ("\n\n(See the attached image of a region from the paper.)" if images else ""))]

    def fin(answer, prov):
        chats = list_chats(lib, pid)
        c = next(x for x in chats if x["id"] == cid)
        c["messages"].append({"role": "user", "content": user_text, "has_image": bool(images), "at": time.time()})
        c["messages"].append({"role": "assistant", "content": answer, "provider": prov,
                              "routed": routed, "at": time.time()})
        if c["title"] == "새 대화":
            c["title"] = message.strip().splitlines()[0][:40] or c["title"]
        _save_chats(lib, pid, chats)
        return c
    job = Job(provider, system, msgs, images=images, finish=fin, lock=f"{pid}:chat:{cid}")
    if routed:
        job.status.append(f"Jev: {'가벼운' if routed == 'light' else '강한'} 모델({provider})로 배정")
    return job


async def chat(lib, cfg, pid, cid, message, images=None, quote="", page=None):
    return await run_job(cfg, await job_chat(lib, cfg, pid, cid, message, images, quote, page))
