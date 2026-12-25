"""Supabase Postgres uchun moslik qatlami.

Cloud (Render) muhitda `SUPABASE_DB_URL` (yoki `DATABASE_URL`,
`POSTGRES_URL`) berilsa, `memory/db.py`, `memory/local_cache.py` va
`userbot/store.py` SQLite o'rniga Supabase Postgres'ga yozadi. Lokal (laptop)
muhitda bu o'zgaruvchilar bo'lmaydi va SQLite ishlaydi.

Qatlam SQLite uslubidagi `?` joy egallovchilarini `%s` ga aylantiradi va
qatorlarni dict ko'rinishida qaytaradi. Shu tufayli mavjud SQL deyarli
o'zgarmaydi.
"""
from __future__ import annotations

import os
import re

PG_ENV_KEYS = ("SUPABASE_DB_URL", "DATABASE_URL", "POSTGRES_URL")

# `lastrowid` kerak bo'ladigan (id ustuni bor) jadvallar.
_TABLES_WITH_ID = {
    "messages", "action_log", "facts", "memories", "local_response_cache",
    "userbot_accounts", "userbot_chat_history", "userbot_unanswered",
    "file_archive", "info_items",
}


def postgres_url() -> str:
    """Faol Postgres ulanish manzili (bo'lmasa bo'sh satr)."""
    for key in PG_ENV_KEYS:
        val = os.getenv(key, "").strip()
        if val.startswith(("postgres://", "postgresql://")):
            return val
    return ""


def is_postgres() -> bool:
    return bool(postgres_url())


def translate_sql(sql: str) -> str:
    """SQLite SQL'ini PostgreSQL uchun moslashtiradi."""
    s = sql.replace("?", "%s")
    s = re.sub(
        r"INTEGER\s+PRIMARY\s+KEY\s+AUTOINCREMENT",
        "BIGSERIAL PRIMARY KEY",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(r"\bREAL\b", "DOUBLE PRECISION", s)
    return s


def _insert_table(sql: str) -> str:
    m = re.match(r"\s*INSERT\s+INTO\s+([A-Za-z_][A-Za-z0-9_]*)", sql, flags=re.IGNORECASE)
    return m.group(1).lower() if m else ""


class CompatCursor:
    def __init__(self, cur) -> None:
        self._cur = cur
        self.lastrowid = None
        self.rowcount = cur.rowcount

    def fetchone(self):
        return self._cur.fetchone()

    def fetchall(self):
        return self._cur.fetchall()


class CompatConnection:
    """psycopg2 ulanishini SQLite'ga o'xshash interfeys bilan o'raydi."""

    def __init__(self, raw) -> None:
        self._raw = raw
        self.row_factory = None  # moslik uchun (e'tiborsiz qoldiriladi)

    def execute(self, sql: str, params=()):
        text = sql.strip()
        if text.upper().startswith("PRAGMA"):
            return _EmptyCursor()
        translated = translate_sql(sql)
        needs_id = (
            text.upper().startswith("INSERT")
            and "RETURNING" not in text.upper()
            and _insert_table(text) in _TABLES_WITH_ID
        )
        if needs_id:
            translated = translated.rstrip().rstrip(";") + " RETURNING id"
        cur = self._raw.cursor()
        cur.execute(translated, params or ())
        wrapped = CompatCursor(cur)
        if needs_id:
            row = cur.fetchone()
            wrapped.lastrowid = row["id"] if row else None
        return wrapped

    def commit(self):
        self._raw.commit()

    def rollback(self):
        self._raw.rollback()

    def close(self):
        self._raw.close()


class _EmptyCursor:
    lastrowid = None
    rowcount = 0

    def fetchone(self):
        return None

    def fetchall(self):
        return []


def connect():
    """PostgreSQL ulanishi (RealDictCursor bilan)."""
    import psycopg2
    import psycopg2.extras

    raw = psycopg2.connect(postgres_url())
    raw.cursor_factory = psycopg2.extras.RealDictCursor
    return CompatConnection(raw)
