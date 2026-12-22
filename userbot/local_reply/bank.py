"""Eski import yo'li: bank endi core/local_reply/bank.py da."""
from core.local_reply import bank as _core

Bank = _core.Bank
BANK_DIR = _core.DEFAULT_DIR
_CACHE = _core._CACHE


def _load(name: str) -> dict:
    return _core._load(name)


def variants(intent: str, lang: str = "uz") -> list[str]:
    return _core.variants(intent, lang)


def custom_reply(text: str):
    return _core.custom_reply(text)


def clear_cache() -> None:
    _core.clear_cache()
