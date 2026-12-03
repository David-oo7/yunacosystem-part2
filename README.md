# Personal AI Agent (Windows 11 + Telegram) — Professional Edition

**Google Gemini** + **Groq** + **Telegram bot** + **Web Mini App**.
Laptopning ~99% funksiya va sozlamalarini boshqaradi.

## Imkoniyatlar (50+ tool)

| Kategoriya | Namuna |
|---|---|
| **Tizim** | CPU/RAM/disk/batareya holati, uyqu, hibernate, blok, logoff, shutdown, bekor qilish, uyg'onish (wake) rejasi |
| **Ovoz/Yorug'lik** | Master volume (pycaw), brightness (WMI/sbc), media keys, mute |

| **Windows** | Oyna ro'yxati, focus, min/max/close, move/resize, minimize all |
| **Jarayonlar** | Top CPU/RAM protseslar, process details, kill (PID/name) |
| **Tarmoq** | WiFi holati/ro'yxati/profillar(parol bilan)/ulash, ipconfig, ping, speedtest |
| **Fayllar** | O'qish, yozish, qidirish (disk bo'yicha), o'chirish, ro'yxat |
| **UI boshqaruv** | type_text, press_key/hotkey, sichqonchani ko'chirish, ekran o'lchami |
| **Ekran** | Skrinshot + vision tahlil, video yozib olish (record_screen), clipboard |
| **Brauzer** | URL ochish, web qidirish (Google/Yandex/Bing/DDG), YouTube |
| **Terminal** | Har qanday PowerShell/cmd buyrug'i |
| **Dasturlar** | Ochish, yopish (force kill), shutdown/restart |
| **Kamera** | Foto surat olish, 5/15 soniyalik video yozib yuborish, AI tahlil |
| **Dasturchi** | Git yordamchisi + rollback, test/debug, kod indeksi, dev-server monitoring |
| **Obsidian** | Note CRUD, qidirish, daily notes, knowledge base |
| **Telegram input** | Rasm yuborish → vision tahlil, fayl qabul qilish, ovoz → Groq Whisper |
| **Onlayn qidiruv** | DuckDuckGo/Bing matn natijasi (`web_search`), sahifani o'qish (`read_url`) |
| **Musiqa** | YouTube'dan qo'shiq topib yuklab olish va ijro etish, lokal kutubxona (`music/`) |

## O'rnatish

```
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

Faqat ish stoli kampanioni (`companion_desktop/companion.py` — yon dastur,
kamera/yuz/ovoz qulfi) ishlatmoqchi bo'lsangiz, qo'shimcha ravishda:

```
pip install -r requirements-desktop.txt
```

`.env` to'ldiring:

```
# https://aistudio.google.com/apikey (bepul)
GEMINI_API_KEY=AIza...
# https://console.groq.com/keys (bepul)
GROQ_API_KEY=gsk_...
TELEGRAM_BOT_TOKEN=...
ALLOWED_USER_IDS=...
```

⚠️ **Xavfsizlik:** `.env` faylida haqiqiy API kalitlar va bot token turadi.
Uni hech kimga (shu jumladan zip/arxiv sifatida ham) yubormang, GitHub'ga
push qilmang. Agar tasodifan kimgadir yuborib qo'ysangiz, kalitlarni
Google AI Studio, Groq Console va @BotFather orqali darhol bekor qilib, yangisini oling.

Ishga tushirish:

```
python main.py
```

Telegramda `/start`.

### Yagona backend server (Android + Windows + Telegram)

Butun tizim uchun bitta jarayon yetarli:

```
python -m server
# yoki .env da AELIRA_ROLE=server bo'lsa: python main.py
```

Shu jarayon ichida: REST API (`:8788/api/v1/...`), WebSocket
(`:8788/ws/chat`), hub socket (`:8790` — Android `HubClient` va boshqa
Windows agentlar uchun) va Telegram bot (token bo'lsa avtomatik) ishlaydi.
Tekshirish: `http://localhost:8788/health`, hujjat: `/docs`.

To'liq tafsilot, Vercel'ga deploy qilish va cheklovlar:
[DOCUMENTATION.md §13](DOCUMENTATION.md).

## Bitta installer bilan boshqa laptopga o'rnatish

Loyihani boshqa kompyuterga ko'chirish uchun **BITTA fayl** yetarli:

```
dist\Yuna_Setup_1.0.0.exe    (~463 MB)
```

Uni flashka/fayl almashinuv orqali olib boring, ikki marta bosing.
O'rnatuvchi qadamlar (barchasi avtomatik):

1. Butun loyihani `C:\Yuna`'ga nusxalaydi (admin huquqi so'raladi - reja
   vazifalari uchun).
2. Python yo'q bo'lsa o'zi topib o'rnatadi (`winget install Python.Python.3.12`,
   winget bo'lmasa python.org'dan jimgina: `InstallAllUsers=1 PrependPath=1`).
3. `pip install -r requirements.txt` + `requirements-desktop.txt` (2 marta
   urinish, log: `memory\install_log.txt`), so'ng `edge-tts>=7.3.1` majburiy.
4. `.env` bo'lmasa `.env.example`'dan yaratadi - **kalitlar bo'sh holda**.
5. "Kalitlarni sozlash" oynasini ochadi (quyida).
6. Belgilansa: avtostart reja vazifalari + bot/kampanionni ishga tushiradi.

