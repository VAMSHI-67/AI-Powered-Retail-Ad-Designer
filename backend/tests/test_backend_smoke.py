import os
import pathlib
import pytest
from httpx import AsyncClient, ASGITransport
from PIL import Image

from backend.main import app, _rgba_color, _encode_image


@pytest.mark.asyncio
async def test_health_ok():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        resp = await ac.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data.get("status") == "ok"
    assert "sdxl_enabled" in data and "planner_enabled" in data and "rgba_parser" in data


def _tiny_data_uri(color=(255, 0, 0, 255), size=(2, 2)) -> str:
    img = Image.new("RGBA", size, color)
    return _encode_image(img)


@pytest.mark.asyncio
@pytest.mark.slow
async def test_generate_planner_fallback_ok():
    payload = {
        "packshot": _tiny_data_uri((255, 0, 0, 255)),
        "logo": _tiny_data_uri((255, 255, 255, 255)),
        "headline": "Test",
        "cta": "Shop now",
        "format": "1080x1080",
        "palette": ["#E31C5F", "#6E56CF", "#111111", "#FFFFFF"],
    }
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        resp = await ac.post("/api/layout/generate", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    candidates = data.get("candidates", [])
    assert 5 <= len(candidates) <= 10
    assert all(c.get("thumb") for c in candidates)


def test_rgba_parsing_ok():
    rgba = _rgba_color("rgba(0,0,0,0.2)")
    assert isinstance(rgba, tuple)
    assert len(rgba) == 4
    assert rgba[3] < 255


@pytest.mark.asyncio
@pytest.mark.slow
async def test_export_under_500kb():
    layout = {
        "version": "1.0",
        "canvas": {"width": 1080, "height": 1080, "background": {"type": "color", "value": "#111827"}},
        "layers": [
            {"id": "background", "type": "shape", "x": 0, "y": 0, "w": 1080, "h": 1080, "fill": "#111827", "shape": "rect"},
        ],
        "brand": {"palette": ["#E31C5F", "#6E56CF", "#FFFFFF"]},
        "guidance": {"safeMargins": 24},
    }
    payload = {"layout": layout, "assets": {}}
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        resp = await ac.post("/api/export/bundle", json=payload)
    assert resp.status_code == 200
    content = resp.content
    assert len(content) < 500_000


def test_no_model_dump_left():
    main_path = pathlib.Path(__file__).resolve().parent.parent / "main.py"
    txt = main_path.read_text(encoding="utf-8")
    assert ".model_dump(" not in txt
