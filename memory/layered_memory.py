"""
YUNA — Ikki bosqichli xotira tizimi (Daily Memory & Monthly Memory).

- Daily Memory (`daily_memories`):
  Har bir foydalanuvchi va kun (Asia/Tashkent) uchun muhim ma'lumotlarni
  suhbat vaqti [HH:MM] bilan ixcham saqlaydi (24 soatlik saqlash muddati).
- Monthly Memory (`monthly_memories`):
  Kun yakunida Daily Memory AI yordamida umumlashtirilib, tegishli oy
  yozuviga birlashtiriladi (takrorlarsiz, oldingi kunlarni yo'qotmasdan).
- Idempotency (`memory_rollups`):
  Bir kunlik xotira oylik xotiraga hech qachon 2 marta qo'shilmaydi.

Backend:
  - Neon PostgreSQL (`DATABASE_URL` / `POSTGRES_URL` / `NEON_DATABASE_URL` bo'lsa)
  - SQLite (`config.db_path` — lokal/test fallback)
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, date
import logging
import os
import re
import sqlite3
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

from core.config import config
from core.text_normalize import to_latin
from memory.db import _contains_sensitive_memory_data

logger = logging.getLogger(__name__)

TASHKENT_TZ = ZoneInfo("Asia/Tashkent")

_UZ_MONTHS = {
    1: "yanvar",
    2: "fevral",
    3: "mart",
    4: "aprel",
    5: "may",
    6: "iyun",
    7: "iyul",
    8: "avgust",
    9: "sentabr",
    10: "oktabr",
    11: "noyabr",
    12: "dekabr",
}

MAX_DAILY_ITEM_CHARS = 220
MAX_DAILY_CONTENT_CHARS = 8000
MAX_MONTHLY_SUMMARY_CHARS = 4000

# ---------------------------------------------------------------------------
# Vaqt yordamchilari (Asia/Tashkent)
# ---------------------------------------------------------------------------


def tashkent_now(now: datetime | None = None) -> datetime:
    if now is None:
        return datetime.now(TASHKENT_TZ)
    if now.tzinfo is None:
        return now.replace(tzinfo=TASHKENT_TZ)
    return now.astimezone(TASHKENT_TZ)


def tashkent_today(now: datetime | None = None) -> str:
    return tashkent_now(now).date().isoformat()


def tashkent_yesterday(now: datetime | None = None) -> str:
    return (tashkent_now(now).date() - timedelta(days=1)).isoformat()


def _parse_dt(val) -> datetime | None:
    if val is None:
        return None
    if isinstance(val, datetime):
        return tashkent_now(val)
    s = str(val).strip()
    if not s:
        return None
    try:
        return tashkent_now(datetime.fromisoformat(s.replace("Z", "+00:00")))
    except ValueError:
        return None


def _parse_date(val) -> date:
    if isinstance(val, date) and not isinstance(val, datetime):
        return val
    return date.fromisoformat(str(val)[:10])


# ---------------------------------------------------------------------------
# DB Backend (Neon PostgreSQL yoki SQLite)
# ---------------------------------------------------------------------------


def _postgres_url() -> str:
    for key in ("DATABASE_URL", "POSTGRES_URL", "NEON_DATABASE_URL"):
        val = os.getenv(key, "").strip()
        if val.startswith(("postgres://", "postgresql://")):
            return val
    return ""


def is_postgres() -> bool:
    return bool(_postgres_url())


@contextmanager
def _db_tx():
    """Tranzaksiya konteksti (Neon PostgreSQL yoki SQLite)."""
    pg_url = _postgres_url()
    if pg_url:
        import psycopg2
        import psycopg2.extras

        conn = psycopg2.connect(pg_url)
        try:
            with conn:
                cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
                yield conn, cur, True
        finally:
            conn.close()
        return

    Path(config.db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.db_path)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        _ensure_sqlite_schema(conn)
        cur = conn.cursor()
        yield conn, cur, False
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _ensure_sqlite_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS daily_memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            memory_date TEXT NOT NULL,
            content TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            summary_status TEXT NOT NULL DEFAULT 'pending',
            summarized_at TEXT,
            UNIQUE(user_id, memory_date)
        )"""
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_daily_memories_user_date "
        "ON daily_memories(user_id, memory_date DESC)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_daily_memories_status_expires "
        "ON daily_memories(summary_status, expires_at)"
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS monthly_memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            year INTEGER NOT NULL,
            month INTEGER NOT NULL,
            summary TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL,
            UNIQUE(user_id, year, month)
        )"""
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_monthly_memories_user_ym "
        "ON monthly_memories(user_id, year DESC, month DESC)"
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS memory_rollups (
            user_id INTEGER NOT NULL,
            memory_date TEXT NOT NULL,
            year INTEGER NOT NULL,
            month INTEGER NOT NULL,
            rolled_up_at TEXT NOT NULL,
            PRIMARY KEY (user_id, memory_date)
        )"""
    )


