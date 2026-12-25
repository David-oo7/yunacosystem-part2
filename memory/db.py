"""
Suhbat tarixi va amallar logini SQLite'da saqlash.
WAL rejimi va kontekst-menejer orqali ulanishlar to'g'ri yopiladi
(xato yuz berganda ham connection leak bo'lmaydi).
"""
import sqlite3
import re
from contextlib import contextmanager
from pathlib import Path
from core.config import config


MEMORY_CATEGORIES = {"preference", "project", "fact", "decision", "task", "other"}
MAX_MEMORY_CHARS = 500
_SENSITIVE_MEMORY_PATTERNS = (
    r"\b(?:api[ _-]?key|access[ _-]?token|auth(?:orization)?|bearer|password|parol|secret)\b",
    r"\b(?:sk|gsk|AIza)[-_A-Za-z0-9]{12,}\b",
    r"\b(?:\d[ -]*?){13,19}\b",
)


def _cloud():
    """Agar Supabase to'liq sozlangan bo'lsa `memory.cloud` modulini qaytaradi,
    aks holda None (lokal sqlite ishlatiladi - test/offline fallback).

    `YUNA_CLOUD_DB=0` bo'lsa har doim sqlite: Supabase jadvallari tayyor
    bo'lmasa (ae_messages 404) bot har xabarda yiqilib qolmasin.
    """
    import memory.pg_compat as pg_compat

    if pg_compat.is_postgres():
        return None  # Supabase (Postgres) ustuvor
    if getattr(config, "cloud_db_enabled", True) and getattr(
        config, "supabase_configured", False
    ):
        from memory import cloud
        return cloud
    return None


