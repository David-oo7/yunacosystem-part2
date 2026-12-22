"""Matn moslashtirish: normalizatsiya, sinonimlar, fuzzy o'xshashlik."""
from __future__ import annotations

import json
import re
from pathlib import Path

from core.text_normalize import normalize as _base_normalize, similarity, to_latin

BASE_DIR = Path(__file__).resolve().parent.parent
SYNONYMS_PATH = BASE_DIR / "knowledge" / "synonyms" / "synonyms.json"


def load_synonyms() -> dict[str, str]:
    try:
        data = json.loads(SYNONYMS_PATH.read_text(encoding="utf-8"))
        synonyms = data.get("synonyms", {})
        return {str(k).lower(): str(v).lower() for k, v in synonyms.items()}
    except (OSError, ValueError):
        return {}


def normalize(text: str, *, synonyms: bool = True) -> str:
    norm = _base_normalize(text)
    if not synonyms or not norm:
        return norm
    synonyms_map = load_synonyms()
    for word in sorted(synonyms_map, key=len, reverse=True):
        if word == synonyms_map[word]:
            continue
        norm = re.sub(rf"(?<!\w){re.escape(word)}(?!\w)", synonyms_map[word], norm)
    return re.sub(r"\s+", " ", norm).strip()


def raw_latin(text: str) -> str:
    """Tinish belgilarini saqlab, faqat lotin/kichik ko'rinishga keltiradi."""
    text = to_latin(text or "")
    text = text.replace("`", "'").replace("ʻ", "'").replace("ʼ", "'").replace("‘", "'").replace("’", "'")
    return re.sub(r"\s+", " ", text).strip()


def fuzzy(left: str, right: str) -> float:
    return similarity(normalize(left), normalize(right))


def phrase_in(phrase: str, text: str) -> bool:
    """Ibora normallashtirilgan matnda alohida so'zlar sifatida bormi."""
    norm = normalize(text)
    target = normalize(phrase)
    return bool(target) and f" {target} " in f" {norm} "
