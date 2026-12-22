"""Javob banki: JSON fayllardan yuklanadi (userbot va kompanion banklari)."""
from __future__ import annotations

import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DEFAULT_DIR = BASE_DIR / "userbot" / "local_replies"
COMPANION_DIR = BASE_DIR / "companion_desktop" / "local_replies"


class Bank:
    """Bitta papkadagi javob banki (til fayllari + custom.json)."""

    def __init__(self, directory: Path | str = DEFAULT_DIR):
        self.directory = Path(directory)
        self._cache: dict[str, dict] = {}

    def _load(self, name: str) -> dict:
        if name in self._cache:
            return self._cache[name]
        path = self.directory / name
        data: dict = {}
        try:
            with open(path, "r", encoding="utf-8") as handle:
                data = json.load(handle) or {}
        except FileNotFoundError:
            logger.info("Lokal javob banki topilmadi: %s", path)
        except (OSError, ValueError):
            logger.warning("Lokal javob banki o'qilmadi: %s", path)
            data = {}
        self._cache[name] = data
        return data

    def variants(self, intent: str, lang: str = "uz", fallback: bool = True) -> list[str]:
        """Niyat bo'yicha javob variantlari (til fayli, keyin o'zbekcha)."""
        names = [f"{lang}.json"]
        if fallback and lang != "uz":
            names.append("uz.json")
        for name in names:
            data = self._load(name)
            items = data.get(intent)
            if items:
                return [str(item) for item in items]
        return []

    def custom_reply(self, text: str) -> tuple[str, str] | None:
        """Egasi qo'shgan savol-javob (custom.json)."""
        data = self._load("custom.json")
        norm = (text or "").strip().lower()
        for key, answer in (data or {}).items():
            if key and key.lower() in norm:
                return key, str(answer)
        return None

    def clear_cache(self) -> None:
        self._cache.clear()


_default = Bank(DEFAULT_DIR)
_CACHE = _default._cache


def _load(name: str) -> dict:
    return _default._load(name)


def variants(intent: str, lang: str = "uz", fallback: bool = True) -> list[str]:
    return _default.variants(intent, lang, fallback=fallback)


def custom_reply(text: str) -> tuple[str, str] | None:
    return _default.custom_reply(text)


def clear_cache() -> None:
    _default.clear_cache()