@contextmanager
def _connect():
    """Ulanishni kontekst-menejer sifatida beradi: blok tugaganda (xato bo'lsa ham)
    commit/rollback va close avtomatik bajariladi."""
    import memory.pg_compat as pg_compat

    if pg_compat.is_postgres():
        conn = pg_compat.connect()
        try:
            _ensure_tables(conn)
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
        return

    Path(config.db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.db_path)
    try:
        # WAL: bir vaqtda o'qish/yozish (masalan webapp + bot) ishonchli ishlaydi
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        _ensure_tables(conn)
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _ensure_tables(conn: sqlite3.Connection):
    conn.execute(
        """CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS action_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            tool_name TEXT NOT NULL,
            arguments TEXT,
            result TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS facts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            key TEXT NOT NULL,
            value TEXT NOT NULL,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, key)
        )"""
    )
    # Suhbat tarixi tez-tez user_id bo'yicha so'raladi - indeks qo'shamiz
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_messages_user ON messages(user_id, id)"
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            content TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'other',
            importance INTEGER NOT NULL DEFAULT 3 CHECK(importance BETWEEN 1 AND 5),
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            last_used_at TEXT,
            expires_at TEXT
        )"""
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_memories_user ON memories(user_id, id DESC)"
    )


def init_db():
    """Bot ishga tushganda bitta marta chaqiriladi (jadvallar/indekslarni tayyorlaydi)."""
    c = _cloud()
    if c:
        return c.init_db()
    with _connect():
        pass


def add_message(user_id: int, role: str, content: str):
    c = _cloud()
    if c:
        return c.add_message(user_id, role, content)
    with _connect() as conn:
        conn.execute(
            "INSERT INTO messages (user_id, role, content) VALUES (?, ?, ?)",
            (user_id, role, content),
        )


def get_history(user_id: int, limit: int) -> list[dict]:
    c = _cloud()
    if c:
        return c.get_history(user_id, limit)
    with _connect() as conn:
        rows = conn.execute(
            "SELECT role, content FROM messages WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, limit),
        ).fetchall()
    return [{"role": r, "content": c} for r, c in reversed(rows)]


def log_action(user_id: int, tool_name: str, arguments: dict, result: str):
    with _connect() as conn:
        conn.execute(
            "INSERT INTO action_log (user_id, tool_name, arguments, result) VALUES (?, ?, ?, ?)",
            (user_id, tool_name, str(arguments), result[:2000]),
        )


def get_recent_actions(user_id: int, limit: int = 20) -> list[dict]:
    """Oxirgi bajarilgan tool amallari (status/audit uchun)."""
    with _connect() as conn:
        rows = conn.execute(
            """SELECT tool_name, arguments, result, created_at FROM action_log
               WHERE user_id = ? ORDER BY id DESC LIMIT ?""",
            (user_id, limit),
        ).fetchall()
    return [
        {"tool": t, "arguments": a, "result": r[:200], "time": c}
        for t, a, r, c in rows
    ]


# ---- Uzoq muddatli xotira (long-term memory: fakt/ma'lumotlar) ----

def remember_fact(user_id: int, key: str, value: str):
    """Doston haqida bir faktni (key -> value) uzoq muddatga saqlaydi/yangilaydi."""
    c = _cloud()
    if c:
        return c.remember_fact(user_id, key, value)
    with _connect() as conn:
        conn.execute(
            """INSERT INTO facts (user_id, key, value, updated_at)
               VALUES (?, ?, ?, CURRENT_TIMESTAMP)
               ON CONFLICT(user_id, key)
               DO UPDATE SET value = excluded.value, updated_at = CURRENT_TIMESTAMP""",
            (user_id, key.strip(), value.strip()),
        )


def forget_fact(user_id: int, key: str) -> bool:
    """Berilgan key bo'yicha faktni o'chiradi. Topilsa True qaytaradi."""
    c = _cloud()
    if c:
        return c.forget_fact(user_id, key)
    with _connect() as conn:
        cur = conn.execute(
            "DELETE FROM facts WHERE user_id = ? AND key = ?", (user_id, key.strip())
        )
        deleted = cur.rowcount > 0
    return deleted


def get_facts(user_id: int) -> list[dict]:
    c = _cloud()
    if c:
        return c.get_facts(user_id)
    with _connect() as conn:
        rows = conn.execute(
            "SELECT key, value FROM facts WHERE user_id = ? ORDER BY key", (user_id,)
        ).fetchall()
    return [{"key": k, "value": v} for k, v in rows]


# ---- Token tejamkor uzoq muddatli xotira ----

def _contains_sensitive_memory_data(content: str) -> bool:
    """Xotiraga kalit, parol yoki karta raqami tushib qolishining oldini oladi."""
    return any(re.search(pattern, content, re.IGNORECASE) for pattern in _SENSITIVE_MEMORY_PATTERNS)


def save_memory(
    user_id: int,
    content: str,
    category: str = "other",
    importance: int = 3,
    expires_at: str | None = None,
) -> dict:
    """Bitta qisqa, xavfsiz xotirani saqlaydi va yaratilgan yozuvni qaytaradi."""
    c = _cloud()
    if c:
        return c.save_memory(user_id, content, category, importance, expires_at)
    content = " ".join((content or "").split())
    category = (category or "other").strip().lower()
    if not content:
        raise ValueError("Xotira matni bo'sh.")
    if len(content) > MAX_MEMORY_CHARS:
        raise ValueError(f"Xotira {MAX_MEMORY_CHARS} belgidan oshmasligi kerak.")
    if category not in MEMORY_CATEGORIES:
        raise ValueError("category: preference, project, fact, decision, task yoki other bo'lishi kerak.")
    if _contains_sensitive_memory_data(content):
        raise ValueError("Maxfiy ma'lumot (kalit, token, parol yoki karta raqami) xotiraga saqlanmaydi.")
    try:
        importance = int(importance)
    except (TypeError, ValueError) as exc:
        raise ValueError("importance 1 dan 5 gacha bo'lgan son bo'lishi kerak.") from exc
    if not 1 <= importance <= 5:
        raise ValueError("importance 1 dan 5 gacha bo'lishi kerak.")

    with _connect() as conn:
        cur = conn.execute(
            """INSERT INTO memories (user_id, content, category, importance, expires_at)
               VALUES (?, ?, ?, ?, ?)""",
            (user_id, content, category, importance, expires_at or None),
        )
        memory_id = cur.lastrowid
    return {"id": memory_id, "content": content, "category": category, "importance": importance}


def _memory_rows(user_id: int) -> list[sqlite3.Row]:
    with _connect() as conn:
        conn.row_factory = sqlite3.Row
        return conn.execute(
            """SELECT id, content, category, importance, created_at, last_used_at, expires_at
               FROM memories
               WHERE user_id = ? AND (expires_at IS NULL OR expires_at > CURRENT_TIMESTAMP)""",
            (user_id,),
        ).fetchall()


def _score_memories(rows: list[dict], query: str = "", limit: int = 5,
                    category: str | None = None) -> list[dict]:
    """Berilgan qatorlar ustida kalit-so'z + muhimlik + yangilik bo'yicha
    scoring. Backend'dan mustaqil - sqlite va cloud bir xil foydalanadi."""
    limit = max(1, min(int(limit), 50))
    category = (category or "").strip().lower()
    if category and category not in MEMORY_CATEGORIES:
        raise ValueError("Noma'lum category.")
    tokens = {token for token in re.findall(r"[\w']+", (query or "").lower()) if len(token) > 1}
    results = []
    for row in rows:
        item = dict(row)
        if category and item.get("category") != category:
            continue
        haystack = f"{item.get('category', '')} {item.get('content', '')}".lower()
        matches = sum(haystack.count(token) for token in tokens)
        if tokens and matches == 0:
            continue
        id_val = item.get("id")
        id_num = id_val if isinstance(id_val, (int, float)) else 0
        item["_score"] = matches * 100 + int(item.get("importance", 3)) * 10 + id_num / 1_000_000
        results.append(item)
    results.sort(key=lambda item: item["_score"], reverse=True)
    selected = results[:limit]
    for item in selected:
        item.pop("_score", None)
    return selected


