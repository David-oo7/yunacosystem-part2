"""Cloud/server rejimda yuna_backend aylanma himoyasi testlari."""
from __future__ import annotations

import logging
import os
from contextlib import contextmanager
from unittest.mock import MagicMock, patch

from core import config as config_module
from core.config import config
from providers import factory

_ENV_KEYS = (
    "YUNA_CLOUD_MODE",
    "AELIRA_ROLE",
    "YUNA_ACTIVE_PROVIDER",
    "VERCEL",
)


@contextmanager
def _env(**values):
    old = {key: os.environ.get(key) for key in _ENV_KEYS}
    for key in _ENV_KEYS:
        os.environ.pop(key, None)
    os.environ.update({key: str(value) for key, value in values.items()})
    try:
        yield
    finally:
        for key, value in old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def test_cloud_mode_ignores_yuna_backend_and_logs(monkeypatch, caplog):
    monkeypatch.setattr(config_module, "_loop_guard_warned", False)
    with _env(YUNA_CLOUD_MODE="1", YUNA_ACTIVE_PROVIDER="yuna_backend"):
        with caplog.at_level(logging.WARNING):
            assert config.active_provider == "openrouter"
        assert config.provider_guard_active is True
    assert "yuna_backend o'chirildi" in caplog.text


def test_cloud_mode_guard_uses_config_yaml_value(monkeypatch):
    monkeypatch.setattr(config_module, "_loop_guard_warned", True)
    with _env(YUNA_CLOUD_MODE="1", AELIRA_ROLE="hub"):
        with patch.dict(config._data, {"active_provider": "yuna_backend"}, clear=False):
            assert config.active_provider == "openrouter"
            assert config.provider_guard_active is True


def test_server_role_ignores_yuna_backend(monkeypatch):
    monkeypatch.setattr(config_module, "_loop_guard_warned", True)
    with _env(AELIRA_ROLE="server", YUNA_ACTIVE_PROVIDER="yuna_backend"):
        with patch.object(config, "role", "server"):
            assert config.active_provider == "openrouter"
            assert config.provider_guard_active is True


def test_local_hub_keeps_yuna_backend():
    with _env(YUNA_CLOUD_MODE="0", AELIRA_ROLE="hub", YUNA_ACTIVE_PROVIDER="yuna_backend"):
        assert config.active_provider == "yuna_backend"
        assert config.provider_guard_active is False


def test_userbot_worker_still_uses_backend_locally():
    """Userbot (cloud_mode=0) backendga murojaat qilishi kerak."""
    sentinel = object()
    make = MagicMock(return_value=sentinel)
    with _env(YUNA_CLOUD_MODE="0", AELIRA_ROLE="hub", YUNA_ACTIVE_PROVIDER="yuna_backend"):
        factory.clear_provider_cache()
        try:
            with patch.dict(factory._BUILDERS, {"yuna_backend": make}):
                assert factory.get_active_provider() is sentinel
            make.assert_called_once()
        finally:
            factory.clear_provider_cache()


def test_cloud_factory_does_not_build_yuna_backend(monkeypatch):
    monkeypatch.setattr(config_module, "_loop_guard_warned", True)
    sentinel = object()
    make_backend = MagicMock()
    with _env(YUNA_CLOUD_MODE="1", YUNA_ACTIVE_PROVIDER="yuna_backend"):
        factory.clear_provider_cache()
        try:
            with patch.dict(factory._BUILDERS, {
                "openrouter-router": lambda: sentinel,
                "yuna_backend": make_backend,
            }):
                assert factory.get_active_provider() is sentinel
            make_backend.assert_not_called()
        finally:
            factory.clear_provider_cache()