def ensure_schema() -> None:
    """Postgres va SQLite uchun jadvallarni idempotent yaratadi."""
    with _db_tx() as (_conn, cur, pg):
        if not pg:
            return
        cur.execute(
            """CREATE TABLE IF NOT EXISTS daily_memories (
                id BIGSERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL,
                memory_date DATE NOT NULL,
                content TEXT NOT NULL DEFAULT '',
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                expires_at TIMESTAMPTZ NOT NULL,
                summary_status TEXT NOT NULL DEFAULT 'pending',
                summarized_at TIMESTAMPTZ,
                CONSTRAINT uq_daily_memories_user_date UNIQUE (user_id, memory_date)
            )"""
        )
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_daily_memories_user_date "
            "ON daily_memories (user_id, memory_date DESC)"
        )
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_daily_memories_status_expires "
            "ON daily_memories (summary_status, expires_at)"
        )
        cur.execute(
            """CREATE TABLE IF NOT EXISTS monthly_memories (
                id BIGSERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL,
                year INTEGER NOT NULL,
                month INTEGER NOT NULL,
                summary TEXT NOT NULL DEFAULT '',
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                CONSTRAINT uq_monthly_memories_user_ym UNIQUE (user_id, year, month)
            )"""
        )
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_monthly_memories_user_ym "
            "ON monthly_memories (user_id, year DESC, month DESC)"
        )
        cur.execute(
            """CREATE TABLE IF NOT EXISTS memory_rollups (
                user_id BIGINT NOT NULL,
                memory_date DATE NOT NULL,
                year INTEGER NOT NULL,
                month INTEGER NOT NULL,
                rolled_up_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                PRIMARY KEY (user_id, memory_date)
            )"""
        )


def _ph(pg: bool) -> str:
    return "%s" if pg else "?"


# ---------------------------------------------------------------------------
# Muhim ma'lumotlarni ajratish va takrorlarni filtrlash
# ---------------------------------------------------------------------------
_TRIVIAL_RE = re.compile(
    r"^(?:salom|assalomu alaykum|qalaysan|qalesan|nima gap|ha|yo['`]q|"
    r"ok|okay|rahmat|raxmat|xo['`]p|bo['`]ldi|tushundim|mayli|hi|hello|"
    r"thanks|xayr|bye)[!?. ]*$",
    re.I,
)

_IMPORTANT_RE = re.compile(
    r"(?:"
    r"reja|vazifa|qilaman|qilishim\s+kerak|bajar|tugat|yarat|tuzat|ishla|"
    r"uchrashuv|soat\s+\d{1,2}[:.]?\d{0,2}|ertaga|bugun|vaqt|muddat|deadline|"
    r"muammo|xato|bug|yechim|hal\s+qil|sababi|"
    r"qaror|kelish|tanla|tasdiq|muhim|eslab\s+qol|unutma|"
    r"xohlayman|istayman|loyiha|backend|frontend|server|vercel|neon|postgres|"
    r"voqea|tug['`]ilgan\s+kun|bayram|safar|dars|imtihon"
    r")",
    re.I,
)


