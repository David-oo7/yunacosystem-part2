# Aelira — Loyiha hujjati (Professional Documentation)

**Versiya:** 1.0.0 · **Platforma:** Windows 11 · **Til:** Python 3.12
**Yozuv kodi:** 71 ta `.py` fayl / ~20 000 satr · **Vositalar:** 47 ta · **Testlar:** 21 fayl / ~514 test

---

## 1. Umumiy tavsif

Aelira — Windows 11 noutbukini Telegram orqali masofadan boshqaradigan shaxsiy
AI agent. Foydalanuvchi tabiiy til (o'zbek/ingliz) da yozadi, tizim esa:

1. Xabarni **agentic sikl** orqali LLM (yuna_backend / OpenRouter / Groq) ga uzatadi;
2. Model vosita (tool) chaqiradi;
3. Vosita Windows'da bajariladi;
4. Natija LLM ga qaytarilib, yakuniy javob Telegram ga yuboriladi.

Loyiha bitta repo'ida quyidagi mustaqil mahsulotlarni birlashtiradi:

| Mahsulot | Tavsif |
|---|---|
| **Telegram agent** | 47 ta vosita: tizim, fayl, ovoz, kamera, brauzer, musiqa, xotira |
| **Desktop kompanion** | PySide6 animatsiyali yon dastur (kamera/yuz qulfi) |
| **Android ilova** | `launcher_app/` — Kotlin/Gradle mobil klient |

---

## 2. Arxitektura

### 2.1 Qatlamli tuzilish

```
┌─────────────────────────────────────────────────────────────┐
│  KIRISH QATLAMI                                             │
│  bot/telegram_handler.py  ·  server/app.py  ·  CLI           │
├─────────────────────────────────────────────────────────────┤
│  YADRO (core/)                                              │
│  orchestrator.py  →  agentic sikl (maks. 6 tool tur)        │
│  tools_registry.py →  47 ta sxema + 47 ta dispatch          │
│  safety.py        →  xavfli vositalar + tasdiqlash (600s)   │
│  config.py        →  config.yaml + .env birlashtirish       │
├─────────────────────────────────────────────────────────────┤
│  BAJARUVCHI (tools/) — 24 ta modul                          │
│  file_ops · system_ops · music_ops · camera_ops · ...       │
├─────────────────────────────────────────────────────────────┤
│  PROVAYDERLAR (providers/)                                  │
│  base.py → openrouter/groq/yuna_backend · factory           │
├─────────────────────────────────────────────────────────────┤
│  XOTIRA (memory/)                                           │
│  db.py (SQLite)  ·  cloud.py (Supabase)                     │
└─────────────────────────────────────────────────────────────┘
```

### 2.2 Agentic sikl (asosiy oqim)

```
Foydalanuvchi xabari
      ↓
Orchestrator.process_message(user_id, text)
      ↓
LLM so'rovi (OpenRouter/Groq · tool_calling · dinamik sxema)
      ↓
Vosita chaqiruvlari (bir nechta)
      ↓
Safety tekshiruvi → xavfli? → ✅/❌ tasdiq (600 soniya TTL)
      ↓
Bajarish (timeout 90s) → natija (2500 belgi) → LLM ga qaytarish
      ↓
Yana tool kerakmi? → HA (maks. 6 marta) → takrorlash
      ↓
YO'Q → Yakuniy javob → bo'laklarga bo'linib Telegram ga yuborish
```

**Muhit parametrlari** (`config.yaml`):

| Parametr | Qiymat | Maqsad |
|---|---|---|
| `max_tool_rounds` | 6 | Bitta xabar uchun maksimal tool sikli |
| `tool_timeout_seconds` | 90 | Bitta vosita bajarilish cheklovi |
| `llm_max_retries` | 3 | Tarmoq xatolarida exponential backoff |
| `memory_context_messages` | 10 | Modelga yuboriladigan oxirgi chat xabarlari |
| `memory_context_limit` | 5 | So'rovga mos maksimal xotira yozuvi |

### 2.3 Papkalar

| Papka | Vazifa | Hajm |
|---|---|---|
| `core/` | Yadro: orkestrator, xavfsizlik, konfiguratsiya, reyestr | 8 modul |
| `tools/` | Bajaruvchi vositalar (tizim, fayl, ovoz, kamera…) | 24 fayl |
| `bot/` | Telegram handler, tugmalar, tasdiq oqimi, uxlanish rejasi | 2 modul |
| `providers/` | LLM provayderlari (OpenRouter, Groq, yuna_backend) | 5 modul |
| `memory/` | SQLite xotira + Supabase cloud + loglar | 2 modul |
| `tests/` | Offline test to'plami | 21 fayl |
| `scripts/` | Build, autostart, kalit sozlash, boshqaruv skriptlari | 21 fayl |
| `companion_desktop/` | PySide6 animatsiyali yon dastur | 10 fayl |
| `launcher_app/` | Android ilova (Kotlin, Gradle) | 148 fayl |
| `supabase/` | Cloud xotira sxemasi (`schema.sql`) | 1 fayl |
| `resources/` | Ikonkalar va grafika | 2 fayl |

---

## 3. Yadro modullari (`core/`)

| Modul | Vazifa |
|---|---|
| `orchestrator.py` | Asosiy agentic sikl. `_TOOL_ROUTES` vositalarni modullarga
yo'naltiradi; tasdiqlash oqimi; xato boshqaruvi va qayta urinishlar. |
| `tools_registry.py` | Ikki jadval: `TOOLS_SCHEMA` (47 ta OpenAI-format
vosita sxemasi) va `DISPATCH` (47 ta lambda — sxemani funksiyaga ulaydi). Shu
yerning o'zida `FILE_SEND_TOOLS` va voiceprint boshqaruv yordamchisi. |
| `safety.py` | `is_dangerous()` — `config.yaml` → `dangerous_tools` ro'yxati;
`_READONLY_ACTIONS` — tasdiq talab qilmaydigan o'qish amallari; `pending`
tasdiqlash keshi (TTL **600 s**), `confirm`/`reject` mantiqi. |
| `config.py` | `config.yaml` + `.env` ni birlashtirib o'qiydi; provider
kalitlarini, Telegram tokenini, rollarni tekshiradi. |
| `rules.py` | Xabar filtrlari va javob formati qoidalari. |
| `singleton.py` | Yagona (singleton) orchestrator instansiyasi. |
| `logging_setup.py` | Log sozlamalari: rotatsiya (~2MB × 3 nusxa), format. |
| `local_responses.py` | Lokal javoblar tizimi: intent bazasi, fuzzy moslik, vaqt/sana/batareya/kalkulyator/dastur ochish amallari. LLM'siz ishlaydi. |
| `text_normalize.py` | O'zbekcha matn normalizatsiyasi: lotin/kirill, apostroflar, sheva va imlo xatolari. |

### 3.1 Lokal javoblar tizimi (Local Response Engine)

Foydalanuvchi xabari cloud LLM'ga yuborilishidan oldin uch bosqichli filtrdan
o'tadi (`core/orchestrator.py` → `process_message`):

1. **Lokal intent/action** (`core/local_responses.py`) — salomlashish,
   identifikatsiya, vaqt/sana, batareya, kalkulyator va dastur ochish kabi
   buyruqlar `resources/yuna_intents.json` bazasidan topiladi va 10–50 ms
   ichida javob beriladi.
2. **To'liq LLM oqimi** — murakkab savollar odatdagidek cloud modelga
   yuboriladi; tool ishlatilmagan javob keshga yoziladi.

Semantik kesh kodda mavjud, lekin **o'chirilgan** (`local_cache_enabled:
false`) — o'xshash savollarga noto'g'ri eski javob qaytish xavfi yo'q.
Dastur ochish amali mavjud tool yo'li orqali bajariladi. Offline rejimda
1-bosqich ishlashda davom etadi.

Sozlamalar (`config.yaml`):

```yaml
local_engine_enabled: true      # lokal intent qatlami
local_cache_enabled: false      # semantik kesh (o'chirilgan)
local_cache_threshold: 0.88     # 0..1
```

---

## 4. Vositalar (`tools/`) — 47 ta

### 4.1 Tizim va quvvat

| Modul | Vositalar |
|---|---|
| `system_ops.py` | `get_system_stats`, `cancel_shutdown`, `control_volume`,
`set_brightness`/`get_brightness`, `media_control`, clipboard, notification |
| `power_ops.py` | `power_ops(action)` — `status`, `wake_capabilities`,
`wake_schedule`, `wake_plan`, `wake_cancel`, `enable_wake_timers` (Windows
Task Scheduler'da **WakeToRun** vazifasi yaratadi) |
| `process_ops.py` | `get_top_processes`, `get_process_details`, `kill_process` |
| `app_control.py` | `open_app`, `close_app`, `list_running_apps` |
| `window_ops.py` | `list_windows`, `focus_window`, `window_action` |

### 4.2 Fayllar va terminal

| Modul | Vositalar |
|---|---|
| `file_ops.py` | `read_file`, `write_file`, `list_dir`, `search_files`,
`find_file`, `list_drives`, `get_file_info`, `prepare_send`, `delete_file`,
`delete_folder` |
| `terminal_ops.py` | `run_terminal_command` — har qanday PowerShell/cmd buyrug'i |
| `cleanup_ops.py` | Kesh/skrinshot papkalarini avtomatik tozalash (200 ta limit) |

### 4.3 Veb va brauzer

| Modul | Vositalar |
|---|---|
| `web_search.py` | `search` (DuckDuckGo → Bing fallback), `search_items`,
`read_url` |
| `browser_ops.py` | `open_url` — URL ochish, YouTube qidiruv |

### 4.4 Ovoz, ekran, kamera

| Modul | Vositalar |
|---|---|
| `tts_ops.py` | `synthesize_to_file` (edge-tts), `voice_status` |
| `voice_ops.py` | Groq Whisper orqali ovoz → matn transkripsiyasi |
| `screenshot_ops.py` | `capture_screenshot`, `analyze_screenshot` (vision) |
| `ui_control.py` | `type_text`, `press_key`, `press_hotkey`, `record_screen` |
| `camera_ops.py` | `capture_camera_frame`, `record_camera_video` (5/15 s),
`analyze_camera` |
| `face_ops.py` | `enroll_owner`, `verify_owner` — yuz qulfi uchun
(insightface / ArcFace — offline) |
| `voiceprint_ops.py` | Ovoz qulfi: enrollment, d-vector embedding (256),
`verify_pcm`, threshold, `.env` ga yozish |
| `mic_ops.py` | Mikrofon yozuvi |
| `system_audio.py` | Tizim audiosini loopback yozish (pyaudiowpatch) |
| `audio_player.py` | MCI (`winmm`) → playsound → `os.startfile` zaxira zanjiri |

### 4.5 Musiqa

`music_ops.py` (~800 satr) — bitta vosita, `action` bilan **10 ta amal**:
`search`, `play`, `save`, `pause`, `stop`, `status`, `library_list`,
`library_play`, `library_add`, `open_folder`.

Zanjir: yt-dlp `ytsearch` → HTML `videoRenderer` → DuckDuckGo/Bing fallback →
`imageio-ffmpeg` bilan mp3 → MCI ijro → `memory/music_cache/` keshi.

### 4.6 Xotira

| Modul | Vositalar |
|---|---|
| `memory/db.py` | `save_memory`, `search_memories`, `list_memories`,
`delete_memory` — API kalit, parol va karta raqamlari saqlanmaydi |

---

## 5. Kirish qatlami

### 5.1 Telegram bot (`bot/telegram_handler.py`)

- **Buyruqlar:** `/start`, `/menu`, `/help`, `/status`, `/stats`,
  `/screenshot`, `/video`, `/power`, `/music`, `/router`, `/userbot`
  (+ fayl brauzeri: `/pwd`, `/ls`, `/cd`, `/get`, `/find`)
- **Tugmalar:** Menyu, Skrinshot, Tahlil, Kameradan video, 🎵 Musiqa,
  Dasturlar, Quvvat, Tizim holati, Yordam
- **Media:** rasm → vision tahlil; hujjat → xotiraga qo'shiladi; ovoz →
  Groq Whisper transkripsiyasi
- **Tasdiq oqimi:** xavfli vosita → `safety.pending` → inline keyboard
  `confirm:<id>` / `reject:<id>` (TTL 600 s) → orchestrator davom ettiradi
  yoki bekor qiladi
- **Xavfsizlik:** `ALLOWED_USER_IDS` da yo'q foydalanuvchi faqat "Bu bot faqat
  egasiga xizmat qiladi" javobini oladi; ro'yxat bo'sh bo'lsa bot hech kim ga
  javob bermaydi

### 5.2 Ish stoli kompanion (`companion_desktop/companion.py`)

PySide6 / Qt 6 animatsiyali kiberpank hamroh. Ko'zlar kursorni kuzatadi,
chap tugma — gapirish, sudrash — ko'chirish, o'ng tugma — menyu. Tiz tog'da
(tray) paydo bo'ladi. Holat `companion_desktop/config.json` da saqlanadi.

---

## 6. Konfiguratsiya

### 6.1 `config.yaml`

```yaml
active_provider: yuna_backend      # yuna_backend | openrouter | groq
gemini_model: gemini-3.5-flash-lite  # vision uchun
# Eslatma: active_provider: yuna_backend faqat lokal uchun. Cloud/server
# rejimida kod uni e'tiborsiz qoldirib, openrouter ishlatadi (aylanma himoyasi).
groq_model: whisper-large-v3       # ovoz transkripsiyasi uchun
voice_reply_default: true

dangerous_tools:                   # ✅/❌ tasdiq talab qiladi (8 ta)
  - delete_file, delete_folder, run_terminal_command
  - close_app, power_ops
  - kill_process, delete_memory, forget_all_memories

max_tool_rounds: 6
tool_timeout_seconds: 90
llm_max_retries: 3
db_path: memory/agent.db
local_engine_enabled: true
local_cache_enabled: false
local_cache_threshold: 0.88
tts_voice: uz-UZ-MadinaNeural
```

### 6.2 `.env` (maxfiy kalitlar)

```
GEMINI_API_KEY=...                 # aistudio.google.com/apikey (bepul)
GROQ_API_KEY=...                   # console.groq.com/keys (bepul)
TELEGRAM_BOT_TOKEN=...
ALLOWED_USER_IDS=...
COMPANION_PASSCODE=...
MUSIC_COOKIE_BROWSER=chrome        # YouTube cookie cheklovi uchun
```

> ⚠️ `.env` hech qachon GitHub'ga push qilmaydi. Kalit oqib ketsa —
> Google AI Studio, Groq Console va @BotFather da darhol bekor qilinadi.

---

## 7. Ishga tushirish

```bash
# 1. Muhit
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
pip install -r requirements-desktop.txt      # kompanion uchun (ixtiyoriy)

# 2. Kalitlar (oynasiz)
python scripts\key_setup.py --cli

# 3. Ishga tushirish
python main.py                                # bot
python -m server                              # yagona backend: REST/WS + bot
python companion_desktop\companion.py         # yon dastur
```

**Avtostart:** `scripts\install_autostart.bat` (UAC → Ha).
**Tez boshlash/to'xtatish:** `Yuna_Start.exe` / `Yuna_Stop.exe`.

### Testlar

```bash
python -m unittest discover -s tests          # barchasi (to'liq offline)
python -m unittest tests.test_voice_reply     # ovozli javob (25 ta)
```

---

## 8. Xavfsizlik modeli

| Qatlam | Mexanizm |
|---|---|
| **Foydalanuvchi** | `ALLOWED_USER_IDS` allowlist — notanish foydalanuvchi javob olmaydi |
| **Vosita** | `dangerous_tools` ro'yxati → ✅/❌ inline tasdiq (600 s TTL) |
| **O'qish** | `_READONLY_ACTIONS` — xavfsiz amallar tasdiq so'ramaydi |
| **Xotira** | API kalit, token, parol, karta raqamlari saqlanmaydi |
| **Log** | Kalitlar hech qachon log qilinmaydi; `bot.log` aylanadi (~2MB × 3) |

**Kamaytirilgan zaifliklar (ko'rib chiqish uchun):**

1. `run_terminal_command` — `shell=True` bilan xom buyruq o'tadi; allowlist +
   buyruq jurnali qo'shish tavsiya etiladi.
2. `write_file` — yo'l cheklovi yo'q; `PermissionError` da sukut bilan
   Desktop'ga yozadi.
3. `safety._pending` xotirada → jarayon qayta ishga tushsa tasdiqlar
   yo'qoladi; DB ga ko'chirish maqsadga muvofiq.
4. `config.yaml` da `forget_all_memories` bor, lekin reyestrda bunday vosita yo'q.

---

## 9. Bog'liqliklar (`requirements.txt`)

| Guruh | Paketlar |
|---|---|
| Asosiy | `python-telegram-bot==21.4`, `python-dotenv`, `PyYAML`, `openai==1.51.0`, `psutil` |
| Backend | `fastapi>=0.115`, `uvicorn[standard]>=0.30` (yagona REST/WS server) |
| UI/ekran | `pyautogui`, `pygetwindow`, `mss`, `Pillow`, `opencv-python`, `numpy` |
| Ovoz | `edge-tts>=7.3.1` (⚠️ 7.2.x da 403 xatosi), `pyaudiowpatch`, `pycaw`, `comtypes` |
| Musiqa | `yt-dlp`, `imageio-ffmpeg` |
| Tizim | `screen-brightness-control`, `pyperclip`, `winotify` |
| Desktop (qo'shimcha) | `sounddevice`, `scipy`, `playsound`, `insightface`, `onnxruntime`, `resemblyzer`, `setuptools<81`, PySide6 |

**Zaxira mexanizmlari:** DuckDuckGo → Bing; yt-dlp → HTML qidiruv;
MCI → playsound → `os.startfile`.

---

## 10. Test strategisi

| Guruh | Fayllar |
|---|---|
| Yadro/orkestrator | `test_orchestrator`, `test_upgrades`, `test_local_responses` |
| Xavfsizlik | `test_bot_hygiene` |
| Xotira/cloud | `test_memory`, `test_cloud_backend` |
| Vositalar | `test_music_ops`, `test_web_search`, `test_power_wake`, `test_image_explainer` |
| Ovoz/interfeys | `test_voice_lock`, `test_voice_reply`, `test_sleep_plan` |

Barcha testlar **to'liq offline** ishlaydi — tarmoq talab qilinmaydi.

---

## 11. Arxitektura qoidalari (qo'shishda rioya qilinadi)

1. **Yangi vosita qo'shish:**
   - Funksiyani `tools/<modul>.py` yozing;
   - `core/tools_registry.py` da `TOOLS_SCHEMA` ga OpenAI-format sxema va
     `DISPATCH` ga lambda qo'shing;
   - Xavfli bo'lsa — `config.yaml` → `dangerous_tools` ga qo'shing;
   - O'qish amali bo'lsa — `core/safety.py` → `_READONLY_ACTIONS` ga qo'shing.
2. **Token tejash:** natijani belgilangan limitda qisqartiring; sxemalarni
   guruhlang va faqat mos guruhni yuboring.
3. **Zaxira:** har bir tashqi xizmat uchun offline/fallback yo'l qoldiring.
4. **Test:** har bir yangi modul uchun `tests/test_<modul>.py` yozing.
5. **Hujjat:** modul docstring'i o'zbekcha bo'lsin (joriy qamrov: modullar
   94%, funksiyalar ~56%).

---

## 12. Loyiha holati va tavsiyalar

**Kuchli tomonlar:**
- Aniq qatlamli arxitektura — kirish / yadro / bajaruvchi / provayder ajralgan;
- Xavfsizlik ongli — ko'p qatlamli himoya va allowlist;
- Yuqori hujjatlanish — `README.md` + `DOCUMENTATION.md`;
- Keng test qamrovi — ~442 test, offline;
- Zaxira mexanizmlari — barcha tashqi xizmatlar uchun fallback.

**Tavsiyalar (ustuvorlik bo'yicha):**

| # | Masala | Tavsiya |
|---|---|---|
| 1 | Git: 1 ta commit, katta o'chirishlar commit qilinmagan | `git add -A && git commit` — zaxira yo'q |
| 2 | Terminal/file xavfsizlik | Buyruq allowlist + ish katalogini cheklash |
| 3 | Token solishtirish | `hmac.compare_digest` ga o'tkazish |
| 4 | O'lik konfiguratsiya | `forget_all_memories` ni reyestrga qo'shing yoki olib tashlang |
| 6 | Docstring teshiklari | `tools/` bo'yicha funksiyalar uchun hujjat yozish |
| 7 | Katta fayllar | `music_ops.py` (~800 satr) ni MCI / yt-dlp / kesh modullariga bo'lish |

---

## 13. Yagona backend server (Android + Windows + Telegram)

Bitta jarayon uch **kirish nuqtasini** birga xizmat qiladi:

| Komponent | Manzil | Vazifa |
|---|---|---|
| REST API | `http://<host>:8788/api/v1/...` | Android, Windows kompanion, tashqi mijozlar |
| WebSocket | `ws://<host>:8788/ws/chat` | Real-time suhbat |
| Telegram bot | polling yoki webhook | Server ishga tushishi bilan avtomatik |

### 13.1 Ishga tushirish

```bash
# 1-usul
python -m server

# 2-usul (main.py orqali)
# .env ga: AELIRA_ROLE=server
python main.py
```

Ishga tushganda:

1. `memory/db.py` jadvallari tayyorlanadi;
2. `TELEGRAM_BOT_TOKEN` bo'lsa va `BOT_AUTOSTART=1` bo'lsa bot
   **o'sha jarayon ichida** ishga tushadi (polling yoki webhook);
3. API `BACKEND_HOST:BACKEND_PORT` da tinglaydi (standart `0.0.0.0:8788`).

Tekshirish: `http://localhost:8788/health` va `http://localhost:8788/docs`
(Swagger). `TELEGRAM_BOT_TOKEN` bo'lmasa server baribir ishlaydi — faqat bot
qismi o'chiq bo'ladi (logda ogohlantirish chiqadi).

### 13.2 API

| Metod | Yo'l | Tavsif |
|---|---|---|
| `GET` | `/` | Servis haqida qisqa ma'lumot |
| `GET` | `/health` | Holat: rejim, provider, lokal dvigatel, bot holati |
| `POST` | `/api/v1/chat` | `{text, user_id?, origin?}` → javob |
| `POST` | `/api/v1/confirm` | `{confirmation_id, approved, user_id?}` — xavfli amalni tasdiqlash |
| `GET` | `/api/v1/history?user_id=...&limit=20` | Suhbat tarixi |
| `POST` | `/api/v1/telegram/webhook/{secret}` | Telegram webhook (cloud rejim) |
| `WS` | `/ws/chat?token=...&user_id=...` | Real-time suhbat |

```bash
curl -X POST http://localhost:8788/api/v1/chat ^
  -H "Content-Type: application/json" ^
  -H "X-API-Key: <BACKEND_API_KEY>" ^
  -d "{\"text\":\"salom\",\"user_id\":8443499770}"
```

Javob formati:

```json
{
  "text": "Salom! Eshityapman, qanday vazifam bor?",
  "user_id": 8443499770,
  "source": "local",
  "needs_confirmation": null,
  "files": []
}
```

`source` — `local` (lokal intent/kesh), `llm` (model) yoki `cache`.
`needs_confirmation` to'ldirilgan bo'lsa, mijoz `/api/v1/confirm` orqali
tasdiqlashi kerak.

### 13.3 Autentifikatsiya va foydalanuvchi

- `X-API-Key: <kalit>` yoki `Authorization: Bearer <kalit>`.
- `BACKEND_API_KEY` bo'sh bo'lsa API **ochiq** — faqat `localhost` uchun.
- `ALLOWED_USER_IDS` — ruxsat etilgan foydalanuvchilar; ro'yxatda yo'q
  `user_id` → `403`.
- `BACKEND_DEFAULT_USER_ID` — so'rovda `user_id` berilmasa ishlatiladigan ID.

### 13.4 Android va Windows ulanishi

- **Android launcher:** AI suhbat uchun bulut backend (`/api/v1/chat`)
  yoki o'z OpenAI-mos provayderidan foydalanadi.
- **REST mijozlar:** `http://<host>:8788` + `X-API-Key`.
- **Windows kompanion:** lokalda `http://127.0.0.1:8788`.

### 13.5 Vercel (cloud) rejimi

Vercel uchun tayyorlangan fayllar: `pyproject.toml` (`tool.vercel.entrypoint
= "server.app:app"`), `vercel.json`, `.python-version`, `api/index.py`,
`uv.lock`.

```bash
npm i -g vercel
vercel login          # yoki: set VERCEL_TOKEN=...
vercel --prod
```

Vercel muhit o'zgaruvchilari (Project → Settings → Environment Variables):

```
YUNA_CLOUD_MODE=1
TELEGRAM_BOT_TOKEN=...
OPENROUTER_API_KEY=...           # yoki GEMINI_API_KEY / GROQ_API_KEY
BACKEND_API_KEY=...              # kuchli tasodifiy kalit
TELEGRAM_WEBHOOK_URL=https://<loyiha>.vercel.app
TELEGRAM_WEBHOOK_SECRET=...      # ixtiyoriy, bo'sh bo'lsa avtomatik
ALLOWED_USER_IDS=...
```

Deploydan keyin Telegram webhook'ini bir marta o'rnatish:

```bash
curl "https://api.telegram.org/bot<TOKEN>/setWebhook?url=https://<loyiha>.vercel.app/api/v1/telegram/webhook/<SECRET>"
```

**Cloud rejim cheklovlari:**

- Windows tool'lari (dastur ochish, screenshot, terminal) **yo'q**;
- SQLite vaqtinchalik (`/tmp`) — doimiy xotira uchun Supabase kerak;
- Vercel Hobby funksiyalari qisqa muddatli — uzoq LLM javoblari timeout
  bo'lishi mumkin;
- bot polling serverless'da ishlamaydi — faqat webhook.

To'liq funksiyalar (Windows boshqaruvi + doimiy bot) uchun **VPS** yoki uy
serveri tavsiya etiladi: `AELIRA_ROLE=server python main.py` + HTTPS reverse
proxy (Caddy/Nginx).

---

*Hujjat loyihani tahlil qilish asosida tuzilgan: `C:\Users\David_0458\OneDrive\Desktop\Aelira`*
*Yaratilgan sana: 2026-11-03*
