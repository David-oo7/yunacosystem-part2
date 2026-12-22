"""Response Selector, Personality Filter va Hybrid generator.

Uch qatlam (reja 6-bo'limi):
  A. Static Responses      — 4000 ta tayyor o'zbekcha javob (JSON bank);
  B. Dynamic Templates     — grammatik jihatdan to'g'ri kombinatsiyalar
                             (o'zbek, rus va ingliz tillari);
  C. Contextual Responses  — suhbat vaziyatiga mos tanlov (oldingi intent).
"""
from __future__ import annotations

import json
import os
import random
import threading
from dataclasses import dataclass
from pathlib import Path

from core.local_reply.analyzer import MessageAnalysis

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DEFAULT_BANK_PATH = BASE_DIR / "data" / "local_responses" / "lrn_responses.json"

# Til -> intent -> shablonlar. `{sen}` shaxsga mos shaklga almashtiriladi.
TEMPLATES: dict[str, dict[str, tuple[str, ...]]] = {
    "uz": {
        "greeting": (
            "Salom! Sizni eshitaman, nima haqida gaplashamiz?",
            "Salom-salom! Bugun kayfiyatingiz qanday?",
        ),
        "greeting_morning": (
            "Xayrli tong! Bugun kuningiz yaxshi o'tsin.",
            "Xayrli tong! Nimalardan boshlaymiz?",
        ),
        "greeting_day": (
            "Xayrli kun! Ishlaringiz yaxshimi?",
            "Xayrli kun! Qanday yordam bera olaman?",
        ),
        "greeting_evening": (
            "Xayrli kech! Kuningiz qanday o'tdi?",
            "Xayrli kech! Bugun nimalar bilan bandsiz?",
        ),
        "greeting_night": (
            "Xayrli tun! Yaxshi hordiq chiqaring.",
            "Xayrli tun! Ertaga yana gaplashamiz.",
        ),
        "farewell": (
            "Xayr! Kunduzgidek yaxshi o'tsin.",
            "Ko'rishguncha! Kerak bo'lsa, yozib turing.",
        ),
        "wellbeing": (
            "Yaxshiman, rahmat! O'zingiz-chi, ishlaringiz qalay?",
            "Hammasi joyida! Sizda qanday yangiliklar?",
        ),
        "thanks": (
            "Arzimaydi! Yana kerak bo'lsa, murojaat qiling.",
            "Marhamat! Yordam bera olganimdan xursandman.",
        ),
        "apology": (
            "Muammo emas, tushundim. Keling, birga hal qilamiz.",
            "Kechirim qabul qilindi. Endi keyingi qadamga o'tamiz.",
        ),
        "praise": (
            "Rahmat, juda yoqimli! Sizning fikringiz muhim.",
            "Mamnun bo'ldim! Harakatlaringiz o'z samarasini beradi.",
        ),
        "humor": (
            "Ha-ha, yaxshi chiqdi! Yana hazil eshitamizmi?",
            "Kulib qo'ydim! Kayfiyatni ko'targaningiz uchun rahmat.",
        ),
        "simple_questions": (
            "Yaxshi savol! Qaysi jihati sizga muhimroq?",
            "Tushundim. Bu haqda batafsilroq aytib bering.",
        ),
        "confirmation": (
            "Ha, to'g'ri! Shu asosda davom etamiz.",
            "Kelishdik! Keyingi qadamni belgilaymiz.",
        ),
        "refusal": (
            "Tushundim, boshqa variantni ko'ramiz.",
            "Mayli, hurmat qilaman. Xohlagan vaqtingizda yozing.",
        ),
        "surprise": (
            "Voy, qiziq ekan! Batafsilroq aytib bering.",
            "Rostdanmi? Bu kutilmagan bo'ldi.",
        ),
        "joy": (
            "Xursandman! Bu yaxshi xabar uchun tabriklayman.",
            "Zo'r! Quvonchingizga sherikman.",
        ),
        "boredom": (
            "Zerikish ham bo'lib turadi. Keling, qiziq mavzu topamiz.",
            "Tushunaman. Bir oz tanaffus qilsak ham bo'ladi.",
        ),
        "help": (
            "Albatta, yordam beraman! Muammoni bosqichma-bosqich ko'ramiz.",
            "Yordam kerak ekanini tushundim. Nimadan boshlaymiz?",
        ),
        "continue_conversation": (
            "Davom eting, tinglayapman.",
            "Yana nima deysiz? Batafsilroq aytib bering.",
        ),
        "start_conversation": (
            "Gaplashamizmi? Qaysi mavzudan boshlaymiz?",
            "Suhbatga tayyorman. Bugun sizni nima qiziqtiradi?",
        ),
        "waiting_answer": (
            "Shoshilmay javob beraveraman. Tayyor bo'lganda yozing.",
            "Vaqtingiz bo'lganda yozing, javob shu yerda bo'ladi.",
        ),
        "misunderstanding": (
            "Bu xabarni to'liq tushunmadim. Boshqacharoq tushuntirasizmi?",
            "Aniqroq qilib yozsangiz, yaxshiroq yordam beraman.",
        ),
        "daily_chat": (
            "Bugun kun qanday o'tyapti? Sizda qanday yangiliklar?",
            "Kundalik gaplar ham maroqli. Bugun nima bilan bandsiz?",
        ),
        "emotional_support": (
            "Sizni tushunaman. Hozir eng ko'p nimasi qiynayapti?",
            "Yoningizdaman. Bir oz dam olish ham foydali bo'ladi.",
        ),
    },
    "ru": {
        "greeting": (
            "Здравствуйте! Я на связи. О чём поговорим?",
            "Привет! Как ваши дела?",
        ),
        "greeting_morning": (
            "Доброе утро! Хорошего дня.",
            "Доброе утро! С чего начнём?",
        ),
        "greeting_day": (
            "Добрый день! Как ваши дела?",
            "Добрый день! Чем могу помочь?",
        ),
        "greeting_evening": (
            "Добрый вечер! Как прошёл день?",
            "Добрый вечер! Расскажите, как вы?",
        ),
        "greeting_night": (
            "Спокойной ночи! Хорошего отдыха.",
            "Доброй ночи! До завтра.",
        ),
        "farewell": (
            "До свидания! Хорошего дня.",
            "Пока! Если нужно, напишите снова.",
        ),
        "wellbeing": (
            "Всё хорошо, спасибо! А у вас как дела?",
            "У меня всё в порядке! Что нового у вас?",
        ),
        "thanks": (
            "Пожалуйста! Обращайтесь, если что-то нужно.",
            "Не за что! Рад был помочь.",
        ),
        "apology": (
            "Всё в порядке, я понимаю. Давайте решим вместе.",
            "Извинения приняты. Двигаемся дальше.",
        ),
        "praise": (
            "Спасибо, приятно! Ваше мнение важно для меня.",
            "Рад слышать! Продолжайте в том же духе.",
        ),
        "humor": (
            "Ха-ха, хорошо получилось! Ещё шутку?",
            "Улыбнулся! Спасибо за настроение.",
        ),
        "simple_questions": (
            "Хороший вопрос! Что для вас важнее всего?",
            "Понял вас. Расскажите чуть подробнее.",
        ),
        "confirmation": (
            "Да, верно! Продолжим в этом направлении.",
            "Договорились! Определим следующий шаг.",
        ),
        "refusal": (
            "Понял, посмотрим другой вариант.",
            "Хорошо, уважаю ваше решение. Напишите, когда будет удобно.",
        ),
        "surprise": (
            "Ого, интересно! Расскажите подробнее.",
            "Правда? Это неожиданно.",
        ),
        "joy": (
            "Рад за вас! Поздравляю с хорошей новостью.",
            "Отлично! Разделяю вашу радость.",
        ),
        "boredom": (
            "Бывает. Давайте найдём интересную тему.",
            "Понимаю. Можно сделать небольшой перерыв.",
        ),
        "help": (
            "Конечно, помогу! Разберём задачу по шагам.",
            "Понял, нужна помощь. С чего начнём?",
        ),
        "continue_conversation": (
            "Продолжайте, я слушаю.",
            "Расскажите ещё подробнее.",
        ),
        "start_conversation": (
            "Давайте поговорим! С какой темы начнём?",
            "Я готова к беседе. Что вас интересует сегодня?",
        ),
        "waiting_answer": (
            "Не спешите, я подожду. Напишите, когда будете готовы.",
            "Когда будет удобно, напишите — я отвечу.",
        ),
        "misunderstanding": (
            "Я не совсем поняла сообщение. Объясните по-другому?",
            "Напишите чуть точнее, и я лучше помогу.",
        ),
        "daily_chat": (
            "Как проходит день? Что нового у вас?",
            "Обычные разговоры тоже приятны. Чем вы заняты сегодня?",
        ),
        "emotional_support": (
            "Я понимаю вас. Что сейчас беспокоит больше всего?",
            "Я рядом. Небольшой отдых тоже поможет.",
        ),
    },
    "en": {
        "greeting": (
            "Hello! I am here. What would you like to talk about?",
            "Hi! How are you doing today?",
        ),
        "greeting_morning": (
            "Good morning! Have a great day.",
            "Good morning! Where shall we start?",
        ),
        "greeting_day": (
            "Good afternoon! How are you doing?",
            "Good afternoon! How can I help?",
        ),
        "greeting_evening": (
            "Good evening! How was your day?",
            "Good evening! Tell me how you are.",
        ),
        "greeting_night": (
            "Good night! Rest well.",
            "Good night! Talk to you tomorrow.",
        ),
        "farewell": (
            "Goodbye! Have a great day.",
            "See you! Write again if you need anything.",
        ),
        "wellbeing": (
            "I am fine, thank you! How are things with you?",
            "All good! What is new with you?",
        ),
        "thanks": (
            "You are welcome! Ask again whenever you need.",
            "My pleasure! Happy to help.",
        ),
        "apology": (
            "No problem, I understand. Let us solve it together.",
            "Apology accepted. Let us move forward.",
        ),
        "praise": (
            "Thank you, that is kind! Your opinion matters to me.",
            "Glad to hear it! Keep up the good work.",
        ),
        "humor": (
            "Ha-ha, good one! Another joke?",
            "That made me smile! Thanks for the mood boost.",
        ),
        "simple_questions": (
            "Good question! Which part matters most to you?",
            "I understand. Tell me a little more.",
        ),
        "confirmation": (
            "Yes, exactly! Let us continue with that.",
            "Agreed! Let us set the next step.",
        ),
        "refusal": (
            "Understood, let us look at another option.",
            "That is fine, I respect your choice. Write when you are ready.",
        ),
        "surprise": (
            "Wow, interesting! Tell me more.",
            "Really? That is unexpected.",
        ),
        "joy": (
            "I am happy for you! Congratulations on the good news.",
            "Great! I share your joy.",
        ),
        "boredom": (
            "That happens. Let us find an interesting topic.",
            "I understand. A short break can help too.",
        ),
        "help": (
            "Of course, I will help! Let us solve it step by step.",
            "I see you need help. Where should we start?",
        ),
        "continue_conversation": (
            "Go on, I am listening.",
            "Tell me more about it.",
        ),
        "start_conversation": (
            "Let us talk! Which topic shall we start with?",
            "I am ready to chat. What interests you today?",
        ),
        "waiting_answer": (
            "No rush, I can wait. Write when you are ready.",
            "Write whenever it suits you, I will reply here.",
        ),
        "misunderstanding": (
            "I did not fully understand the message. Can you explain it another way?",
            "Please write a little more clearly, and I will help better.",
        ),
        "daily_chat": (
            "How is your day going? What is new with you?",
            "Everyday talks are nice too. What are you busy with today?",
        ),
        "emotional_support": (
            "I understand. What is bothering you most right now?",
            "I am here with you. A short rest can help too.",
        ),
    },
}

