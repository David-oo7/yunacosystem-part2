"""Yuna Skydive sozlamalari (.env faylidan o'qiladi).

Kalitlar hech qachon kodga yozilmaydi - faqat muhitdan yoki `.env` dan olinadi.
Qiymatlar tekshiriladi: noto'g'ri tur yoki manfiy son bo'lsa `ConfigError`.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / ".env"

DEFAULT_MODEL = "gemini-3.5-flash-lite"

_TRUE_VALUES = {"1", "true", "yes", "ha", "on", "y"}
_FALSE_VALUES = {"0", "false", "no", "yo'q", "yoq", "off", "n", ""}


class ConfigError(Exception):
    """Sozlama xatosi - foydalanuvchiga tushunarli o'zbekcha matn bilan."""


def load_dotenv_once() -> None:
    """Loyiha `.env` faylini bir marta yuklaydi (mavjud env'ni o'zgartirmaydi)."""
    try:
        from dotenv import load_dotenv

        if ENV_PATH.exists():
            load_dotenv(ENV_PATH, override=False)
    except Exception:  # noqa: BLE001 - dotenv bo'lmasa ham env ishlaydi
        pass


@dataclass
class SkydiveConfig:
    gemini_api_key: str = ""
    model: str = DEFAULT_MODEL
    max_steps: int = 40
    step_delay: float = 0.8
    mouse_speed: float = 0.4
    stop_hotkey: str = "ctrl+alt+q"
    reopen_hotkey: str = "ctrl+alt+s"
    dry_run: bool = False
    require_confirm: bool = True
    max_image_side: int = 1280
    user_note: str = ""
    monitor: int = 1
    debug_screenshots: bool = False
    confirm_timeout: float = 60.0
    voice_enabled: bool = False
    voice_hotkey: str = "ctrl+alt+v"
    voice_language: str = "uz"
    log_dir: Path = field(default_factory=lambda: BASE_DIR / "logs")


def _raw(env: Mapping[str, str] | None, key: str, default: str = "") -> str:
    if env is not None:
        value = env.get(key, default)
    else:
        value = os.getenv(key, default)
    if value is None:
        return default
    return str(value).strip()


def _get_bool(env: Mapping[str, str] | None, key: str, default: bool) -> bool:
    raw = _raw(env, key, "1" if default else "0").lower()
    if raw in _TRUE_VALUES:
        return True
    if raw in _FALSE_VALUES:
        return False
    raise ConfigError(
        f"⚠️ {key} qiymati noto'g'ri: «{raw}». true yoki false yozing."
    )


def _get_int(
    env: Mapping[str, str] | None,
    key: str,
    default: int,
    minimum: int = 0,
) -> int:
    raw = _raw(env, key, str(default))
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(
            f"⚠️ {key} butun son bo'lishi kerak, hozir: «{raw}»."
        ) from exc
    if value < minimum:
        raise ConfigError(
            f"⚠️ {key} manfiy yoki juda kichik: {value}. Kamida {minimum} bo'lsin."
        )
    return value


def _get_float(
    env: Mapping[str, str] | None,
    key: str,
    default: float,
    minimum: float = 0.0,
    maximum: float | None = None,
) -> float:
    raw = _raw(env, key, str(default))
    try:
        value = float(raw.replace(",", "."))
    except ValueError as exc:
        raise ConfigError(
            f"⚠️ {key} son bo'lishi kerak, hozir: «{raw}»."
        ) from exc
    if value < minimum:
        raise ConfigError(
            f"⚠️ {key} manfiy yoki juda kichik: {value}. Kamida {minimum} bo'lsin."
        )
    if maximum is not None and value > maximum:
        raise ConfigError(
            f"⚠️ {key} juda katta: {value}. Ko'pi bilan {maximum} bo'lsin."
        )
    return value


def from_env(env: Mapping[str, str] | None = None) -> SkydiveConfig:
    """Sozlamalarni muhitdan (yoki berilgan lug'atdan) yig'adi."""
    if env is None:
        load_dotenv_once()
    return SkydiveConfig(
        gemini_api_key=_raw(env, "GEMINI_API_KEY"),
        model=_raw(env, "SKYDIVE_MODEL", DEFAULT_MODEL) or DEFAULT_MODEL,
        max_steps=_get_int(env, "SKYDIVE_MAX_STEPS", 40, minimum=1),
        step_delay=_get_float(env, "SKYDIVE_STEP_DELAY", 0.8, maximum=30.0),
        mouse_speed=_get_float(env, "SKYDIVE_MOUSE_SPEED", 0.4, maximum=10.0),
        stop_hotkey=_raw(env, "SKYDIVE_STOP_HOTKEY", "ctrl+alt+q") or "ctrl+alt+q",
        reopen_hotkey=_raw(env, "SKYDIVE_REOPEN_HOTKEY", "ctrl+alt+s")
        or "ctrl+alt+s",
        dry_run=_get_bool(env, "SKYDIVE_DRY_RUN", False),
        require_confirm=_get_bool(env, "SKYDIVE_REQUIRE_CONFIRM", True),
        max_image_side=_get_int(env, "SKYDIVE_MAX_IMAGE_SIDE", 1280, minimum=100),
        user_note=_raw(env, "SKYDIVE_USER_NOTE"),
        monitor=_get_int(env, "SKYDIVE_MONITOR", 1, minimum=0),
        debug_screenshots=_get_bool(env, "SKYDIVE_DEBUG_SCREENSHOTS", False),
        confirm_timeout=_get_float(
            env, "SKYDIVE_CONFIRM_TIMEOUT", 60.0, minimum=0.1, maximum=600.0
        ),
        voice_enabled=_get_bool(env, "SKYDIVE_VOICE", False),
        voice_hotkey=_raw(env, "SKYDIVE_VOICE_HOTKEY", "ctrl+alt+v")
        or "ctrl+alt+v",
        voice_language=_raw(env, "SKYDIVE_VOICE_LANGUAGE", "uz") or "uz",
    )


def load_config(
    require_api_key: bool = True,
    *,
    env: Mapping[str, str] | None = None,
    **overrides,
) -> SkydiveConfig:
    """Sozlamani yuklaydi va tekshiradi.

    `dry_run=True` bo'lsa API kalit talab qilinmaydi (harakat bajarilmaydi).
    """
    cfg = from_env(env)
    for key, value in overrides.items():
        if not hasattr(cfg, key):
            raise ConfigError(f"⚠️ Noma'lum sozlama: {key}")
        setattr(cfg, key, value)
    if not cfg.dry_run and require_api_key and not cfg.gemini_api_key:
        raise ConfigError(
            "⚠️ GEMINI_API_KEY topilmadi. .env fayliga GEMINI_API_KEY=... qo'shing "
            "(kalit: https://aistudio.google.com/apikey)."
        )
    return cfg