def _norm_tokens(text: str) -> set[str]:
    clean = re.sub(r"^\[\d{2}:\d{2}\]\s*", "", text.strip())
    words = re.findall(r"[a-z0-9']+", to_latin(clean).lower())
    return {w for w in words if len(w) >= 3}


def _is_duplicate_line(candidate: str, existing_lines: list[str]) -> bool:
    cand_body = re.sub(r"^\[\d{2}:\d{2}\]\s*", "", candidate).strip().lower()
    cand_toks = _norm_tokens(candidate)
    for line in existing_lines:
        ex_body = re.sub(r"^\[\d{2}:\d{2}\]\s*", "", line).strip().lower()
        if cand_body == ex_body:
            return True
        ex_toks = _norm_tokens(line)
        if cand_toks and ex_toks:
            jaccard = len(cand_toks & ex_toks) / max(len(cand_toks | ex_toks), 1)
            if jaccard >= 0.85:
                return True
    return False


def extract_daily_items(user_text: str, assistant_text: str = "") -> list[str]:
    """Suhbatdan kunlik xotiraga yozishga arziydigan ixcham faktlarni ajratadi."""
    u = " ".join((user_text or "").split()).strip()
    if not u or len(u) < 6 or _TRIVIAL_RE.match(to_latin(u)):
        return []
    if _contains_sensitive_memory_data(u):
        return []
    if not _IMPORTANT_RE.search(to_latin(u)) and len(u) < 40:
        return []

    # Gaplarga bo'lib eng muhim 1-2 ta ixcham bandni olamiz
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", u) if s.strip()]
    items: list[str] = []
    for sent in sentences:
        if len(sent) < 6 or _TRIVIAL_RE.match(to_latin(sent)):
            continue
        if _contains_sensitive_memory_data(sent):
            continue
        if _IMPORTANT_RE.search(to_latin(sent)) or len(sent) >= 35:
            compact = sent[:MAX_DAILY_ITEM_CHARS].rstrip()
            if len(sent) > MAX_DAILY_ITEM_CHARS:
                compact += "..."
            items.append(compact)
        if len(items) >= 3:
            break

    # Agar assistant aniq yechim yoki tasdiq bergan bo'lsa (masalan muammo yechimi), qisqa qayd qo'shish
    a = " ".join((assistant_text or "").split()).strip()
    if (
        items
        and a
        and not _contains_sensitive_memory_data(a)
        and re.search(r"(?:yechim|tuzat|qaror|kelish|reja)", to_latin(a), re.I)
    ):
        first_a = re.split(r"(?<=[.!?])\s+", a)[0].strip()
        if 12 <= len(first_a) <= 160:
            items.append(f"Yuna qayd: {first_a}")

    return items


# ---------------------------------------------------------------------------
# Daily Memory CRUD
# ---------------------------------------------------------------------------