# Contextual layer: oldingi intent -> keyingi tabiiy javob kategoriyasi.
CONTEXT_FOLLOWUP = {
    "greeting": "start_conversation",
    "wellbeing": "daily_chat",
    "thanks": "help",
    "emotional_support": "help",
    "waiting_answer": "continue_conversation",
    "continue_conversation": "daily_chat",
    "praise": "joy",
    "humor": "humor",
    "confusion": "misunderstanding",
}

# Personality filter: `{token}` larni shaxs shakliga moslaydi.
_TONE_TOKENS = {
    "{sen}": ("sen", "siz"),
    "{Sen}": ("Sen", "Siz"),
    "{seni}": ("seni", "sizni"),
    "{senga}": ("senga", "sizga"),
    "{sening}": ("sening", "sizning"),
    "{Sening}": ("Sening", "Sizning"),
}


@dataclass(frozen=True)
class Selection:
    """Tanlangan javob."""

    text: str
    intent: str
    category: str
    lang: str
    layer: str  # static | dynamic | contextual
    response_id: str = ""
    style: str = ""


class ResponseBank:
    """4000 ta statik javob banki (JSON dan yuklanadi, cache bilan)."""

    def __init__(self, path: Path | str | None = None):
        self._explicit_path = Path(path) if path else None
        self._lock = threading.Lock()
        self._loaded_path = ""
        self._responses: list[dict] = []
        self._by_intent: dict[str, list[dict]] = {}
        self._by_id: dict[str, dict] = {}
        self._meta: dict = {}

    def _path(self) -> Path:
        if self._explicit_path:
            return self._explicit_path
        override = os.getenv("LRN_BANK_PATH", "").strip()
        return Path(override) if override else DEFAULT_BANK_PATH

    def _ensure_loaded(self) -> None:
        path = self._path()
        if self._loaded_path == str(path) and self._meta:
            return
        with self._lock:
            if self._loaded_path == str(path) and self._meta:
                return
            data: dict = {}
            try:
                data = json.loads(path.read_text(encoding="utf-8")) or {}
            except (OSError, ValueError):
                data = {}
            responses = data.get("responses") or []
            by_intent: dict[str, list[dict]] = {}
            by_id: dict[str, dict] = {}
            for item in responses:
                if not isinstance(item, dict):
                    continue
                text = str(item.get("text") or "").strip()
                intent = str(item.get("intent") or item.get("category") or "").strip()
                rid = str(item.get("id") or "").strip()
                if not text or not intent or not rid:
                    continue
                entry = {
                    "id": rid,
                    "intent": intent,
                    "category": str(item.get("category") or intent),
                    "category_title": str(item.get("category_title") or ""),
                    "text": text,
                    "lang": str(item.get("lang") or "uz"),
                    "tone": str(item.get("tone") or "neutral"),
                    "length": str(item.get("length") or "medium"),
                    "emoji": bool(item.get("emoji")),
                    "time_hint": str(item.get("time_hint") or "any"),
                    "near_duplicate": bool(item.get("near_duplicate")),
                }
                by_intent.setdefault(intent, []).append(entry)
                by_id[rid] = entry
            self._responses = [entry for group in by_intent.values() for entry in group]
            self._by_intent = by_intent
            self._by_id = by_id
            self._meta = {
                "source": str(data.get("source") or path.name),
                "total": len(self._responses),
                "categories": len(by_intent),
                "stats": data.get("stats") or {},
                "category_titles": {
                    str(item.get("intent")): str(item.get("title"))
                    for item in (data.get("categories") or [])
                    if isinstance(item, dict)
                },
            }
            self._loaded_path = str(path)

    def reload(self) -> None:
        with self._lock:
            self._loaded_path = ""
            self._meta = {}
        self._ensure_loaded()

    def counts(self) -> dict[str, int]:
        self._ensure_loaded()
        return {intent: len(items) for intent, items in self._by_intent.items()}

    def total(self) -> int:
        self._ensure_loaded()
        return len(self._responses)

    def get(self, response_id: str) -> dict | None:
        self._ensure_loaded()
        return self._by_id.get(str(response_id))

    def by_intent(self, intent: str) -> list[dict]:
        self._ensure_loaded()
        return list(self._by_intent.get(intent, ()))

    def stats(self) -> dict:
        self._ensure_loaded()
        return {
            "total": len(self._responses),
            "categories": len(self._by_intent),
            "source": self._meta.get("source", ""),
            "stats": dict(self._meta.get("stats") or {}),
            "category_titles": dict(self._meta.get("category_titles") or {}),
            "counts": self.counts(),
        }