### Kalitlar (.env faylini qo'lda yozish shart emas)

O'rnatuvchi ichida va repo'da haqiqiy kalitlar YO'Q - har bir foydalanuvchi
o'z kalitlarini o'zi kiritadi. Har yangi laptopga o'rnatilganda `.env`
QAYTADAN (bo'sh kalitlar bilan) yaratiladi: fayl boshiga
`# aelira-machine=<kompyuter nomi>` belgisi qo'yiladi va shu belgi keyinchalik
fayl boshqa mashinadan ko'chirilganini aniqlashga yordam beradi.

`scripts\setup_env.ps1` mantig'i:

| Holat | Natija |
|---|---|
| `.env` yo'q (yangi laptop / o'rnatuvchi) | shablondan yangi, kalitlari BO'SH `.env` yaratiladi + kompanion oynasi ochiladi |
| belgi = bu kompyuter | mavjud kalitlar SAQLANADI, shablondagi yangi kalit nomlari qo'shib chiqiladi |
| belgi = boshqa kompyuter (papka ko'chirilgan) | eskisi `.env.from-<host>-<sana>.bak` ga ko'chiriladi, yangi bo'sh `.env` yaratiladi, kompanion holati (config.json, eslatmalar, bosqinchi jurnali) tozalanadi |
| belgi umuman yo'q | kalitlar saqlanadi, faqat belgi qo'shiladi |

Qo'shimcha kalitlar: `-ForceEnv` (majburian yangi .env), `-KeepEnv`
(hech narsani o'zgartirmaslik). Kalitlar oynasi o'rnatuv oxirida har doim
ochiladi (task tanlashga bog'liq emas) va unda qaysi mashina uchun yozayotganingiz
ko'rsatiladi.

```
scripts\key_setup.bat        # GUI oyna (PySide6)
python scripts\key_setup.py --cli   # oynasiz, terminal orqali
```

Kiritiladigan kalitlar: `TELEGRAM_BOT_TOKEN`, `ALLOWED_USER_IDS`, bitta yoki
birnecha LLM kaliti (`GROQ_API_KEY` / `GEMINI_API_KEY` / `OPENROUTER_API_KEY`),
`COMPANION_PASSCODE`, `AGENT_TOKEN`, musiqa/Supabase/
Obsidian sozlamalari. Fayl izohlar saqlangan holda yoziladi, so'ng bot
qayta ishga tushadi.

### O'rnatuvchini qayta qurish (bu laptopdan)

```
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_installer.ps1
# -StageOnly  : faqat stage papkani yig'ib, kalit tekshiruvini ko'rish
# -KeepStage  : stage papkani o'chirmaslik
# -Version=1.2.0 : boshqa versiya nomida chiqarish
```

Skript avval `installer\stage\Yuna`'ni yig'adi: `.env`, `.git`,
`__pycache__`, `.pytest_cache`, `_tmp*`, `dist/`, `installer/` va
`music/` treklari tashlab ketiladi. `memory/` papkada esa faqat PYTHON
MODULLARI (`db.py`, `cloud.py`) qoladi - suhbat bazasi, loglar, skrinshotlar,
kamera/yuz ma'lumotlari o'chiriladi (ular bu laptopga tegishli). Shuningdek
kompanion holati neytrallanadi (`companion_desktop/config.json` standart
qiymatlarga qaytadi, `reminders.json`/`intruders.log` yollanmaydi) va
`launcher_app/local.properties` (bu mashinaning SDK yo'li) chetlanadi. So'ng
**maxfiy kalit skaneridan** o'tkazadi (`sk-or-v1-…`, `gsk_…`, `atr_…`,
`AIza…`, Telegram token androzalari) - bittasi ham topsa, qurish to'xtatiladi.
Inno Setup (`winget install --id JRSoftware.InnoSetup -e`) bilan `dist\` ga
.exe chiqadi.

O'chirishda (`Yuna` → Ochiq) `AI_Bot_Agent_Startup/Autostart/Wake` reja
vazifalari ham o'chiriladi, `.env` esa saqlanib qoladi.

> Ikkinchi laptop "agent" bo'lib ishlashi kerak bo'lsa - `HUB_HOST` ga
> birinchi laptopning Tailscale IP'sini kiriting: quyidagi
> "Ko'p laptopni boshqarish" bo'limi.

## Xavfsizlik: kim botga yoza oladi?

`ALLOWED_USER_IDS`da ko'rsatilmagan har qanday Telegram foydalanuvchisi
botga yozsa, bot ularga faqat "Bu bot faqat egasiga xizmat qiladi..." deb
javob beradi va hech qanday tool (fayl, terminal, dastur boshqarish)
ishlatilmaydi. `ALLOWED_USER_IDS` bo'sh qolsa, bot HECH KIMGA javob bermaydi -
buni har doim to'ldirib qo'ying.

## Jurnal (log)

Barcha xatolar va asosiy hodisalar `memory/bot.log` fayliga yoziladi
(avtomatik aylanadi, ~2MB x 3 nusxa). Bot kutilmagan xato tufayli
"jim" yiqilib qolmaydi - foydalanuvchiga xabar beradi va xatoni jurnalga yozadi.

## Diskni tozalash

`memory/screenshots/` va `memory/camera/` papkalari avtomatik tozalanadi -
har birida oxirgi 200 tadan ortiq fayl saqlanmaydi (eski Real Time Cam
kadrlari va skrinshotlar avtomatik o'chadi).

## Uzoq muddatli xotira

Agent foydalanuvchi aniq so'raganda qisqa xotiralarni SQLite bazasida
saqlashi mumkin. Masalan: `Buni eslab qol: React loyiham TypeScript bilan`.
Har yangi xabarda faqat unga mos bo'lgan ko'pi bilan 5 ta xotira va oxirgi
10 ta chat xabari modelga yuboriladi; butun tarix yuborilmaydi.

- `Nimani eslaysan?` — saqlangan ma'lumotlarni qidiradi yoki ko'rsatadi.
- `Mening xotiralarimni unut` — tasdiqlashdan keyin xotiralarni o'chiradi.
- API kalit, token, parol va karta raqamlari xotiraga saqlanmaydi.

## Onlayn qidiruv va musiqa (YouTube + lokal kutubxona)

**1) Onlayn qidiruv** — `tools/web_search.py`. Natija MATN bo'lib qaytadi, ya'ni
model uni o'qib javob tuza oladi (brauzer ochib, skrinshot tahlil qilish shart emas).

```
«O'zbekiston aholisi 2026 necha?»  →  web_search (DuckDuckGo, bo'lmasa Bing)
«shu sahifani o'qib chiqib xulosa ber»  →  read_url
```

**2) Musiqa** — `tools/music_ops.py` (bitta tool, `action` bilan 10 ta amal):
`search`, `play`, `save`, `pause`, `stop`, `status`, `library_list`,
`library_play`, `library_add`, `open_folder`.

```
«Sevara Nazarkhan Kurgim Kelar ni qo'yib ber»   → qidiradi → yuklaydi → ijro etadi
«topilganlarni ko'rsat» / «2-ni qo'y»          → raqam bilan tanlash
«kutubxonaga saqla»                            → music/ papkasiga yuklaydi
«kutubxonadagi treklarni ko'rsat»              → lokal ro'yxat
«o'sha trekni qo'lda qo'yilgan fayldan qo'y»   → library_add
```

Telegram'da **🎵 Musiqa** tugmasi (yoki `/music`): qidiruv, natijalar ro'yxati,
▶ Ijro / 💾 Saqlash tugmalari, ⏸/⏹/📊 holat, 📂 kutubxona va papkani ochish.

Qanday ishlaydi: qidiruv uchun yt-dlp `ytsearch` → ishlamasa YouTube qidiruv
sahifasi (HTML ichidagi `videoRenderer` JSON) → u ham bo'lmasa DuckDuckGo/Bing
dagi `youtube.com/watch?v=` havolalari. Audio yuklab olingach `imageio-ffmpeg`
(orqali) mp3'ga aylantiriladi, ijro Windows **MCI** (`winmm.dll`) bilan bo'ladi;
MCI ishlamasa standart pleyer ochiladi. Yuklangan fayllar `memory/music_cache/`da
qoladi - ikkinchi marta tarmoqsiz ijro etiladi.

⚠️ **YouTube cookie cheklovi.** Ko'pincha yuklab olishda
`Sign in to confirm you're not a bot` xatosi chiqadi (IP bot emasligini tekshiradi).
Yechim - YouTube'ga kirgan brauzer cookie'sini ko'rsatish (`.env`):

```
MUSIC_COOKIE_BROWSER=chrome   # yoki edge / firefox / brave / opera
MUSIC_COOKIES_FILE=cookies.txt  # alternativa: qo'shimcha bilan eksport qilingan
```

Cookie sozlanmasa ham ishlaydigan yo'llar qoladi: qo'shiqni brauzerda ochish va
lokal kutubxonadan ijro etish (mp3'ni `music/` papkasiga qo'lda tashlasangiz,
darhol ko'rinadi).

Testlar (to'liq offline, tarmoqqa chiqmaydi):

```
python -m unittest tests.test_web_search tests.test_music_ops
```

## Dasturchi rejimi (Git, test, indeks, dev-server)

Bu blokdagi barcha imkoniyatlar `project_path` (loyiha papkasi) bo'yicha
ishlaydi va AI tokenlarini tejash uchun imkon qadar bitta tool ichida
`action` parametri bilan berilgan.

| Tool | Vazifasi | Token-tejamkorlik |
|---|---|---|
| `git_status`, `git_diff`, `git_log` | O'qish: holat, patch preview, tarix | diff `context_lines`/`max_chars` bilan cheklanadi |
| `git_ops` | Yozish va rollback: `init`, `add`, `commit`, `branch_create`, `checkout`, `pull`, `push`, `stash`, `restore_files`, `rollback_all`, `revert_last_commit`, `patch_save/patch_list/patch_apply`, `show`, `remote` | 19 ta amal bitta sxema ichida (19 ta alohida sxema emas) |
| `run_project_tests` | Test/debug: freymvork `auto` aniqlanadi (pytest, unittest, jest, vitest, npm, go, cargo, dotnet, maven, gradle), `target`/`keyword` filtri | natija 2500 belgikka qisqartiriladi, timeout 80s |
| `code_index` | Loyiha kodini indekslash: `build`, `status`, `summary` (loyiha xaritasi), `symbol`, `text` | indeks `.ai-agent/code_index.db`da saqlanadi, inkremental yangilanadi |
| `search_code` | Qidiruv: `mode='paths'` (faqat `fayl:qator`) yoki `mode='snippet'` | paths rejimi ~10 barobar oz token |
| `read_code_window` | Faylning faqat kerakli qatorlari (≤120) | butun fayl o'qilmaydi |
| `start_dev_server`, `list_dev_servers`, `dev_server_doctor`, `read_dev_server_log`, `stop_dev_server`, `restart_dev_server` | Dev-server monitoring: jonlilik, `port` ochiq/yopiq, uptime, crash sababi, log filtri | `pattern='error'` bilan faqat muhim qatorlar |
| `inspect_dependencies`, `inspect_sqlite_database` | Manifest + `pip check`, SQLite schema (ma'lumot emas) | chiqish qisqa |

**Xavfsizlik:** yozuvchi/rollback va server amallari `config.yaml` →
`dangerous_tools` ro'yxatida (`git_ops`, `run_project_tests`,
`start_dev_server`, `stop_dev_server`, `restart_dev_server`) va Telegram'da
✅/❌ tasdiq so'raydi. `core/safety.py`dagi `_READONLY_ACTIONS` ro'yxatiga
kirgan o'qish amallari (`git_ops(action='patch_list')`,
`power_ops(action='status')` va h.k.) tasdiq **so'ramaydi**.

**Token tejash siyosati (orchestrator):**

- Dasturchi sxemalari 3 ta kichik guruhga bolinigan: Git, test/indeks,
  dev-server. Faqat xabardagi kalit so'zga mos guruh yuboriladi —
  masalan «git commit qil» da dev-server sxemalari umuman ketmaydi.
- Oddiy suhbatda (`salom`) faqat 6 ta core sxema yuboriladi.
- Bir xabarda chaqirilgan dasturchi tool'lari keyingi qisqa xabar uchun
  «sticky» bo'lib saqlanadi (maks. 8 ta), shuning uchun «ha», «davom et»
  deganda sxemalar yo'qolib qolmaydi va qayta so'ralmaydi.
- Har bir natija `tools/dev_common.py:trim()` orqali 2500 belgiga, LLM'ga
  qaytishdan oldin esa 3000 belgiga qisqartiriladi.

Imkoniyatlarni quyidagicha sinab ko'rish mumkin (Git repository shart emas):

```
«C:\Users\David_0458\OneDrive\Desktop\Ai-bot-agent-main loyihasini indekslab, xaritasini ko'rsat»
«shu loyihada testlarni ishga tushir»
```

Testlar:

```
python -m unittest tests.test_dev_upgrades tests.test_developer_ops
```

## Foydalanish

Oddiy yozing (O'zbek yoki ingliz tilida):

```
«salom»
«Chrome ni och»
«D diskdagi report.pdf ni top»
«ekranda nima bor?»
«qaysi protseslar eng ko'p CPU olgan?»
«ovozni 70% qo'y»
«yorqinlikni kamaytir»
«o'yinni yop» (kill_process)
«wifi ulanish holatini ko'rsat»
「Googledan python asyncio top»
「Chrome oynasini kengaytir」
「ekranni 10 soniya yozib ber」
「clipboard ga matn nusxa qil」
「Windows bildirishnoma chiqar」
```

**Rasm/fayl yuborish**: Telegram'dan rasm yuborsangiz → vision tahlil. Dokument yuborsangiz → saqlanadi va agent xotirasiga qo'shiladi.

**Ovozli buyruq**: Mikrofon bilan ovoz yuboring → Groq Whisper transkripsiyasi → agent bajaradi.

**Tugmalar**: Menyu, Skrinshot, Tahlil, Kameradan video, 🎵 Musiqa, Dasturlar,
Quvvat, Tizim holati, Yordam.

**⏻ Quvvat tugmasi**: Sleep, Lock, Hibernate, Cancel shutdown, Logoff + Uyg'onish
(wake) bo'limi — tasdiq bilan.

## Laptop uyqu/hibernate'dan o'zi uyg'onishi (wake)

`tools/power_ops.py` + `tools/wake_task.ps1` Windows Task Scheduler'da
**WakeToRun** vazifasi yaratadi: laptop UYQU (sleep) yoki HIBERNATE'da
turganda belgilangan vaqtda o'zi uyg'onadi va `autostart_all.bat` orqali botni
ishga tushiradi (mutex tufayli ikkinchi nusxa ziddiyat keltirmaydi).

Telegram'dan misollar:

```
«har kuni ertaga 7:30 da uyg'onib, botni ishga tushir»
«soat 22:00 da uyquga yubor, ertaga 7:00 da uyg'on»
«uyg'onish rejasini ko'rsat» / «uyg'onish rejasini bekor qil»
«batareyada ham uyg'onsin»
«laptop o'chiq turganda ishga tushadimi?» (imkoniyatlarni tekshir)
```

Imkoniyatni tekshirish (`power_ops` action turlari):

| Action | Vazifasi |
|---|---|
| `status` | Batareya/tok, wake timers (AC/DC), uyg'onish rejasi |
| `wake_capabilities` | Bu apparatda WoL/hibernate/S5 imkonlari |
| `wake_schedule` | `time='07:30'` yoki `'+45m'`, `mode='daily'\|'once'` |
| `wake_plan` / `wake_cancel` | Rejani ko'rish / o'chirish |
| `enable_wake_timers` | Uyqu soatlarini yoqadi (batareyada ham) |

### Cheklov (muhim)

Windows fizikasi: **haqiqiy o'chirish (shutdown, S5) holatidan kompyuterni
hech qanday dastur yoqa olmaydi.** Buning uchun faqat apparat yo'llari bor:

- BIOS/UEFI'da **RTC Alarm Power On** yoki **Wake on AC** (+ aqlli rozetka);
- **Wake-on-LAN** — tarmoq adapteri va BIOS'da WoL yoqilgan bo'lishi kerak.

Shu loyiha sinovdan o'tkazilgan mashinada WoL ishlamaydi (WiFi adapteri
taymerlar ro'yxatida yo'q), shuning uchun tavsiya: laptopni o'chirmang —
**sleep/hibernate** rejimiga yuboring va `wake_schedule` rejasini ishlating.

Test: `python -m unittest tests.test_power_wake`

## Model / Providerlar

Ikkita provider qo'llab-quvvatlanadi (config.yaml `active_provider`):

```yaml
active_provider: gemini                  # gemini yoki groq
gemini_model: gemini-2.5-flash           # https://ai.google.dev/gemini-api/docs/models
groq_model: llama-3.3-70b-versatile      # https://console.groq.com/docs/models
```

- **Gemini (Google)** — asosiy provider: chat, tool calling, vision (skrinshot/rasm tahlili). Kalit: https://aistudio.google.com/apikey (bepul)
- **Groq** — tez chat + ovozli xabarlar (Whisper) + vision. Kalit: https://console.groq.com/keys (bepul)
- Vision uchun Gemini avtomatik afzal ko'riladi; ovoz uchun Groq.
- OpenRouter butunlay olib tashlangan.

## Arxitektura - Agentic ko'p bosqichli sikl

```
Foydalanuvchi xabari
       ↓
Orchestrator.process_message(user_id, text)
       ↓
  LLM so'rovi (Gemini/Groq tool_calling)
       ↓
  Tool chaqiruvlari (bir nechta)
       ↓
  Bajarish (timeout bilan) → natija → LLM'ga qaytarish
       ↓
  LLM yana tool chaqiradimi? → HA (maks. 6 marta) → takrorlash
       ↓
  YO'Q → Final javob → Telegram'ga yuborish
```

- `max_tool_rounds: 6` — bitta xabar uchun maksimal 6 ta tool sikli
- `tool_timeout_seconds: 90` — bitta tool bajarilishiga cheklov
- `llm_max_retries: 3` — tarmoq xatolarida exponential backoff
- Xavfli tool'lar → ✅/❌ inline keyboard tasdiq (600 soniya TTL)

## Testlar

```bash
python -m unittest discover -s tests   # yoki: python -m pytest tests/ -q
```

Registry integrity, message splitting, safety, config, tool funksiyalari tekshiriladi.
Ovozli javob va o'rnatuvchi uchun alohida (tarmoqsiz) to'plamlar:

- `tests/test_voice_reply.py` - edge-tts urinishi, SAPI fallback, MCI ijrosi,
  `voice_reply_default` holati
- `tests/test_installer.py` - `key_setup.py` (.env yozish/izohlar saqlash,
  yetishmaydigan kalitlar), shablonlarda kalit qoldig'i yo'qligi,
  `.iss`/qurish skriptlari qadamlari

## Kameradan video (5 / 15 soniya)

Laptop kamerasidan qisqa video yozib, to'g'ridan-to'g'ri Telegram'ga yuboradi.

- **Tugma orqali**: 🎬 Kameradan video → "5 soniya" yoki "15 soniya" tugmasini bosing.
- **Yozma buyruq orqali**: «kameradan video ol», «5 sekundlik video ol», «kameradan 15 soniyalik video yubor».
- Videolar `memory\camera\camvid_*.mp4` da saqlanadi (eng yangi 30 tasi saqlanib, qog'ir auto-tozalanadi).

## Kompyuter yoqilganda avtomatik ishga tushirish (Autostart)

Agent Windows tizimga kirilganda o'zi, yashirin holda (cmd oynasisiz) ishga tushishi uchun:

1. `scripts\install_autostart.bat` faylini ikki marta bosing (UAC so'roviga **Ha** deng - vazifa administrator darajasida yaratiladi).
2. Shu bilan tugadi — endi har safar kompyuter yoqilib, tizimga kirilganda agent fonda avtomatik ishga tushadi (batareyada ham).

Bot alohida yashirin jarayon bo'lib ishlaydi: **istalgan ochiq oynani yopsangiz ham bot ishlashda davom etadi** va Telegram orqali hamma funksiyalar masofadan mavjud bo'lib qoladi.

Boshqa foydali fayllar (barchasi `scripts\` papkasida):
- **`..\Yuna_Start.exe`** — loyiha ildizidagi bitta kliklik ishga tushiruvchi: bot + kampanionni birga fonga chiqaradi. Qayta yig'ish uchun: `scripts\build_exe.bat` (manba: `scripts\launcher.cs`, Windows'dagi `csc.exe` bilan). **Eslatma:** u "allaqachon ishlayaptimi?"ni WMI `CommandLine` orqali tekshiradi; bot SYSTEM/elevated jarayon bo'lsa, oddiy (elevated bo'lmagan) Start uni **ko'ra olmaydi** va dublikat ochadi — shuning uchun Start'ni ham administrator sifatida ishga tushirgan ma'qul.
- **`..\Yuna_Stop.exe`** — loyiha ildizidagi bitta kliklik to'xtatuvchi. Ular ketma-ket: (1) admin bo'lmasa UAC so'raydi (SYSTEM jarayonlarini ko'rish/oldirish shart), (2) `SeDebugPrivilege`ni yoqadi, (3) `schtasks /End` bilan `AI_Bot_Agent_Startup` va `AI_Bot_Agent_Autostart` vazifalarini to'xtatadi, (4) qo'riq sikl → bot (main.py) → kampanionni o'ldiradi (`Kill` ishlamasa `taskkill /F /T`), (5) qayta tekshirib, **qolgan PID'larni ham halol ko'rsatadi**. Qayta yig'ish: `scripts\build_stop_exe.bat` (manba: `scripts\stopper.cs`).
- `run_bot.bat` — botni hoziryoq fonga ishga tushiradi (eski nusxalarni to'xtatib); oynani yopsa ham bot o'lmaydi
- `autostart_all.bat` — fonga yashirin siklni yoqadi (mutex: ikki marta bossa ziddiyat bo'lmaydi)
- `stop_bot.bat` — hozir fonda ishlab turgan botni to'xtatadi
- `uninstall_autostart.bat` — avtomatik ishga tushirishni bekor qiladi
- `memory\bot.log` — botning ishlash jurnali (xatolarni shu yerdan ko'rish mumkin)

Eslatma: agent xato bilan to'xtab qolsa, fonga sikl uni 10 soniyadan keyin avtomatik qayta ishga tushiradi.

## Ko'p laptopni boshqarish (Hub + Agent, Tailscale)

Bitta admin (hub) laptop'dan boshqa laptoplarni Telegram orqali boshqarish mumkin.
Hub - Telegram va LLM kalitlarini egallaydi va buyruqlarni yuboradi; agentlar
(Telegram/LLM kalitsiz) hub'ga chiquvchi TCP ulanish orqali ulanib, buyruqlarni
mahalliy bajaradi. Tarmoq Tailscale (WireGuard shifrlash) orqali.

- Qurilma roli `.env`dagi `AELIRA_ROLE` (`hub`/`agent`) bilan belgilanadi.
- Telegram buyruqlari: `/devices` (ro'yxat), `/use <nom yoki raqam>` (maqsadni
  tanlash), `/local` (admin PC'ga qaytish). Faol qurilma javoblar oldida
  `📟 [Nom]` ko'rinishida ko'rsatiladi.
- Bir marta o'rnatish: `scripts\setup_machine.ps1`; agent'ni qo'lda:
  `scripts\run_agent.bat`.
- To'liq qo'llanma: **`MULTI_MACHINE_SETUP.md`**.

## Obsidian integratsiyasi

Agent Obsidian Vault'ingizni bilim bazasi/xotira sifatida ishlata oladi -
mavjud Gemini/Groq/Telegram tizimiga qo'shimcha capability sifatida, uni
almashtirmaydi.

### 1. Vault yo'lini topish

Obsidian ilovasida: Settings → About → "Vault path da ko'rsatilgan yo'lni
nusxalab oling (masalan `C:\Users\SizningIsm\Documents\ObsidianVault`).

### 2. `.env` sozlash

`.env` fayliga (allaqachon qo'shilgan, faqat to'ldiring):

```
OBSIDIAN_VAULT_PATH=C:\Users\SizningIsm\Documents\ObsidianVault
OBSIDIAN_DAILY_NOTES_FOLDER=Daily Notes
OBSIDIAN_MEMORY_FOLDER=AI Memory
OBSIDIAN_KB_FOLDER=AI Knowledge Base
```

Oxirgi uchtasi ixtiyoriy - berilmasa shu standart nomlar ishlatiladi. Vault
ichida bu papkalar hali mavjud bo'lmasa, agent kerak bo'lganda ularni
avtomatik yaratadi; mavjud bo'lsa, ulardan foydalanadi (majburan qayta
tuzilmaydi).

`OBSIDIAN_VAULT_PATH` bo'sh qoldirilsa, Obsidian tool'lari shunchaki xato
xabari qaytaradi - botning qolgan barcha funksiyalari (fayllar, terminal,
skrinshot va h.k.) odatdagidek ishlashda davom etadi.

### 3. Agentni ishga tushirish

Odatdagidek: `python main.py` (yoki `run_bot.bat`). Qo'shimcha dependency
kerak emas - Obsidian modulida faqat Python standart kutubxonasi ishlatilgan.

### 4. Obsidian tool'lari

| Tool | Vazifasi |
|---|---|
| `obsidian_read_note` | Note'ni o'qish (matn + metadata + wikilinklar) |
| `obsidian_create_note` | Yangi note yaratish (frontmatter avtomatik) |
| `obsidian_update_note` | Mavjud note'ni append/prepend/replace qilish |
| `obsidian_delete_note` | Note'ni o'chirish — **xavfli**, ✅/❌ tasdiq talab qiladi |
| `obsidian_search_notes` | Fayl nomi, sarlavha, tag yoki matn bo'yicha qidirish |
| `obsidian_list_notes` | Papkadagi (yoki butun Vault'dagi) note'larni ro'yxatlash |
| `obsidian_create_daily_note` | Bugungi/berilgan sanadagi kundalik note yaratish |

### 5. Buyruq misollari (o'zbek tilida, tabiiy suhbat)

- «Bugun o'rgangan Python mavzularimni Obsidian'ga saqla»
- «Obsidian'dan Python haqidagi ma'lumotlarimni top»
- «Bugungi daily note'ni och»
- «Python note'iga bugungi ma'lumotni qo'sh»
- «AI Agent haqida knowledge note yarat va Programming bilan bog'la»
- «Bu note'ni o'chir» (o'chirishdan oldin tasdiq so'raladi)

### 6. Xavfsizlik

- Agent FAQAT `OBSIDIAN_VAULT_PATH` ichida ishlaydi; Vault tashqarisiga
  chiqishga (`../..`, absolute yo'llar, symlink orqali chiqish) urinish
  bloklanadi.
- Default holatda faqat `.md` fayllar bilan ishlanadi.
- `obsidian_delete_note` `config.yaml`dagi `dangerous_tools` ro'yxatiga
  qo'shilgan — boshqa xavfli amallar (`delete_file` va h.k.) kabi avtomatik
  ✅/❌ tasdiq so'raladi.
- API key, token va boshqa maxfiy ma'lumotlar hech qachon log qilinmaydi.

### 7. Nosozliklarni tuzatish

| Xato | Yechim |
|---|---|
| "Vault yo'li sozlanmagan" | `.env` da `OBSIDIAN_VAULT_PATH` to'ldirilmagan |
| "Vault topilmadi" | Yo'l noto'g'ri yozilgan yoki papka o'chirilgan/ko'chirilgan |
| "path traversal aniqlandi" | Note yo'lida `..` ishlatilgan — Vault ichidagi nisbiy yo'l bering |
| "Vault chegarasidan tashqariga chiqadi" | Symlink orqali Vault tashqarisiga chiqishga urinish aniqlandi |
| "note allaqachon mavjud" | `obsidian_create_note`ga `overwrite=true` bering yoki `obsidian_update_note` ishlating |

Testlarni ishga tushirish (haqiqiy Vault'ga tegmaydi, vaqtinchalik papkada ishlaydi):

```
python -m unittest tests/test_obsidian_ops.py -v
```

### Ma'lum cheklovlar

- Gemini va Groq'ning barcha chaqiruvlari OpenAI-compatible endpoint orqali
  ketadi (`openai` kutubxonasi) — qo'shimcha SDK kerak emas.
- Bitta xabarda LLM bir nechta tool birdan chaqirsa va ulardan biri xavfli
  bo'lsa, tasdiqgacha keyingi tool'lar bajarilmaydi.
- pycaw, screen-brightness-control, winotify, speedtest-cli o'rnatilmasa,
  tegishli funksiyalar oddiyroq fallback orqali bajariladi (ishlaydi, lekin
  kamroq aniqlik bilan).
- Voice input faqat **Groq API key** (`GROQ_API_KEY`) bo'lsa ishlaydi.

---

## Ovozli javob (TTS) - qanday ishlaydi

Kampanion yoki bot javobini ovozda aytib berish zanjiri:

```
companion_desktop/companion.py  SpeakWorker
        -> tools/tts_ops.py  synthesize_to_file(text)
            1) tools/voicelab_tts.py  (wav, o'zbek ayol ovozi, API kalit)
            2) edge-tts               (mp3, neural, kalit kerak emas)
            3) Windows SAPI           (wav, offline zaxira)
        -> tools/audio_player.py  play(path, volume=...)  # MCI -> playsound -> os.startfile
```

Yonish (yoqish) joylari:

- `config.yaml` -> `voice_reply_default: true` (bot javoblari uchun umumiy holat,
  `core/config.py``dagi `voice_reply_default` orqali o'qiladi/yoziladi)
- `companion_desktop/config.json` -> `"voice_enabled": true` (kampanion balonchasi)
- Ovoz tanlash: `config.yaml` -> `tts_voice` ( edge-tts uchun standart:
  `uz-UZ-MadinaNeural`, erkak uchun `uz-UZ-SarvarNeural`)

### VoiceLab (asosiy o'zbek ovozi)

`.env` da `VOICELAB_API_KEY` bo'lsa, Yuna odatiy AI javoblarini VoiceLab'dagi
tanlangan o'zbek ayol ovozida o'qiydi. Kalit bo'lmasa yoki VoiceLab xato bersa,
zanjir avtomatik `edge-tts` -> Windows SAPI ga qaytadi - mavjud xatti-harakat
buzilmaydi.

```dotenv
VOICELAB_API_KEY=<kalit>
VOICELAB_VOICE_ID=voice_7b350d91-4e56-4bc3-869c-8cd6ba646c3c
VOICELAB_LANGUAGE=uz
VOICELAB_MODEL_ID=          # bo'sh = VoiceLab standarti ("lison")
VOICELAB_SPEED=1.0          # 0.5-2.0
TTS_VOLUME=100              # 0-100 (ijroda qo'llanadi)
```

`config.yaml` dagi mos sozlamalar: `tts_provider` (`auto` / `voicelab` / `edge`),
`tts_speed`, `tts_volume`, `voicelab_voice_id`, `voicelab_language`,
`voicelab_model_id`. Kampanion menyusi: **Sozlamalar -> Tezlik / Balandlik**.

Rasmiy API (https://docs.voicelab.uz/api/tts) bo'yicha:

- `POST https://api.voicelab.uz/v1/tts`, `Authorization: Bearer <kalit>`;
- `text` 1-5000 belgi (klient 4500 da gap chegarasida bo'laklaydi va WAV'larni
  birlashtiradi), `language`, `voice_id`, ixtiyoriy `model_id`;
- yagona prosodiya parametri - `speed` (0.5-2.0). **Volume API'da yo'q**, shuning
  uchun balandlik Windows MCI (`setaudio ... volume`) orqali qo'llanadi;
- 200 -> 24 kHz mono 16-bit WAV; 202 -> `status_url` so'raladi, tugagach
  imzolangan `audio_url` kalitsiz yuklab olinadi;
- 429/5xx da bir xil `Idempotency-Key` bilan cheklangan qayta urinish.

Tekshirish (kalit qo'yilgach):

```bash
python scripts\voicelab_check.py            # katalog + sintez + ijro
python scripts\voicelab_check.py --no-play  # faqat WAV saqlash
```

### Tuzatilgan nosozlik (403) va himoya qatlamlari

- **Asosiy sabab:** eski `edge-tts` (repo'da `6.1.12` deb qotirilgan edi) Microsoft
  readaloud servisiga ulanishda `WSServerHandshakeError: 403, message='Invalid
  response status'` berar edi. `requirements.txt` ga `edge-tts>=7.3.1` qo'yildi,
  eski pin olib tashlandi. Yangi laptopga o'rnatishda `setup_env.ps1` versiyani
  majburan tekshiradi.
- **Qayta urinish:** har bir sintezda 2 urinish, prosodi yoqilgan/o'chirilgan
  holda, `asyncio.wait_for` bilan 45 soniya limit (ovosiz ilon bo'lib qolmasin).
- **Offline fallback:** VoiceLab ham, edge-tts ham ishlamasa (internet yo'q,
  proksi to'siq) Windows'ning o'z ovozi (`System.Speech` SAPI, PowerShell orqali)
  `.wav` yasaydi - javob baribir ovozli eshitiladi.
- **Ijro:** MCI (`winmm.mciSendStringW`) bitta maxsus oqimda (thread-local holat
  buzilmasin), har ijro o'z aliasiga ega (`aeliraVoice1, 2, ...`), shuning uchun
  musiqa bilan urishmaydi; MCI ham bo'lmasa `playsound`, u ham bo'lmasa
  `os.startfile`.

### Holatni tekshirish

```bash
python -c "from tools import tts_ops; print(tts_ops.voice_status())"
# provider=auto voicelab=tayyor voice=voice_... lang=uz speed=1.0 ... fallback=edge_tts->windows_sapi

python -c "from tools import tts_ops, audio_player; p=tts_ops.synthesize_to_file('Salom, men Yuna.'); print(p); print(audio_player.play(p))"
```

Testlar: `tests/test_voice_reply.py` va `tests/test_voicelab_tts.py` (offline -
tarmoq va API kaliti talab qilinmaydi).

---

## Kampanion: YUNA // Night City (Cyberpunk 2077 uslubi)

Ish stolida yashaydigan animatsiyali kiberpank hamroh (PySide6 / Qt 6).
Manba: `companion_desktop/companion.py` - loyihadagi **yagona** kampanion.

```
scripts\run_companion.bat             # konsolsiz ishga tushirish (pythonw)
python companion_desktop\companion.py # to'g'ridan-to'g'ri
companion_desktop\start.bat           # muqob (PySide6 yo'q bo'lsa o'rnatadi)
```

- Chap tugma - kampanion gapiradi; sudrash - ekranda ko'chirish; o'ng tugma - menyu
  (o'lcham: Kichik/O'rtacha/Katta, Doim tepada, Yashirish, Chiqish).
- Ko'zlar kursorni butun ekran bo'ylab kuzatadi; tiz tog'da (tray) belgi paydo bo'ladi.
- Holat `companion_desktop/config.json` faylida saqlanadi (joylashuv, o'lcham, tepada).
- Bog'liqlik: `pip install PySide6`.

## Tez boshlash

```bash
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
pip install -r requirements-desktop.txt
python scripts\key_setup.py --cli   # .env kalitlarini o'zing kiritasan
python main.py                     # bot + hub
python companion_desktop\companion.py   # (yoki scripts\run_companion.bat)
```

> Boshqa laptopga ko'chirishda yuqoridagilarning hech biri kerak emas -
> faqat `dist\Yuna_Setup_1.0.0.exe` faylini olib boring.
