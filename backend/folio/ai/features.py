"""Reading features: 3-line summary, summary, explain, translate, chat, AI highlights."""
from __future__ import annotations

import asyncio
import json
import re
import time
import uuid

from ..pdftext import extract_pages
from ..storage import Library
from . import jev
from .providers import Msg, get_provider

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


async def _ask(cfg: dict, feature: str, system: str, user: str, images=None, provider: str | None = None,
               max_tokens: int = 4000) -> tuple[str, str]:
    name = provider or cfg["features"].get(feature) or "codex"
    prov = get_provider(cfg, name)
    text = await prov.complete(system, [Msg("user", user)], images=images, max_tokens=max_tokens)
    return text, name


async def cached(lib: Library, cfg: dict, pid: str, name: str, force: bool, make) -> dict:
    async with _lock(f"{pid}:{name}"):
        if not force:
            c = lib.read_blob(pid, f"ai/{name}")
            if c:
                return c
        out = await make()
        out["at"] = time.time()
        lib.write_blob(pid, f"ai/{name}", out)
        return out


async def summary3(lib, cfg, pid, force=False):
    async def make():
        text, prov = await _ask(cfg, "summary", _sys(cfg),
            "Summarize this paper in exactly three bullet lines (each starting with '- '):\n"
            "1) the problem/motivation, 2) the key idea or method, 3) the main result (with the headline "
            "number if the paper gives one). One sentence each, no preamble.\n\n" + paper_context(lib, pid))
        return {"text": text, "provider": prov}
    return await cached(lib, cfg, pid, "summary3", force, make)


async def summary(lib, cfg, pid, force=False):
    async def make():
        text, prov = await _ask(cfg, "summary", _sys(cfg),
            "Write a structured summary of this paper in Markdown with these sections (use ### headings):\n"
            "문제 설정 / 핵심 아이디어 / 방법 / 실험과 결과 / 한계 / 기여.\n"
            "Under '방법', explain the pipeline step by step and define important symbols. Under '실험과 "
            "결과', name datasets, baselines and the main numbers with page citations. Be concrete and "
            "concise; skip filler.\n\n" + paper_context(lib, pid), max_tokens=6000)
        return {"text": text, "provider": prov}
    return await cached(lib, cfg, pid, "summary", force, make)


def _page_window(lib, pid, page: int | None, radius: int = 1) -> str:
    pg = pages(lib, pid)
    if not pg or not page:
        return ""
    lo, hi = max(1, page - radius), min(len(pg), page + radius)
    return "\n".join(f"[p.{i}]\n{pg[i-1]}" for i in range(lo, hi + 1))


async def explain(lib, cfg, pid, text: str, page: int | None = None, image: bytes | None = None):
    ctx = paper_context(lib, pid, limit=60_000)
    local = _page_window(lib, pid, page)
    prompt = (f"The reader selected this {'region (see image)' if image else 'passage'} on page {page or '?'}:\n"
              f"<<<\n{text}\n>>>\n\nExplain it so a researcher outside this sub-field understands it: what it "
              f"says, why it matters in this paper, and — if it is an equation, figure or table — what each "
              f"symbol/axis/column means. Be concise (under ~200 words unless an equation needs more).\n\n"
              f"NEARBY TEXT:\n{local}\n\nPAPER (for context):\n{ctx}")
    out, prov = await _ask(cfg, "explain", _sys(cfg), prompt, images=[image] if image else None)
    return {"text": out, "provider": prov}


async def translate(lib, cfg, pid, text: str, page: int | None = None):
    target = cfg.get("translate_to") or "한국어"
    sys = (f"You are a professional translator of machine-learning papers into {target}. Translate faithfully, "
           f"keep established English terms in parentheses on first use (e.g. 양자화(quantization)), keep "
           f"LaTeX math, citation markers like [12] and model names unchanged. Output only the translation.")
    local = _page_window(lib, pid, page, radius=0)
    prompt = f"Text to translate:\n<<<\n{text}\n>>>"
    if local:
        prompt += f"\n\n(Surrounding page text, for terminology only — do not translate it:)\n{local[:6000]}"
    out, prov = await _ask(cfg, "translate", sys, prompt)
    return {"text": out, "provider": prov}


async def translate_page(lib, cfg, pid, page: int, force=False):
    async with _lock(f"{pid}:tp{page}"):
        store = lib.read_blob(pid, "ai/translate_pages", {}) or {}
        if not force and str(page) in store:
            return store[str(page)]
        pg = pages(lib, pid)
        if not (1 <= page <= len(pg)):
            raise ValueError("페이지 범위를 벗어났습니다.")
        res = await translate(lib, cfg, pid, pg[page - 1], None)
        store[str(page)] = res | {"at": time.time()}
        lib.write_blob(pid, "ai/translate_pages", store)
        return store[str(page)]


HL_CATS = ["contribution", "method", "result", "limitation"]


async def highlights(lib, cfg, pid, force=False):
    async def make():
        sys = ("You select key sentences from research papers. Respond with JSON only, shaped like "
               '{"highlights": [{"text": "...", "category": "contribution|method|result|limitation", "page": 3}]}.')
        prompt = ("Pick 8-14 sentences a researcher should not miss: main contributions, the core method, "
                  "headline results, and stated limitations. Copy each sentence EXACTLY as it appears in the "
                  "text below (same words and order; you may drop a trailing citation). Prefer sentences "
                  "under 40 words. Include the page number from the [p.N] markers.\n\n" + paper_context(lib, pid))
        text, prov = await _ask(cfg, "highlights", sys, prompt)
        items = _parse_highlights(text)
        return {"items": _anchor(items, pages(lib, pid)), "provider": prov}
    return await cached(lib, cfg, pid, "highlights", force, make)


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


async def chat(lib, cfg, pid, cid: str, message: str, images: list[bytes] | None = None,
               quote: str = "", page: int | None = None):
    async with _lock(f"{pid}:chat:{cid}"):
        chats = list_chats(lib, pid)
        c = next((x for x in chats if x["id"] == cid), None)
        if c is None:
            raise KeyError(cid)
        meta = lib.get(pid)
        provider = cfg["features"].get("chat") or "codex"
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
        history = [Msg(m["role"], m["content"]) for m in c["messages"][-12:]]
        system = _sys(cfg) + "\n\nThe full paper text follows. Use it to answer.\n\n" + paper_context(lib, pid)
        msgs = history + [Msg("user", user_text + ("\n\n(See the attached image of a region from the paper.)" if images else ""))]
        prov = get_provider(cfg, provider)
        answer = await prov.complete(system, msgs, images=images)
        c["messages"].append({"role": "user", "content": user_text, "has_image": bool(images), "at": time.time()})
        c["messages"].append({"role": "assistant", "content": answer, "provider": provider,
                              "routed": routed, "at": time.time()})
        if c["title"] == "새 대화":
            c["title"] = message.strip().splitlines()[0][:40] or c["title"]
        _save_chats(lib, pid, chats)
        return c
