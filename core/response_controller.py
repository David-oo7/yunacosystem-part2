"""
YUNA SMART RESPONSE SYSTEM — Javob uzunligi va uslubini boshqarish kontrolleri.

Har bir foydalanuvchi xabarini kontekst va suhbat tarixi asosida tahlil qilib,
4 ta javob rejimidan birini tanlaydi:
  - MICRO    : Juda qisqa (1 gap yoki 1-10 so'z) — salomlashish, tasdiq, oddiy suhbat
  - SHORT    : Qisqa (1-3 gap) — oddiy savollar, kundalik maslahatlar, buyruqlar
  - NORMAL   : O'rtacha — texnik savollar, ko'p bosqichli vazifalar
  - DETAILED : Batafsil (cheklovsiz) — chuqur tahlil, reja, loyiha, "batafsil" so'rovlari

Shuningdek:
  - System promptga rejim va tabiiy uslub yo'riqnomasini qo'shadi.
  - Model token limitlarini (max_tokens) rejimga moslashtiradi.
  - Javobdagi robotga xos kirish iboralari va takroriy gaplarni kamaytiradi.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

from core.text_normalize import to_latin

# ---------------------------------------------------------------------------
# Rejimlar va maqsadlar
# ---------------------------------------------------------------------------
MODE_MICRO = "micro"
MODE_SHORT = "short"
MODE_NORMAL = "normal"
MODE_DETAILED = "detailed"

INTENT_GREETING = "greeting"
INTENT_CONFIRMATION = "confirmation"
INTENT_CASUAL = "casual_chat"
INTENT_BRIEF_REQUEST = "brief_request"
INTENT_DETAILED_REQUEST = "detailed_request"
INTENT_TECHNICAL = "technical"
INTENT_COMMAND = "command"
INTENT_ADVICE = "advice"
INTENT_QUESTION = "question"

MODE_MAX_TOKENS: dict[str, int | None] = {
    MODE_MICRO: 120,
    MODE_SHORT: 260,
    MODE_NORMAL: 700,
    MODE_DETAILED: None,  # Batafsil rejimda uzunlik cheklanmaydi
}


@dataclass(frozen=True)
class ResponsePlan:
    mode: str
    intent: str
    max_tokens: int | None
    uses_history_context: bool
    directive: str


# ---------------------------------------------------------------------------
# Kontekst va niyatni aniqlash patternlari (o'zbek + ingliz + ruscha asosiy)
# ---------------------------------------------------------------------------
_BRIEF_OVERRIDE_RE = re.compile(
    r"(?:qisqa\s*(?:qilib\s*)?ayt|qisqacha|lo['`]nda|londa|muxtasar|"
    r"bitta\s+gap|bir\s+og['`]iz|qisqa\s+javob|qisqa\s+qil|"
    r"tl;?dr|briefly|in\s+short|keep\s+it\s+short)",
    re.I,
)

_DETAILED_OVERRIDE_RE = re.compile(
    r"(?:batafsil|to['`]liq|toliq|chuqur(?:roq)?|keng(?:roq)?|"
    r"qadam[- ]ba[- ]qadam|bosqichma[- ]bosqich|hammasini\s+tushuntir|"
    r"reja\s+(?:tuz|yoz|ber)|loyiha\s+(?:tuz|yoz|reja)|texnik\s+hujjat|"
    r"arxitektura|taqqosla|tahlil\s+qil|detailed|step\s+by\s+step|"
    r"in\s+depth|comprehensive|full\s+explanation)",
    re.I,
)

_GREETING_WORDS = {
    "salom", "assalomu alaykum", "assalom", "alaykum", "salomlar",
    "qalaysan", "qalesan", "qalaysiz", "ishlar qalay", "ishlar qanday",
    "nima gap", "nima gaplar", "tinchmi", "yaxshimisan", "yaxshimisiz",
    "xayrli tong", "xayrli kun", "xayrli kech", "xayr", "ko'rishguncha",
    "hi", "hello", "hey", "yo", "privet", "poka", "bye",
}

_CONFIRMATION_WORDS = {
    "ha", "xa", "xo'p", "xop", "ok", "okay", "oke", "yaxshi", "bo'ldi",
    "boldi", "bo'pti", "bopti", "tushundim", "tushunarli", "rahmat",
    "raxmat", "katta rahmat", "yo'q", "yoq", "mayli", "davay", "albatta",
    "to'g'ri", "togri", "zo'r", "zor", "gap yo'q", "ajoyib", "a'lo",
    "yes", "no", "nope", "yep", "thanks", "thank you", "got it", "cool",
}

_FOLLOWUP_RE = re.compile(
    r"^(?:nega|nimaga|nima\s+uchun|qanday\s+qilib|qanaqa|qanday|"
    r"yana|davom\s+et|tushunmadim|misol\s*ber|misol|keyin(?:chi)?|"
    r"buni\s+tushuntir|why|how|continue|more|example)\??$",
    re.I,
)

_TECHNICAL_RE = re.compile(
    r"(?<![a-z'])(?:kod|code|script|skript|funksiya|function|debug|"
    r"xato|xatolik|bug|error|traceback|exception|stack|class|def\s|"
    r"import|syntax|compile|dastur|program|python|javascript|typescript|"
    r"html|css|sql|sqlite|postgres|supabase|api|endpoint|rest|json|yaml|"
    r"docker|git|commit|merge|branch|server|port|fastapi|pyside|qt|"
    r"android|kotlin|gradle|pip|npm|pytest|test|refactor|algoritm|"
    r"konfiguratsiya|config|\.env)(?![a-z])",
    re.I,
)

_COMMAND_RE = re.compile(
    r"(?:och(?:ib\s+ber)?|yop|o['`]chir|ishga\s+tushir|top(?:ib\s+ber)?|"
    r"qidir|ko['`]rsat|yubor|jo['`]nat|skrinshot|screenshot|kamera|"
    r"musiqa|qo['`]shiq|ovoz(?:ni)?|yorqinlik|wifi|ping|terminal|"
    r"eslatma|reminder|fayl|papka|notepad|obsidian|saqla)",
    re.I,
)

_ADVICE_RE = re.compile(
    r"(?:maslahat|tavsiya|nima\s+qilay|qaysi\s+biri\s+yaxshi|"
    r"qaysini\s+tanla|maslahat\s+ber|recommend|suggest|advice)",
    re.I,
)

_QUESTION_RE = re.compile(
    r"(?:\?|(?<![a-z'])(?:nima|kim|qayer|qachon|qancha|qanday|necha|"
    r"nechta|nega|nimaga|qaysi|mumkinmi|bo['`]ladimi|bormi|what|who|"
    r"where|when|why|how|which|can\s+you)(?![a-z']))",
    re.I,
)


def _norm_text(text: str) -> str:
    latin = to_latin(text or "")
    latin = re.sub(r"\s+", " ", latin).strip()
    return latin


def _clean_phrase(text: str) -> str:
    s = _norm_text(text).lower()
    s = re.sub(r"[!?.,:;\"'()]+", "", s).strip()
    return s


def _history_is_technical_or_detailed(history: list[dict] | None) -> bool:
    if not history:
        return False
    recent = " ".join(
        str(m.get("content", ""))
        for m in history[-4:]
        if isinstance(m.get("content"), str)
    )
    if len(recent) > 450:
        return True
    return bool(_TECHNICAL_RE.search(recent) or _DETAILED_OVERRIDE_RE.search(recent))


def detect_intent(
    query: str,
    history: list[dict] | None = None,
    has_image: bool = False,
) -> tuple[str, bool]:
    """Xabar niyatini va oldingi suhbat kontekstiga bog'liqligini aniqlaydi."""
    raw = _norm_text(query)
    clean = _clean_phrase(raw)
    words = clean.split() if clean else []

    if _BRIEF_OVERRIDE_RE.search(raw):
        return INTENT_BRIEF_REQUEST, bool(history)

    if _DETAILED_OVERRIDE_RE.search(raw):
        return INTENT_DETAILED_REQUEST, bool(history)

    if clean in _GREETING_WORDS or (
        len(words) <= 4
        and any(g in clean for g in ("salom", "assalom", "qalaysan", "qalesan", "nima gap"))
        and not _TECHNICAL_RE.search(raw)
        and not _COMMAND_RE.search(raw)
    ):
        return INTENT_GREETING, False

    if (
        clean in _CONFIRMATION_WORDS
        or (words and len(words) <= 5 and all(w in _CONFIRMATION_WORDS for w in words))
    ) and not _TECHNICAL_RE.search(raw):
        return INTENT_CONFIRMATION, bool(history)

    if history and _FOLLOWUP_RE.match(raw):
        return INTENT_QUESTION, True

    if has_image or _TECHNICAL_RE.search(raw):
        return INTENT_TECHNICAL, bool(history)

    if _COMMAND_RE.search(raw):
        return INTENT_COMMAND, bool(history)

    if _ADVICE_RE.search(raw):
        return INTENT_ADVICE, bool(history)

    if _QUESTION_RE.search(raw):
        return INTENT_QUESTION, bool(history)

    return INTENT_CASUAL, bool(history)


