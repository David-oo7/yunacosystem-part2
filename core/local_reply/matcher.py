"""O'xshashlik qidirish: rapidfuzz bo'lsa u, aks holda stdlib difflib."""
from __future__ import annotations

from difflib import SequenceMatcher

try:  # rapidfuzz yengil, lekin majburiy emas
    from rapidfuzz import fuzz as _fuzz
except Exception:  # noqa: BLE001 - kutubxona bo'lmasa difflib ishlaydi
    _fuzz = None


def similarity(left: str, right: str) -> float:
    """0.0 - 1.0 oralig'idagi o'xshashlik."""
    if not left or not right:
        return 0.0
    if _fuzz is not None:
        return float(_fuzz.ratio(left, right)) / 100.0
    return SequenceMatcher(None, left, right).ratio()


def best_match(text: str, phrases) -> tuple[str, float]:
    """Eng o'xshash ibora va uning bahosi."""
    best, score = "", 0.0
    for phrase in phrases:
        current = similarity(text, phrase)
        if current > score:
            best, score = phrase, current
    return best, score
