-- Userbot: akkaunt sessiyasi, sozlamalar va chat qoidalari.
-- Memory/db.py SQLite bazasida jadvallar avtomatik yaratiladi (userbot/store.py),
-- bu fayl sxemani qo'lda ko'rish/ko'chirish uchun.

CREATE TABLE IF NOT EXISTS userbot_accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_tg_id INTEGER NOT NULL UNIQUE,
    phone_enc TEXT NOT NULL,          -- Fernet bilan shifrlangan telefon
    session_enc TEXT NOT NULL,        -- Fernet bilan shifrlangan session string
    username TEXT,
    status TEXT NOT NULL DEFAULT 'connected',  -- connected / disconnected / xato
    connected_at TEXT DEFAULT CURRENT_TIMESTAMP,
    last_seen_at TEXT
);

CREATE TABLE IF NOT EXISTS userbot_settings (
    account_id INTEGER PRIMARY KEY,
    replies_enabled INTEGER NOT NULL DEFAULT 1,
    only_private_chats INTEGER NOT NULL DEFAULT 1,
    pause_minutes_after_my_reply INTEGER NOT NULL DEFAULT 15
);

CREATE TABLE IF NOT EXISTS userbot_chat_rules (
    account_id INTEGER NOT NULL,
    peer_id INTEGER NOT NULL,
    mode TEXT NOT NULL,               -- allow / deny / on / off
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(account_id, peer_id)
);

CREATE TABLE IF NOT EXISTS userbot_chat_state (
    account_id INTEGER NOT NULL,
    peer_id INTEGER NOT NULL,
    paused_until REAL NOT NULL DEFAULT 0,
    intro_sent INTEGER NOT NULL DEFAULT 0,
    last_reply_at REAL NOT NULL DEFAULT 0,
    UNIQUE(account_id, peer_id)
);
