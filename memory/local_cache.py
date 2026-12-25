"""
Lokal semantik javob keshi.

Bulutli LLM'dan olingan javoblar SQLite'da saqlanadi va keyingi o'xshash
savollarga LLM'siz qaytariladi. Embedding modeli talab qilinmaydi: o'xshashlik
so'z (Jaccard) va belgi (SequenceMatcher) darajasida hisoblanadi, shu bilan
tizim offline va kam resursli muhitda ham ishlaydi.

Muhim cheklovlar:
  - Kesh HAR BIR foydalanuvchi uchun alohida (shaxsiy javoblar aralashmaydi).
  - Faqat savolga o'xshash so'rovlar keshlanadi; buyruqlar emas.
  - Maxfiy ma'lumot (parol, token, karta raqami) keshlanmaydi.
  - Har bir yozuvda TTL bor; ob-havo/narx kabi tez eskiradigan javoblar
    qisqa muddat saqlanadi.
"""
import re
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from core.config import config
from core.text_normalize import normalize, similarity, tokens

DEFAULT_TTL_SECONDS = 7 * 24 * 60 * 60
SHORT_TTL_SECONDS = 60 * 60
MAX_CACHED_ROWS = 500
MAX_ANSWER_CHARS = 4000
MAX_QUERY_CHARS = 500

_QUESTION_WORDS = frozenset({
    "nima", "kim", "qanday", "qachon", "qayer", "qayerda", "nega",
    "nechta", "nechchi", "necha", "narx", "ob", "havo", "kurs",
    "ma'lumot", "tushuntir", "tushuntirib", "ayt", "aytib", "izohla",
    "farqi", "nima uchun", "nimaga", "qancha", "bormi", "kerakmi",
})

_COMMAND_WORDS = frozenset({
    "och", "yop", "ochir", "o'chir", "yoz", "saqla", "qo'y", "qoy",
    "ishga", "tushir", "yubor", "jonat", "jo'nat", "top", "qidir",
    "eslat", "budilnik", "timer", "qoshiq", "qo'shiq", "musiqa", "ovoz",
    "yorqinlik", "wifi", "vayfay", "terminal", "skrinshot", "rasm",
    "screenshot", "yukla", "ornat", "o'rnat", "boshlash", "to'xtat",
    "qayta", "restart", "shutdown", "uxla", "blokla", "nusxala",
})

_SHORT_TTL_WORDS = frozenset({
    "ob", "havo", "ob-havo", "narx", "kurs", "yangilik", "yangiliklar",
    "bugun", "hozir", "hozirgi", "qancha", "nechchi", "vaqt",
})

_SENSITIVE_RE = (
    r"\b(?:api[ _-]?key|access[ _-]?token|auth(?:orization)?|bearer|password|parol|secret)\b",
    r"\b(?:sk|gsk|AIza)[-_A-Za-z0-9]{12,}\b",
    r"\b(?:\d[ -]*?){13,19}\b",
)

_ERROR_PREFIXES = ("⚠️", "xato", "kechirasiz, hozir internetga")


def enabled() -> bool:
    return bool(getattr(config, "local_cache_enabled", True))


def threshold() -> float:
    return float(getattr(config, "local_cache_threshold", 0.88))


