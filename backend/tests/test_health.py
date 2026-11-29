import asyncio
import httpx

from backend.app.main import app


async def _get(path: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.get(path)


def test_health_returns_ok():
    response = asyncio.run(_get("/api/health"))
    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_root_serves_html():
    response = asyncio.run(_get("/"))
    assert response.status_code == 200
    assert "AI Game Master" in response.text
    assert "/static/app.js" in response.text


def test_static_assets_served():
    css = asyncio.run(_get("/static/style.css"))
    js = asyncio.run(_get("/static/app.js"))
    assert css.status_code == 200
    assert js.status_code == 200
