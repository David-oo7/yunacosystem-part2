"""Javob banki: `userbot/local_replies/*.json` fayllaridan yuklanadi."""
from __future__ import annotations

import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

BANK_DIR = Path(__file__).resolve().parent.parent / "local_replies"
_CACHE: dict[str, dict] = {}


def _load(name: str) -> dict:
    if name in _CACHE:
        return _CACHE[name]
    path = BANK_DIR / name
    data: dict = {}
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle) or {}
    except FileNotFoundError:
        logger.info("Lokal javob banki topilmadi: %s", path)
    except (OSError, ValueError):
        logger.warning("Lokal javob banki o'qilmadi: %s", path)
        data = {}
    _CACHE[name] = data
    return data


def variants(intent: str, lang: str = "uz") -> list[str]:
    """Niyat bo'yicha javob variantlari (til fayli, keyin o'zbekcha)."""
    for name in (f"{lang}.json", "uz.json"):
        data = _load(name)
        items = data.get(intent)
        if items:
            return [str(item) for item in items]
    return []


def custom_reply(text: str) -> tuple[str, str] | None:
    """Egasi qo'shgan savol-javob (custom.json)."""
    data = _load("custom.json")
    norm = (text or "").strip().lower()
    for key, answer in (data or {}).items():
        if key and key.lower() in norm:
            return key, str(answer)
    return None


def clear_cache() -> None:
    _CACHE.clear()