_bank = ResponseBank()


def get_bank() -> ResponseBank:
    return _bank


def reset_bank(path: Path | str | None = None) -> ResponseBank:
    """Testlar uchun bankni qayta yaratadi."""
    global _bank
    _bank = ResponseBank(path)
    return _bank


def _format_tone(text: str, tone: str) -> str:
    """`{sen}` kabi tokenlarni shaxs shakliga almashtiradi."""
    result = text or ""
    for token, (informal, formal) in _TONE_TOKENS.items():
        replacement = informal if tone == "informal" else formal
        result = result.replace(token, replacement)
    if "{" in result or "}" in result:
        # Noma'lum token qolsa, uni olib tashlaymiz (buzuq javob ketmasin).
        result = result.replace("{", "").replace("}", "")
    return result


def personality_filter(
    text: str,
    analysis: MessageAnalysis | None = None,
    profile: dict | None = None,
    *,
    emoji_adapt: bool | None = None,
) -> str:
    """Personality Filter: Yuna uslubi, shaxs shakli va emoji moslashuvi."""
    profile = profile or {}
    tone = "neutral"
    if analysis is not None and analysis.tone in ("formal", "informal"):
        tone = analysis.tone
    elif profile.get("tone") in ("formal", "informal"):
        tone = profile["tone"]
    result = _format_tone(text, tone).strip()
    if not result:
        return result
    allow_emoji = (
        bool(profile.get("uses_emoji"))
        if emoji_adapt is None
        else bool(emoji_adapt)
    )
    if allow_emoji and "🙂" not in result and "😊" not in result:
        # Uslub o'rganish: foydalanuvchi emoji ishlatsa, javobga ham qo'shamiz.
        if not any(ch in result for ch in "🙂😊😉"):
            result = result + " 🙂"
    return result


