import asyncio

import httpx
import pytest

from snowlit import netfetch, service
from snowlit.storage import Library
from tests.test_core import make_pdf

PDF = make_pdf()


def run(c):
    return asyncio.run(c)


@pytest.fixture
def dns(monkeypatch):
    table = {"papers.example.org": {"93.184.216.34"}, "evil.example.org": {"93.184.216.35"},
             "intranet.local": {"10.0.0.5"}, "meta.example.org": {"169.254.169.254"},
             "mixed.example.org": {"93.184.216.36", "127.0.0.1"}}

    async def resolve(host):
        if host in table:
            return table[host]
        try:  # IP literals resolve to themselves
            import ipaddress
            ipaddress.ip_address(host)
            return {host}
        except ValueError:
            raise OSError("nxdomain")
    monkeypatch.setattr(netfetch, "_addresses", resolve)
    return table


def client(routes):
    seen = []

    def handler(req):
        seen.append(str(req.url))
        v = routes.get(str(req.url))
        if v is None:
            return httpx.Response(404)
        return v
    c = httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=True)
    c.seen = seen
    return c


def test_public_pdf_and_arxiv_rewrite(dns):
    c = client({"https://papers.example.org/a.pdf": httpx.Response(200, content=PDF),
                "https://arxiv.org/pdf/2408.00714": httpx.Response(200, content=PDF)})
    dns["arxiv.org"] = {"151.101.3.42"}
    assert run(netfetch.fetch_pdf(c, "https://papers.example.org/a.pdf#page=2"))[1] == PDF
    url, _ = run(netfetch.fetch_pdf(c, "https://arxiv.org/abs/2408.00714/"))
    assert url == "https://arxiv.org/pdf/2408.00714"


@pytest.mark.parametrize("url", ["http://127.0.0.1:8765/api/settings", "http://intranet.local/x.pdf",
                                 "http://meta.example.org/latest/meta-data", "http://[::1]/x.pdf",
                                 "http://mixed.example.org/x.pdf", "file:///etc/passwd",
                                 "http://user:pw@papers.example.org/a.pdf", "http://nosuch.example/x.pdf"])
def test_rejects_private_and_odd_addresses(dns, url):
    c = client({})
    with pytest.raises(ValueError):
        run(netfetch.fetch_pdf(c, url))
    assert c.seen == []  # nothing was requested


def test_redirect_into_private_network_is_blocked(dns):
    c = client({"https://evil.example.org/r": httpx.Response(302, headers={"location": "http://10.0.0.5/secret.pdf"})})
    with pytest.raises(ValueError, match="내부 네트워크"):
        run(netfetch.fetch_pdf(c, "https://evil.example.org/r"))
    assert c.seen == ["https://evil.example.org/r"]  # the private target was never fetched
    ok = client({"https://evil.example.org/r": httpx.Response(301, headers={"location": "/a.pdf"}),
                 "https://evil.example.org/a.pdf": httpx.Response(200, content=PDF)})
    assert run(netfetch.fetch_pdf(ok, "https://evil.example.org/r"))[0] == "https://evil.example.org/a.pdf"


def test_not_pdf_too_big_and_http_errors(dns, monkeypatch):
    c = client({"https://papers.example.org/page": httpx.Response(200, text="<html>login</html>"),
                "https://papers.example.org/big.pdf": httpx.Response(200, content=b"%PDF-" + b"0" * 2000),
                "https://papers.example.org/gone.pdf": httpx.Response(403)})
    with pytest.raises(ValueError, match="PDF가 아닙니다"):
        run(netfetch.fetch_pdf(c, "https://papers.example.org/page"))
    monkeypatch.setattr(netfetch, "LIMIT", 1000)
    with pytest.raises(ValueError, match="100MB"):
        run(netfetch.fetch_pdf(c, "https://papers.example.org/big.pdf"))
    with pytest.raises(ValueError, match="HTTP 403"):
        run(netfetch.fetch_pdf(c, "https://papers.example.org/gone.pdf"))


def test_import_query_uses_the_safe_fetch(dns, tmp_path):
    L = Library(tmp_path)
    cfg = {"citekey_pattern": "{auth}{year}{title}", "protect_title": True, "jev": {"enabled": False}}
    with pytest.raises(ValueError, match="내부 네트워크"):
        run(service.import_query(L, cfg, "http://127.0.0.1:24817/api/settings", None, client=client({})))
    assert L.papers() == []
