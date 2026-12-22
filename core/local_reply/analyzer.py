"""Message Analyzer: matnni tahlil qiladi (til, tur, uslub, vaqt).

LRN rejasining 5-bo'limi: Message Analyzer komponenti.
Tarmoqqa chiqmaydi va AI'siz ishlaydi.
"""
from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass

from core.local_reply.normalize import detect_language, normalize

_EMOJI_RE = re.compile(
    "[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F\u2764]"
)
_INFORMAL_WORDS = frozenset({
    "sen", "senga", "seni", "sening", "senda", "senchi", "san",
    "qalesan", "qalaysan", "qandaysan", "yaxshimisan", "o'zing", "o'zingni",
    "qilyapsan", "berasan", "yozasan", "bolasan", "ayt", "ber", "keldin",
})
_FORMAL_WORDS = frozenset({
    "siz", "sizga", "sizni", "sizning", "sizda", "sizchi",
    "qalaysiz", "qandaysiz", "yaxshimisiz", "o'zingiz", "o'zingizni",
    "qilyapsiz", "berasiz", "yozasiz", "bolasiz", "ayting", "bering",
})
_GREETING_RE = re.compile(
    r"^(?:salom|assalomu?\s+alaykum|assalom|xayrli\s+(?:tong|kun|kech|tun)|"
    r"hello|hi|hey|privet|zdravstvuyte|dobroe\s+utro)\b",
    re.I,
)
_TZ_OFFSET_RE = re.compile(r"^UTC\s*([+-])\s*(\d{1,2})$", re.I)


@dataclass(frozen=True)
class MessageAnalysis:
    """Bitta xabar tahlili natijasi."""

    raw: str
    norm: str
    lang: str
    lang_confidence: str  # high | low
    message_type: str  # greeting | question | statement | emoji | empty
    words: int
    chars: int
    has_emoji: bool
    emoji_count: int
    is_question: bool
    tone: str  # informal | formal | neutral
    formal_markers: int
    informal_markers: int
    time_part: str


def tz_offset_seconds() -> int:
    """Vaqt mintaqasi siljishi (standart Asia/Tashkent = UTC+5)."""
    raw = os.getenv("LRN_DEFAULT_TZ", "Asia/Tashkent").strip() or "Asia/Tashkent"
    match = _TZ_OFFSET_RE.match(raw)
    if match:
        sign = 1 if match.group(1) == "+" else -1
        return sign * int(match.group(2)) * 3600
    # Asia/Tashkent, Tashkent, UZ — barchasi UTC+5.
    low = raw.lower()
    if "tashkent" in low or "uzbekistan" in low or low in ("uz", "asia/tashkent"):
        return 5 * 3600
    if low in ("utc", "gmt", "z"):
        return 0
    return 5 * 3600


def time_part(ts: float | None = None) -> str:
    """Kun qismi: morning | day | evening | night."""
    current = time.time() if ts is None else float(ts)
    hour = time.gmtime(current + tz_offset_seconds()).tm_hour
    if 5 <= hour < 12:
        return "morning"
    if 12 <= hour < 18:
        return "day"
    if 18 <= hour < 23:
        return "evening"
    return "night"


def emoji_count(text: str) -> int:
    return len(_EMOJI_RE.findall(text or ""))


def _tone_markers(norm: str) -> tuple[int, int]:
    words = set((norm or "").split())
    formal = len(words & _FORMAL_WORDS)
    informal = len(words & _INFORMAL_WORDS)
    return formal, informal


def _message_type(raw: str, norm: str) -> str:
    if not raw:
        return "empty"
    letters = re.sub(r"[^0-9a-zа-яёўқғҳ']+", "", raw.lower())
    if not letters and _EMOJI_RE.search(raw):
        return "emoji"
    if _GREETING_RE.match(raw.strip()):
        return "greeting"
    if "?" in raw or norm.startswith(("qanday", "nima", "nega", "qachon", "qayer")):
        return "question"
    return "statement"


def _lang_confidence(raw: str, lang: str) -> str:
    letters = len(re.findall(r"[^\W\d_]", raw or ""))
    if letters < 2:
        return "low"
    if lang == "ru":
        return "high"
    if lang == "en":
        return "high"
    words = set(normalize(raw).split())
    if words & {"salom", "assalomu", "alaykum", "rahmat", "xayr", "qalaysan",
                "qalaysiz", "yaxshi", "nima", "qanday", "yordam", "kechir",
                "mayli", "tashakkur", "uzr", "kimsan", "qayerda", "bugun"}:
        return "high"
    return "low"


def analyze(text: str, now: float | None = None) -> MessageAnalysis:
    """Xabarni to'liq tahlil qiladi."""
    raw = (text or "").strip()
    norm = normalize(raw)
    lang = detect_language(raw)
    formal, informal = _tone_markers(norm)
    if informal > formal:
        tone = "informal"
    elif formal > informal:
        tone = "formal"
    else:
        tone = "neutral"
    words = len(norm.split()) if norm else 0
    return MessageAnalysis(
        raw=raw,
        norm=norm,
        lang=lang,
        lang_confidence=_lang_confidence(raw, lang),
        message_type=_message_type(raw, norm),
        words=words,
        chars=len(raw),
        has_emoji=bool(_EMOJI_RE.search(raw)),
        emoji_count=emoji_count(raw),
        is_question=("?" in raw),
        tone=tone,
        formal_markers=formal,
        informal_markers=informal,
        time_part=time_part(now),
    )
