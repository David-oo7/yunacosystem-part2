"""
Userbot sessiyalari, sozlamalari va chat qoidalari uchun baza qatlami.

Sessiya matni (session string) ochiq holda saqlanmaydi: Fernet bilan
shifrlanadi va kalit faqat `.env` dagi SESSION_ENCRYPTION_KEY da turadi.
Telefon raqami ham shifrlangan holda saqlanadi. Baza - loyihadagi SQLite
(memory/agent.db), shuning uchun sessiya faylga emas, bazaga yoziladi.
"""
import base64
import hashlib
import logging
import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from core.config import BASE_DIR, config

# Chat qoidasi rejimlari:
#   allow - oq ro'yxat (faqat shu chatlarga javob)
#   deny  - qora ro'yxat (bu chatga javob yo'q)
#   on    - majburan yoqilgan (oq ro'yxat bo'lsa ham javob)
#   off   - majburan o'chirilgan
RULE_MODES = ("allow", "deny", "on", "off")

logger = logging.getLogger(__name__)

DEFAULT_SETTINGS = {
    "replies_enabled": 1,
    "only_private_chats": 1,
    "pause_minutes_after_my_reply": 15,
    "reply_delay_seconds": 180,
}


def _connect():
    """SQLite ulanishi (loyihadagi memory/db.py bilan bir xil fayl)."""
    Path(config.db_path).parent.mkdir(parents=True, exist_ok=True)
    # timeout/busy_timeout: Windows'da boshqa ulanish qisqa vaqt ushlab tursa,
    # "database is locked" xatosi o'rniga kutadi.
    conn = sqlite3.connect(config.db_path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.row_factory = sqlite3.Row
    return conn


@contextmanager
def _db():
    import memory.pg_compat as pg_compat

    if pg_compat.is_postgres():
        conn = pg_compat.connect()
        try:
            _ensure_tables_pg(conn)
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
        return

    conn = _connect()
    try:
        _ensure_tables(conn)
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _ensure_tables_pg(conn):
    """Supabase PostgreSQL sxemasi. Sessiya/telefon shifrlangan holda qoladi."""
    conn.execute(
        """CREATE TABLE IF NOT EXISTS userbot_accounts (
            id BIGSERIAL PRIMARY KEY,
            owner_tg_id BIGINT NOT NULL UNIQUE,
            phone_enc TEXT NOT NULL,
            session_enc TEXT NOT NULL,
            username TEXT,
            status TEXT NOT NULL DEFAULT 'connected',
            connected_at TEXT DEFAULT CURRENT_TIMESTAMP,
            last_seen_at TEXT
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS userbot_settings (
            account_id BIGINT PRIMARY KEY,
            replies_enabled INTEGER NOT NULL DEFAULT 1,
            only_private_chats INTEGER NOT NULL DEFAULT 1,
            pause_minutes_after_my_reply INTEGER NOT NULL DEFAULT 15,
            reply_delay_seconds INTEGER NOT NULL DEFAULT 180
        )"""
    )
    conn.execute(
        "ALTER TABLE userbot_settings ADD COLUMN IF NOT EXISTS reply_delay_seconds INTEGER NOT NULL DEFAULT 180"
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS userbot_chat_rules (
            account_id BIGINT NOT NULL,
            peer_id BIGINT NOT NULL,
            mode TEXT NOT NULL,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(account_id, peer_id)
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS userbot_chat_state (
            account_id BIGINT NOT NULL,
            peer_id BIGINT NOT NULL,
            paused_until DOUBLE PRECISION NOT NULL DEFAULT 0,
            intro_sent INTEGER NOT NULL DEFAULT 0,
            last_reply_at DOUBLE PRECISION NOT NULL DEFAULT 0,
            UNIQUE(account_id, peer_id)
        )"""
    )
    for name, definition in CHAT_STATE_COLUMNS.items():
        pg_def = definition.replace("REAL", "DOUBLE PRECISION")
        conn.execute(
            f"ALTER TABLE userbot_chat_state ADD COLUMN IF NOT EXISTS {name} {pg_def}"
        )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS userbot_chat_history (
            id BIGSERIAL PRIMARY KEY,
            account_id BIGINT NOT NULL,
            peer_id BIGINT NOT NULL,
            role TEXT NOT NULL,
            text TEXT NOT NULL,
            created_at DOUBLE PRECISION NOT NULL
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS userbot_unanswered (
            id BIGSERIAL PRIMARY KEY,
            account_id BIGINT NOT NULL,
            peer_id BIGINT NOT NULL,
            text TEXT NOT NULL,
            created_at DOUBLE PRECISION NOT NULL
        )"""
    )


def _ensure_tables(conn: sqlite3.Connection):
    conn.execute(
        """CREATE TABLE IF NOT EXISTS userbot_accounts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_tg_id INTEGER NOT NULL UNIQUE,
            phone_enc TEXT NOT NULL,
            session_enc TEXT NOT NULL,
            username TEXT,
            status TEXT NOT NULL DEFAULT 'connected',
            connected_at TEXT DEFAULT CURRENT_TIMESTAMP,
            last_seen_at TEXT
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS userbot_settings (
            account_id INTEGER PRIMARY KEY,
            replies_enabled INTEGER NOT NULL DEFAULT 1,
            only_private_chats INTEGER NOT NULL DEFAULT 1,
            pause_minutes_after_my_reply INTEGER NOT NULL DEFAULT 15,
            reply_delay_seconds INTEGER NOT NULL DEFAULT 180
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS userbot_chat_rules (
            account_id INTEGER NOT NULL,
            peer_id INTEGER NOT NULL,
            mode TEXT NOT NULL,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(account_id, peer_id)
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS userbot_chat_state (
            account_id INTEGER NOT NULL,
            peer_id INTEGER NOT NULL,
            paused_until REAL NOT NULL DEFAULT 0,
            intro_sent INTEGER NOT NULL DEFAULT 0,
            last_reply_at REAL NOT NULL DEFAULT 0,
            UNIQUE(account_id, peer_id)
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS userbot_chat_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            account_id INTEGER NOT NULL,
            peer_id INTEGER NOT NULL,
            role TEXT NOT NULL,
            text TEXT NOT NULL,
            created_at REAL NOT NULL
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS userbot_unanswered (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            account_id INTEGER NOT NULL,
            peer_id INTEGER NOT NULL,
            text TEXT NOT NULL,
            created_at REAL NOT NULL
        )"""
    )
    _migrate_chat_state(conn)
    try:
        conn.execute(
            "ALTER TABLE userbot_settings ADD COLUMN reply_delay_seconds INTEGER NOT NULL DEFAULT 180"
        )
    except sqlite3.OperationalError:
        pass


# Suhbat holati uchun qo'shimcha ustunlar (eski bazada ham qo'shiladi).
CHAT_STATE_COLUMNS = {
    "state": "TEXT NOT NULL DEFAULT 'idle'",
    "state_until": "REAL NOT NULL DEFAULT 0",
    "last_greeting_at": "REAL NOT NULL DEFAULT 0",
    "last_alert_at": "REAL NOT NULL DEFAULT 0",
    "forwarded": "INTEGER NOT NULL DEFAULT 0",
}


def _migrate_chat_state(conn: sqlite3.Connection) -> None:
    """Mavjud `userbot_chat_state` jadvaliga yangi ustunlarni qo'shadi."""
    existing = {
        row[1] for row in conn.execute("PRAGMA table_info(userbot_chat_state)").fetchall()
    }
    for name, definition in CHAT_STATE_COLUMNS.items():
        if name in existing:
            continue
        try:
            conn.execute(
                f"ALTER TABLE userbot_chat_state ADD COLUMN {name} {definition}"
            )
        except sqlite3.OperationalError:
            # Ustun allaqachon bor (ikki jarayon bir vaqtda migratsiya qilsa).
            pass


def init_db():
    with _db():
        pass


# ---- Supabase bilan sinxronlash (ixtiyoriy) ----

def _remote_schedule(owner_tg_id: int):
    """Muhim o'zgarishdan keyin holatni Supabase'ga (fon thread'da) yozadi."""
    try:
        from userbot import remote_store

        if remote_store.enabled():
            remote_store.schedule_save(int(owner_tg_id))
    except Exception:
        logger.warning("Supabase sinxronizatsiyasini boshlab bo'lmadi")


def _remote_clear(owner_tg_id: int):
    """Akkaunt uzilganda Supabase'dagi yozuvni ham o'chiradi."""
    try:
        from userbot import remote_store

        if remote_store.enabled():
            remote_store.clear(int(owner_tg_id))
    except Exception:
        logger.warning("Supabase yozuvini o'chirib bo'lmadi")


# ---- Shifrlash ----

def _fernet_key(raw: str) -> bytes:
    """Fernet kaliti: to'g'ri formatda bo'lsa o'zi, aks holda SHA-256 dan."""
    raw = (raw or "").strip()
    if raw:
        try:
            if len(base64.urlsafe_b64decode(raw.encode())) == 32:
                return raw.encode()
        except Exception:
            pass
        return base64.urlsafe_b64encode(hashlib.sha256(raw.encode()).digest())
    raise ValueError("SESSION_ENCRYPTION_KEY bo'sh.")


def ensure_encryption_key() -> str:
    """Kalit bo'lmasa yaratib, `.env` ga yozadi (git'ga tushmaydi)."""
    key = (config.userbot_session_key or "").strip()
    if key:
        return key
    key = Fernet.generate_key().decode()
    env_path = BASE_DIR / ".env"
    try:
        existing = env_path.read_text(encoding="utf-8") if env_path.exists() else ""
        if "SESSION_ENCRYPTION_KEY" not in existing:
            with env_path.open("a", encoding="utf-8") as f:
                if existing and not existing.endswith("\n"):
                    f.write("\n")
                f.write(f"SESSION_ENCRYPTION_KEY={key}\n")
    except OSError:
        # .env yozilmasa ham jarayon davomida ishlaydi (keyingi restartda yangi
        # kalit kerak bo'ladi - session ochilmaydi, qayta ulash so'raladi).
        pass
    os.environ["SESSION_ENCRYPTION_KEY"] = key
    config.userbot_session_key = key
    return key


def encrypt(value: str) -> str:
    f = Fernet(_fernet_key(ensure_encryption_key()))
    return f.encrypt((value or "").encode()).decode()


def decrypt(token: str) -> str:
    f = Fernet(_fernet_key(ensure_encryption_key()))
    try:
        return f.decrypt((token or "").encode()).decode()
    except InvalidToken as exc:
        raise ValueError("Sessiyani ochib bo'lmadi (kalit o'zgargan).") from exc


# ---- Snapshot (Supabase uchun) ----

def export_snapshot(owner_tg_id: int) -> dict | None:
    """Akkaunt, sozlamalar, qoidalar va chat holatini bitta dict qilib qaytaradi.

    Sessiya va telefon allaqachon shifrlangan ustunlar bilan olinadi.
    """
    with _db() as conn:
        row = conn.execute(
            "SELECT * FROM userbot_accounts WHERE owner_tg_id = ?", (int(owner_tg_id),)
        ).fetchone()
        if row is None:
            return None
        account = dict(row)
        account_id = int(account["id"])
        settings = conn.execute(
            "SELECT * FROM userbot_settings WHERE account_id = ?", (account_id,)
        ).fetchone()
        rules = conn.execute(
            "SELECT * FROM userbot_chat_rules WHERE account_id = ?", (account_id,)
        ).fetchall()
        states = conn.execute(
            "SELECT * FROM userbot_chat_state WHERE account_id = ?", (account_id,)
        ).fetchall()
    return {
        "version": 1,
        "account": account,
        "settings": dict(settings) if settings else None,
        "rules": [dict(r) for r in rules],
        "chat_state": [dict(s) for s in states],
    }


def import_snapshot(owner_tg_id: int, data: dict) -> bool:
    """Snapshot'ni lokal bazaga yozadi (mavjud yozuvni almashtiradi)."""
    account = (data or {}).get("account") or {}
    if not account.get("session_enc"):
        logger.warning("Snapshot'da sessiya yo'q - tiklanmadi")
        return False

    with _db() as conn:
        old = conn.execute(
            "SELECT id FROM userbot_accounts WHERE owner_tg_id = ?", (int(owner_tg_id),)
        ).fetchone()
        if old:
            old_id = int(old["id"])
            conn.execute("DELETE FROM userbot_settings WHERE account_id = ?", (old_id,))
            conn.execute("DELETE FROM userbot_chat_rules WHERE account_id = ?", (old_id,))
            conn.execute("DELETE FROM userbot_chat_state WHERE account_id = ?", (old_id,))
            conn.execute("DELETE FROM userbot_chat_history WHERE account_id = ?", (old_id,))
            conn.execute(
                "DELETE FROM userbot_accounts WHERE owner_tg_id = ?", (int(owner_tg_id),)
            )
        cur = conn.execute(
            """INSERT INTO userbot_accounts
                   (owner_tg_id, phone_enc, session_enc, username, status,
                    connected_at, last_seen_at)
               VALUES (?, ?, ?, ?, ?, COALESCE(?, CURRENT_TIMESTAMP),
                       COALESCE(?, CURRENT_TIMESTAMP))""",
            (
                int(owner_tg_id),
                account.get("phone_enc") or "",
                account.get("session_enc") or "",
                account.get("username") or "",
                account.get("status") or "connected",
                account.get("connected_at"),
                account.get("last_seen_at"),
            ),
        )
        account_id = int(cur.lastrowid)

        settings = (data or {}).get("settings") or {}
        conn.execute(
            """INSERT INTO userbot_settings
                   (account_id, replies_enabled, only_private_chats,
                    pause_minutes_after_my_reply, reply_delay_seconds)
               VALUES (?, ?, ?, ?, ?) ON CONFLICT DO NOTHING""",
            (
                account_id,
                int(settings.get("replies_enabled", DEFAULT_SETTINGS["replies_enabled"])),
                int(settings.get("only_private_chats", DEFAULT_SETTINGS["only_private_chats"])),
                int(settings.get(
                    "pause_minutes_after_my_reply",
                    DEFAULT_SETTINGS["pause_minutes_after_my_reply"],
                )),
                int(settings.get(
                    "reply_delay_seconds", DEFAULT_SETTINGS["reply_delay_seconds"]
                )),
            ),
        )

        for rule in (data or {}).get("rules") or []:
            try:
                conn.execute(
                    """INSERT INTO userbot_chat_rules
                           (account_id, peer_id, mode, updated_at) VALUES (?, ?, ?, ?)
                       ON CONFLICT(account_id, peer_id) DO UPDATE SET
                           mode = excluded.mode, updated_at = excluded.updated_at""",
                    (
                        account_id,
                        int(rule.get("peer_id")),
                        str(rule.get("mode")),
                        rule.get("updated_at"),
                    ),
                )
            except (TypeError, ValueError):
                continue

        for state in (data or {}).get("chat_state") or []:
            try:
                conn.execute(
                    """INSERT INTO userbot_chat_state
                           (account_id, peer_id, paused_until, intro_sent, last_reply_at,
                            state, state_until, last_greeting_at, last_alert_at, forwarded)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                       ON CONFLICT(account_id, peer_id) DO UPDATE SET
                           paused_until = excluded.paused_until,
                           intro_sent = excluded.intro_sent,
                           last_reply_at = excluded.last_reply_at,
                           state = excluded.state,
                           state_until = excluded.state_until,
                           last_greeting_at = excluded.last_greeting_at,
                           last_alert_at = excluded.last_alert_at,
                           forwarded = excluded.forwarded""",
                    (
                        account_id,
                        int(state.get("peer_id")),
                        float(state.get("paused_until") or 0),
                        int(state.get("intro_sent") or 0),
                        float(state.get("last_reply_at") or 0),
                        str(state.get("state") or "idle"),
                        float(state.get("state_until") or 0),
                        float(state.get("last_greeting_at") or 0),
                        float(state.get("last_alert_at") or 0),
                        int(state.get("forwarded") or 0),
                    ),
                )
            except (TypeError, ValueError):
                continue
    logger.info("Userbot snapshot'i bazaga tiklandi (owner=%s)", owner_tg_id)
    return True


# ---- Akkauntlar ----

def save_account(owner_tg_id: int, phone: str, session_string: str,
                 username: str = "") -> int:
    with _db() as conn:
        conn.execute(
            """INSERT INTO userbot_accounts
                   (owner_tg_id, phone_enc, session_enc, username, status, last_seen_at)
               VALUES (?, ?, ?, ?, 'connected', CURRENT_TIMESTAMP)
               ON CONFLICT(owner_tg_id) DO UPDATE SET
                   phone_enc = excluded.phone_enc,
                   session_enc = excluded.session_enc,
                   username = excluded.username,
                   status = 'connected',
                   last_seen_at = CURRENT_TIMESTAMP""",
            (int(owner_tg_id), encrypt(phone), encrypt(session_string), username or ""),
        )
        row = conn.execute(
            "SELECT id FROM userbot_accounts WHERE owner_tg_id = ?", (int(owner_tg_id),)
        ).fetchone()
        account_id = int(row["id"])
        conn.execute(
            """INSERT INTO userbot_settings
                   (account_id, replies_enabled, only_private_chats,
                    pause_minutes_after_my_reply, reply_delay_seconds)
               VALUES (?, ?, ?, ?, ?) ON CONFLICT DO NOTHING""",
            (
                account_id,
                DEFAULT_SETTINGS["replies_enabled"],
                DEFAULT_SETTINGS["only_private_chats"],
                DEFAULT_SETTINGS["pause_minutes_after_my_reply"],
                DEFAULT_SETTINGS["reply_delay_seconds"],
            ),
        )
    _remote_schedule(owner_tg_id)
    return account_id


def get_account(owner_tg_id: int) -> dict | None:
    """Akkaunt yozuvi (sessiya va telefon ochilgan holda)."""
    with _db() as conn:
        row = conn.execute(
            "SELECT * FROM userbot_accounts WHERE owner_tg_id = ?", (int(owner_tg_id),)
        ).fetchone()
    if row is None:
        return None
    item = dict(row)
    item["phone"] = decrypt(item.pop("phone_enc"))
    item["session"] = decrypt(item.pop("session_enc"))
    return item


def get_account_public(owner_tg_id: int) -> dict | None:
    """Menyu uchun xavfsiz ko'rinish: sessiya ochilmaydi, telefon maskalanadi."""
    with _db() as conn:
        row = conn.execute(
            "SELECT id, owner_tg_id, username, status, connected_at, last_seen_at "
            "FROM userbot_accounts WHERE owner_tg_id = ?",
            (int(owner_tg_id),),
        ).fetchone()
    return dict(row) if row else None


def delete_account(owner_tg_id: int):
    with _db() as conn:
        row = conn.execute(
            "SELECT id FROM userbot_accounts WHERE owner_tg_id = ?", (int(owner_tg_id),)
        ).fetchone()
        if row:
            account_id = int(row["id"])
            conn.execute("DELETE FROM userbot_settings WHERE account_id = ?", (account_id,))
            conn.execute("DELETE FROM userbot_chat_rules WHERE account_id = ?", (account_id,))
            conn.execute("DELETE FROM userbot_chat_state WHERE account_id = ?", (account_id,))
            conn.execute("DELETE FROM userbot_chat_history WHERE account_id = ?", (account_id,))
        conn.execute(
            "DELETE FROM userbot_accounts WHERE owner_tg_id = ?", (int(owner_tg_id),)
        )
    _remote_clear(owner_tg_id)


def set_status(owner_tg_id: int, status: str):
    with _db() as conn:
        conn.execute(
            "UPDATE userbot_accounts SET status = ?, last_seen_at = CURRENT_TIMESTAMP "
            "WHERE owner_tg_id = ?",
            (status, int(owner_tg_id)),
        )


def touch(owner_tg_id: int):
    with _db() as conn:
        conn.execute(
            "UPDATE userbot_accounts SET last_seen_at = CURRENT_TIMESTAMP "
            "WHERE owner_tg_id = ?",
            (int(owner_tg_id),),
        )


# ---- Sozlamalar ----

def get_settings(account_id: int) -> dict:
    with _db() as conn:
        conn.execute(
            "INSERT INTO userbot_settings (account_id) VALUES (?) ON CONFLICT DO NOTHING",
            (int(account_id),),
        )
        row = conn.execute(
            "SELECT * FROM userbot_settings WHERE account_id = ?", (int(account_id),)
        ).fetchone()
    item = dict(row)
    item["replies_enabled"] = bool(item.get("replies_enabled"))
    item["only_private_chats"] = bool(item.get("only_private_chats"))
    return item


def update_settings(account_id: int, **values) -> dict:
    allowed = {
        "replies_enabled", "only_private_chats", "pause_minutes_after_my_reply",
        "reply_delay_seconds",
    }
    updates = {k: v for k, v in values.items() if k in allowed}
    if updates:
        for key in ("replies_enabled", "only_private_chats"):
            if key in updates:
                updates[key] = 1 if updates[key] else 0
        assignment = ", ".join(f"{k} = ?" for k in updates)
        with _db() as conn:
            conn.execute(
                "INSERT INTO userbot_settings (account_id) VALUES (?) ON CONFLICT DO NOTHING",
                (int(account_id),),
            )
            conn.execute(
                f"UPDATE userbot_settings SET {assignment} WHERE account_id = ?",
                (*updates.values(), int(account_id)),
            )
    return get_settings(account_id)


# ---- Chat qoidalari ----

def set_rule(account_id: int, peer_id: int, mode: str):
    mode = (mode or "").strip().lower()
    if mode not in RULE_MODES:
        raise ValueError(f"mode: {', '.join(RULE_MODES)} bo'lishi kerak.")
    with _db() as conn:
        conn.execute(
            """INSERT INTO userbot_chat_rules (account_id, peer_id, mode, updated_at)
               VALUES (?, ?, ?, CURRENT_TIMESTAMP)
               ON CONFLICT(account_id, peer_id) DO UPDATE SET
                   mode = excluded.mode, updated_at = CURRENT_TIMESTAMP""",
            (int(account_id), int(peer_id), mode),
        )


def delete_rule(account_id: int, peer_id: int):
    with _db() as conn:
        conn.execute(
            "DELETE FROM userbot_chat_rules WHERE account_id = ? AND peer_id = ?",
            (int(account_id), int(peer_id)),
        )


def list_rules(account_id: int) -> dict[int, str]:
    with _db() as conn:
        rows = conn.execute(
            "SELECT peer_id, mode FROM userbot_chat_rules WHERE account_id = ?",
            (int(account_id),),
        ).fetchall()
    return {int(r["peer_id"]): r["mode"] for r in rows}


# ---- Chat holati (pauza, tanishtiruv) ----

def get_chat_state(account_id: int, peer_id: int) -> dict:
    with _db() as conn:
        conn.execute(
            "INSERT INTO userbot_chat_state (account_id, peer_id) VALUES (?, ?) "
            "ON CONFLICT DO NOTHING",
            (int(account_id), int(peer_id)),
        )
        row = conn.execute(
            "SELECT * FROM userbot_chat_state WHERE account_id = ? AND peer_id = ?",
            (int(account_id), int(peer_id)),
        ).fetchone()
    return dict(row)


def set_paused_until(account_id: int, peer_id: int, ts: float):
    with _db() as conn:
        conn.execute(
            """INSERT INTO userbot_chat_state (account_id, peer_id, paused_until)
               VALUES (?, ?, ?)
               ON CONFLICT(account_id, peer_id) DO UPDATE SET
                   paused_until = excluded.paused_until""",
            (int(account_id), int(peer_id), float(ts)),
        )


def mark_intro_sent(account_id: int, peer_id: int):
    with _db() as conn:
        conn.execute(
            """INSERT INTO userbot_chat_state (account_id, peer_id, intro_sent)
               VALUES (?, ?, 1)
               ON CONFLICT(account_id, peer_id) DO UPDATE SET intro_sent = 1""",
            (int(account_id), int(peer_id)),
        )


CHAT_STATE_FIELDS = set(CHAT_STATE_COLUMNS) | {"paused_until", "intro_sent"}


def update_chat_state(account_id: int, peer_id: int, **values):
    """Suhbat holatining ruxsat etilgan maydonlarini yangilaydi."""
    updates = {key: value for key, value in values.items() if key in CHAT_STATE_FIELDS}
    if not updates:
        return
    assignment = ", ".join(f"{key} = ?" for key in updates)
    with _db() as conn:
        conn.execute(
            "INSERT INTO userbot_chat_state (account_id, peer_id) VALUES (?, ?) "
            "ON CONFLICT DO NOTHING",
            (int(account_id), int(peer_id)),
        )
        conn.execute(
            f"UPDATE userbot_chat_state SET {assignment} "
            "WHERE account_id = ? AND peer_id = ?",
            (*updates.values(), int(account_id), int(peer_id)),
        )


def add_unanswered(account_id: int, peer_id: int, text: str):
    """Lokal tizim javob bera olmagan xabarni saqlaydi (keyin o'rgatish uchun)."""
    body = " ".join((text or "").split())[:1000]
    if not body:
        return
    with _db() as conn:
        conn.execute(
            """INSERT INTO userbot_unanswered (account_id, peer_id, text, created_at)
               VALUES (?, ?, ?, ?)""",
            (int(account_id), int(peer_id), body, time.time()),
        )
        conn.execute(
            """DELETE FROM userbot_unanswered WHERE id NOT IN (
                   SELECT id FROM userbot_unanswered ORDER BY id DESC LIMIT 200
               )"""
        )


def list_unanswered(limit: int = 20) -> list[dict]:
    """Javobsiz xabarlar ro'yxati (yangisidan eskisiga)."""
    with _db() as conn:
        rows = conn.execute(
            "SELECT id, peer_id, text, created_at FROM userbot_unanswered "
            "ORDER BY id DESC LIMIT ?",
            (max(1, int(limit)),),
        ).fetchall()
    return [dict(row) for row in rows]


def count_unanswered() -> int:
    with _db() as conn:
        row = conn.execute("SELECT COUNT(*) AS total FROM userbot_unanswered").fetchone()
    return int(row["total"] if row else 0)


def mark_replied(account_id: int, peer_id: int):
    with _db() as conn:
        conn.execute(
            """INSERT INTO userbot_chat_state (account_id, peer_id, last_reply_at)
               VALUES (?, ?, ?)
               ON CONFLICT(account_id, peer_id) DO UPDATE SET
                   last_reply_at = excluded.last_reply_at""",
            (int(account_id), int(peer_id), time.time()),
        )


# ---- Suhbat tarixi (takrorlanmaslik va kontekst uchun) ----

HISTORY_LIMIT = 8


def add_history(account_id: int, peer_id: int, role: str, text: str):
    """Chat tarixiga bitta xabarni yozadi va eski yozuvlarni qisqartiradi."""
    body = " ".join((text or "").split())[:1000]
    if not body:
        return
    with _db() as conn:
        conn.execute(
            """INSERT INTO userbot_chat_history
                   (account_id, peer_id, role, text, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            (int(account_id), int(peer_id), str(role), body, time.time()),
        )
        conn.execute(
            """DELETE FROM userbot_chat_history
               WHERE account_id = ? AND peer_id = ? AND id NOT IN (
                   SELECT id FROM userbot_chat_history
                   WHERE account_id = ? AND peer_id = ?
                   ORDER BY id DESC LIMIT ?
               )""",
            (int(account_id), int(peer_id), int(account_id), int(peer_id),
             HISTORY_LIMIT * 2),
        )


def get_history(account_id: int, peer_id: int, limit: int = HISTORY_LIMIT) -> list[dict]:
    """Oxirgi xabarlar (eskisidan yangisiga) - LLM `messages` ko'rinishida."""
    with _db() as conn:
        rows = conn.execute(
            "SELECT role, text FROM userbot_chat_history "
            "WHERE account_id = ? AND peer_id = ? ORDER BY id DESC LIMIT ?",
            (int(account_id), int(peer_id), max(1, int(limit))),
        ).fetchall()
    return [{"role": r["role"], "content": r["text"]} for r in reversed(rows)]


def clear_history(account_id: int, peer_id: int | None = None):
    with _db() as conn:
        if peer_id is None:
            conn.execute(
                "DELETE FROM userbot_chat_history WHERE account_id = ?",
                (int(account_id),),
            )
        else:
            conn.execute(
                "DELETE FROM userbot_chat_history WHERE account_id = ? AND peer_id = ?",
                (int(account_id), int(peer_id)),
            )


def clear_runtime_state(account_id: int, peer_id: int | None = None):
    """Pauza holatini tozalash (ulash/uzishda)."""
    with _db() as conn:
        if peer_id is None:
            conn.execute(
                "UPDATE userbot_chat_state SET paused_until = 0 WHERE account_id = ?",
                (int(account_id),),
            )
        else:
            conn.execute(
                "UPDATE userbot_chat_state SET paused_until = 0 "
                "WHERE account_id = ? AND peer_id = ?",
                (int(account_id), int(peer_id)),
            )
