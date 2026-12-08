"""
Userbot qaror qabul qilish mantig'i: sof (tarmoqsiz) funksiyalar.

Bu qismlar Telethon'ga bog'liq emas, shuning uchun test qilish oson.
"""
import re

INTRO_TEXT = "Men Yuna — Dostonning avtomatik yordamchisiman. U hozir javob bera olmaydi."
MAX_REPLY_CHARS = 4096
MAX_REPLY_PARTS = 2

_SECRET_PATTERNS = (
    # API kalitlar / tokenlar
    r"\b(?:sk|gsk|AIza|hf|xox[baprs]|ghp)[-_A-Za-z0-9]{12,}\b",
    r"\b\d{8,10}:[A-Za-z0-9_-]{30,}\b",           # bot token
    # "parol: ..." / "password: ..."
    r"(?i)\b(?:parol|password|pass|pin|kod)\s*[:=]\s*\S+",
    # Karta raqami (16 raqam, bo'shliq/chiziq bilan ham)
    r"\b(?:\d[ -]?){15}\d\b",
)


def normalize_code(text: str) -> str:
    """Kodni ajratgichlardan tozalaydi: «1-2-3-4-5» -> «12345»."""
    digits = re.sub(r"\D", "", text or "")
    return digits


def mask_phone(phone: str) -> str:
    """Telefonning oxirgi 3-4 raqamini ko'rsatadi: +998901234567 -> +998***4567."""
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) < 6:
        return "***"
    return "+" + digits[:3] + "***" + digits[-4:]


def scrub_secrets(text: str) -> str:
    """AI ga yuborishdan oldin matndan kalit/parol/karta raqamlarini yashiradi."""
    cleaned = text or ""
    for pattern in _SECRET_PATTERNS:
        cleaned = re.sub(pattern, "[maxfiy]", cleaned)
    return cleaned


def should_reply(settings: dict, rules: dict[int, str], peer_id: int,
                 is_private: bool, sender_is_bot: bool, sender_is_self: bool,
                 now: float, paused_until: float) -> tuple[bool, str]:
    """Javob berish kerakmi - (javob, sabab) qaytaradi."""
    if not settings.get("replies_enabled", True):
        return False, "replies_off"
    if sender_is_self:
        return False, "self"
    if sender_is_bot:
        return False, "bot"
    if settings.get("only_private_chats", True) and not is_private:
        return False, "not_private"

    mode = (rules or {}).get(int(peer_id), "")
    if mode in ("deny", "off"):
        return False, "rule_blocked"
    if mode not in ("allow", "on"):
        # Oq ro'yxat yoqilgan bo'lsa - faqat undagi chatlarga javob beriladi.
        if any(m == "allow" for m in (rules or {}).values()):
            return False, "not_whitelisted"

    if paused_until and now < paused_until:
        return False, "paused"
    return True, "ok"


def pause_seconds(minutes: int) -> int:
    try:
        return max(0, int(minutes)) * 60
    except (TypeError, ValueError):
        return 0


def with_intro(text: str, intro_sent: bool) -> str:
    """Birinchi javobda qisqa tanishtiruv qo'shadi (bir marta).

    Javob o'zi Yuna ekanini aytib qo'ygan bo'lsa, takror qo'shilmaydi —
    qoidalar bir xil gapni takrorlashni taqiqlaydi.
    """
    body = (text or "").strip()
    if intro_sent:
        return body
    lowered = body.lower()
    if "yuna" in lowered or "yordamchi" in lowered:
        return body
    return f"{INTRO_TEXT}\n\n{body}".strip()


def split_reply(text: str) -> list[str]:
    """4096 limitiga bo'ladi; userbot ko'p xabar yubormasligi uchun 2 bo'lak."""
    text = (text or "").strip() or "(bo'sh javob)"
    if len(text) <= MAX_REPLY_CHARS:
        return [text]

    cut = text.rfind("\n", 0, MAX_REPLY_CHARS)
    if cut < MAX_REPLY_CHARS // 2:
        cut = MAX_REPLY_CHARS
    parts = [text[:cut].strip()]
    rest = text[cut:].strip()
    if len(rest) > MAX_REPLY_CHARS:
        rest = rest[: MAX_REPLY_CHARS - 20].rstrip() + "\n... [qisqartirildi]"
    if rest:
        parts.append(rest)
    return parts[:MAX_REPLY_PARTS]
