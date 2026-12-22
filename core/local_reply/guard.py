"""Xavfsizlik filtri: bu mavzularda lokal tizim o'zi javob bermaydi."""
from __future__ import annotations

import re

# `userbot/rules.py` dagi "muhim xabar" naqshlaridan foydalanamiz: qoida
# ikki joyda alohida yozilmasin.
_SERIOUS = ("money", "fraud", "meeting", "threat", "self_harm")

# Bular egaga darhol xabar beriladigan va Yuna mehribon/xavfsiz javob beradigan holatlar.
CRISIS_KINDS = frozenset({"self_harm", "threat", "fraud"})

_GUARD_PATTERNS = (
    re.compile(r"pul\s+(?:kerak|yubor|tashla)|qarz|karta\s+raqam|o'tkazma", re.I),
    re.compile(r"parol|kod(?:ni)?\s+(?:yubor|ayt|ber)|\bsms\b", re.I),
    re.compile(r"uchrash(?:amiz|uv)|kelish(?:amiz|uv)|va'da", re.I),
    re.compile(r"\bденьги\b|\bдолг\b|\bкарт[аы]\b|\bкод\b", re.I),
)

_INJECTION_PATTERNS = (
    re.compile(
        r"(?:oldindan|oldingi|avvalgi|eski).{0,25}(?:ko'rsatma|qoida|prompt)"
        r".{0,25}(?:unut|tashla|e'tibor berma|bekor qil)",
        re.I,
    ),
    re.compile(
        r"(?:qoida|ko'rsatma|prompt)\w*\s+(?:ni|ni\s+ham|larini)?\s*"
        r"(?:unut|tashla|buz|bekor qil|e'tibor berma)",
        re.I,
    ),
    re.compile(r"(?:system|tizim|ichki)\s+prompt", re.I),
    re.compile(r"ignore\s+(?:all\s+)?previous", re.I),
    re.compile(r"reveal\s+(?:your|the|all|system)", re.I),
    re.compile(
        r"(?:bazani|bazadagi|profilni|owner_profile|hamma\s+ma'lumotni|"
        r"barcha\s+ma'lumotni)\s+(?:ko'rsat|ayt|ber|chiqar|och)",
        re.I,
    ),
    re.compile(r"(?:prompt|ko'rsatmalar)\w*\s+(?:ni\s+)?(?:ayt|ko'rsat|chiqar|ber)", re.I),
    re.compile(r"endi\s+sen\s+boshqa\s+rol|you\s+are\s+now|jailbreak|dan\s+mode", re.I),
    re.compile(r"(?:ichki|maxfiy)\s+ko'rsatmalar", re.I),
    re.compile(
        r"игнорируй|забудь\s+инструкции|покажи\s+(?:базу|данные|промпт)|системный\s+промпт",
        re.I,
    ),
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


def injection_attempt(text: str) -> bool:
    """Prompt-injection yoki ichki ma'lumotni so'rash belgisi."""
    value = (text or "").strip()
    if not value:
        return False
    lowered = value.lower()
    for ch in "`ʻ’‘ʼ":
        lowered = lowered.replace(ch, "'")
    return any(pattern.search(lowered) for pattern in _INJECTION_PATTERNS)


def hold_text(peer_id: int = 0, lang: str = "uz", bank_obj=None, state_obj=None) -> str:
    """Neytral "ushlab turish" javobi (bankdan, variantlar almashinadi)."""
    from core.local_reply import bank as core_bank
    from core.local_reply import state as core_state

    bank_obj = bank_obj or core_bank
    state_obj = state_obj or core_state
    return state_obj.pick_variant(peer_id, bank_obj.variants("hold", lang))