def append_daily_memory(
    user_id: int,
    items: list[str] | str,
    now: datetime | None = None,
) -> dict | None:
    """Foydalanuvchining joriy kunlik xotirasiga yangi bandlarni takrorsiz qo'shadi."""
    if isinstance(items, str):
        items = [items]
    cleaned = [
        " ".join(str(x).split()).strip()[:MAX_DAILY_ITEM_CHARS]
        for x in items
        if str(x).strip() and not _contains_sensitive_memory_data(str(x))
    ]
    if not cleaned:
        return None

    ts = tashkent_now(now)
    m_date = ts.date().isoformat()
    hhmm = ts.strftime("%H:%M")
    expires = (ts + timedelta(hours=24)).isoformat()
    created = ts.isoformat()

    with _db_tx() as (_conn, cur, pg):
        p = _ph(pg)
        cur.execute(
            f"SELECT id, content, created_at, expires_at, summary_status "
            f"FROM daily_memories WHERE user_id = {p} AND memory_date = {p}",
            (int(user_id), m_date),
        )
        row = cur.fetchone()
        existing_lines = (
            [ln.strip() for ln in (row["content"] or "").splitlines() if ln.strip()]
            if row
            else []
        )
        new_lines: list[str] = []
        for item in cleaned:
            stamped = item if re.match(r"^\[\d{2}:\d{2}\]", item) else f"[{hhmm}] {item}"
            if not _is_duplicate_line(stamped, existing_lines + new_lines):
                new_lines.append(stamped)

        if not new_lines and row:
            return dict(row)

        merged = "\n".join(existing_lines + new_lines)[-MAX_DAILY_CONTENT_CHARS:]
        if row:
            cur.execute(
                f"UPDATE daily_memories SET content = {p}, expires_at = {p}, "
                f"summary_status = CASE WHEN summary_status = 'summarized' THEN 'pending' ELSE summary_status END "
                f"WHERE id = {p}",
                (merged, expires, row["id"]),
            )
            return {
                "id": row["id"],
                "user_id": int(user_id),
                "memory_date": m_date,
                "content": merged,
                "created_at": str(row["created_at"]),
                "expires_at": expires,
                "summary_status": "pending",
            }

        if pg:
            cur.execute(
                f"INSERT INTO daily_memories (user_id, memory_date, content, created_at, expires_at, summary_status) "
                f"VALUES ({p}, {p}, {p}, {p}, {p}, 'pending') RETURNING id",
                (int(user_id), m_date, merged, created, expires),
            )
            new_id = cur.fetchone()["id"]
        else:
            cur.execute(
                f"INSERT INTO daily_memories (user_id, memory_date, content, created_at, expires_at, summary_status) "
                f"VALUES ({p}, {p}, {p}, {p}, {p}, 'pending')",
                (int(user_id), m_date, merged, created, expires),
            )
            new_id = cur.lastrowid

        return {
            "id": new_id,
            "user_id": int(user_id),
            "memory_date": m_date,
            "content": merged,
            "created_at": created,
            "expires_at": expires,
            "summary_status": "pending",
        }


def get_daily_memory(
    user_id: int,
    memory_date: str | None = None,
    include_expired: bool = False,
    now: datetime | None = None,
) -> dict | None:
    ts = tashkent_now(now)
    m_date = memory_date or ts.date().isoformat()
    with _db_tx() as (_conn, cur, pg):
        p = _ph(pg)
        cur.execute(
            f"SELECT id, user_id, memory_date, content, created_at, expires_at, summary_status, summarized_at "
            f"FROM daily_memories WHERE user_id = {p} AND memory_date = {p}",
            (int(user_id), m_date),
        )
        row = cur.fetchone()
    if not row:
        return None
    item = dict(row)
    item["memory_date"] = str(item["memory_date"])[:10]
    if not include_expired:
        exp = _parse_dt(item.get("expires_at"))
        if exp is not None and exp <= ts:
            return None
    return item


def delete_daily_memory(user_id: int, memory_date: str) -> bool:
    with _db_tx() as (_conn, cur, pg):
        p = _ph(pg)
        cur.execute(
            f"DELETE FROM daily_memories WHERE user_id = {p} AND memory_date = {p}",
            (int(user_id), memory_date),
        )
        return cur.rowcount > 0


def record_conversation_turn(
    user_id: int,
    user_text: str,
    assistant_text: str = "",
    now: datetime | None = None,
) -> dict | None:
    items = extract_daily_items(user_text, assistant_text=assistant_text)
    if not items:
        return None
    return append_daily_memory(user_id, items, now=now)


# ---------------------------------------------------------------------------
# Monthly Memory CRUD & Qidiruv
# ---------------------------------------------------------------------------


def get_monthly_memory(user_id: int, year: int, month: int) -> dict | None:
    with _db_tx() as (_conn, cur, pg):
        p = _ph(pg)
        cur.execute(
            f"SELECT id, user_id, year, month, summary, updated_at "
            f"FROM monthly_memories WHERE user_id = {p} AND year = {p} AND month = {p}",
            (int(user_id), int(year), int(month)),
        )
        row = cur.fetchone()
    return dict(row) if row else None