def select_mode(
    query: str,
    intent: str,
    history: list[dict] | None = None,
    uses_history: bool = False,
) -> str:
    """Niyat va matn murakkabligiga qarab 4 rejimdan birini tanlaydi."""
    raw = _norm_text(query)
    words = raw.split()

    if intent == INTENT_BRIEF_REQUEST:
        return MODE_MICRO

    if intent == INTENT_DETAILED_REQUEST:
        return MODE_DETAILED

    if intent in (INTENT_GREETING, INTENT_CONFIRMATION):
        return MODE_MICRO

    if intent == INTENT_TECHNICAL:
        # Murakkab loyiha / ko'p savolli texnik so'rovlar DETAILED, odatiy texnik -> NORMAL
        if len(words) >= 45 or raw.count("?") >= 3:
            return MODE_DETAILED
        return MODE_NORMAL

    if intent == INTENT_COMMAND:
        if len(words) >= 25:
            return MODE_NORMAL
        return MODE_SHORT

    if intent == INTENT_ADVICE:
        if len(words) >= 25:
            return MODE_NORMAL
        return MODE_SHORT

    if intent == INTENT_QUESTION:
        if uses_history and _FOLLOWUP_RE.match(raw):
            return MODE_NORMAL if _history_is_technical_or_detailed(history) else MODE_SHORT
        if len(words) >= 25 or raw.count("?") >= 2:
            return MODE_NORMAL
        return MODE_SHORT

    # INTENT_CASUAL
    if len(words) <= 10:
        return MODE_MICRO
    return MODE_SHORT


