"""Fetch a PDF from a user-typed address without letting the server reach private networks.

Every hop (the first request and each redirect) must resolve only to globally routable
addresses; redirects are followed by hand so each one is checked. The body is streamed with
a size cap and has to start like a PDF. arXiv abstract/HTML pages are turned into their PDF.

Known gap: the address is resolved for the check and again by the HTTP client, so a DNS answer
that changes in between (rebinding) is not caught. Folio only answers localhost or a token
holder, which keeps that window small.
"""
# Adapted from a colleague's private project (used with permission).
from __future__ import annotations

import asyncio
import ipaddress
import socket

import httpx

from .bib.resolver import find_arxiv_id

LIMIT = 100 * 2**20  # bytes
HOPS = 5
_ARXIV_HOSTS = {"arxiv.org", "www.arxiv.org", "export.arxiv.org"}


class FetchError(ValueError):
    """Shown to the user as is."""


def target(raw: str) -> httpx.URL:
    """Validate an address and point arXiv pages at their PDF."""
    raw = (raw or "").strip()
    if len(raw) > 2048:
        raise FetchError("주소가 너무 깁니다.")
    try:
        url = httpx.URL(raw)
    except Exception:
        raise FetchError("주소를 해석할 수 없습니다.") from None
    if url.scheme not in {"http", "https"} or not url.host:
        raise FetchError("웹 주소(http/https)만 가져올 수 있습니다.")
    if url.userinfo:
        raise FetchError("아이디·비밀번호가 들어 있는 주소는 쓸 수 없습니다.")
    if url.host in _ARXIV_HOSTS and not url.path.startswith("/pdf/"):
        aid = find_arxiv_id(url.path)
        if aid:
            return httpx.URL(f"https://arxiv.org/pdf/{aid}")
    return url.copy_with(fragment=None)


async def _addresses(host: str) -> set[str]:
    loop = asyncio.get_running_loop()
    found = await loop.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    return {sockaddr[0].partition("%")[0] for *_, sockaddr in found}


async def check_public(host: str) -> None:
    try:
        addrs = await _addresses(host)
    except OSError:
        raise FetchError(f"{host} 를 찾을 수 없습니다.") from None
    private = [a for a in addrs if not ipaddress.ip_address(a).is_global]
    if not addrs or private:
        raise FetchError("이 주소는 내부 네트워크를 가리켜서 가져올 수 없습니다. PDF 파일을 직접 올려 주세요.")


async def fetch_pdf(client: httpx.AsyncClient, raw_url: str) -> tuple[str, bytes]:
    """(address the PDF finally came from, its bytes)."""
    url = target(raw_url)
    for _hop in range(HOPS + 1):
        await check_public(url.host)
        request = client.build_request("GET", url, headers={"Accept": "application/pdf, */*;q=0.5"})
        try:
            response = await client.send(request, stream=True, follow_redirects=False)
        except httpx.HTTPError:
            raise FetchError("주소에 연결하지 못했습니다.") from None
        async with _closing(response):
            if response.is_redirect:
                location = response.headers.get("location")
                if not location:
                    raise FetchError("잘못된 리디렉션 응답입니다.")
                url = target(str(url.join(location)))
                continue
            if response.status_code != 200:
                raise FetchError(f"서버가 PDF를 주지 않았습니다 (HTTP {response.status_code}). "
                                 "내려받아서 직접 올려 주세요.")
            declared = response.headers.get("content-length", "")
            if declared.isdigit() and int(declared) > LIMIT:
                raise FetchError("100MB가 넘는 PDF는 가져올 수 없습니다.")
            data = bytearray()
            try:
                async for part in response.aiter_bytes():
                    data.extend(part)
                    if len(data) > LIMIT:
                        raise FetchError("100MB가 넘는 PDF는 가져올 수 없습니다.")
            except httpx.HTTPError:
                raise FetchError("받는 도중 연결이 끊겼습니다.") from None
        if not bytes(data[:1024]).lstrip().startswith(b"%PDF-") and b"%PDF-" not in data[:1024]:
            raise FetchError("받은 내용이 PDF가 아닙니다. 로그인이 필요한 사이트라면 확장 프로그램이나 파일 올리기를 쓰세요.")
        return str(url), bytes(data)
    raise FetchError("리디렉션이 너무 많습니다.")


class _closing:
    def __init__(self, response: httpx.Response):
        self.response = response

    async def __aenter__(self):
        return self.response

    async def __aexit__(self, *exc):
        await self.response.aclose()
