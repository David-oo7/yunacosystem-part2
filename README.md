# Personal AI Agent (Windows 11 + Telegram) — Professional Edition

**Google Gemini** + **Groq** + **Telegram bot** + **Web Mini App**.
Laptopning ~99% funksiya va sozlamalarini boshqaradi.

## Imkoniyatlar (47 tool)

| Kategoriya | Namuna |
|---|---|
| **Tizim** | CPU/RAM/disk/batareya holati, uyqu, hibernate, blok, logoff, shutdown, bekor qilish, uyg'onish (wake) rejasi |
| **Ovoz/Yorug'lik** | Master volume (pycaw), brightness (WMI/sbc), media keys, mute |

| **Windows** | Oyna ro'yxati, focus, min/max/close |
| **Jarayonlar** | Top CPU/RAM protseslar, process details, kill (PID/name) |
| **Fayllar** | O'qish, yozish, qidirish (disk bo'yicha), o'chirish, ro'yxat |
| **UI boshqaruv** | type_text, press_key/hotkey |
| **Ekran** | Skrinshot + vision tahlil, video yozib olish (record_screen), clipboard |
| **Brauzer** | URL ochish, web qidirish (Google/Yandex/Bing/DDG), YouTube |
| **Terminal** | Har qanday PowerShell/cmd buyrug'i |
| **Dasturlar** | Ochish, yopish (force kill), shutdown/restart |
| **Kamera** | Foto surat olish, 5/15 soniyalik video yozib yuborish, AI tahlil |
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
kamera/yuz qulfi) ishlatmoqchi bo'lsangiz, qo'shimcha ravishda:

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
(`:8788/ws/chat`) va Telegram bot (token bo'lsa avtomatik) ishlaydi.
Tekshirish: `http://localhost:8788/health`, hujjat: `/docs`.

To'liq tafsilot, Vercel'ga deploy qilish va cheklovlar:
[DOCUMENTATION.md §13](DOCUMENTATION.md).

## Kalitlarni sozlash

Repo'da haqiqiy kalitlar YO'Q — har bir kompyuterda `.env` o'zi to'ldiriladi.
`.env` bo'lmasa `.env.example`'dan nusxalab, quyidagi skript bilan kiritiladi:

```
scripts\key_setup.bat               # GUI oyna (PySide6)
python scripts\key_setup.py --cli   # oynasiz, terminal orqali
```

Kiritiladigan kalitlar: `TELEGRAM_BOT_TOKEN`, `ALLOWED_USER_IDS`, bitta yoki
bir nechta LLM kaliti (`GROQ_API_KEY` / `OPENROUTER_API_KEY`),
`COMPANION_PASSCODE`, musiqa/Supabase sozlamalari. Fayl izohlar saqlangan
holda yoziladi, so'ng bot qayta ishga tushadi.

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
gemini_model: gemini-3.5-flash-lite     # https://ai.google.dev/gemini-api/docs/models
groq_model: llama-3.3-70b-versatile      # https://console.groq.com/docs/models
```

- **Gemini (Google)** — asosiy provider: chat, tool calling, vision (skrinshot/rasm tahlili). Kalit: https://aistudio.google.com/apikey (bepul)
- **Groq** — tez chat + ovozli xabarlar (Whisper) + vision. Kalit: https://console.groq.com/keys (bepul)
- Vision uchun Gemini avtomatik afzal ko'riladi; ovoz uchun Groq.
- OpenRouter butunlay olib tashlangan.

> Eslatma: `config.yaml` da `active_provider: yuna_backend` faqat lokal
> kompyuter uchun. Cloud/server rejimida (`YUNA_CLOUD_MODE=1` yoki
> `AELIRA_ROLE=server`) kod uni e'tiborsiz qoldiradi va `openrouter`
> ishlatadi — backend o'z-o'ziga so'rov yuborib cheksiz aylanmaga
> tushmasligi uchun. `/health` dagi `provider_guard` buni ko'rsatadi.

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
Ovozli javob uchun alohida (tarmoqsiz) to'plam:

- `tests/test_voice_reply.py` - edge-tts urinishi, MCI ijrosi,
  `voice_reply_default` holati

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
- `autostart_all.bat` — bot va kampanionni birdan, bir marta fonga yashirin ishga tushiradi (mutex: ikki marta bossa ziddiyat bo'lmaydi)
- `stop_bot.bat` — hozir fonda ishlab turgan botni to'xtatadi
- `uninstall_autostart.bat` — avtomatik ishga tushirishni bekor qiladi
- `memory\bot.log` — botning ishlash jurnali (xatolarni shu yerdan ko'rish mumkin)

Eslatma: bot va kampanion har bootda bir marta ishga tushadi. To'xtasa yoki xato bersa, avtomatik qayta ko'tarilmaydi; qayta ishga tushirish uchun `scripts\run_bot.bat`.

## Ovozli javob (TTS) - qanday ishlaydi

Javobni ovozga aylantirish **faqat edge-tts** orqali ishlaydi (kalit kerak
emas, o'zbek tilini qo'llab-quvvatlaydi):

```
companion_desktop/companion.py  SpeakWorker
        -> tools/tts_ops.py  synthesize_to_file(text)   # edge-tts (mp3)
        -> tools/audio_player.py  play(path, volume=...)  # MCI -> playsound -> os.startfile
```

Sozlamalar (`config.yaml`):

- `voice_reply_default: true` — bot javoblari uchun umumiy holat;
- `tts_voice: uz-UZ-MadinaNeural` (erkak ovozi: `uz-UZ-SarvarNeural`);
- `tts_speed` (0.5-2.0), `tts_volume` (0-100).

Ovozdan matn: Groq Whisper (`voice_ops`). Kampanion menyusi:
**Sozlamalar -> Tezlik / Balandlik**.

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
python main.py                     # bot
python companion_desktop\companion.py   # (yoki scripts\run_companion.bat)
```