def list_monthly_memories(user_id: int, limit: int = 12) -> list[dict]:
    with _db_tx() as (_conn, cur, pg):
        p = _ph(pg)
        cur.execute(
            f"SELECT id, user_id, year, month, summary, updated_at "
            f"FROM monthly_memories WHERE user_id = {p} "
            f"ORDER BY year DESC, month DESC LIMIT {p}",
            (int(user_id), int(limit)),
        )
        rows = cur.fetchall()
    return [dict(r) for r in rows]


def upsert_monthly_memory(
    user_id: int,
    year: int,
    month: int,
    summary: str,
    now: datetime | None = None,
) -> dict:
    ts = tashkent_now(now).isoformat()
    clean_summary = (summary or "").strip()[:MAX_MONTHLY_SUMMARY_CHARS]
    with _db_tx() as (_conn, cur, pg):
        p = _ph(pg)
        cur.execute(
            f"INSERT INTO monthly_memories (user_id, year, month, summary, updated_at) "
            f"VALUES ({p}, {p}, {p}, {p}, {p}) "
            f"ON CONFLICT (user_id, year, month) DO UPDATE SET "
            f"summary = EXCLUDED.summary, updated_at = EXCLUDED.updated_at",
            (int(user_id), int(year), int(month), clean_summary, ts),
        )
    return {
        "user_id": int(user_id),
        "year": int(year),
        "month": int(month),
        "summary": clean_summary,
        "updated_at": ts,
    }


def delete_monthly_memory(user_id: int, year: int, month: int) -> bool:
    with _db_tx() as (_conn, cur, pg):
        p = _ph(pg)
        cur.execute(
            f"DELETE FROM monthly_memories WHERE user_id = {p} AND year = {p} AND month = {p}",
            (int(user_id), int(year), int(month)),
        )
        return cur.rowcount > 0


def search_monthly_memories(
    user_id: int,
    query: str,
    limit: int = 2,
    now: datetime | None = None,
) -> list[dict]:
    """Savolga mos oylik xotiralarni sana va mavzu bo'yicha topadi."""
    ts = tashkent_now(now)
    q_lat = to_latin(query or "").lower()
    all_rows = list_monthly_memories(user_id, limit=24)
    if not all_rows:
        return []

    # "o'tgan oy" / "last month"
    if re.search(r"(?:o['`]tgan\s+oy|oldingi\s+oy|last\s+month)", q_lat):
        prev = ts.replace(day=1) - timedelta(days=1)
        exact = [r for r in all_rows if r["year"] == prev.year and r["month"] == prev.month]
        if exact:
            return exact[:limit]

    # "bu oy" / "shu oy" / "this month"
    if re.search(r"(?:bu\s+oy|shu\s+oy|joriy\s+oy|this\s+month)", q_lat):
        exact = [r for r in all_rows if r["year"] == ts.year and r["month"] == ts.month]
        if exact:
            return exact[:limit]

    q_toks = _norm_tokens(q_lat)
    scored: list[tuple[int, dict]] = []
    for row in all_rows:
        s_toks = _norm_tokens(row.get("summary", ""))
        overlap = len(q_toks & s_toks)
        if overlap > 0:
            scored.append((overlap, row))

    if scored:
        scored.sort(key=lambda x: (x[0], x[1]["year"], x[1]["month"]), reverse=True)
        return [r for _, r in scored[:limit]]

    # Umumiy xotira savollari ("qanday qarorlar", "qaysi vazifalar") -> oxirgi oy
    if re.search(r"(?:qaror|vazifa|reja|nimalar|esla|xotira)", q_lat):
        return all_rows[:1]

    return []


