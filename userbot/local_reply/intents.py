"""Niyatlar ro'yxati va moslashtirish (kalit so'z + o'xshashlik)."""
from __future__ import annotations

from userbot.local_reply.matcher import similarity
from userbot.local_reply.normalize import normalize

INTENT_PHRASES = {
    "greeting": (
        "salom", "assalomu alaykum", "assalom", "aslom", "salomm",
        "xayrli tong", "xayrli kun", "xayrli kech", "xayrli tun",
        "privet", "zdravstvuyte", "hello", "hi",
    ),
    "alo": ("alo", "allo", "aloo", "labbay", "eshtyapsizmi", "eshtayapsizmi"),
    "wellbeing": (
        "qalaysan", "qalaysiz", "qalesan", "yaxshimisan", "yaxshimisiz",
        "ahvollaring qalay", "ahvolingiz qalay", "ishlaring qalay",
        "ishlaringiz qalay", "qandaysan", "qandaysiz", "kak dela",
    ),
    "whatdoing": (
        "nima qilyapsan", "nima qilyapsiz", "nimalar gap", "chem qilyapsan",
        "nima bilan band",
    ),
    "thanks": ("rahmat", "raxmat", "tashakkur", "katta rahmat", "spasibo"),
    "farewell": (
        "xayr", "ko'rishguncha", "salomat bo'ling", "yaxshi qoling",
        "poka", "do svidaniya",
    ),
    "who_are_you": (
        "sen kimsan", "siz kimsiz", "sen botsan", "botmisan", "botmisiz",
        "isming nima", "ismingiz nima", "kim siz", "kto ty", "yuna kimsan",
        "odammisan", "sen sun'iy intellektmisan", "sun'iy intellektmisan",
    ),
    "owner_presence": (
        "doston bormi", "doston qani", "doston qayerda", "doston uydami",
        "doston bilan gaplashsam bo'ladi", "doston qachon keladi",
        "doston nima qilyapti",
    ),
    "when_reply": (
        "qachon javob beradi", "qachon javob qaytaradi",
        "doston qachon javob beradi", "qachon yozadi", "javob qachon",
    ),
    "busy": (
        "bo'sh vaqting bormi", "bo'sh vaqtingiz bormi",
        "keyinroq yozsam bo'ladi", "bandmisan", "bandmisiz",
    ),
    "yes_no": (
        "ha", "xo'p", "ok", "okay", "mayli", "yo'q", "da", "net",
        "horosho", "ladno",
    ),
}

MATCH_THRESHOLD = 0.82


def _norm_phrases() -> dict[str, tuple[str, ...]]:
    result: dict[str, list[str]] = {}
    for intent, phrases in INTENT_PHRASES.items():
        items: list[str] = []
        for phrase in phrases:
            norm = normalize(phrase)
            if norm and norm not in items:
                items.append(norm)
        result[intent] = items
    return {key: tuple(value) for key, value in result.items()}


_NORM_PHRASES = _norm_phrases()


def _score(norm: str, phrase: str) -> float:
    """Ibora matn ichida alohida so'z sifatida bo'lsa - to'liq mos."""
    if f" {phrase} " in f" {norm} ":
        return 1.0
    return similarity(norm, phrase)


def match_intent(text: str) -> tuple[str, float]:
    """(niyat, baho). Baho chegaradan past bo'lsa niyat 'unknown'."""
    norm = normalize(text)
    if not norm:
        return "unknown", 0.0
    best, score = "", 0.0
    for intent, phrases in _NORM_PHRASES.items():
        for phrase in phrases:
            current = _score(norm, phrase)
            if current > score:
                best, score = intent, current
    if score >= MATCH_THRESHOLD:
        return best, score
    return "unknown", score
