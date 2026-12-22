"""Matnni tayyorlash: bir xil niyat har xil yozuvda ham topilsin."""
from __future__ import annotations

import re

from userbot.chat_state import normalize as _base_normalize

_CYRILLIC_RE = re.compile(r"[а-яёўқғҳ]")

# Ingliz va o'zbek tilini ajratish uchun marker so'zlar.
_EN_MARKERS = frozenset({
    "hello", "hi", "hey", "thanks", "thank", "please", "good", "morning",
    "evening", "night", "how", "are", "you", "what", "why", "who", "when",
    "where", "sorry", "yes", "bye", "goodbye", "help", "fine", "great",
    "nice", "see", "later", "love", "sad", "tired", "happy", "bored",
    "joke", "funny", "really", "wow", "the", "is", "my", "your", "and",
    "appreciate", "welcome", "congrats", "about", "doing", "today", "again",
    "understand", "mean", "repeat", "explain", "waiting", "answer",
})
_UZ_MARKERS = frozenset({
    "salom", "assalom", "assalomu", "alaykum", "xayrli", "rahmat", "qalay",
    "qalaysan", "qalaysiz", "yaxshi", "xayr", "nima", "qanday", "sen", "siz",
    "mening", "bugun", "ertaga", "yordam", "kechir", "mayli", "yo'q", "bilan",
    "uchun", "bu", "shu", "kimsan", "qayerda", "qachon", "salomat",
    "tashakkur", "uzr", "xo'p", "gap", "ishlar", "ahvol", "kayfiyat",
})


def normalize(text: str) -> str:
    """Kichik harf, birlashtirilgan apostrof, takroriy harflar qisqartirilgan."""
    return _base_normalize(text)


def detect_language(text: str) -> str:
    """Tilni aniqlaydi: 'ru' (kirill), 'en' (ingliz markerlari), aks holda 'uz'."""
    value = text or ""
    cyrillic = len(_CYRILLIC_RE.findall(value.lower()))
    letters = len(re.findall(r"[^\W\d_]", value))
    if letters and cyrillic / letters > 0.4:
        return "ru"
    words = set(normalize(value).split())
    en_hits = len(words & _EN_MARKERS)
    uz_hits = len(words & _UZ_MARKERS)
    if en_hits and en_hits > uz_hits:
        return "en"
    return "uz"