def build_memory_context(
    user_id: int,
    query: str,
    now: datetime | None = None,
) -> str:
    """AI kontekstiga qo'shiladigan ixcham kunlik + oylik xotira bloki."""
    ts = tashkent_now(now)
    q_lat = to_latin(query or "").lower()
    parts: list[str] = []

    today_str = ts.date().isoformat()
    daily_today = get_daily_memory(user_id, today_str, include_expired=False, now=ts)
    if daily_today and daily_today.get("content"):
        parts.append(f"[Bugungi xotira — {today_str} (Asia/Tashkent)]\n{daily_today['content']}")

    if re.search(r"(?:kecha|yesterday|oldingi\s+kun)", q_lat):
        yest_str = tashkent_yesterday(ts)
        daily_yest = get_daily_memory(user_id, yest_str, include_expired=False, now=ts)
        if daily_yest and daily_yest.get("content"):
            parts.append(f"[Kechagi xotira — {yest_str}]\n{daily_yest['content']}")

    monthly = search_monthly_memories(user_id, query, limit=2, now=ts)
    for m in monthly:
        m_name = _UZ_MONTHS.get(int(m["month"]), str(m["month"]))
        parts.append(f"[Oylik xotira — {m['year']}-yil {m_name}]\n{m['summary']}")

    if not parts:
        return ""

    return (
        "\n\n# KUNLIK VA OYLIK XOTIRA\n"
        + "\n\n".join(parts)
        + "\n\nQoida: Yuqoridagi xotirada bo'lmagan faktlarni o'ylab topma. "
        "Ma'lumot topilmasa, buni ochiq ayt."
    )


# ---------------------------------------------------------------------------
# Kunlik xotirani oylik xotiraga umumlashtirish (AI + Idempotency + Cleanup)
# ---------------------------------------------------------------------------


def _default_llm_summarizer(existing_summary: str, daily_content: str, year: int, month: int, memory_date: str) -> str:
    """Mavjud oylik mazmun + kunlik xotirani AI yordamida birlashtiradi."""
    from providers.factory import get_provider

    m_name = _UZ_MONTHS.get(month, str(month))
    prompt = (
        f"Sana: {memory_date} ({year}-yil {m_name}).\n"
        f"Mavjud oylik xotira:\n{existing_summary or '(hali mavjud emas)'}\n\n"
        f"Yangi kunlik xotira:\n{daily_content}\n\n"
        "Vazifa:\n"
        f"- '{year}-yil {m_name}: ...' shaklida yagona, ixcham va mazmunli oylik xulosa yoz.\n"
        "- Oldingi kunlardagi muhim ma'lumotlar, sanalar va qarorlarni YO'QOTMA.\n"
        "- Bir xil fikrlarni takrorlama.\n"
        "- Keraksiz mayda gaplarni olib tashla.\n"
        "- Faqat o'zbek tilida, 2–6 gapdan oshmasin."
    )
    provider = get_provider()
    resp = provider.chat(
        [
            {
                "role": "system",
                "content": "Sen YUNA xotira umumlashtiruvchisisiz. Aniq, ixcham va faktlarga tayangan xulosa yoz.",
            },
            {"role": "user", "content": prompt},
        ],
        tools=None,
    )
    text = (resp.text or "").strip()
    if not text:
        raise RuntimeError("AI bo'sh xulosa qaytardi")
    return text


def _deterministic_merge_summary(
    existing_summary: str,
    daily_content: str,
    year: int,
    month: int,
) -> str:
    """AI kaliti bo'lmagan muhitlarda zaxira birlashtirish."""
    m_name = _UZ_MONTHS.get(month, str(month))
    prefix = f"{year}-yil {m_name}:"
    existing_body = (existing_summary or "").strip()
    if existing_body.lower().startswith(prefix.lower()):
        existing_body = existing_body[len(prefix):].strip()

    existing_parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", existing_body) if p.strip()]
    for raw_line in daily_content.splitlines():
        clean = re.sub(r"^\[\d{2}:\d{2}\]\s*", "", raw_line).strip()
        if not clean:
            continue
        if not clean.endswith((".", "!", "?")):
            clean += "."
        if not _is_duplicate_line(clean, existing_parts):
            existing_parts.append(clean)

    return f"{prefix} " + " ".join(existing_parts)


