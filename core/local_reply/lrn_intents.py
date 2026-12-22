"""Intent Detector: LRN ning 20 kategoriyasi uchun niyat aniqlash.

Faqat kalit so'z matching bilan cheklanmaydi: ibora (word boundary),
o'xshashlik (fuzzy) va kontekst belgilari birgalikda ishlatiladi.
Kirillcha matn `normalize()` orqali lotinga o'giriladi, shuning uchun
ruscha iboralar ham lotin ko'rinishida yozilgan.
"""
from __future__ import annotations

from dataclasses import dataclass

from core.local_reply.matcher import similarity
from core.local_reply.normalize import normalize

# Har bir intent uchun iboralar (o'zbek, rus (lotin), ingliz).
INTENT_PHRASES: dict[str, tuple[str, ...]] = {
    "greeting": (
        "salom", "assalomu alaykum", "assalom", "assalom aleykum", "xayrli tong",
        "xayrli kun", "xayrli kech", "xayrli tun", "hello", "hi",
        "hey", "privet", "zdravstvuyte", "dobroe utro", "dobryy den",
        "dobryy vecher", "good morning", "good afternoon", "good evening",
    ),
    "farewell": (
        "xayr", "xayr salomat", "xayr salom", "ko'rishguncha", "ko'rishguncha",
        "salomat bo'l", "salomat bo'ling", "yaxshi qol", "yaxshi qoling",
        "keyin gaplashamiz", "hozircha", "poka", "do svidaniya", "proshchay",
        "bye", "goodbye", "good bye", "see you", "see you later", "good night",
    ),
    "wellbeing": (
        "qalaysan", "qalaysiz", "qalesan", "yaxshimisan", "yaxshimisiz",
        "ahvoling qalay", "ahvolingiz qalay", "ishlaring qalay", "ishlaringiz qalay",
        "qandaysan", "qandaysiz", "holing qalay", "how are you", "how is it going",
        "how are you doing", "what's up", "kak dela", "kak ty", "kak samochuvstvie",
    ),
    "thanks": (
        "rahmat", "raxmat", "tashakkur", "katta rahmat", "rahmat sizga",
        "rahmat senga", "minnatdorman", "spasibo", "blagodaryu", "thanks",
        "thank you", "thank u", "thx", "appreciate it",
    ),
    "apology": (
        "kechirasiz", "kechir", "kechiring", "uzr", "uzr so'rayman", "kechirim so'rayman",
        "aybdorman", "xatolik uchun uzr", "sorry", "i am sorry", "i'm sorry", "forgive me",
        "my bad", "izvini", "izvinite", "prosti", "prostite", "vinovat",
    ),
    "praise": (
        "zo'r", "zor", "ajoyib", "a'lo", "yaxshi ish", "uper", "super", "bravo",
        "qoyil", "sen zo'rsan", "siz zo'rsiz", "juda yaxshi", "yaxshi javob",
        "sen aqllisan", "great job", "well done", "awesome", "excellent", "amazing",
        "good job", "nice work", "molodets", "otlichno", "super rabota",
    ),
    "humor": (
        "hazil", "hazil qildim", "kuldim", "kuldir", "kulgili", "qiziq", "lol",
        "haha", "xaxa", "hihi", "shunaqa hazil", "joke", "funny", "laugh", "haha",
        "smex", "shutka", "smeshno",
    ),
    "simple_questions": (
        "nima gap", "nimalar gap", "nimalar bo'lyapti", "qanday yangiliklar",
        "nima yangilik", "yangiliklar bormi", "sen kimsan", "siz kimsiz",
        "isming nima", "ismingiz nima", "nima qilyapsan", "nima qilyapsiz",
        "what are you doing", "what is your name", "who are you", "what's new",
        "chem zanimaeshsya", "kto ty", "kak tebya zovut", "chto novogo",
    ),
    "confirmation": (
        "ha", "xo'p", "mayli", "ok", "okay", "albatta", "roziman", "to'g'ri",
        "ha to'g'ri", "shunday", "kelishdik", "yes", "sure", "agreed", "of course",
        "da", "khorosho", "ladno", "soglasen", "soglasna", "verno",
    ),
    "refusal": (
        "yo'q", "yoq", "kerak emas", "xohlamayman", "istamayman", "mumkin emas",
        "rad etaman", "qo'shilmayman", "no", "nope", "not now", "i don't want",
        "ne ob etom", "net", "otkaz", "ne nado", "ne khotu",
    ),
    "surprise": (
        "voy", "qoyil", "ajab", "rostdanmi", "ciddi", "ciddimi", "rostdan",
        "hayratlanarli", "wow", "really", "omg", "no way", "unbelievable",
        "nado zhe", "nichego sebe", "vot eto da", "pravda",
    ),
    "joy": (
        "xursandman", "baxtliman", "zo'r bo'ldi", "quvonaman", "xursand bo'ldim",
        "yay", "happy", "i'm happy", "im happy", "great news", "ura",
        "ura", "rad", "ya rad", "prekrasno",
    ),
    "boredom": (
        "zerikdim", "zerikaman", "zerikish", "ko'ngil xushlik", "tinka madorim quridi",
        "bored", "i am bored", "i'm bored", "boring", "skuchno", "mne skuchno",
        "nadоеlo", "nadoelo",
    ),
    "help": (
        "yordam", "yordam ber", "yordam bering", "ko'mak", "ko'maklash", "maslahat",
        "maslahat ber", "yordam kerak", "nima qilay", "help me", "help", "can you help",
        "assist", "pomogi", "pomogite", "nuzhna pomoshch", "sovet",
    ),
    "continue_conversation": (
        "davom et", "davom ettir", "yana gapir", "yana ayt", "keyin nima",
        "keyin nima bo'ldi", "davomi bormi", "undan keyin", "continue", "go on",
        "tell me more", "what happened next", "prodolzhay", "dalshe", "a chto potom",
    ),
    "start_conversation": (
        "suhbat boshlaymiz", "gaplashamizmi", "gaplashib olamizmi",
        "nima haqida gaplashamiz", "nimalarni gaplashamiz", "suhbatga tayyormisan",
        "let's talk", "lets talk", "can we talk", "talk to me", "pogovorim",
        "davay pogovorim", "obsudim",
    ),
    "waiting_answer": (
        "javob kutayapman", "javob ber", "javob bering", "tezroq javob", "kutaman",
        "javob qachon", "qachon javob berasan", "answer me", "i am waiting",
        "waiting for answer", "otvet", "otvet mne", "zhdu otvet", "kogda otvet",
    ),
    "misunderstanding": (
        "tushunmadim", "tushunmayapman", "nima deding", "nima dediniz", "takrorla",
        "takrorlang", "aniqroq ayt", "aniqlashtir", "boshqacha tushuntir",
        "i don't understand", "i dont understand", "what do you mean", "repeat",
        "explain again", "ne ponyal", "ne ponimayu", "povtori", "obyasni",
    ),
    "daily_chat": (
        "bugun nima qilding", "bugun nimalar qilding", "kuning qanday o'tdi",
        "qanday kun bo'ldi", "kundalik", "hayot qalay", "ishlar qalay bugun",
        "how was your day", "what did you do today", "how is life",
        "kak proshyol den", "chto delal segodnya", "kak dela segodnya",
    ),
    "emotional_support": (
        "xafaman", "xafa", "yomonman", "yomon his", "charchadim", "charchaganman",
        "tushkunlikdaman", "stress", "qayg'uraman", "qayg'u", "yig'layapman",
        "tushkun", "ruhiy tushkin", "sad", "i am sad", "i'm sad", "tired",
        "i am tired", "i'm tired", "upset", "stressed", "depressed", "lonely",
        "grustno", "mne grustno", "ustal", "ya ustal", "plokho", "odinoko",
    ),
}

