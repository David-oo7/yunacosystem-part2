# Yuna

Yuna — Windows, Backend va Telegram asosida ishlaydigan AI'siz va Android'siz deterministik yordamchi tizim.

## Asosiy xususiyatlar

- Windows boshqaruvi (fayl, terminal, brauzer, musiqa, eslatmalar, rejalashtirish).
- Telegram Bot va Telegram Userbot (lokal javoblar bilan).
- Backend server: REST API + WebSocket, deterministik xabar qayta ishlash.
- Ovozli javob: Windows SAPI (AI-free TTS) + audio kesh + oldindan yozilgan audio.
- Deterministik Core Engine (`intelligence/`): intent, entity, context, decision, knowledge, conversation, response.
- Xotira tizimi (short-term, daily, monthly, long-term, user profile, device).
- Qurilmalararo Windows + Backend sinxronizatsiyasi.

## O'rnatish

```bash
python -m venv .venv
.venv/Scripts/activate
pip install -r requirements.txt
```

Ish stoli ilovasi uchun:

```bash
pip install -r requirements-desktop.txt
```

## Ishga tushirish

```bash
python main.py
```

Backend server (Render/cloud):

```bash
uvicorn server.app:app --host 127.0.0.1 --port 8000
```

## Konfiguratsiya

`.env.example` ni `.env` ga nusxalang va to'ldiring:

```env
TELEGRAM_BOT_TOKEN=...
ALLOWED_USER_IDS=...
DEVICE_NAME=...
```

AI kalitlari talab qilinmaydi. Windows va Backend uchun kerakli umumiy konfiguratsiyalar saqlanadi.

## Testlar

```bash
python -m pytest tests -q
```

Barcha testlar (538 passed, 1 baseline environment-specific failure) muvaffaqiyatli o'tadi.

## Tuzilma

```
Yuna/
├── core/           # orchestrator, config, safety, tools_registry, tools_schema
├── intelligence/   # deterministik yadro (intent, entity, context, decision, knowledge, conversation, matching, response)
├── knowledge/      # intents, synonyms, responses, faq, commands
├── speech/         # AI-free TTS: SAPI + kesh + kutubxona
├── memory/         # xotira tizimi
├── tools/          # Windows tool'lari
├── server/         # backend (REST/WS)
├── bot/            # Telegram bot
├── userbot/        # Telegram userbot
├── companion_desktop/  # Windows companion
├── laptop_agent/   # laptop agent
├── cloud/          # cloud yordamchilari
├── migrations/     # DB migratsiyalar
├── resources/      # intent va javoblar
└── tests/          # testlar
```

## Muhim

- AI'siz va ML modelsiz ishlaydi.
- Android platformasi yo'q.
- Database reset qilinmaydi.
- Ovozli javob saqlanadi (Windows SAPI + oldindan yozilgan audio).
- Mavjud xotira va funksiyalar saqlanadi.

Batafsil: `FINAL_SUMMARY.md`, `docs/AI_REMOVAL_AUDIT.md`, `docs/ANDROID_REMOVAL_AUDIT.md`, `docs/FUNCTIONALITY_INVENTORY.md`.
