"""
Suhbat holati va "egasiga xabar" niyati (AI'dan OLDIN ishlaydi).

Bu modul tarmoqqa bog'lanmaydi va AI'ga ham bog'lanmaydi, shuning uchun AI
ishlamay qolganda ham (lokal rejimda) shoshilinch xabar to'g'ri qabul
qilinadi va egasiga yetkaziladi.

Ikki holat:
  idle              — oddiy suhbat.
  awaiting_message  — "Dostonga xabarim bor" deyildi; kelgan har qanday
                      xabar egasiga yetkaziladi (TTL 15 daqiqa).
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

STATE_IDLE = "idle"
STATE_AWAITING = "awaiting_message"

AWAITING_TTL = 15 * 60
GREETING_WINDOW = 30 * 60
ALERT_COOLDOWN = 10 * 60
MAX_FORWARDED = 2

PROMISE_REPLY = "Tushundim. Xabaringizni yozing, darhol Dostonga yetkazaman."
WAITING_REPLY = "Xabaringizni yozib qoldiring, Dostonga yetkazaman."
NO_PROMISE_REPLY = "Tushundim. Xabaringizni yozib qoldiring, imkon bo'lishi bilan yetkazaman."
DELIVERED_REPLY = "Yetkazdim. Doston imkon topishi bilan javob beradi."

_APOSTROPHES = "'`ʻ’‘ʼ"
_CYRILLIC = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo",
    "ж": "j", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sh",
    "ъ": "", "ы": "i", "ь": "", "э": "e", "ю": "yu", "я": "ya",
    "ў": "o", "қ": "q", "ғ": "g", "ҳ": "h",
}

_GREETINGS = (
    "salom", "assalom", "assalomu", "assalomu alaykum", "alo", "privet",
    "zdravstvuyte",
)

_URGENT_WORDS = (
    "shoshilinch", "shoshilich", "zudlik", "srochno", "tezda", "muhim", "vajniy",
)
_MESSAGE_WORDS = (
    "xabrim", "xabarim", "xabar", "habar", "ayt", "aytib", "yetkaz", "gaplash",
    "qoldir", "doston",
)
_MESSAGE_HINTS = ("bor", "ayt", "yetkaz", "qoldir", "kerak", "gaplash")

_FILLER_QUESTIONS = re.compile(
    r"(yangiliklar(?:ingiz)?\s+bormi|nima\s+gap|nimalar\s+gap|qandaysiz\s+o'zingiz)",
    re.IGNORECASE,
)


def normalize(text: str) -> str:
    """Matnni taqqoslash uchun tozalaydi.

    - kichik harf;
    - apostroflar birlashtiriladi;
    - kirillcha o'zbekcha/ruscha lotinga o'giriladi;
    - takroriy harflar qisqartiriladi ("xaabrim" -> "xabrim");
    - tinish belgilari olib tashlanadi.
    """
    value = (text or "").lower()
    for ch in _APOSTROPHES:
        value = value.replace(ch, "'")
    value = "".join(_CYRILLIC.get(ch, ch) for ch in value)
    value = re.sub(r"([^\W\d_])\1+", r"\1", value)
    value = re.sub(r"[^0-9a-z']+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def _fuzzy_word(text: str, keyword: str, cutoff: float = 0.82) -> bool:
    """Bitta so'z kalit so'zga o'xshashmi (imlo xatolariga chidamli)."""
    if not text or not keyword:
        return False
    if keyword in text:
        return True
    for word in text.split():
        if abs(len(word) - len(keyword)) > 3:
            continue
        if SequenceMatcher(None, word, keyword).ratio() >= cutoff:
            return True
    return False


def detect_owner_intent(text: str) -> str:
    """'Dostonga xabarim bor' niyati. '' -> yo'q, 'urgent' yoki 'message'."""
    norm = normalize(text)
    if not norm:
        return ""
    if any(_fuzzy_word(norm, word) for word in _URGENT_WORDS):
        return "urgent"
    has_message = any(_fuzzy_word(norm, word) for word in _MESSAGE_WORDS)
    has_hint = any(_fuzzy_word(norm, word) for word in _MESSAGE_HINTS)
    if has_message and has_hint:
        return "message"
    return ""


def is_greeting(text: str) -> bool:
    norm = normalize(text)
    if not norm:
        return False
    for greeting in _GREETINGS:
        value = normalize(greeting)
        if value and (norm == value or norm.startswith(value + " ")):
            return True
    return False


def greeted_recently(last_greeting_at: float, now: float) -> bool:
    return bool(last_greeting_at) and now - float(last_greeting_at) < GREETING_WINDOW


def strip_greeting(reply: str) -> str:
    """Javob boshidagi "Salom!" ni olib tashlaydi (takroriy salom yo'q)."""
    body = (reply or "").strip()
    if not body:
        return body
    cleaned = re.sub(
        r"^(?:(?:salom|assalomu\s+alaykum|assalom|привет|здравствуйте|hello|hi)"
        r"[\s!,.\-–—:)]*)+",
        "",
        body,
        flags=re.IGNORECASE,
    )
    cleaned = cleaned.strip()
    if not cleaned:
        return body
    return cleaned[0].upper() + cleaned[1:] if cleaned else cleaned


def strip_filler_questions(reply: str) -> str:
    """Suhbatni cho'zadigan keraksiz savollarni olib tashlaydi."""
    body = (reply or "").strip()
    if not body or not _FILLER_QUESTIONS.search(body):
        return body
    parts = re.split(r"(?<=[.!?])\s+", body)
    kept = [part for part in parts if not _FILLER_QUESTIONS.search(part)]
    result = " ".join(part for part in kept if part.strip()).strip()
    return result or body


def post_check(reply: str, greeted: bool) -> str:
    """Yuborishdan oldin javobni tekshiradi va tuzatadi."""
    body = strip_filler_questions(reply)
    if greeted:
        body = strip_greeting(body)
    return body.strip()


def style_hint(greeted: bool, awaiting: bool = False) -> str:
    """AI promptiga qo'shiladigan qisqa ko'rsatma."""
    lines = [
        "Qo'shimcha qoidalar:",
        "- Har javob 1-2 jumla bo'lsin.",
        "- O'zing haqingda his-tuyg'u gapirma (\"hammasi joyida\", \"charchadim\").",
        "- Suhbatni cho'zadigan savol qo'shma (\"Yangiliklar bormi?\", \"Nima gap?\").",
        "- Doston nomidan va'da berma.",
    ]
    if greeted:
        lines.append("- Bu suhbatda allaqachon salomlashilgan. Qayta salom berma.")
    if awaiting:
        lines.append(
            "- Inson Dostonga xabar yubormoqchi. Faqat xabarni qabul qil va "
            "qisqa tasdiqla; oddiy suhbatga o'tma."
        )
    return "\n".join(lines)


def forward_text(sender: str, text: str) -> str:
    """Egasiga yetkaziladigan xabar matni."""
    who = sender or "noma'lum"
    return (
        "📨 Dostonga xabar\n"
        f"Kimdan: {who}\n"
        f"Xabar: {' '.join((text or '').split())[:800]}"
    )


def urgent_alert_text(sender: str, text: str) -> str:
    """Niyat aniqlanganda egasiga darhol ketadigan ogohlantirish."""
    who = sender or "Noma'lum"
    return (
        "⚡ Shoshilinch xabar\n"
        f"{who} sizga xabar bor deyapti. Xabarni kutyapman.\n"
        f"Birinchi xabar: {' '.join((text or '').split())[:400]}"
    )