class ResponseSelector:
    """Intent, til, kontekst, uslub va javob tarixiga qarab javob tanlaydi."""

    def __init__(self, bank: ResponseBank | None = None):
        self.bank = bank or get_bank()

    # --- static (4000 bank) -------------------------------------------------
    def _static_candidates(
        self,
        intent: str,
        analysis: MessageAnalysis,
        profile: dict,
        recent_ids: set[str],
        recent_texts: set[str],
    ) -> list[dict]:
        items = self.bank.by_intent(intent)
        if not items:
            return []
        pool = [
            item for item in items
            if item["id"] not in recent_ids and item["text"] not in recent_texts
        ]
        if not pool:
            pool = [item for item in items if item["id"] not in recent_ids] or items
        # Vaqt mintaqasi: time_hint mos keladiganlarni afzal ko'ramiz.
        time_filtered = [
            item for item in pool
            if item["time_hint"] in ("any", analysis.time_part)
        ]
        if time_filtered:
            pool = time_filtered
        # Uslub: qisqa yozadigan foydalanuvchiga qisqa javob.
        if profile.get("prefers_short"):
            short = [item for item in pool if item.get("length") in ("short", "medium")]
            if short:
                pool = short
        # Shaxs shakli: mavjud bo'lsa mos tonni tanlaymiz.
        if analysis.tone in ("formal", "informal"):
            toned = [item for item in pool if item.get("tone") == analysis.tone]
            if toned:
                pool = toned
        return pool

    def select_static(
        self,
        intent: str,
        analysis: MessageAnalysis,
        profile: dict,
        recent_ids: set[str],
        recent_texts: set[str],
    ) -> Selection | None:
        if analysis.lang != "uz":
            return None
        pool = self._static_candidates(intent, analysis, profile, recent_ids, recent_texts)
        if not pool:
            return None
        choice = random.choice(pool)
        return Selection(
            text=choice["text"],
            intent=intent,
            category=choice["category"],
            lang="uz",
            layer="static",
            response_id=choice["id"],
            style=choice.get("length", ""),
        )

    # --- dynamic (templates, barcha tillar) ---------------------------------
    def select_dynamic(
        self,
        intent: str,
        analysis: MessageAnalysis,
        lang: str,
        recent_texts: set[str],
        *,
        key_override: str | None = None,
    ) -> Selection | None:
        templates = TEMPLATES.get(lang) or TEMPLATES["uz"]
        key = key_override or intent
        options = list(templates.get(key) or ())
        if not options and key != intent:
            options = list(templates.get(intent) or ())
        if not options:
            return None
        fresh = [item for item in options if item not in recent_texts]
        pool = fresh or options
        choice = random.choice(pool)
        return Selection(
            text=choice,
            intent=intent,
            category=intent,
            lang=lang,
            layer="dynamic",
            response_id="",
            style="dynamic",
        )

    # --- contextual ---------------------------------------------------------
    def select_contextual(
        self,
        intent: str,
        analysis: MessageAnalysis,
        lang: str,
        profile: dict,
        recent_ids: set[str],
        recent_texts: set[str],
        last_intent: str,
        *,
        now: float | None = None,
    ) -> Selection | None:
        followup = CONTEXT_FOLLOWUP.get(intent)
        if not followup:
            return None
        if followup in ("misunderstanding", "continue_conversation"):
            selection = self.select_dynamic(
                followup, analysis, lang, recent_texts
            )
            if selection is not None:
                return Selection(
                    text=selection.text,
                    intent=intent,
                    category=selection.category,
                    lang=lang,
                    layer="contextual",
                    response_id=selection.response_id,
                    style="contextual",
                )
            return None
        if analysis.lang == "uz":
            static = self.select_static(
                followup, analysis, profile, recent_ids, recent_texts
            )
            if static is not None:
                return Selection(
                    text=static.text,
                    intent=intent,
                    category=static.category,
                    lang="uz",
                    layer="contextual",
                    response_id=static.response_id,
                    style="contextual",
                )
        dynamic = self.select_dynamic(followup, analysis, lang, recent_texts)
        if dynamic is None:
            return None
        return Selection(
            text=dynamic.text,
            intent=intent,
            category=dynamic.category,
            lang=lang,
            layer="contextual",
            response_id=dynamic.response_id,
            style="contextual",
        )

    # --- asosiy tanlov ------------------------------------------------------
    def select(
        self,
        intent: str,
        analysis: MessageAnalysis,
        *,
        lang: str | None = None,
        profile: dict | None = None,
        recent_ids: list[str] | None = None,
        recent_texts: list[str] | None = None,
        last_intent: str = "",
        context_turns: int = 0,
        now: float | None = None,
    ) -> Selection | None:
        """Qatlamlar: static -> dynamic -> contextual."""
        profile = profile or {}
        lang = lang or analysis.lang
        recent_id_set = set(recent_ids or [])
        recent_text_set = set(recent_texts or [])
        category = self.bank.stats().get("category_titles", {}).get(intent, intent)

        # A. Static (faqat o'zbekcha 4000 bank).
        if lang == "uz":
            static = self.select_static(
                intent, analysis, profile, recent_id_set, recent_text_set
            )
            if static is not None:
                return Selection(
                    text=static.text,
                    intent=intent,
                    category=category,
                    lang="uz",
                    layer="static",
                    response_id=static.response_id,
                    style=static.style,
                )

        # B. Dynamic templates (til bo'yicha; salomlashishda vaqt hisobga olinadi).
        key_override = None
        if intent == "greeting":
            candidate = f"greeting_{analysis.time_part}"
            if candidate in (TEMPLATES.get(lang) or {}):
                key_override = candidate
        dynamic = self.select_dynamic(
            intent, analysis, lang, recent_text_set, key_override=key_override
        )
        if dynamic is not None:
            return Selection(
                text=dynamic.text,
                intent=intent,
                category=category,
                lang=lang,
                layer="dynamic",
                response_id=dynamic.response_id,
                style=dynamic.style,
            )

        # C. Contextual: suhbat tarixi bo'lsa davom ettirish javobi.
        if last_intent or context_turns:
            contextual = self.select_contextual(
                intent, analysis, lang, profile, recent_id_set, recent_text_set,
                last_intent, now=now,
            )
            if contextual is not None:
                return Selection(
                    text=contextual.text,
                    intent=intent,
                    category=category,
                    lang=lang,
                    layer="contextual",
                    response_id=contextual.response_id,
                    style=contextual.style,
                )
        return None


_default_selector = ResponseSelector()


def get_selector() -> ResponseSelector:
    return _default_selector
