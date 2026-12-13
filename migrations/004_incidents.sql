-- 004_incidents.sql
-- Kuzatuv (watchdog) hodisalari va harakatlar jurnali.
-- Supabase'da bir marta ishlatiladi: SQL Editor -> Run.

create table if not exists public.yuna_incidents (
    id            text primary key,
    owner_id      uuid not null,
    service       text not null,
    kind          text not null,
    status        text not null default 'open',
    severity      text not null default 'warning',
    summary       text not null default '',
    log_excerpt   text not null default '',
    diagnosis     text not null default '',
    branch        text not null default '',
    diff_stat     text not null default '',
    attempts      integer not null default 0,
    approved_by   text not null default '',
    approved_at   double precision,
    result        text not null default '',
    notified_at   double precision,
    created_at    double precision not null default extract(epoch from now()),
    updated_at    double precision not null default extract(epoch from now())
);

create index if not exists yuna_incidents_status_idx
    on public.yuna_incidents (owner_id, status, created_at desc);

create table if not exists public.yuna_watchdog_actions (
    id          bigserial primary key,
    owner_id    uuid not null,
    incident_id text not null default '',
    service     text not null default '',
    action      text not null,
    result      text not null default '',
    created_at  double precision not null default extract(epoch from now())
);

create index if not exists yuna_watchdog_actions_service_idx
    on public.yuna_watchdog_actions (owner_id, created_at desc);

alter table public.yuna_incidents enable row level security;
alter table public.yuna_watchdog_actions enable row level security;

-- Server `service_role` kaliti bilan ishlaydi (RLS'ni chetlab o'tadi).
-- Telefon/anonim mijoz uchun faqat o'z qatorlarini ko'rish:
drop policy if exists yuna_incidents_owner_read on public.yuna_incidents;
create policy yuna_incidents_owner_read on public.yuna_incidents
    for select using (owner_id = auth.uid());
