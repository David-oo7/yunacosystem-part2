"""Backend manzili bitta (Render) ekanini tekshiradi."""
from __future__ import annotations

from pathlib import Path

from core.config import config
from providers import yuna_backend_provider

ROOT = Path(__file__).resolve().parent.parent
RENDER_URL = "https://yuna-backend-suc3.onrender.com"


def test_provider_default_url_is_render():
    assert yuna_backend_provider.DEFAULT_BASE_URL == RENDER_URL


def test_config_default_url_is_render(monkeypatch):
    monkeypatch.delenv("YUNA_BACKEND_URL", raising=False)
    assert config.yuna_backend_url == RENDER_URL


def test_config_env_override(monkeypatch):
    monkeypatch.setenv("YUNA_BACKEND_URL", "https://example.test/")
    assert config.yuna_backend_url == "https://example.test"


def test_env_example_uses_render_url():
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert f"YUNA_BACKEND_URL={RENDER_URL}" in text
    assert "yuna-backend.vercel.app" not in text
