"""Niyatlar ro'yxati va moslashtirish (kalit so'z + o'xshashlik)."""
from __future__ import annotations

from userbot.local_reply.matcher import similarity
from userbot.local_reply.normalize import normalize

INTENT_PHRASES = {
    "greeting": (
        "salom", "assalomu alaykum", "assalom", "alo", "privet", "zdravstvuyte",
    ),
    "wellbeing": (
        "qalaysan", "qalaysiz", "yaxshimisan", "yaxshimisiz", "ahvollaring qalay",
        "ishlaring qalay", "kak dela",
    ),
    "whatdoing": (
        "nima qilyapsan", "nima qilyapsiz", "nima gap", "nimalar gap", "bandmisan",
        "chem qilyapsan",
    ),
    "thanks": ("rahmat", "tashakkur", "katta rahmat", "spasibo"),
    "farewell": (
        "xayr", "ko'rishguncha", "salomat bo'ling", "yaxshi qoling", "pok",
    ),
    "who_are_you": (
        "sen kimsan", "siz kimsiz", "sen botsan", "botmisan", "isming nima",
        "kim siz", "kto ty",
    ),
    "owner_presence": (
        "doston bormi", "doston qani", "doston qayerda", "doston uydami",
        "doston bilan gaplashsam bo'ladi",
    ),
    "busy": (
        "bo'sh vaqting bormi", "bandmisan", "keyinroq yozsam bo'ladi",
    ),
    "yes_no": ("ha", "xo'p", "ok", "mayli", "yo'q", "okay"),
}

MATCH_THRESHOLD = 0.82


def match_intent(text: str) -> tuple[str, float]:
    """(niyat, baho). Baho chegaradan past bo'lsa niyat 'unknown'."""
    norm = normalize(text)
    if not norm:
        return "unknown", 0.0
    best, score = "", 0.0
    for intent, phrases in INTENT_PHRASES.items():
        for phrase in phrases:
            current = similarity(norm, phrase)
            if current > score:
                best, score = intent, current
    if score >= MATCH_THRESHOLD:
        return best, score
    return "unknown", score