@contextmanager
def _connect():
    import memory.pg_compat as pg_compat

    if pg_compat.is_postgres():
        conn = pg_compat.connect()
    else:
        Path(config.db_path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(config.db_path)
    try:
        if not pg_compat.is_postgres():
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute(
            """CREATE TABLE IF NOT EXISTS local_response_cache (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                query_norm TEXT NOT NULL,
                answer TEXT NOT NULL,
                created_at REAL NOT NULL,
                expires_at REAL NOT NULL,
                last_used_at REAL,
                hits INTEGER NOT NULL DEFAULT 0
            )"""
        )
        conn.execute(
            """CREATE INDEX IF NOT EXISTS idx_local_cache_user
               ON local_response_cache(user_id, id DESC)"""
        )
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _contains_sensitive(text: str) -> bool:
    return any(re.search(pattern, text or "", re.IGNORECASE) for pattern in _SENSITIVE_RE)


def should_cache_query(text: str) -> bool:
    """So'rov kesh uchun mos savolmi? (buyruqlar va juda uzun matn - yo'q)."""
    norm = normalize(text)
    if not norm or len(norm) > MAX_QUERY_CHARS:
        return False
    words = set(tokens(norm))
    if words & _COMMAND_WORDS:
        return False
    if "?" in (text or ""):
        return True
    return bool(words & _QUESTION_WORDS)


def _ttl_for(norm: str, override: int | None = None) -> int:
    if override is not None:
        return max(1, int(override))
    if set(tokens(norm)) & _SHORT_TTL_WORDS:
        return SHORT_TTL_SECONDS
    return DEFAULT_TTL_SECONDS


def lookup(
    user_id: int,
    query: str,
    min_similarity: float | None = None,
    now: float | None = None,
) -> str | None:
    """O'xshash savolga saqlangan javobni qaytaradi yoki None."""
    if not enabled():
        return None
    norm = normalize(query)
    if not norm:
        return None
    min_similarity = threshold() if min_similarity is None else float(min_similarity)
    now = time.time() if now is None else float(now)

    with _connect() as conn:
        conn.execute("DELETE FROM local_response_cache WHERE expires_at <= ?", (now,))
        rows = conn.execute(
            """SELECT id, query_norm, answer FROM local_response_cache
               WHERE user_id = ? ORDER BY id DESC LIMIT ?""",
            (user_id, MAX_CACHED_ROWS),
        ).fetchall()
        best: tuple[float, int, str] | None = None
        for row_id, cached_norm, answer in rows:
            score = similarity(norm, cached_norm)
            if score >= min_similarity and (best is None or score > best[0]):
                best = (score, row_id, answer)
        if best is None:
            return None
        conn.execute(
            """UPDATE local_response_cache
               SET hits = hits + 1, last_used_at = ? WHERE id = ?""",
            (now, best[1]),
        )
        return best[2]


def store(
    user_id: int,
    query: str,
    answer: str,
    ttl_seconds: int | None = None,
    now: float | None = None,
) -> bool:
    """LLM javobini keshga yozadi. Yozildi bo'lsa True."""
    if not enabled():
        return False
    answer = (answer or "").strip()
    norm = normalize(query)
    if not norm or not should_cache_query(query):
        return False
    if not answer or len(answer) > MAX_ANSWER_CHARS:
        return False
    if answer.lower().startswith(_ERROR_PREFIXES):
        return False
    if _contains_sensitive(query) or _contains_sensitive(answer):
        return False

    now = time.time() if now is None else float(now)
    expires_at = now + _ttl_for(norm, ttl_seconds)
    with _connect() as conn:
        conn.execute(
            "DELETE FROM local_response_cache WHERE user_id = ? AND query_norm = ?",
            (user_id, norm),
        )
        conn.execute(
            """INSERT INTO local_response_cache
               (user_id, query_norm, answer, created_at, expires_at, last_used_at, hits)
               VALUES (?, ?, ?, ?, ?, NULL, 0)""",
            (user_id, norm, answer, now, expires_at),
        )
        # Har bir foydalanuvchi uchun eski yozuvlarni cheklab turamiz.
        conn.execute(
            """DELETE FROM local_response_cache
               WHERE user_id = ? AND id NOT IN (
                   SELECT id FROM local_response_cache
                   WHERE user_id = ? ORDER BY id DESC LIMIT ?
               )""",
            (user_id, user_id, MAX_CACHED_ROWS),
        )
    return True


def clear(user_id: int | None = None) -> int:
    """Keshni tozalaydi (user_id berilsa - faqat shu foydalanuvchiniki)."""
    with _connect() as conn:
        if user_id is None:
            cur = conn.execute("DELETE FROM local_response_cache")
        else:
            cur = conn.execute(
                "DELETE FROM local_response_cache WHERE user_id = ?", (user_id,)
            )
        return cur.rowcount
