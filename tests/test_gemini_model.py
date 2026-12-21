"""Gemini model nomi va 404 xatosida zanjirning davom etishini tekshiradi."""
from __future__ import annotations

import logging
from pathlib import Path
from unittest.mock import MagicMock, patch

from core.config import DEFAULT_GEMINI_MODEL, config
from providers import vision

ROOT = Path(__file__).resolve().parent.parent


def test_default_gemini_model_is_current():
    assert DEFAULT_GEMINI_MODEL == "gemini-3.5-flash-lite"
    with patch.object(config, "_data", {}):
        assert config.gemini_model == "gemini-3.5-flash-lite"


def test_env_example_vision_model_is_current():
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert "VISION_MODEL=gemini-3.5-flash-lite" in text
    assert "gemini-2.5" not in text


def test_model_not_found_falls_back_and_logs(caplog):
    broken = MagicMock()
    broken.describe_image.side_effect = RuntimeError(
        "Error code: 404 - models/gemini-2.5-flash is not found"
    )
    working = MagicMock()
    working.describe_image.return_value = "Rasmda olma bor."
    with patch.object(vision, "_vision_providers", return_value=[broken, working]):
        with caplog.at_level(logging.WARNING):
            text = vision.describe(b"jpeg", "nima bu?")
    assert text == "Rasmda olma bor."
    assert "Vision model ishlamadi" in caplog.text
    working.describe_image.assert_called_once()
