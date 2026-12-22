-- ============================================================================
-- Yuna - Supabase (Postgres) sxemasi  [Fase 0: SQL Editor'da ishga tushiring]
-- ----------------------------------------------------------------------------
-- Barcha komponentlar (laptop/bot + Windows mijoz) shu BITTA bazani bo'lishadi.
-- Telefon: anon key + o'z JWT (RLS `owner_id = auth.uid()` himoyasi).
-- Laptop/bot: service_role (RLS'ni aylanib o'tadi) + AE_OWNER_UID bilan yozadi.
-- MUHO: `AE_OWNER_UID` (laptop env) = telefon hisobining auth.uid() (uuid)
--       bo'lishi shart - aks holda sharing uziladi.
-- ============================================================================

-- gen_random_uuid() uchun (Supabase'da odatda mavjud).
create extension if not exists pgcrypto;

-- ---- Xotira (memories): db.py save_memory / search_memories ----
create table if not exists ae_memories (
  id          uuid primary key default gen_random_uuid(),
  owner_id    uuid        not null,
  content     text        not null,
  category    text        not null default 'other',
  importance  int         not null default 3,
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now(),
  deleted     boolean     not null default false
);
-- content bo'yicha dedupe (upsert on_conflict=owner_id,content shu indexga tayanadi).
create unique index if not exists mem_uniq on ae_memories (owner_id, content);
create index if not exists mem_owner_updated on ae_memories (owner_id, updated_at);

-- ---- Faktlar (facts): key -> value. upsert on_conflict=owner_id,key ----
create table if not exists ae_facts (
  owner_id   uuid        not null,
  key        text        not null,
  value      text        not null,
  updated_at timestamptz not null default now(),
  deleted    boolean     not null default false,
  primary key (owner_id, key)
);

-- ---- Suhbat xabarlari (messages). id KLIYENT tomonidan (uuid) beriladi ----
-- (telefon `on_conflict=id` bilan qayta itarishdan saqlanadi).
create table if not exists ae_messages (
  id         uuid primary key,
  owner_id   uuid        not null,
  role       text        not null,
  content    text        not null,
  created_at timestamptz not null default now(),
  deleted    boolean     not null default false
);
create index if not exists msg_idx on ae_messages (owner_id, created_at);
create index if not exists msg_owner_updated on ae_messages (owner_id, created_at desc);

-- ---- Sozlamalar (settings). upsert on_conflict=owner_id,key ----
create table if not exists ae_settings (
  owner_id   uuid        not null,
  key        text        not null,
  value      text,
  updated_at timestamptz not null default now(),
  primary key (owner_id, key)
);

-- ============================================================================
-- Row Level Security: har bir foydalanuvchi FAQAT o'z qatorlarini ko'radi.
-- service_role (laptop) RLS'ni aylanib o'tadi; anon+JWT (telefon) shu politikaga
-- bo'ysunadi. `updated_at` push'nda yangilanishi uchun trigger qo'shiladi.
-- ============================================================================
alter table ae_memories  enable row level security;
alter table ae_facts     enable row level security;
alter table ae_messages  enable row level security;
alter table ae_settings  enable row level security;

drop policy if exists owner_only on ae_memories;
create policy "owner_only" on ae_memories
  for all using (owner_id = auth.uid()) with check (owner_id = auth.uid());

drop policy if exists owner_only on ae_facts;
create policy "owner_only" on ae_facts
  for all using (owner_id = auth.uid()) with check (owner_id = auth.uid());

drop policy if exists owner_only on ae_messages;
create policy "owner_only" on ae_messages
  for all using (owner_id = auth.uid()) with check (owner_id = auth.uid());

drop policy if exists owner_only on ae_settings;
create policy "owner_only" on ae_settings
  for all using (owner_id = auth.uid()) with check (owner_id = auth.uid());

-- ---- updated_at har yozuvda avtomatik yangilansin (incremental pull uchun) ----
create or replace function ae_touch_updated_at()
returns trigger language plpgsql as $$
begin
  new.updated_at = now();
  return new;
end $$;

drop trigger if exists trg_touch_ae_memories on ae_memories;
create trigger trg_touch_ae_memories before update on ae_memories
  for each row execute function ae_touch_updated_at();

drop trigger if exists trg_touch_ae_facts on ae_facts;
create trigger trg_touch_ae_facts before update on ae_facts
  for each row execute function ae_touch_updated_at();

drop trigger if exists trg_touch_ae_settings on ae_settings;
create trigger trg_touch_ae_settings before update on ae_settings
  for each row execute function ae_touch_updated_at();

-- ============================================================================
-- Tekshirish (laptop'da yozuvdan so'ng dashboard SQL'da):
--   select owner_id, count(*) from ae_memories group by owner_id;
--   select content, category, updated_at from ae_memories order by updated_at desc limit 5;
-- ============================================================================
