"""
O'zbekcha matnni lokal javob tizimi uchun normallashtirish.

Vazifasi:
  - Katta/kichik harf, tinish belgilari va ortiqcha bo'shliqlarni tozalash.
  - Lotin/Kirill alifbolarini bitta (lotin) ko'rinishga keltirish.
  - Apostrof variantlarini (' ʻ ʼ ‘ ’ ` ´) bitta belgiga keltirish.
  - Sheva va tez-tez uchraydigan imlo xatolarini lug'at orqali tuzatish
    ("qalesan" -> "qalaysan", "slom" -> "salom", "nma" -> "nima").

Bu modul faqat matn bilan ishlaydi: tarmoqqa chiqmaydi va hech qanday
yon ta'sir qilmaydi.
"""
import difflib
import re
import unicodedata

# Turli apostrof belgilari bitta oddiy apostrofga keltiriladi.
_APOSTROPHES = "\u02bb\u02bc\u2018\u2019\u201b`\u00b4\u2032"
_APOSTROPHE_RE = re.compile(f"[{re.escape(_APOSTROPHES)}]")

# O'zbek kirill alifbosi -> lotin alifbosi.
_CYRILLIC_MAP = {
    "а": "a", "б": "b", "в": "v", "г": "g", "ғ": "g'", "д": "d",
    "е": "e", "ё": "yo", "ж": "j", "з": "z", "и": "i", "й": "y",
    "к": "k", "қ": "q", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ў": "o'",
    "ф": "f", "х": "x", "ҳ": "h", "ц": "ts", "ч": "ch", "ш": "sh",
    "щ": "sh", "ъ": "", "ы": "i", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}

# So'z (yoki ibora) darajasidagi normalizatsiya lug'ati. Kalitlar ham
# normallashtirilgan ko'rinishda bo'ladi.
_SLANG_MAP = {
    "qalesan": "qalaysan",
    "qalesiz": "qalaysiz",
    "qalaysanmi": "qalaysan",
    "nma": "nima",
    "nma gap": "nima gap",
    "nmagap": "nima gap",
    "slom": "salom",
    "sallom": "salom",
    "salomlar": "salom",
    "assalom": "assalomu alaykum",
    "assalomu": "assalomu alaykum",
    "alaykum": "assalomu alaykum",
    "qattasan": "qayerdasan",
    "qattasiz": "qayerdasiz",
    "qayerdasan": "qayerdasan",
    "qaerda": "qayerda",
    "qaerdasan": "qayerdasan",
    "qaer": "qayer",
    "hop": "xo'p",
    "hup": "xo'p",
    "xn": "xayr",
    "xayrli": "xayrli",
    "rahmat": "rahmat",
    "raxmat": "rahmat",
    "tashakur": "tashakkur",
    "tashakkkur": "tashakkur",
    "kattakon": "katta",
    "malades": "barakalla",
    "zooor": "zo'r",
    "zor": "zo'r",
    "yaxshimisan": "yaxshimisan",
    "kayfiyat": "kayfiyat",
    "nechchi": "nechchi",
    "necha": "necha",
    "soatnecha": "soat necha",
    "bugunnecha": "bugun necha",
    "dasturching": "dasturching",
    "yaratuvching": "yaratuvching",
    "qandaysan": "qandaysan",
    "bandmiz": "bandmiz",
}

# Apostrofli so'zlarning tinish belgilarisiz variantlari.
_SLANG_MAP.update({k.replace("'", ""): v for k, v in list(_SLANG_MAP.items()) if "'" in k})

_WORD_RE = re.compile(r"[a-z0-9']+")


def to_latin(text: str) -> str:
    """Kirill matnni lotin alifbosiga o'giradi (lotin matnga tegmaydi)."""
    lowered = (text or "").lower()
    return "".join(_CYRILLIC_MAP.get(ch, ch) for ch in lowered)


def normalize(text: str) -> str:
    """Matnni qidiruv uchun yagona ko'rinishga keltiradi."""
    if not text:
        return ""
    # Unicode'ni NFKC bilan birlashtiramiz (masalan, birikkan belgilar ajraladi).
    text = unicodedata.normalize("NFKC", text)
    text = _APOSTROPHE_RE.sub("'", text)
    text = to_latin(text)
    # Faqat harflar, raqamlar, apostrof va bo'shliq qoladi.
    text = re.sub(r"[^a-z0-9' ]+", " ", text)
    # Apostrofsiz qisqartmalar uchun ham bir xil ko'rinish.
    text = re.sub(r"\s+", " ", text).strip()
    # 3 va undan ortiq takrorlangan harflarni bittaga qisqartiramiz ("salooom").
    text = re.sub(r"(.)\1{2,}", r"\1", text)
    # Lug'at bo'yicha so'z/ibora almashtirish (uzun iboralar birinchi).
    for wrong in sorted(_SLANG_MAP, key=len, reverse=True):
        text = re.sub(rf"(?<!\w){re.escape(wrong)}(?!\w)", _SLANG_MAP[wrong], text)
    return re.sub(r"\s+", " ", text).strip()


def tokens(text: str) -> list[str]:
    """Normallashtirilgan matndan so'zlar ro'yxati."""
    return _WORD_RE.findall(normalize(text))


def similarity(left: str, right: str) -> float:
    """Ikki matn orasidagi 0..1 oralig'idagi o'xshashlik.

    SequenceMatcher (belgi darajasida) va Jaccard (so'z darajasida)
    natijalaridan kattasi olinadi - qisqa va xato yozilgan so'rovlarni
    ham, so'z tartibi o'zgargan iboralarni ham qamrab oladi.
    """
    if not left or not right:
        return 0.0
    if left == right:
        return 1.0
    ratio = difflib.SequenceMatcher(None, left, right).ratio()
    left_tokens, right_tokens = set(tokens(left)), set(tokens(right))
    union = left_tokens | right_tokens
    jaccard = len(left_tokens & right_tokens) / len(union) if union else 0.0
    return max(ratio, jaccard)
