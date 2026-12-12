"""Xavfsizlik filtri: bu mavzularda lokal tizim o'zi javob bermaydi."""
from __future__ import annotations

import re

# `userbot/rules.py` dagi "muhim xabar" naqshlaridan foydalanamiz: qoida
# ikki joyda alohida yozilmasin.
_SERIOUS = ("money", "fraud", "meeting", "threat", "self_harm")

_GUARD_PATTERNS = (
    re.compile(r"pul\s+(?:kerak|yubor|tashla)|qarz|karta\s+raqam|o'tkazma", re.I),
    re.compile(r"parol|kod(?:ni)?\s+(?:yubor|ayt|ber)|\bsms\b", re.I),
    re.compile(r"uchrash(?:amiz|uv)|kelish(?:amiz|uv)|va'da", re.I),
    re.compile(r"\bденьги\b|\bдолг\b|\bкарт[аы]\b|\bкод\b", re.I),
)

HOLD_TEXTS = (
    "Xabaringizni Dostonga yetkazaman, o'zi javob beradi.",
    "Buni Dostonga aytib qo'yaman — imkon topishi bilan javob beradi.",
    "Tushundim, Dostonga yetkazaman.",
)


def blocked_reason(text: str) -> str:
    """Xavfli mavzu bo'lsa sabab, aks holda ''."""
    value = (text or "").strip()
    if not value:
        return ""
    try:
        from userbot.rules import detect_alerts

        alerts = detect_alerts(value)
        for key in _SERIOUS:
            if key in alerts:
                return key
    except Exception:  # noqa: BLE001 - qoidalar yuklanmasa ham filtr ishlaydi
        pass
    if any(pattern.search(value) for pattern in _GUARD_PATTERNS):
        return "sensitive"
    return ""


def hold_text(peer_id: int = 0) -> str:
    """Neytral "ushlab turish" javobi (variantlar almashinadi)."""
    from userbot.local_reply import state

    return state.pick_variant(peer_id, HOLD_TEXTS)