_CORE_STYLE_RULES = (
    "Javob yozish qoidalari:\n"
    "1. Eng muhim javobni birinchi jumlada ber.\n"
    "2. Keraksiz kirish ('Albatta!', 'Sizga yordam berishdan xursandman...') va sun'iy xulosa yozma.\n"
    "3. Bir fikrni takrorlama, so'ralmagan qo'shimcha ma'lumot qo'shma.\n"
    "4. Tabiiy, insoniy ohangda yoz; har doim ro'yxat yoki sarlavha ishlatma.\n"
    "5. Emoji faqat vaziyatga mos bo'lsa (kam).\n"
    "6. Istisno: texnik ko'rsatma, xavfsizlik ogohlantirishi, shart/cheklov, kod/konfiguratsiya "
    "va zarur qadamlarni qisqalik deb tushirib qoldirma. Bilmasang taxmin qilma, ochiq ayt."
)

_MODE_DIRECTIVES: dict[str, str] = {
    MODE_MICRO: (
        "REJIM: MICRO (juda qisqa). Faqat 1 ta qisqa gap yoki 1–10 ta so'z bilan javob ber. "
        "Misol: 'Salom! Nima gap?' yoki 'Ha, bo'ladi. Boshlaymizmi?'"
    ),
    MODE_SHORT: (
        "REJIM: SHORT (qisqa). 1–3 ta aniq gap bilan javob ber. "
        "Ortiqcha izoh, kirish va xulosa qo'shma."
    ),
    MODE_NORMAL: (
        "REJIM: NORMAL (o'rtacha). Muammoni aniq tushuntir; zarur bo'lsa qisqa punktlar "
        "yoki kod ber, lekin suv qo'shma va bir fikrni takrorlama."
    ),
    MODE_DETAILED: (
        "REJIM: DETAILED (batafsil). Foydalanuvchi chuqur/batafsil javob yoki reja so'radi — "
        "uzunlikni cheklama, barcha muhim tafsilot va bosqichlarni tizimli yoz."
    ),
}


def build_prompt_directive(plan: ResponsePlan) -> str:
    """System prompt oxiriga qo'shiladigan ixcham javob-siyosati bloki."""
    lines = [
        "\n\n# JAVOB UZUNLIGI VA USLUBI (SMART RESPONSE)",
        _MODE_DIRECTIVES[plan.mode],
        _CORE_STYLE_RULES,
    ]
    if plan.uses_history_context:
        lines.append("Oldingi suhbat kontekstini saqlab javob ber.")
    return "\n".join(lines)


def plan_response(
    query: str,
    history: list[dict] | None = None,
    has_image: bool = False,
) -> ResponsePlan:
    """So'rov uchun to'liq javob rejasini (mode, intent, max_tokens, directive) tuzadi."""
    intent, uses_history = detect_intent(query, history=history, has_image=has_image)
    mode = select_mode(query, intent, history=history, uses_history=uses_history)
    max_tokens = MODE_MAX_TOKENS[mode]
    plan = ResponsePlan(
        mode=mode,
        intent=intent,
        max_tokens=max_tokens,
        uses_history_context=uses_history,
        directive="",
    )
    return ResponsePlan(
        mode=plan.mode,
        intent=plan.intent,
        max_tokens=plan.max_tokens,
        uses_history_context=plan.uses_history_context,
        directive=build_prompt_directive(plan),
    )


