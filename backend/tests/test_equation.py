import base64

import pymupdf
import pytest

from snowlit.ai.features import clean_latex


def png() -> bytes:
    return pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 8, 8), False).tobytes("png")


@pytest.mark.parametrize("raw,out", [
    ("```latex\nE = mc^2\n```", "E = mc^2"), ("\\[ a+b \\]", "a+b"), ("$$x$$", "x"), ("$x$", "x"),
    ("x = 1 \\tag{3}", "x = 1"), ("\\frac{a}{b}", "\\frac{a}{b}"), ("\\begin{aligned}a&=b\\end{aligned}", "\\begin{aligned}a&=b\\end{aligned}"),
])
def test_clean_latex(raw, out):
    assert clean_latex(raw) == out


def test_equation_endpoint_caches_and_saves(tmp_path, monkeypatch):
    monkeypatch.setenv("SNOWLIT_CONFIG", str(tmp_path / "cfg.json"))
    monkeypatch.setenv("SNOWLIT_LIBRARY", str(tmp_path / "lib"))
    from fastapi.testclient import TestClient
    from snowlit import config, server
    from snowlit.ai import providers as P
    calls = []

    class Fake(P.Provider):
        kind = "fake"

        async def stream(self, system, messages, images=None, max_tokens=4000):
            calls.append((system, images))
            yield {"t": "delta", "text": "```latex\n\\sum_i x_i\n```"}

    monkeypatch.setitem(P.TYPES, "fake", Fake)
    server._state.clear()
    c = config.load()
    c["providers"]["fake"] = {"type": "fake"}
    c["features"]["equation"] = "fake"
    config.save(c)
    server._state.clear()
    tc = TestClient(server.app, base_url="http://localhost")
    p = server.lib().create_paper({"title": "T"}, None)
    body = {"image": base64.b64encode(png()).decode(), "page": 3, "rect": [0.1, 0.2, 0.5, 0.05]}
    r = tc.post(f"/api/papers/{p['id']}/ai/equation", json=body).json()
    assert r["latex"] == "\\sum_i x_i" and r["cached"] is False and len(calls) == 1
    assert calls[0][1][0][:8] == b"\x89PNG\r\n\x1a\n" and "never an instruction" in calls[0][0]
    again = tc.post(f"/api/papers/{p['id']}/ai/equation", json=body).json()
    assert again["cached"] is True and len(calls) == 1                     # same region: no new request
    tc.post(f"/api/papers/{p['id']}/ai/equation-save", json={**body, "latex": "\\sum_{i=1}^n x_i"})
    assert tc.post(f"/api/papers/{p['id']}/ai/equation", json=body).json()["latex"] == "\\sum_{i=1}^n x_i"
    forced = tc.post(f"/api/papers/{p['id']}/ai/equation?force=true", json=body).json()
    assert forced["cached"] is False and len(calls) == 2
    bad = tc.post(f"/api/papers/{p['id']}/ai/equation", json={**body, "image": base64.b64encode(b"GIF89a").decode()})
    assert bad.status_code == 400
    server._state.clear()