# Legacy intentlar bilan mos keladigan kategoriyalar (dvigatelda legacy ustuvor).
LEGACY_INTENTS = frozenset({
    "greeting", "farewell", "wellbeing", "thanks", "simple_questions",
    "confirmation", "refusal",
})

MATCH_THRESHOLD = 0.84
FUZZY_MIN_LEN = 4


@dataclass(frozen=True)
class IntentMatch:
    intent: str
    confidence: float
    method: str  # exact | phrase | fuzzy | none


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


def _score(norm: str, phrase: str) -> tuple[float, str]:
    padded = f" {norm} "
    if f" {phrase} " in padded:
        return 1.0, "exact"
    if " " in phrase and phrase in norm:
        # Ko'p so'zli ibora gap ichida kelsa.
        return 0.9, "phrase"
    if " " not in phrase:
        # Bitta so'z boshqa so'z ichida qatnashmasin ("ha" != "haqida").
        return 0.0, "none"
    score = similarity(norm, phrase)
    if len(phrase) >= FUZZY_MIN_LEN and score >= MATCH_THRESHOLD:
        return score, "fuzzy"
    return 0.0, "none"


def detect_intent(text: str) -> IntentMatch:
    """Matndan LRN intentini aniqlaydi."""
    norm = normalize(text)
    if not norm:
        return IntentMatch("unknown", 0.0, "none")
    best = IntentMatch("unknown", 0.0, "none")
    for intent, phrases in _NORM_PHRASES.items():
        for phrase in phrases:
            score, method = _score(norm, phrase)
            if score > best.confidence:
                best = IntentMatch(intent, float(score), method)
    if best.confidence >= MATCH_THRESHOLD:
        return best
    return IntentMatch("unknown", best.confidence, "none")


def phrases_for(intent: str) -> tuple[str, ...]:
    return _NORM_PHRASES.get(intent, ())
