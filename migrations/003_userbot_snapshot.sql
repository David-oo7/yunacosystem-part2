-- Userbot holatini Supabase'da saqlash (Render kabi efemer fayl tizimli
-- muhitlar uchun). Supabase Dashboard -> SQL Editor da bir marta ishlating.
--
-- `payload` - butun snapshot (sessiya, telefon, sozlamalar, qoidalar)
-- SESSION_ENCRYPTION_KEY bilan Fernet orqali shifrlangan JSON matni.
-- Shuning uchun sessiya bazada ochiq holda ko'rinmaydi.

CREATE TABLE IF NOT EXISTS public.userbot_snapshots (
    owner_id BIGINT PRIMARY KEY,
    payload TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Faqat service_role (server) kaliti ishlaydi; anon/brauzer uchun yopiq.
ALTER TABLE public.userbot_snapshots ENABLE ROW LEVEL SECURITY;

COMMENT ON TABLE public.userbot_snapshots IS
    'Yuna userbot: shifrlangan sessiya/sozlamalar snapshot (owner_id = Telegram owner ID)';