def summarize_daily_to_monthly(
    user_id: int,
    memory_date: str,
    llm_fn: Callable[[str, str, int, int, str], str] | None = None,
    now: datetime | None = None,
) -> dict:
    """
    Bitta kunlik xotirani oylik xotiraga idempotent tarzda umumlashtiradi.
    Xato bo'lsa kunlik xotira O'CHIRILMAYDI, status 'failed' bo'ladi.
    """
    ts = tashkent_now(now)
    d = _parse_date(memory_date)
    year, month = d.year, d.month
    m_date = d.isoformat()

    # 1) Idempotency + daily_memory o'qish
    with _db_tx() as (_conn, cur, pg):
        p = _ph(pg)
        cur.execute(
            f"SELECT 1 FROM memory_rollups WHERE user_id = {p} AND memory_date = {p}",
            (int(user_id), m_date),
        )
        if cur.fetchone():
            return {"status": "already_summarized", "idempotent": True, "user_id": int(user_id), "memory_date": m_date}

        cur.execute(
            f"SELECT id, content, summary_status FROM daily_memories "
            f"WHERE user_id = {p} AND memory_date = {p}",
            (int(user_id), m_date),
        )
        daily = cur.fetchone()
        if not daily:
            return {"status": "not_found", "user_id": int(user_id), "memory_date": m_date}

        daily_id = daily["id"]
        daily_content = (daily["content"] or "").strip()

        cur.execute(
            f"SELECT summary FROM monthly_memories WHERE user_id = {p} AND year = {p} AND month = {p}",
            (int(user_id), year, month),
        )
        m_row = cur.fetchone()
        existing_summary = (m_row["summary"] if m_row else "") or ""

    if not daily_content:
        with _db_tx() as (_conn, cur, pg):
            p = _ph(pg)
            cur.execute(
                f"UPDATE daily_memories SET summary_status = 'summarized', summarized_at = {p} WHERE id = {p}",
                (ts.isoformat(), daily_id),
            )
            cur.execute(
                f"INSERT INTO memory_rollups (user_id, memory_date, year, month, rolled_up_at) "
                f"VALUES ({p}, {p}, {p}, {p}, {p}) ON CONFLICT (user_id, memory_date) DO NOTHING",
                (int(user_id), m_date, year, month, ts.isoformat()),
            )
        return {"status": "empty_skipped", "user_id": int(user_id), "memory_date": m_date}

    # 2) AI orqali (yoki berilgan llm_fn orqali) umumlashtirish
    try:
        summarizer = llm_fn or _default_llm_summarizer
        new_summary = summarizer(existing_summary, daily_content, year, month, m_date)
    except Exception as exc:
        logger.exception("Kunlik xotirani umumlashtirishda xato (user=%s, date=%s)", user_id, m_date)
        with _db_tx() as (_conn, cur, pg):
            p = _ph(pg)
            cur.execute(
                f"UPDATE daily_memories SET summary_status = 'failed' WHERE id = {p}",
                (daily_id,),
            )
        return {"status": "failed", "error": str(exc), "user_id": int(user_id), "memory_date": m_date}

    new_summary = (new_summary or "").strip()[:MAX_MONTHLY_SUMMARY_CHARS]
    if not new_summary:
        new_summary = _deterministic_merge_summary(existing_summary, daily_content, year, month)

    # 3) Tranzaksiya ichida monthly_memories + memory_rollups + daily_memories yangilash
    try:
        with _db_tx() as (_conn, cur, pg):
            p = _ph(pg)
            cur.execute(
                f"SELECT 1 FROM memory_rollups WHERE user_id = {p} AND memory_date = {p}",
                (int(user_id), m_date),
            )
            if cur.fetchone():
                return {"status": "already_summarized", "idempotent": True, "user_id": int(user_id), "memory_date": m_date}

            cur.execute(
                f"INSERT INTO monthly_memories (user_id, year, month, summary, updated_at) "
                f"VALUES ({p}, {p}, {p}, {p}, {p}) "
                f"ON CONFLICT (user_id, year, month) DO UPDATE SET "
                f"summary = EXCLUDED.summary, updated_at = EXCLUDED.updated_at",
                (int(user_id), year, month, new_summary, ts.isoformat()),
            )
            cur.execute(
                f"INSERT INTO memory_rollups (user_id, memory_date, year, month, rolled_up_at) "
                f"VALUES ({p}, {p}, {p}, {p}, {p})",
                (int(user_id), m_date, year, month, ts.isoformat()),
            )
            cur.execute(
                f"UPDATE daily_memories SET summary_status = 'summarized', summarized_at = {p} "
                f"WHERE id = {p}",
                (ts.isoformat(), daily_id),
            )
    except Exception as exc:
        logger.exception("Oylik xotirani DB'ga yozishda xato (user=%s, date=%s)", user_id, m_date)
        with _db_tx() as (_conn, cur, pg):
            p = _ph(pg)
            cur.execute(
                f"UPDATE daily_memories SET summary_status = 'failed' WHERE id = {p}",
                (daily_id,),
            )
        return {"status": "failed", "error": str(exc), "user_id": int(user_id), "memory_date": m_date}

    return {
        "status": "summarized",
        "user_id": int(user_id),
        "memory_date": m_date,
        "year": year,
        "month": month,
        "summary": new_summary,
    }


