"""Fetch a PDF from a user-typed address without letting the server reach private networks.

Every hop (the first request and each redirect) must resolve only to globally routable
addresses; redirects are followed by hand so each one is checked. The body is streamed with
a size cap and has to start like a PDF. arXiv abstract/HTML pages are turned into their PDF.

Known gap: the address is resolved for the check and again by the HTTP client, so a DNS answer
that changes in between (rebinding) is not caught. Snowlit only answers localhost or a token
holder, which keeps that window small.
"""
# Adapted from a colleague's private project (used with permission).
from __future__ import annotations

import asyncio
import ipaddress
import socket

import httpx

from .bib.resolver import find_arxiv_id
from .i18n import t as tr

LIMIT = 100 * 2**20  # bytes
HOPS = 5
_ARXIV_HOSTS = {"arxiv.org", "www.arxiv.org", "export.arxiv.org"}


class FetchError(ValueError):
    """Shown to the user as is."""


def target(raw: str) -> httpx.URL:
    """Validate an address and point arXiv pages at their PDF."""
    raw = (raw or "").strip()
    if len(raw) > 2048:
        raise FetchError(tr("fetch.tooLong"))
    try:
        url = httpx.URL(raw)
    except Exception:
        raise FetchError(tr("fetch.unparsable")) from None
    if url.scheme not in {"http", "https"} or not url.host:
        raise FetchError(tr("fetch.webOnly"))
    if url.userinfo:
        raise FetchError(tr("fetch.userinfo"))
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
        raise FetchError(tr("fetch.noHost", host=host)) from None
    private = [a for a in addrs if not ipaddress.ip_address(a).is_global]
    if not addrs or private:
        raise FetchError(tr("fetch.private"))


async def fetch_pdf(client: httpx.AsyncClient, raw_url: str) -> tuple[str, bytes]:
    """(address the PDF finally came from, its bytes)."""
    url = target(raw_url)
    for _hop in range(HOPS + 1):
        await check_public(url.host)
        request = client.build_request("GET", url, headers={"Accept": "application/pdf, */*;q=0.5"})
        try:
            response = await client.send(request, stream=True, follow_redirects=False)
        except httpx.HTTPError:
            raise FetchError(tr("fetch.connect")) from None
        async with _closing(response):
            if response.is_redirect:
                location = response.headers.get("location")
                if not location:
                    raise FetchError(tr("fetch.badRedirect"))
                url = target(str(url.join(location)))
                continue
            if response.status_code != 200:
                raise FetchError(tr("fetch.httpStatus", status=response.status_code))
            declared = response.headers.get("content-length", "")
            if declared.isdigit() and int(declared) > LIMIT:
                raise FetchError(tr("fetch.tooBig"))
            data = bytearray()
            try:
                async for part in response.aiter_bytes():
                    data.extend(part)
                    if len(data) > LIMIT:
                        raise FetchError(tr("fetch.tooBig"))
            except httpx.HTTPError:
                raise FetchError(tr("fetch.cutOff")) from None
        if not bytes(data[:1024]).lstrip().startswith(b"%PDF-") and b"%PDF-" not in data[:1024]:
            raise FetchError(tr("fetch.notPdf"))
        return str(url), bytes(data)
    raise FetchError(tr("fetch.tooManyRedirects"))


class _closing:
    def __init__(self, response: httpx.Response):
        self.response = response

    async def __aenter__(self):
        return self.response

    async def __aexit__(self, *exc):
        await self.response.aclose()