# ---------------------------------------------------------------------------
# Javobni tozalash va takrorlarni kamaytirish (Post-processing)
# ---------------------------------------------------------------------------
_FILLER_OPENER_RE = re.compile(
    r"^(?:"
    r"(?:ha,?\s*)?albatta[!.,:\s]+|"
    r"sizga\s+yordam\s+berishdan\s+(?:juda\s+)?xursandman[!.,:\s]+|"
    r"albatta,?\s+men\s+sizga\s+(?:bu\s+borada\s+)?yordam\s+bera\s+olaman[!.,:\s]+|"
    r"mana\s+(?:sizning\s+)?javob(?:ingiz)?[:\s]+|"
    r"savolingiz\s+uchun\s+rahmat[!.,:\s]+"
    r")",
    re.I,
)

_EMOTION_PREFIX_RE = re.compile(r"^(\[\s*\w+\s*\]\s*)")
_CODE_BLOCK_RE = re.compile(r"(```[\s\S]*?```)")


def _sentence_tokens(sentence: str) -> set[str]:
    words = re.findall(r"[a-z0-9']+", to_latin(sentence).lower())
    return {w for w in words if len(w) >= 3}


def _dedupe_text_segment(segment: str) -> str:
    """Matn bo'lagidagi takroriy yoki mazmunan bir xil gaplarni olib tashlaydi."""
    lines = segment.splitlines()
    out_lines: list[str] = []
    seen_sentences: list[set[str]] = []

    for line in lines:
        stripped = line.strip()
        if not stripped:
            out_lines.append(line)
            continue

        # Bullet yoki sarlavha qatorlari bo'lsa qator bo'yicha tekshiramiz
        if stripped.startswith(("-", "*", "#")) or re.match(r"^\d+[.)]\s", stripped):
            toks = _sentence_tokens(stripped)
            if toks and any(
                len(toks & prev) / max(len(toks | prev), 1) >= 0.88
                for prev in seen_sentences
            ):
                continue
            if toks:
                seen_sentences.append(toks)
            out_lines.append(line)
            continue

        # Oddiy paragrafni gaplarga bo'lib tekshiramiz
        parts = re.split(r"(?<=[.!?])\s+", stripped)
        kept: list[str] = []
        for p in parts:
            toks = _sentence_tokens(p)
            if len(toks) >= 3 and any(
                len(toks & prev) / max(len(toks | prev), 1) >= 0.85
                for prev in seen_sentences
            ):
                continue
            if toks:
                seen_sentences.append(toks)
            kept.append(p)
        if kept:
            out_lines.append(" ".join(kept))

    return "\n".join(out_lines)


def refine_response(
    text: str,
    plan: ResponsePlan | None = None,
    history: list[dict] | None = None,
) -> str:
    """
    Javobdan keraksiz robotga xos kirish iboralarini va takroriy gaplarni
    tozalaydi. Kod bloklari va [emotion] tegi daxlsiz qoladi.
    """
    raw = (text or "").strip()
    if not raw:
        return raw

    emo_prefix = ""
    m_emo = _EMOTION_PREFIX_RE.match(raw)
    if m_emo:
        emo_prefix = m_emo.group(1)
        raw = raw[m_emo.end():].strip()

    # MICRO va SHORT rejimlarda faqat haqiqiy mazmun qolsa, boshidagi shablon kirishlarni olib tashlash
    if plan is not None and plan.mode in (MODE_MICRO, MODE_SHORT):
        for _ in range(3):
            stripped = _FILLER_OPENER_RE.sub("", raw, count=1).strip()
            if stripped == raw or len(stripped) < 2:
                break
            raw = stripped[0].upper() + stripped[1:] if stripped[0].islower() else stripped

    # Kod bloklarini ajratib olib, faqat oddiy matn qismlarida takrorlarni tozalaymiz
    chunks = _CODE_BLOCK_RE.split(raw)
    cleaned_chunks: list[str] = []
    for chunk in chunks:
        if chunk.startswith("```"):
            cleaned_chunks.append(chunk)
        else:
            cleaned_chunks.append(_dedupe_text_segment(chunk))
    result = "".join(cleaned_chunks).strip()
    result = re.sub(r"\n{3,}", "\n\n", result)

    return f"{emo_prefix}{result}".strip()