def cleanup_expired_daily_memories(now: datetime | None = None) -> int:
    """Faqat oylik xotiraga muvaffaqiyatli yozilgan va 24 soati tugagan daily_memories'ni o'chiradi."""
    ts = tashkent_now(now).isoformat()
    with _db_tx() as (_conn, cur, pg):
        p = _ph(pg)
        cur.execute(
            f"DELETE FROM daily_memories "
            f"WHERE summary_status = 'summarized' AND expires_at <= {p}",
            (ts,),
        )
        return cur.rowcount


def rollup_and_cleanup(
    batch_size: int = 15,
    target_date: str | None = None,
    llm_fn: Callable[[str, str, int, int, str], str] | None = None,
    now: datetime | None = None,
) -> dict:
    """
    Serverless Cron uchun xavfsiz batch jarayon:
      1. Kechagi/oldingi (yoki target_date) pending/failed kunlik xotiralarni umumlashtiradi.
      2. Faqat muvaffaqiyatli umumlashtirilgan + 24 soati tugagan yozuvlarni tozalaydi.
    """
    ensure_schema()
    ts = tashkent_now(now)
    today_str = ts.date().isoformat()
    limit = max(1, min(int(batch_size), 50))

    with _db_tx() as (_conn, cur, pg):
        p = _ph(pg)
        if target_date:
            cur.execute(
                f"SELECT user_id, memory_date FROM daily_memories "
                f"WHERE summary_status IN ('pending', 'failed') AND memory_date = {p} "
                f"ORDER BY memory_date ASC LIMIT {p}",
                (target_date, limit),
            )
        else:
            cur.execute(
                f"SELECT user_id, memory_date FROM daily_memories "
                f"WHERE summary_status IN ('pending', 'failed') "
                f"AND (memory_date < {p} OR expires_at <= {p}) "
                f"ORDER BY memory_date ASC LIMIT {p}",
                (today_str, ts.isoformat(), limit),
            )
        candidates = [(int(r["user_id"]), str(r["memory_date"])[:10]) for r in cur.fetchall()]

    summarized = 0
    failed = 0
    already = 0
    for uid, m_date in candidates:
        res = summarize_daily_to_monthly(uid, m_date, llm_fn=llm_fn, now=ts)
        st = res.get("status")
        if st == "summarized":
            summarized += 1
        elif st == "already_summarized":
            already += 1
        elif st == "failed":
            failed += 1

    cleaned = cleanup_expired_daily_memories(now=ts)
    return {
        "ok": True,
        "processed": len(candidates),
        "summarized": summarized,
        "already_summarized": already,
        "failed": failed,
        "cleaned": cleaned,
        "tashkent_time": ts.isoformat(),
    }
