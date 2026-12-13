"""Loglarni tozalash va xato turini aniqlash.

Log "ma'lumot", buyruq emas: tuzatuvchi AI'ga beriladigan matndan kalit,
token, telefon, karta va foydalanuvchi xabari kabi maxfiy narsalar olib
tashlanadi. Xato turi oddiy qoidalar bilan aniqlanadi (AI'siz ham ishlaydi).
"""
from __future__ import annotations

import re

MAX_LINES = 200
MAX_CHARS = 8000

# ---- tozalash ----

_PATTERNS = [
    # API kalitlar va tokenlar
    (re.compile(r"AIza[0-9A-Za-z_\-]{20,}"), "[kalit]"),
    (re.compile(r"sk-[A-Za-z0-9_\-]{16,}"), "[kalit]"),
    (re.compile(r"gsk_[A-Za-z0-9_\-]{16,}"), "[kalit]"),
    (re.compile(r"eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{6,}"), "[token]"),
    (re.compile(r"[0-9a-f]{32,}"), "[kalit]"),
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-]{12,}"), r"\1[maxfiy]"),
    (re.compile(r"(?i)((?:api[_-]?key|token|secret|password|parol)\s*[=:]\s*)\S+"), r"\1[maxfiy]"),
    # Telefon va karta
    (re.compile(r"\+\d[\d\s\-()]{8,}\d"), "[telefon]"),
    (re.compile(r"\b(?:\d[ -]?){13,19}\b"), "[karta]"),
]

_IMPORTANT = re.compile(
    r"(?i)(error|traceback|exception|critical|fatal|conflict|"
    r"not found|moduleNotFound|importerror|oauth|conflict: getupdates|"
    r"out of memory|oom|killed|timeout|timed out|refused|unauthorized|"
    r"forbidden|402|401|403|429|500|502|503|504|build failed|deploy failed)"
)


def scrub(text: str) -> str:
    """Maxfiy qiymatlarni `[belgi]` bilan almashtiradi."""
    out = text or ""
    for pattern, repl in _PATTERNS:
        out = pattern.sub(repl, out)
    return out


def pick_lines(text: str, limit: int = MAX_LINES) -> list[str]:
    """Faqat muhim qatorlarni ajratadi; topilmasa oxirgi qatorlar qaytadi."""
    lines = [line.rstrip() for line in (text or "").splitlines() if line.strip()]
    important = [line for line in lines if _IMPORTANT.search(line)]
    chosen = important or lines
    return chosen[-max(1, int(limit)):]


def excerpt(text: str, limit: int = MAX_LINES, max_chars: int = MAX_CHARS) -> str:
    """Tozalangan va qisqartirilgan log parchasi."""
    clean = scrub(text or "")
    lines = pick_lines(clean, limit=limit)
    out = "\n".join(lines)
    if len(out) > max_chars:
        out = out[-max_chars:]
    return out


def classify(text: str) -> dict:
    """Xato turini aniqlaydi: {"kind", "title", "advice"}."""
    low = (text or "").lower()

    def _has(*words: str) -> bool:
        return all(word in low for word in words)

    if _has("conflict") and "getupdates" in low:
        return {
            "kind": "conflict",
            "title": "Ikkita bot bir token'da polling qilyapti",
            "advice": "Lokal botni yoki yuna-cloud'ni to'xtating (bitta poller qolsin).",
        }
    if "modulenotfounderror" in low or "no module named" in low:
        return {
            "kind": "module",
            "title": "Kutubxona yetishmayapti",
            "advice": "requirements faylini tekshiring va qayta deploy qiling.",
        }
    if "build failed" in low or "deploy failed" in low or "pip" in low and "error" in low:
        return {
            "kind": "build",
            "title": "Build yoki deploy muvaffaqiyatsiz",
            "advice": "Build logini ko'ring: requirements yoki sintaksis xatosi.",
        }
    if "out of memory" in low or "oom" in low or "memoryerror" in low:
        return {
            "kind": "memory",
            "title": "Xotira yetmayapti",
            "advice": "Reja/limitni oshiring yoki keshni kamaytiring.",
        }
    if re.search(r"\b(401|402|403)\b", text or ""):
        return {
            "kind": "auth",
            "title": "Kalit yoki balans muammosi",
            "advice": "API kalitni va to'lov balansini tekshiring. Restart foyda bermaydi.",
        }
    if "traceback" in low:
        return {
            "kind": "code",
            "title": "Kod xatosi (Traceback)",
            "advice": "Traceback qatorlarini ko'rib, minimal tuzatish qilish kerak.",
        }
    if "timeout" in low or "timed out" in low or "connection" in low or "refused" in low:
        return {
            "kind": "network",
            "title": "Tashqi xizmat javob bermadi",
            "advice": "Supabase/backend/LLM manzilini va tarmoqni tekshiring.",
        }
    return {
        "kind": "unknown",
        "title": "Sabab aniq emas",
        "advice": "Loglarni qo'lda ko'rib chiqing.",
    }


def diagnose(text: str) -> str:
    """Qisqa, o'qishga qulay tashxis matni."""
    info = classify(text)
    return f"Xato: {info['title']}.\nTaklif: {info['advice']}"
