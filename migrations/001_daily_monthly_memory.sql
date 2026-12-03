-- ============================================================================
-- YUNA: Daily Memory & Monthly Memory (Neon PostgreSQL Migration 001)
-- Vaqt mintaqasi: Asia/Tashkent (UTC+5)
-- ============================================================================

CREATE TABLE IF NOT EXISTS daily_memories (
    id              BIGSERIAL PRIMARY KEY,
    user_id         BIGINT      NOT NULL,
    memory_date     DATE        NOT NULL,
    content         TEXT        NOT NULL DEFAULT '',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at      TIMESTAMPTZ NOT NULL,
    summary_status  TEXT        NOT NULL DEFAULT 'pending'
                    CHECK (summary_status IN ('pending', 'processing', 'summarized', 'failed')),
    summarized_at   TIMESTAMPTZ,
    CONSTRAINT uq_daily_memories_user_date UNIQUE (user_id, memory_date)
);

CREATE INDEX IF NOT EXISTS idx_daily_memories_user_date
    ON daily_memories (user_id, memory_date DESC);

CREATE INDEX IF NOT EXISTS idx_daily_memories_status_expires
    ON daily_memories (summary_status, expires_at);


CREATE TABLE IF NOT EXISTS monthly_memories (
    id          BIGSERIAL PRIMARY KEY,
    user_id     BIGINT      NOT NULL,
    year        INTEGER     NOT NULL,
    month       INTEGER     NOT NULL CHECK (month BETWEEN 1 AND 12),
    summary     TEXT        NOT NULL DEFAULT '',
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_monthly_memories_user_ym UNIQUE (user_id, year, month)
);

CREATE INDEX IF NOT EXISTS idx_monthly_memories_user_ym
    ON monthly_memories (user_id, year DESC, month DESC);


-- Idempotency jadvali: bir kunlik xotira oylik xotiraga 2 marta qo'shilmasligi uchun
CREATE TABLE IF NOT EXISTS memory_rollups (
    user_id      BIGINT      NOT NULL,
    memory_date  DATE        NOT NULL,
    year         INTEGER     NOT NULL,
    month        INTEGER     NOT NULL,
    rolled_up_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (user_id, memory_date)
);