def search_memories(user_id: int, query: str = "", limit: int = 5, category: str | None = None) -> list[dict]:
    """Embedding ishlatmasdan kalit-so'z, muhimlik va yangilik bo'yicha qidiradi."""
    c = _cloud()
    if c:
        return c.search_memories(user_id, query, limit, category)
    return _score_memories(_memory_rows(user_id), query=query, limit=limit, category=category)


def list_memories(user_id: int, category: str | None = None, limit: int = 50) -> list[dict]:
    """Foydalanuvchining xotiralarini, boshqa foydalanuvchilardan ajratgan holda qaytaradi."""
    return search_memories(user_id, query="", limit=limit, category=category)


def mark_memories_used(user_id: int, memory_ids: list[int]):
    """Contextga kiritilgan xotiralarning oxirgi ishlatilgan vaqtini yangilaydi."""
    c = _cloud()
    if c:
        return c.mark_memories_used(user_id, memory_ids)
    ids = [int(memory_id) for memory_id in memory_ids if isinstance(memory_id, int)]
    if not ids:
        return
    placeholders = ",".join("?" for _ in ids)
    with _connect() as conn:
        conn.execute(
            f"UPDATE memories SET last_used_at = CURRENT_TIMESTAMP WHERE user_id = ? AND id IN ({placeholders})",
            (user_id, *ids),
        )


def delete_memory(user_id: int, memory_id: int) -> bool:
    """Faqat egasiga tegishli bitta xotirani o'chiradi."""
    c = _cloud()
    if c:
        return c.delete_memory(user_id, memory_id)
    with _connect() as conn:
        cur = conn.execute("DELETE FROM memories WHERE user_id = ? AND id = ?", (user_id, int(memory_id)))
        return cur.rowcount > 0


def save_memory_if_new(
    user_id: int,
    content: str,
    category: str = "other",
    importance: int = 3,
) -> bool:
    """Mobil sinxron (MEM_PUSH) uchun: xuddi shu matnli xotira allaqachon
    bo'lmasa saqlaydi. True agar yangi yozuv qo'shilgan bo'lsa."""
    c = _cloud()
    if c:
        return c.save_memory_if_new(user_id, content, category, importance)
    content = " ".join((content or "").split())
    if not content:
        return False
    with _connect() as conn:
        row = conn.execute(
            "SELECT 1 FROM memories WHERE user_id = ? AND content = ? LIMIT 1",
            (user_id, content),
        ).fetchone()
    if row is not None:
        return False
    try:
        save_memory(user_id, content, category, importance)
    except ValueError:
        # Sezgir/noto'g'ri yozuvni jimgina o'tkazib yuboramiz (sinxron uzilmasin).
        return False
    return True


def delete_memory_by_content(user_id: int, content: str) -> bool:
    """Mobil tombstone (o'chirish sinxroni) uchun: matn bo'yicha xotirani o'chiradi."""
    c = _cloud()
    if c:
        return c.delete_memory_by_content(user_id, content)
    content = " ".join((content or "").split())
    if not content:
        return False
    with _connect() as conn:
        cur = conn.execute(
            "DELETE FROM memories WHERE user_id = ? AND content = ?", (user_id, content)
        )
        return cur.rowcount > 0


def forget_all_memories(user_id: int, category: str | None = None) -> int:
    """Faqat egasining barcha yoki berilgan turdagi xotiralarini o'chiradi."""
    c = _cloud()
    if c:
        return c.forget_all_memories(user_id, category)
    category = (category or "").strip().lower()
    if category and category not in MEMORY_CATEGORIES:
        raise ValueError("Noma'lum category.")
    with _connect() as conn:
        if category:
            cur = conn.execute("DELETE FROM memories WHERE user_id = ? AND category = ?", (user_id, category))
        else:
            cur = conn.execute("DELETE FROM memories WHERE user_id = ?", (user_id,))
        return cur.rowcount
