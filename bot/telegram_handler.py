"""
Telegram bot - matn, foto, hujjat va ovozli xabarlarni qabul qiladi.
Barcha ogir ishlar (LLM, tool'lar) event loop'ni bloklamasligi uchun
alohida thread'da bajariladi (asyncio.to_thread) - shu tufayli kamera
oqimi va boshqa xabarlar parallel ishlashda davom etadi.
"""
import asyncio
import logging
import time
from pathlib import Path
from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyKeyboardMarkup,
    KeyboardButton,
    InputMediaPhoto,
)
from telegram.error import Conflict, NetworkError, RetryAfter, TimedOut
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)

from core.config import config
from core import orchestrator, safety
from core.tools_registry import execute_tool
from tools import screenshot_ops, camera_ops, voice_ops, music_ops
from memory import db as memory_db
from bot import file_browser, image_explainer, sleep_plan, userbot_menu
from userbot import manager as userbot_manager, store as userbot_store

MENU_BUTTON = "📋 Menyu"
SCREENSHOT_BUTTON = "📸 Skrinshot"
ANALYZE_SCREEN_BUTTON = "🔍 Ekranni tahlil qil"
REALTIME_CAM_BUTTON = "🎥 Real Time Cam"
CAM_VIDEO_BUTTON = "🎬 Kameradan video"
APPS_BUTTON = "📱 Dasturlar"
POWER_BUTTON = "⏻ Quvvat"
STATS_BUTTON = "📊 Tizim holati"
STATUS_BUTTON = "ℹ️ Holat"
DEV_BUTTON = "🧰 Dasturchi"
HELP_BUTTON = "❓ Yordam"
MUSIC_BUTTON = "🎵 Musiqa"
USERBOT_BUTTON = "👤 Userbot"

MAIN_KEYBOARD = ReplyKeyboardMarkup(
    [
        [KeyboardButton(MENU_BUTTON), KeyboardButton(USERBOT_BUTTON)],
        [KeyboardButton(SCREENSHOT_BUTTON), KeyboardButton(ANALYZE_SCREEN_BUTTON)],
        [KeyboardButton(REALTIME_CAM_BUTTON), KeyboardButton(CAM_VIDEO_BUTTON)],
        [KeyboardButton(MUSIC_BUTTON), KeyboardButton(STATS_BUTTON)],
        [KeyboardButton(POWER_BUTTON), KeyboardButton(APPS_BUTTON)],
        [KeyboardButton(STATUS_BUTTON), KeyboardButton(DEV_BUTTON)],
        [KeyboardButton(HELP_BUTTON)],
    ],
    resize_keyboard=True,
)

# Dasturchi funksiyalari ro'yxati. Telegram'ning eski (v1) Markdown parseri
# tool nomlaridagi _ belgilarini entity deb o'qib "can't parse entities" xatosi
# beradi - shuning uchun bu matn parse_mode'siz, oddiy tekst yuboriladi.
DEV_HELP_TEXT = (
    "🧰 Dasturchi imkoniyatlari\n\n"
    "GIT (git_ops):\n"
    "• «git status» / «oxirgi 5 ta commit ni ko'rsat»\n"
    "• «commit qil: xabar matni» / «branch yarat: test-1»\n"
    "• «patch saqla» / «barcha o'zgarishlarni qaytar» (rollback)\n"
    "• «repo ochib ber» (git init) / «push qil»\n\n"
    "TEST VA DEBUG (run_project_tests):\n"
    "• «testlarni ishga tushir» (pytest/unittest/jest/vitest/go)\n"
    "• «faqat test_login ni ishga tushir»\n"
    "• «read_code_window bilan 10-50 setr orasini ko'rsat»\n\n"
    "KOD QIDIRUV (search_code):\n"
    "• «koddan X ni qidir» / «fayl nomlari bo'yicha qidir»\n"
    "• «qaysi fayl/yozilgan» (mode=paths - fayl:qator ro'yxati)\n\n"
    "DEV-SERVER KUZATUVI (list_dev_servers):\n"
    "• «dev server ishga tushir: npm run dev, port 5173»\n"
    "• «serverlar holatini ko'rsat» (jonlilik, port, oxirgi xato)\n"
    "• «serverni restart qil» / «server loglarini ko'rsat»\n\n"
    "⚠ Yozuv/ochirish amallari (commit, rollback_all, "
    "restart_dev_server) «✅ Tasdiqlang» tugmasini so'raydi; o'qish "
    "amallari so'ramaydi.\n"
    "📁 Indeks va patchlar .ai-agent papkasida saqlanadi.\n\n"
    "Hammasi oddiy yozuv bilan ishlaydi - masalan: «loyihada login qayerda»"
)

TELEGRAM_TEXT_LIMIT = 4096

logger = logging.getLogger(__name__)

# user_id -> True/False: real-time kamera oqimi hozir faolmi
_active_camera_streams: dict[int, bool] = {}


def _allowed(user_id: int) -> bool:
    if not config.allowed_user_ids:
        return False
    return user_id in config.allowed_user_ids


def _model_label() -> str:
    """Joriy provider+modelning qisqa nomi (foydalanuvchiga ko'rsatish uchun)."""
    provider = config.active_provider
    if provider == "gemini":
        model = config.gemini_model
    elif provider == "groq":
        model = config.groq_model
    else:
        model = config.openrouter_model
    return f"{provider.capitalize()} (`{model}`)"


def _device_name_for(device_id: str) -> tuple[str, bool]:
    """Hub ro'yxatidan device_id bo'yicha (ism, online) ni topadi."""
    try:
        from net.hub_server import get_hub
        hub = get_hub()
        if hub:
            for did, nm, online, _ls in hub.list_devices():
                if did == device_id:
                    return nm, online
    except Exception:
        pass
    return device_id, False


def _target_prefix(user_id: int) -> str:
    """Faol masofaviy qurilma nomi bilan javobni belgilaydi (local bo'lsa - bo'sh).
    Shunda qaysi laptop boshqarilib turgani doim aniq ko'rinadi."""
    if config.role != "hub":
        return ""
    tid = orchestrator.get_target(user_id)
    if tid in (None, "", "local"):
        return ""
    name, online = _device_name_for(tid)
    status = "" if online else " ⚠️oflayn"
    return f"📟 [{name}{status}] "


def _apps_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("🌐 Chrome", callback_data="app_open_chrome"),
                InlineKeyboardButton("📝 Notepad", callback_data="app_open_notepad"),
            ],
            [
                InlineKeyboardButton("📁 Explorer", callback_data="app_open_explorer"),
                InlineKeyboardButton("💻 VS Code", callback_data="app_open_code"),
            ],
            [
                InlineKeyboardButton("📋 Ishlayotgan dasturlar", callback_data="app_list_running"),
            ],
            [
                InlineKeyboardButton("⬅️ Orqaga", callback_data="menu_back"),
            ],
        ]
    )


IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
VIDEO_EXTS = {".mp4", ".avi", ".mov", ".mkv", ".webm"}


def _split_message(text: str, limit: int = TELEGRAM_TEXT_LIMIT) -> list[str]:
    """Telegram'ning 4096 belgi limitiga moslab xabarni bo'laklarga bo'ladi.
    Avval qatorlar bo'yicha, bo'lmasa qattiq chegaradan kesadi."""
    text = text or ""
    if len(text) <= limit:
        return [text]
    parts: list[str] = []
    current = ""
    for line in text.splitlines(keepends=True):
        while len(line) > limit:
            if current:
                parts.append(current)
                current = ""
            parts.append(line[:limit])
            line = line[limit:]
        if current and len(current) + len(line) > limit:
            parts.append(current)
            current = ""
        current += line
    if current.strip():
        parts.append(current)
    return parts or ["(bo'sh javob)"]


async def _send_text(message, text: str, reply_markup=None, parse_mode="Markdown"):
    """Xabarni bo'laklab yuboradi; Markdown xato bersa oddiy matn sifatida
    qayta yuboradi (bot javobi hech qachon yo'qolmaydi)."""
    parts = _split_message(text)
    for i, part in enumerate(parts):
        markup = reply_markup if i == 0 else None
        try:
            await message.reply_text(part, reply_markup=markup, parse_mode=parse_mode)
        except Exception:
            try:
                await message.reply_text(part, reply_markup=markup)
            except Exception as e:
                logger.error("Xabarni yuborishda muammo: %s", e)


async def _keep_typing(chat_id: int, context: ContextTypes.DEFAULT_TYPE, stop: asyncio.Event):
    """Ogir amallar davomida 'yozmoqda...' indikatorini har 4 soniyada yangilaydi."""
    try:
        while not stop.is_set():
            try:
                await context.bot.send_chat_action(chat_id=chat_id, action="typing")
            except Exception:
                pass
            await asyncio.sleep(4)
    except asyncio.CancelledError:
        pass


async def _run_orchestrator(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str):
    """process_message'ni event loop'ni bloklamasdan thread'da bajaradi va
    natijani yuboradi. Butun botning asosiy yo'li - handle_text, tugmalar va
    ovozli xabarlar ham shu yerdan o'tadi."""
    user_id = update.effective_user.id
    stop = asyncio.Event()
    typing_task = asyncio.create_task(
        _keep_typing(update.effective_chat.id, context, stop)
    )
    try:
        result = await asyncio.to_thread(orchestrator.process_message, user_id, text)
    finally:
        stop.set()
        typing_task.cancel()
    await _reply_with_result(update, user_id, result)


async def _send_files(update: Update, paths: list[str]):
    for path in paths:
        p = Path(path)
        try:
            if not p.exists():
                await update.effective_message.reply_text(f"⚠️ Fayl endi topilmadi: {path}")
                continue
            with open(p, "rb") as f:
                if p.suffix.lower() in IMAGE_EXTS:
                    await update.effective_message.reply_photo(photo=f)
                elif p.suffix.lower() in VIDEO_EXTS:
                    await update.effective_message.reply_video(video=f)
                else:
                    await update.effective_message.reply_document(document=f, filename=p.name)
        except Exception as e:
            await update.effective_message.reply_text(f"⚠️ Faylni yuborib bo'lmadi ({path}): {e}")


async def _reply_with_result(update: Update, user_id: int, result: orchestrator.AgentResult):
    message = update.effective_message
    prefix = _target_prefix(user_id)
    if result.needs_confirmation:
        c = result.needs_confirmation
        keyboard = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("✅ Ha", callback_data=f"cf_ok:{c['confirmation_id']}"),
                    InlineKeyboardButton("❌ Yo'q", callback_data=f"cf_no:{c['confirmation_id']}"),
                ]
            ]
        )
        await _send_text(message, f"{prefix}{result.text}", reply_markup=keyboard, parse_mode="Markdown")
        if result.files:
            await _send_files(update, result.files)
        return
    await _send_text(message, f"{prefix}{result.text or '(bo\'sh javob)'}", reply_markup=MAIN_KEYBOARD)
    if result.files:
        await _send_files(update, result.files)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not _allowed(user_id):
        await update.message.reply_text(
            f"Bu bot faqat egasiga xizmat qiladi. Sening Telegram ID'ing: {user_id}\n"
            f"Buni .env faylidagi ALLOWED_USER_IDS ga qo'shing."
        )
        return
    await update.message.reply_text(
        "Salom, Doston! Men sening shaxsiy AI agentingman 🤖\n\n"
        "Men bilan **oddiygina yoz** — buyruq shart emas.\n"
        "Masalan:\n"
        "• «salom, qalaysan?»\n"
        "• «Chrome ni och»\n"
        "• «D diskdagi report.pdf ni top»\n"
        "• «C dagi Desktop papkasini ko'rsat»\n"
        "• «ekranda nima bor?»\n"
        "• «ertaga 7:30 da uyg'onib, botni ishga tushir»\n"
        "• «loyihani indeksla» / «testlarni ishga tushir»\n\n"
        f"Model: {_model_label()}\n"
        "Pastdagi tugmalardan ham foydalanishing mumkin —\n"
        "🧰 Dasturchi: barcha yangi Git/test/indeks/dev-server funksiyalari.\n\n"
        "Ko'p laptopni boshqarish: /devices — ro'yxat, /use <nom> — almashtirish, /local — bu PC'ga qaytish.",
        reply_markup=MAIN_KEYBOARD,
        parse_mode="Markdown",
    )


async def menu_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not _allowed(user_id):
        return
    await update.message.reply_text(
        f"⚙️ **Sozlamalar**\n"
        f"Model: {_model_label()}\n\n"
        f"Ovozli javob o'chirilgan. Faqat matn orqali yozing.\n\n"
        f"👤 Userbot — shaxsiy akkauntni ulash, javoblar va chat qoidalari.\n\n"
        f"🧰 Dasturchi tugmasi — Git, test, kod indeksi, dev-server "
        f"funksiyalari ro'yxati.",
        reply_markup=MAIN_KEYBOARD,
        parse_mode="Markdown",
    )


async def screenshot_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _allowed(update.effective_user.id):
        return
    await update.message.reply_text("📸 Skrinshot olinmoqda...")
    path = screenshot_ops.capture_screenshot()
    await update.message.reply_photo(photo=open(path, "rb"), reply_markup=MAIN_KEYBOARD)


async def analyze_screen_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not _allowed(user_id):
        return
    await update.message.reply_text("🔍 Ekran tahlil qilinmoqda...")
    await _run_orchestrator(
        update, context, "Ekrandan skrinshot ol va nima ko'rinayotganini batafsil tushuntir"
    )


async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Tezkor tugma: tizim holati (CPU/RAM/disk/batareya) - LLM orqali chiroyli javob."""
    user_id = update.effective_user.id
    if not _allowed(user_id):
        return
    await _run_orchestrator(
        update, context,
        "Tizim holatini ko'rsat: CPU, RAM, disklar, batareya. Qisqa va chiroyli jadval korinishida",
    )


async def status_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not _allowed(user_id):
        return
    tid = orchestrator.get_target(user_id)
    if tid in (None, "", "local"):
        target_line = "• Faol qurilma: Local (bu PC)"
    else:
        name, online = _device_name_for(tid)
        target_line = f"• Faol qurilma: {name} ({'online' if online else 'oflayn'})"
    await update.message.reply_text(
        f"ℹ️ **Agent holati**\n\n"
        f"• Model: {_model_label()}\n"
        f"{target_line}\n"
        f"• Ovozli javob: o'chiq\n\n"
        f"Qurilmalar ro'yxati: /devices. Almashtirish: /use <nom yoki raqam>. "
        f"Bu PC'ga qaytish: /local",
        reply_markup=MAIN_KEYBOARD,
        parse_mode="Markdown",
    )


async def router_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """OpenRouter multi-model router holatini ko'rish va rejimni almashtirish."""
    user_id = update.effective_user.id
    if not _allowed(user_id):
        return
    from providers.factory import get_router_summary, set_router_mode
    from providers.ai_router import ALL_MODES

    args = context.args or []
    if args:
        mode = args[0].strip().lower()
        manual_model = args[1].strip() if len(args) > 1 else ""
        if mode not in ALL_MODES:
            await update.message.reply_text(
                f"❌ Noma'lum rejim: {mode}\n"
                f"Mavjud rejimlar: {', '.join(ALL_MODES)}\n"
                f"Misol: /router smart  yoki  /router manual google/gemma-4-31b-it:free"
            )
            return
        config.openrouter_mode = mode
        if mode == "manual" and manual_model:
            config.openrouter_manual_model = manual_model
        msg = set_router_mode(mode, manual_model)
        await update.message.reply_text(msg)
        return

    summary = get_router_summary()
    if len(summary) > 3800:
        summary = summary[:3800] + "\n... [qisqartirildi]"
    await update.message.reply_text(
        f"{summary}\n\n"
        f"Rejimni o'zgartirish: /router <{'|'.join(ALL_MODES)}>"
    )


async def devices_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Boshqariladigan qurilmalar ro'yxati + faol maqsadni ko'rsatadi."""
    user_id = update.effective_user.id
    if not _allowed(user_id):
        return
    if config.role != "hub":
        await update.message.reply_text(
            "Bu qurilma agent (hub emas). Qurilmalarni boshqarish admin (hub) laptop'da.",
            reply_markup=MAIN_KEYBOARD,
        )
        return
    from net.hub_server import get_hub
    hub = get_hub()
    cur = orchestrator.get_target(user_id)
    lines = ["🖥 Boshqariladigan qurilmalar:\n"]
    mark_local = "  <- FAOL" if cur in (None, "", "local") else ""
    lines.append(f"1. Local (bu PC){mark_local}")
    devs = hub.list_devices() if hub else []
    idx = 2
    if not devs:
        lines.append("\n(Hozircha ulangan agent yo'q. Agent laptopda AELIRA_ROLE=agent bilan ishga tushiring.)")
    for did, nm, online, last_seen in devs:
        st = "online" if online else time.strftime("oxirgi %H:%M:%S", time.localtime(last_seen))
        mark = "  <- FAOL" if cur == did else ""
        lines.append(f"{idx}. {nm} - {st}{mark}  (id: {did})")
        idx += 1
    lines.append("\nAlmashtirish: /use <raqam yoki nom>. Misol: /use 2 yoki /use Office")
    lines.append("Bu PC'ga qaytish: /local")
    await _send_text(update.message, "\n".join(lines), reply_markup=MAIN_KEYBOARD, parse_mode=None)


async def use_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/use <raqam|device_id|nom> - faol boshqariladigan qurilmani tanlaydi."""
    user_id = update.effective_user.id
    if not _allowed(user_id):
        return
    if config.role != "hub":
        await update.message.reply_text("Faqat hub (admin laptop) qurilma tanlay oladi.", reply_markup=MAIN_KEYBOARD)
        return
    args = context.args or []
    if not args:
        await update.message.reply_text(
            "Ishlatish: /use <raqam yoki nom>. Avval /devices ni ko'ring.",
            reply_markup=MAIN_KEYBOARD,
        )
        return
    sel = " ".join(args).strip()
    from net.hub_server import get_hub
    hub = get_hub()
    devs = hub.list_devices() if hub else []

    resolved = None
    if sel.lower() in ("local", "1", "bu", "pc"):
        resolved = "local"
    elif sel.isdigit():
        n = int(sel)
        if n == 1:
            resolved = "local"
        elif 2 <= n <= len(devs) + 1:
            resolved = devs[n - 2][0]
    if resolved is None:
        low = sel.lower()
        for did, nm, _online, _ls in devs:
            if did.lower() == low or nm.lower() == low or nm.lower().startswith(low):
                resolved = did
                break
    if resolved is None:
        await update.message.reply_text(
            f"'{sel}' topilmadi. /devices ni tekshiring.", reply_markup=MAIN_KEYBOARD
        )
        return
    orchestrator.set_target(user_id, resolved)
    if resolved == "local":
        label = "Local (bu PC)"
    else:
        nm, online = _device_name_for(resolved)
        label = f"{nm} ({'online' if online else 'oflayn'})"
    await update.message.reply_text(
        f"Endi shu qurilma boshqariladi: {label}\nBuyruqlaringiz shu PC'da bajariladi. Orqaga: /local",
        reply_markup=MAIN_KEYBOARD,
    )


async def local_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/local - faol maqsadni yana bu (hub) PC'ga qaytaradi."""
    user_id = update.effective_user.id
    if not _allowed(user_id):
        return
    orchestrator.set_target(user_id, "local")
    await update.message.reply_text("Faol qurilma: Local (bu PC)", reply_markup=MAIN_KEYBOARD)


async def dev_help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Dasturchi imkoniyatlari ro'yxati - statik matn, LLM chaqirilmaydi
    (token sarflanmaydi). parse_mode ishlatilmaydi: Telegram'ning eski Markdown
    parseri tool nomlardagi _ belgilarini broken entity qilib xato beradi."""
    user_id = update.effective_user.id
    if not _allowed(user_id):
        return
    await update.message.reply_text(
        DEV_HELP_TEXT,
        reply_markup=MAIN_KEYBOARD,
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not _allowed(user_id):
        return
    await update.message.reply_text(
        "❓ **Qanday foydalanish?**\n\n"
        "**Oddiy yozuv** (tavsiya) — hech qanday buyruq shart emas:\n"
        "• «salom» / «qalaysan»\n"
        "• «Chrome ni och» / «Notepad och»\n"
        "• «D diskdagi report.pdf ni top»\n"
        "• «ekranda nima bor?» / «ekranni tahlil qil»\n"
        "• «ovozni 30% qil» / «yorqinlikni 60% qil»\n"
        "• «qo'shiqni to'xtat» / «keyingi qo'shiq»\n"
        "• «yutubdan Sevara ni qo'yib ber» / «kutubxonani ko'rsat»\n"
        "• «internetsidan ... ni qidirib, menga xulosa ber»\n"
        "• «batareya qancha qoldi?» / «tizim holati»\n"
        "• «qanday oynalar ochiq?» / «Chrome oynasini kengaytir»\n"
        "• «nima lag qilyapti?» / «X dasturini yop»\n"
        "• «wifi qanday?» / «internet tezligini o'lch»\n"
        "• «uxlahquv rejimiga o'tkaz» / «ekrani blokla»\n"
        "• «ertaga 7:30 da uyg'onib, botni ishga tushir» / «uyg'onish rejasini bekor qil»\n"
        "• «internetsidan ... ni qidir» / «youtube da ... ni och»\n"
        "• «ekranni 15 soniya yozib ol»\n"
        "• «ekrandagi X tugmasini bos» (skrinshot tahlili orqali)\n"
        "• «loyihani indeksla» / «testlarni ishga tushir»\n"
        "• «git status» / «commit qil» / «server ko'rik qil»\n\n"
        "**Rasm va fayl yuborish:**\n"
        "• 📷 Foto yuborsang — darhol tushuntiraman; izoh yozsang, izohdagi savolga javob beraman\n"
        "• ✏️ Rasmda doira/strelka bilan belgilagan narsang haqida aytaman\n"
        "• 💬 Rasmdan keyin 30 daqiqa ichida savol bersang — o'sha rasmga tayanaman\n"
        "• 📄 Hujjat yuborsang — laptopga saqlayman\n"
        "• 🎤 Ovozli xabar — matnga aylantirib bajaraman\n\n"
        "**Papkalarda yurish va fayl olish:**\n"
        "• /pwd — hozirgi papka · /ls — papka ichi (/ls 2 — keyingi sahifa)\n"
        "• /cd «nom|raqam|..» — papkaga kirish · /cd — ildizga qaytish\n"
        "• /get «nom|raqam» — faylni shu chatga yuborish (49 MB gacha)\n"
        "• /find «so'z» — hozirgi papka ichidan nom bo'yicha qidirish\n"
        "• Faqat FILE_ROOTS dagi papkalar; .env, kalitlar va sessiyalar yuborilmaydi.\n\n"
        "**Tugmalar:**\n"
        "📋 Menyu — sozlamalar\n"
        "📸 Skrinshot — tezkor skrinshot\n"
        "🔍 Ekranni tahlil qil — ekranni AI bilan tahlil qilish\n"
        "🎥 Real Time Cam — kameradan jonli oqim\n"
        "🎬 Kameradan video — kameradan 5 yoki 15 soniyalik video olish\n"
        "📊 Tizim holati — CPU/RAM/disk/batareya\n"
        "⏻ Quvvat — sleep/lock/hibernate + uyg'onish (wake) rejasi\n"
        "📱 Dasturlar — tezkor dastur ochish\n"
        "🎵 Musiqa — YouTube'dan qo'shiq topib ijro etish, lokal kutubxona\n"
        "🧰 Dasturchi — Git/test/indeks/dev-server ro'yxati\n\n"
        "Xavfli amallar (o'chirish, terminal, sleep va h.k.) tasdiq tugmasi bilan so'raladi.",
        reply_markup=MAIN_KEYBOARD,
        parse_mode="Markdown",
    )


def _cam_video_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("5 soniya", callback_data="camvid_5"),
                InlineKeyboardButton("15 soniya", callback_data="camvid_15"),
            ],
            [InlineKeyboardButton("⬅️ Orqaga", callback_data="menu_back")],
        ]
    )


async def cam_video_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _allowed(update.effective_user.id):
        return
    await update.message.reply_text(
        "🎬 Kameradan video yozib olish uchun davomiylikni tanlang:",
        reply_markup=_cam_video_keyboard(),
    )


async def _send_camera_video(query, duration: int):
    """Kameradan `duration` soniyalik video yozadi va Telegram'ga yuboradi."""
    await query.message.reply_text(f"🎥 Kameradan {duration} soniyalik video yozilmoqda...")
    try:
        path = await asyncio.to_thread(camera_ops.record_camera_video, duration)
        with open(path, "rb") as f:
            await query.message.reply_video(
                video=f,
                caption=f"🎬 Kameradan {duration} soniyalik video",
                reply_markup=MAIN_KEYBOARD,
            )
    except Exception as e:
        await query.message.reply_text(
            f"⚠️ Video yozib olinmadi: {e}", reply_markup=MAIN_KEYBOARD
        )


async def apps_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _allowed(update.effective_user.id):
        return
    await update.message.reply_text(
        "📱 Tezkor dasturlar:\nQaysi dasturini ochmoqchisiz?",
        reply_markup=_apps_keyboard(),
    )


def _power_keyboard() -> InlineKeyboardMarkup:
    """Quvvat menyusi - xavfli amallar odatdagidek tasdiq tugmasi so'raydi."""
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("⏾ Uyqu (sleep)", callback_data="pw_sleep"),
                InlineKeyboardButton("🔒 Bloklash (lock)", callback_data="pw_lock"),
            ],
            [
                InlineKeyboardButton("🌙 Hibernate", callback_data="pw_hibernate"),
                InlineKeyboardButton("↩️ O'chirishni bekor qil", callback_data="pw_cancel_shutdown"),
            ],
            [
                InlineKeyboardButton("🚪 Sessiyadan chiqish (logoff)", callback_data="pw_logoff"),
            ],
            # ---- Rejalashtirilgan uyqu bo'limi ----
            [
                InlineKeyboardButton("⏰ Uyqu vaqtini rejalashtir", callback_data="pw_sleep_plan"),
                InlineKeyboardButton("🌙 Hibernate vaqtini rejalashtir", callback_data="pw_hibernate_plan"),
            ],
            [
                InlineKeyboardButton("❌ Uyqu rejasini bekor qil", callback_data="pw_sleep_cancel"),
            ],
            # ---- Uyg'onish (wake) bo'limi ----
            [
                InlineKeyboardButton("🕒 Uyg'onish rejasi", callback_data="pw_wake_plan"),
                InlineKeyboardButton("🔍 Uyg'onish imkoni", callback_data="pw_wake_caps"),
            ],
            [
                InlineKeyboardButton("⚡ Uyg'onishni sinov (5 daq.)", callback_data="pw_wake_test"),
                InlineKeyboardButton("🔋 Batareyada ham uyg'onsin", callback_data="pw_wake_timers"),
            ],
            [
                InlineKeyboardButton("❌ Uyg'onish rejasini bekor qil", callback_data="pw_wake_cancel"),
            ],
            [
                InlineKeyboardButton("⬅️ Orqaga", callback_data="menu_back"),
            ],
        ]
    )


POWER_HELP_TEXT = (
    "⏻ Quvvat va UYG'ONISH menyusi\n\n"
    "Tugmalar:\n"
    "• 🕒 Uyg'onish rejasi - qachon uyg'onilishi\n"
    "• 🔍 Uyg'onish imkoni - bu apparatda nima ishlaydi\n"
    "• ⚡ Uyg'onishni sinov - 5 daqiqadan keyin uyg'onadigan reja\n"
    "• 🔋 Batareyada ham uyg'onsin - wake timers'ni yoqadi\n"
    "• ❌ Uyg'onish rejasini bekor qil\n\n"
    "Rejalashtirilgan UYQU (laptop uyg'iq turibdi):\n"
    "• ⏰ Uyqu vaqtini rejalashtir - tugmani bosib vaqtni yozasiz, bot o'sha\n"
    "  vaqtda laptopni uxlatadi. Masalan: «22:30», «+45», «2 soat», «ertaga 06:45»\n"
    "• 🌙 Hibernate vaqtini rejalashtir - xuddi shu, lekin hibernate bilan\n"
    "• ❌ Uyqu rejasini bekor qil (uyquga 1 daqiqa qolganda yana ogohlantiradi)\n\n"
    "Oddiy yozuv bilan ham ishlaydi:\n"
    "• «har kuni ertaga 7:30 da uyg'onib, botni yoq»\n"
    "• «soat 22:00 da uyquga yubor, ertaga 7:00 da uyg'on»\n\n"
    "⚠ Muhim: laptop HAQIQIY O'CHIRILSA (shutdown) hech narsa uni yoqa\n"
    "olmaydi - uyg'onish faqat UYQU (sleep) yoki HIBERNATE'dan ishlaydi.\n"
    "Xavfli amallar «✅ Ha» tasdig'i so'raydi."
)


async def power_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _allowed(update.effective_user.id):
        return
    await update.message.reply_text(
        POWER_HELP_TEXT + "\n\n" + sleep_plan.plan_text(),
        reply_markup=_power_keyboard(),
        parse_mode=None,
    )


# ---- Musiqa bo'limi: YouTube qidiruv, ijro va lokal kutubxona ----

# Tugmadan keyin kutilayotgan matn turi (LLM'ga yuborilmaydi - «Sevara» kabi
# qisqa nomni model boshqa ma'noda tushunishi mumkin).
_PENDING_MUSIC_KEY = "pending_music_kind"
_MUSIC_KINDS = ("search", "pick", "add", "lib")
_MUSIC_PICK_PROMPT = (
    "🔎 Qidirilgan qo'shiq nomini yozing (masalan: «Sevara Yuregimni qoyib ket»).\n"
    "Bekor qilish: «bekor» yoki menyu tugmasi."
)

MUSIC_HELP_TEXT = (
    "🎵 MUSIQA BO'LIMI\n\n"
    "Tugmalar:\n"
    "• 🔎 YouTube'dan qidir - nomni yozasiz, natijalar chiqadi, tugmani\n"
    "  bosganingizda qo'shiq YUKLAB OLINIB shu laptopda chalinadi\n"
    "• 💾 Kutubxonaga saqla - yuklangan trek music/ papkasiga tushadi\n"
    "• 📂 Lokal kutubxona - music/ papkasidagi treklar ro'yxati (raqam\n"
    "  yoki nom bo'yicha qidirish ham mumkin)\n"
    "• ➕ Kutubxonaga fayl qo'shish - mp3 yo'lini yozing, nusxa olinadi\n"
    "• ⏸ / ⏹ / 🎧 - to'xtab turish, to'xtatish, hozir nima chalyapti\n\n"
    "Oddiy yozuv bilan ham ishlaydi:\n"
    "• «yutubdan Sevara ni qo'yib ber»\n"
    "• «kutubxonadagi ilk trekkni qo'y»\n"
    "• «ovozni 40% qil» (bu alohida - control_volume)\n\n"
    "ℹ️ Kerak: yt-dlp («pip install yt-dlp»). ffmpeg bo'lsa mp3'ga aylantiriladi, "
    "bo'lmasa m4a bilan ijro etiladi. Kesh: memory/music_cache (keyingi safar "
    "oflayn ham chalinadi)."
)


def _music_keyboard() -> InlineKeyboardMarkup:
    """Musiqa menyusi - barcha amallar LLM'siz, to'g'ridan-to'g'ri tool'ga."""
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("🔎 YouTube'dan qidir", callback_data="mu_search"),
                InlineKeyboardButton("📂 Lokal kutubxona", callback_data="mu_lib"),
            ],
            [
                InlineKeyboardButton("⏸ Pauza / davom", callback_data="mu_pause"),
                InlineKeyboardButton("⏹ To'xtatish", callback_data="mu_stop"),
            ],
            [
                InlineKeyboardButton("🎧 Nima chalyapti", callback_data="mu_status"),
                InlineKeyboardButton("📁 Papkani och", callback_data="mu_open"),
            ],
            [
                InlineKeyboardButton("➕ Kutubxonaga fayl qo'shish", callback_data="mu_add"),
            ],
            [InlineKeyboardButton("⬅️ Orqaga", callback_data="menu_back")],
        ]
    )


def _music_results_keyboard(items) -> InlineKeyboardMarkup:
    """Qidiruv natijalari uchun tugmalar: ▶ (ijro) va 💾 (kutubxonaga)."""
    rows = []
    for i, it in enumerate(items[:8], 1):
        label = (it.get("title") or f"{i}").strip()
        rows.append([
            InlineKeyboardButton(f"{i}. {label[:30]}", callback_data=f"mu_play:{i}"),
            InlineKeyboardButton("💾", callback_data=f"mu_save:{i}"),
        ])
    if not rows:
        return _music_keyboard()
    rows.append([InlineKeyboardButton("⬅️ Musiqa menyusi", callback_data="mu_menu")])
    return InlineKeyboardMarkup(rows)


def _music_library_keyboard(files) -> InlineKeyboardMarkup:
    rows = []
    for i, f in enumerate(files[:10], 1):
        rows.append([
            InlineKeyboardButton(f"{i}. {f.stem[:34]}", callback_data=f"mu_libplay:{i}"),
        ])
    if not rows:
        return _music_keyboard()
    rows.append([InlineKeyboardButton("⬅️ Musiqa menyusi", callback_data="mu_menu")])
    return InlineKeyboardMarkup(rows)


async def _music_run(context, user_id: int, arguments: dict) -> str:
    """music_ops'ni thread'da chaqiradi (download 1-2 daqiqa bo'lishi mumkin)."""
    return await asyncio.to_thread(execute_tool, "music_ops", arguments, user_id)


async def music_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _allowed(update.effective_user.id):
        return
    status = await _music_run(context, update.effective_user.id, {"action": "status"})
    await update.message.reply_text(
        MUSIC_HELP_TEXT + "\n\n" + status,
        reply_markup=_music_keyboard(),
        parse_mode=None,
    )


async def _handle_music_pending(update: Update, context, kind: str, text: str) -> bool:
    """Musiqa oqimida kutilayotgan matnni ishlaydi. True = ishlandi."""
    user_id = update.effective_user.id
    if kind not in _MUSIC_KINDS:
        context.user_data.pop(_PENDING_MUSIC_KEY, None)
        return False
    stripped = text.strip()
    if stripped.lower() in _SLEEP_CANCEL_WORDS:
        context.user_data.pop(_PENDING_MUSIC_KEY, None)
        await update.message.reply_text(
            "Bekor qilindi.", reply_markup=_music_keyboard(), parse_mode=None
        )
        return True
    if not stripped:
        return False

    if kind == "search":
        context.user_data[_PENDING_MUSIC_KEY] = "pick"
        result = await _music_run(
            context, user_id,
            {"action": "search", "query": stripped, "source": "youtube"},
        )
        items = music_ops.results_for(user_id)
        await _send_text(
            update.message, result,
            reply_markup=_music_results_keyboard(items) if items else _music_keyboard(),
            parse_mode=None,
        )
        return True

    if kind == "lib":
        # Raqam bo'lsa - kutubxonadan shu trekni qo'yamiz, bo'lmasa filtr.
        if stripped.isdigit():
            result = await _music_run(
                context, user_id,
                {"action": "library_play", "target": stripped},
            )
            await _send_text(
                update.message, result, reply_markup=_music_keyboard(), parse_mode=None
            )
            return True
        result = await _music_run(
            context, user_id, {"action": "library_list", "query": stripped}
        )
        files = music_ops.library_files(stripped)
        await _send_text(
            update.message, result,
            reply_markup=_music_library_keyboard(files) if files else _music_keyboard(),
            parse_mode=None,
        )
        return True

    if kind == "add":
        context.user_data.pop(_PENDING_MUSIC_KEY, None)
        result = await _music_run(
            context, user_id, {"action": "library_add", "target": stripped}
        )
        await _send_text(
            update.message, result, reply_markup=_music_keyboard(), parse_mode=None
        )
        return True

    if kind == "pick" and stripped.isdigit():
        result = await _music_run(
            context, user_id, {"action": "play", "target": stripped}
        )
        context.user_data[_PENDING_MUSIC_KEY] = "pick"
        await _send_text(
            update.message, result, reply_markup=_music_keyboard(), parse_mode=None
        )
        return True

    # "pick" holatida raqam kelmasa - oqim tugadi, oddiy suhbat davom etsin.
    context.user_data.pop(_PENDING_MUSIC_KEY, None)
    return False


_MUSIC_ADD_PROMPT = (
    "➕ Kutubxonaga qo'shiladigan fayl yo'lini yozing:\n"
    "• masalan C:\\Users\\David_0458\\Music\\qoshiq.mp3\n"
    "• yoki papka yo'li - ichidagi barcha mp3 lar nusxa olinadi\n"
    "• yoki Telegram'dan yuborgan faylingizni yo'li\n\n"
    "Bekor qilish: «bekor»."
)


async def _handle_music_callback(update: Update, context, query, data: str):
    """mu_* tugmalari - LLM chaqirilmaydi, music_ops bevosita ishlaydi."""
    user_id = query.from_user.id
    name, _, arg = data.partition(":")

    if name == "mu_menu":
        await query.message.reply_text(
            "🎵 Musiqa menyusi", reply_markup=_music_keyboard(), parse_mode=None
        )
        return

    if name == "mu_search":
        context.user_data[_PENDING_MUSIC_KEY] = "search"
        await query.message.reply_text(_MUSIC_PICK_PROMPT, parse_mode=None)
        return

    if name == "mu_add":
        context.user_data[_PENDING_MUSIC_KEY] = "add"
        await query.message.reply_text(_MUSIC_ADD_PROMPT, parse_mode=None)
        return

    if name == "mu_lib":
        result = await _music_run(context, user_id, {"action": "library_list"})
        context.user_data[_PENDING_MUSIC_KEY] = "lib"
        await _send_text(
            query.message, result,
            reply_markup=_music_library_keyboard(music_ops.library_files()),
            parse_mode=None,
        )
        return

    arguments: dict = {}
    if name in ("mu_play", "mu_save"):
        arguments = {"action": "play" if name == "mu_play" else "save", "target": arg}
    elif name == "mu_libplay":
        arguments = {"action": "library_play", "target": arg}
    elif name == "mu_pause":
        arguments = {"action": "pause"}
    elif name == "mu_stop":
        arguments = {"action": "stop"}
    elif name == "mu_status":
        arguments = {"action": "status"}
    elif name == "mu_open":
        arguments = {"action": "open_folder"}
    else:
        return

    if arguments.get("action") in ("play", "save"):
        # Yuklab olish 1-2 daqiqa olishi mumkin - avval xabar beramiz
        await query.message.reply_text(
            "⏳ Qo'shiq yuklab olinmoqda (bir daqiqa davom etishi mumkin)...",
            parse_mode=None,
        )
    result = await _music_run(context, user_id, arguments)
    await _send_text(
        query.message, result, reply_markup=_music_keyboard(), parse_mode=None
    )


# ---- Telegram'dan kelgan fayl/rasm/ovoz qabul qilish ----


def _incoming_dir() -> Path:
    d = Path(config.incoming_files_dir).expanduser()
    d.mkdir(parents=True, exist_ok=True)
    return d


# Rasm tahlili bot/image_explainer.py da (reja 8.1): rasm diskka saqlanmaydi,
# izoh savol sifatida ishlatiladi va oxirgi rasm IMAGE_MEMORY_MINUTES eslab
# qolinadi. Handler `image_explainer.register(app)` orqali ulanadi.


async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Hujjat yuborilganda: laptopga saqlaydi va keyinroq ishlatish uchun
    yo'lini suhbat tarixiga kiritadi."""
    user_id = update.effective_user.id
    if not _allowed(user_id):
        return

    doc = update.message.document
    tg_file = await context.bot.get_file(doc.file_id)
    # Fayl nomini xavfsizlashtiramiz (yo'l traversal oldini olish uchun faqat nom)
    safe_name = Path(doc.file_name or "file").name or "file"
    path = _incoming_dir() / f"doc_{int(time.time() * 1000)}_{safe_name}"
    await tg_file.download_to_drive(str(path))

    size_mb = path.stat().st_size / (1024 * 1024)
    note = (
        f"[Hujjat yubordi: {path} (nomi: {safe_name}, hajmi: {size_mb:.1f}MB)] "
        + (update.message.caption or "")
    )
    memory_db.add_message(user_id, "user", note)

    await _send_text(
        update.effective_message,
        f"✅ Hujjat saqlandi: `{path}` ({size_mb:.1f} MB)\n\n"
        f"Endi shu fayl bilan istalgan amalni so'rashing mumkin - "
        f"masalan: «shu faylni o'qib ber» yoki «shu faylni Obsidian'ga saqla».",
        reply_markup=MAIN_KEYBOARD,
    )


async def handle_voice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Ovozli xabar yuborilganda: matnga aylantirib (Whisper), oddiy matn kabi
    ishlaydi - ya'ni ovoz bilan laptopni boshqarish mumkin."""
    user_id = update.effective_user.id
    if not _allowed(user_id):
        return

    voice = update.message.voice or update.message.audio
    if voice is None:
        return
    tg_file = await context.bot.get_file(voice.file_id)
    suffix = ".oga" if update.message.voice else (Path(voice.file_name or "audio.mp3").suffix or ".mp3")
    path = _incoming_dir() / f"voice_{int(time.time() * 1000)}{suffix}"
    await tg_file.download_to_drive(str(path))

    stop = asyncio.Event()
    typing_task = asyncio.create_task(
        _keep_typing(update.effective_chat.id, context, stop)
    )
    try:
        text = await asyncio.to_thread(voice_ops.transcribe, str(path))
    finally:
        stop.set()
        typing_task.cancel()

    if not text or text.startswith("Xato"):
        await _send_text(
            update.effective_message, f"🎤 {text}", reply_markup=MAIN_KEYBOARD
        )
        return

    await _send_text(
        update.effective_message,
        f"🎤 Aytganing: «{text.strip()[:200]}»",
        reply_markup=None,
    )
    # Matnni oddiy xabar kabi orchestrator'ga beramiz
    await _run_orchestrator(update, context, text.strip())


def _stop_cam_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("⏹ To'xtatish", callback_data="cam_stop")]]
    )


async def realtime_cam_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not _allowed(user_id):
        return

    if _active_camera_streams.get(user_id):
        await update.message.reply_text(
            "🎥 Real Time Cam allaqachon ishlayapti. To'xtatish uchun pastdagi tugmani bos."
        )
        return

    try:
        loop = asyncio.get_event_loop()
        first_frame = await loop.run_in_executor(None, camera_ops.capture_camera_frame)
    except Exception as e:
        await update.message.reply_text(f"⚠️ Kamerani ochib bo'lmadi: {e}", reply_markup=MAIN_KEYBOARD)
        return

    with open(first_frame, "rb") as f:
        msg = await update.message.reply_photo(
            photo=f,
            caption="🎥 Real Time Cam ishga tushdi...",
            reply_markup=_stop_cam_keyboard(),
        )

    _active_camera_streams[user_id] = True
    asyncio.create_task(_run_camera_stream(user_id, msg.chat_id, msg.message_id, context))


async def _run_camera_stream(user_id: int, chat_id: int, message_id: int, context: ContextTypes.DEFAULT_TYPE):
    loop = asyncio.get_event_loop()
    interval = config.camera_stream_interval
    while _active_camera_streams.get(user_id):
        try:
            frame_path = await loop.run_in_executor(None, camera_ops.capture_camera_frame)
            with open(frame_path, "rb") as f:
                await context.bot.edit_message_media(
                    chat_id=chat_id,
                    message_id=message_id,
                    media=InputMediaPhoto(f, caption="🎥 Real Time Cam — jonli"),
                    reply_markup=_stop_cam_keyboard(),
                )
        except Exception as e:
            _active_camera_streams[user_id] = False
            try:
                await context.bot.send_message(chat_id=chat_id, text=f"⚠️ Real Time Cam to'xtadi: {e}")
            except Exception:
                pass
            break
        await asyncio.sleep(interval)


async def stop_camera_stream(user_id: int) -> bool:
    was_active = _active_camera_streams.get(user_id, False)
    _active_camera_streams[user_id] = False
    return was_active



async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id

    if not _allowed(user_id):
        await update.message.reply_text(
            f"Bu bot faqat egasiga xizmat qiladi. Sening Telegram ID'ing: {user_id}\n"
            f"Buni .env faylidagi ALLOWED_USER_IDS ga qo'shing."
        )
        return

    text = update.message.text

    # Vaqt kutilayotgan bo'lsa-yu foydalanuvchi menyu tugmasini bossa -
    # rejalashtirish bekor qilinadi va tugma odatdagi yo'lidan yuradi.
    _menu_labels = {
        MENU_BUTTON, SCREENSHOT_BUTTON, ANALYZE_SCREEN_BUTTON, REALTIME_CAM_BUTTON,
        CAM_VIDEO_BUTTON, APPS_BUTTON, POWER_BUTTON, STATS_BUTTON, STATUS_BUTTON,
        DEV_BUTTON, HELP_BUTTON, MUSIC_BUTTON, USERBOT_BUTTON,
    }
    if context.user_data.get(_PENDING_SLEEP_KEY) and text.strip() in _menu_labels:
        context.user_data.pop(_PENDING_SLEEP_KEY, None)
    if context.user_data.get(_PENDING_MUSIC_KEY) and text.strip() in _menu_labels:
        context.user_data.pop(_PENDING_MUSIC_KEY, None)
    if text.strip() in _menu_labels:
        context.user_data.pop(userbot_menu.STATE_KEY, None)

    # Userbot oqimi: telefon / kod / 2FA parol / chat ID kutilmoqda.
    # Kod va parol LLM'ga yuborilmaydi va o'qilgach o'chiriladi.
    if await userbot_menu.handle_pending(update, context, text):
        return

    if text == USERBOT_BUTTON:
        await userbot_menu.userbot_command(update, context)
        return

    if text == MENU_BUTTON:
        await menu_command(update, context)
        return
    if text == SCREENSHOT_BUTTON:
        await screenshot_command(update, context)
        return
    if text == ANALYZE_SCREEN_BUTTON:
        await analyze_screen_command(update, context)
        return
    if text == REALTIME_CAM_BUTTON:
        await realtime_cam_command(update, context)
        return
    if text == CAM_VIDEO_BUTTON:
        await cam_video_command(update, context)
        return
    if text == APPS_BUTTON:
        await apps_command(update, context)
        return
    if text == POWER_BUTTON:
        await power_command(update, context)
        return
    if text == STATS_BUTTON:
        await stats_command(update, context)
        return
    if text == STATUS_BUTTON:
        await status_command(update, context)
        return
    if text == HELP_BUTTON:
        await help_command(update, context)
        return
    if text == DEV_BUTTON:
        await dev_help_command(update, context)
        return
    if text == MUSIC_BUTTON:
        await music_command(update, context)
        return

    # Musiqa oqimi: qo'shiq nomi / raqam / fayl yo'li kutilmoqda. LLM'ga
    # yuborilmaydi - «2» yoki «Sevara» kabi qisqa javobni model boshqa
    # ma'noda tushunishi mumkin.
    pending_music = context.user_data.get(_PENDING_MUSIC_KEY)
    if pending_music and await _handle_music_pending(update, context, pending_music, text):
        return

    # Rejalashtirilgan uyqu: keyingi matn - vaqt. LLM'ga yuborilmaydi, chunki
    # «22:30» kabi qisqa javobni model boshqa ma'noda tushunishi mumkin.
    pending_kind = context.user_data.get(_PENDING_SLEEP_KEY)
    if pending_kind:
        if text.strip().lower() in _SLEEP_CANCEL_WORDS:
            context.user_data.pop(_PENDING_SLEEP_KEY, None)
            await update.message.reply_text(
                "Bekor qilindi - uyqu rejasiga vaqt kiritilmadi.",
                reply_markup=_power_keyboard(),
            )
            return
        when = sleep_plan.parse_time_input(text)
        if not when:
            await update.message.reply_text(
                "⚠️ Vaqtni tushunmadim. Qayta yozing: «22:30», «+45», «2 soat» "
                "yoki «ertaga 06:45» (bekor: «yo'q»)."
            )
            return
        context.user_data.pop(_PENDING_SLEEP_KEY, None)
        result = await sleep_plan.set_plan(
            context.bot, pending_kind, when, update.effective_chat.id
        )
        await _send_text(
            update.message, result, reply_markup=_power_keyboard(), parse_mode=None
        )
        return

    # Oxirgi rasm xotirada bo'lsa, savol o'sha rasmga tayanib javob oladi
    # (reja 5.2). True bo'lsa oddiy LLM zanjiri ishlamaydi.
    if await image_explainer.handle_followup(update, context, text):
        return

    # Asosiy yo'l: LLM + tool'lar (event loop'ni bloklamaydi)
    await _run_orchestrator(update, context, text)


# Quvvat menyusi tugmalari -> tool nomlari
_POWER_ACTIONS = {
    "pw_sleep": "sleep_system",
    "pw_lock": "lock_workstation",
    "pw_hibernate": "hibernate_system",
    "pw_logoff": "logoff_system",
}

# Quvvat menyusi uyg'onish (wake) tugmalari -> (power_ops action, tasdiq kerakmi)
_POWER_WAKE_ACTIONS = {
    "pw_wake_plan": ("wake_plan", False),
    "pw_wake_caps": ("wake_capabilities", False),
    "pw_wake_test": ("wake_schedule", True),
    "pw_wake_timers": ("enable_wake_timers", True),
    "pw_wake_cancel": ("wake_cancel", True),
}

# Rejalashtirilgan uyqu: tugmani bosgandan keyin foydalanuvchining KEYINGI
# matn xabari vaqt sifatida qabul qilinadi (LLM'ga kirmaydi).
_PENDING_SLEEP_KEY = "pending_sleep_plan_kind"
_SLEEP_PLAN_KINDS = {"pw_sleep_plan": "sleep", "pw_hibernate_plan": "hibernate"}
_SLEEP_CANCEL_WORDS = {"bekor", "yo'q", "y'q", "cancel", "chek", "lop"}
_SLEEP_PLAN_PROMPT = (
    "⏰ Uyqu vaqtini yozing (bir martalik reja):\n"
    "• «22:30» - bugungi soat (o'tib bo'lsa ertaga)\n"
    "• «+45» yoki «45 daqiqa» - shuncha daqiqadan so'ng\n"
    "• «2 soat» - ikki soatdan so'ng\n"
    "• «ertaga 06:45»\n\n"
    "Bekor qilish: «yo'q» yoki «bekor»."
)


def _confirm_keyboard(confirmation_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("✅ Ha", callback_data=f"cf_ok:{confirmation_id}"),
                InlineKeyboardButton("❌ Yo'q", callback_data=f"cf_no:{confirmation_id}"),
            ]
        ]
    )


async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id
    if not _allowed(user_id):
        await query.answer()
        return
    await query.answer()
    data = query.data

    if data.startswith("cf_"):
        action, confirmation_id = data.split(":", 1)
        approved = action == "cf_ok"
        # confirm_action ichida LLM ham ishlashi mumkin - thread'da bajariladi
        stop = asyncio.Event()
        typing_task = asyncio.create_task(
            _keep_typing(query.message.chat_id, context, stop)
        )
        try:
            result_text = await asyncio.to_thread(
                orchestrator.confirm_action, user_id, confirmation_id, approved
            )
        finally:
            stop.set()
            typing_task.cancel()
        try:
            await query.edit_message_text(result_text)
        except Exception:
            # edit_message_text 4096 limitiga tushishi yoki markdown xatosi mumkin
            await _send_text(query.message, result_text, reply_markup=MAIN_KEYBOARD, parse_mode=None)
        return

    if data.startswith("camvid_"):
        try:
            duration = int(data.split("_", 1)[1])
        except ValueError:
            duration = 5
        await _send_camera_video(query, duration)
        return

    if data == "cam_stop":
        was_active = await stop_camera_stream(user_id)
        if was_active:
            try:
                await query.edit_message_caption(caption="⏹ Real Time Cam to'xtatildi.")
            except Exception:
                await query.message.reply_text("⏹ Real Time Cam to'xtatildi.", reply_markup=MAIN_KEYBOARD)
        else:
            await query.message.reply_text("Real Time Cam allaqachon o'chiq.", reply_markup=MAIN_KEYBOARD)
        return

    # Quvvat menyusi: xavfli amallar to'g'ridan-to'g'ri tasdiq so'raydi (LLM'siz,
    # ishonchli va tez). Tasdiqlanganda confirm_action bajaradi.
    if data in _POWER_ACTIONS:
        tool_name = _POWER_ACTIONS[data]
        confirmation_id = safety.create_pending_confirmation(user_id, tool_name, {})
        pretty = {
            "sleep_system": "⏾ uyqu rejimi (sleep)",
            "lock_workstation": "🔒 ekran bloklash (lock)",
            "hibernate_system": "🌙 hibernate",
            "logoff_system": "🚪 sessiyadan chiqish (logoff)",
        }[tool_name]
        await query.message.reply_text(
            f"⚠️ Amalni tasdiqla: {pretty}",
            reply_markup=_confirm_keyboard(confirmation_id),
        )
        return

    if data == "pw_cancel_shutdown":
        # Bu amal xavfli emas - to'g'ridan-to'g'ri bajariladi
        result = await asyncio.to_thread(execute_tool, "cancel_shutdown", {}, user_id)
        await query.message.reply_text(result, reply_markup=MAIN_KEYBOARD)
        return

    # Rejalashtirilgan uyqu: tugma vaqt so'raydi (keyingi matn handle_text'da).
    if data in _SLEEP_PLAN_KINDS:
        context.user_data[_PENDING_SLEEP_KEY] = _SLEEP_PLAN_KINDS[data]
        note = "" if not sleep_plan.current_plan() else "\n\n" + sleep_plan.plan_text()
        await query.message.reply_text(_SLEEP_PLAN_PROMPT + note)
        return

    if data == "pw_sleep_cancel":
        context.user_data.pop(_PENDING_SLEEP_KEY, None)
        result = sleep_plan.cancel_plan()
        await _send_text(
            query.message, result, reply_markup=_power_keyboard(), parse_mode=None
        )
        return

    # Uyg'onish (wake) bo'limi: o'qish amallari darhol, yozuvchi amallar tasdiq bilan.
    if data in _POWER_WAKE_ACTIONS:
        action, needs_confirm = _POWER_WAKE_ACTIONS[data]
        arguments: dict = {"action": action}
        if action == "wake_schedule":
            arguments.update({"time": "+5m", "mode": "once"})
        if needs_confirm:
            confirmation_id = safety.create_pending_confirmation(
                user_id, "power_ops", arguments
            )
            await query.message.reply_text(
                f"⚠️ Amalni tasdiqla: power_ops → {action}",
                reply_markup=_confirm_keyboard(confirmation_id),
            )
            return
        result = await asyncio.to_thread(execute_tool, "power_ops", arguments, user_id)
        await _send_text(query.message, result, reply_markup=_power_keyboard(), parse_mode=None)
        return

    # Musiqa menyusi tugmalari (🎵) - to'g'ridan-to'g'ri music_ops.
    if data.startswith("mu_"):
        await _handle_music_callback(update, context, query, data)
        return

    _APP_QUICK = {
        "app_open_chrome": "Chrome brauzerini och",
        "app_open_notepad": "Notepad ni och",
        "app_open_explorer": "File Explorer ni och",
        "app_open_code": "VS Code ni och",
        "app_list_running": "Hozir ishlayotgan dasturlarni ko'rsat",
    }
    if data in _APP_QUICK:
        await _run_orchestrator(update, context, _APP_QUICK[data])
        return

    if data == "menu_back":
        await query.message.reply_text("Asosiy menyu", reply_markup=MAIN_KEYBOARD)
        return


# ---- Vaqtinchalik aloqa xatolarini saralash ----
# WiFi/tarmoq uzilganda PTB httpx xatolarini NetworkError/TimedOut ko'magida
# (yoki raw httpx.TransportError) chiqaradi. Bular dastur xatosi EMAS.
TRANSIENT_LOG_GAP = 60.0      # sekund - bir xil shovqinni yozish oralig'i
_last_transient_at = 0.0
_TRANSIENT_TYPES: tuple | None = None


def _transient_types() -> tuple:
    global _TRANSIENT_TYPES
    if _TRANSIENT_TYPES is None:
        types: list = [NetworkError, TimedOut, Conflict, RetryAfter]
        try:
            import httpx
            types.append(httpx.TransportError)
        except ImportError:      # httpx bo'lmasa ham ishlaydi
            pass
        _TRANSIENT_TYPES = tuple(types)
    return _TRANSIENT_TYPES


def is_transient_error(err: BaseException | None) -> bool:
    """Xatoda faqat aloqa/tarmoq muammosi bo'lsa True (bug bo'lsa False)."""
    if err is None:
        return False
    return isinstance(err, _transient_types())


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    """Har qanday handler ichida chiqqan kutilmagan xatoni jurnalga yozadi va
    botni yiqitmaydi. Bo'lmasa xato faqat konsolda ko'rinib, foydalanuvchi
    hech qanday javob olmay qolardi.

    VAQTINCHALIK aloqa xatolari (WiFi uzilganda httpx ReadError/ConnectError,
    ikki nusxali Conflict) butun traceback bilan yozilmaydi - 60s'da bir
    marta bitta WARNING qatori. Aks holda jurnal keraksiz shovqinga to'ladi.
    """
    err = getattr(context, "error", None)
    global _last_transient_at
    if is_transient_error(err):
        now = time.time()
        if now - _last_transient_at >= TRANSIENT_LOG_GAP:
            _last_transient_at = now
            logger.warning(
                "Aloqa uzildi (vaqtinchalik, %s): %s",
                type(err).__name__, str(err)[:160],
            )
        return  # javob ham yuborib bo'lmaydi - urinib vaqt yo'qotmaymiz

    logger.exception("Kutilmagan xato yuz berdi", exc_info=err)
    try:
        if isinstance(update, Update) and update.effective_message:
            await update.effective_message.reply_text(
                "⚠️ Kutilmagan ichki xato yuz berdi. Jurnalga yozildi (memory/bot.log), "
                "iltimos qayta urinib ko'ring."
            )
    except Exception:
        pass


async def _start_userbot(application: Application) -> None:
    """Bazada ulangan akkaunt bo'lsa userbotni avtomatik ishga tushiradi (9.3)."""
    if not config.userbot_available or not config.owner_id:
        return
    if userbot_store.get_account_public(config.owner_id) is None:
        return

    loop = asyncio.get_running_loop()
    bot = application.bot

    def _notify(owner_id: int, text: str):
        loop.call_soon_threadsafe(
            lambda: asyncio.create_task(bot.send_message(chat_id=owner_id, text=text))
        )

    userbot_manager.set_notifier(_notify)
    try:
        if await asyncio.to_thread(userbot_manager.start, config.owner_id):
            logger.info("Userbot avtomatik ishga tushdi")
    except Exception as e:
        logger.error("Userbot avtomatik ishga tushmadi: %s", e)


async def _post_init(application: Application) -> None:
    """Bot ishga tushganda saqlangan uyqu rejasini va userbotni tiklaydi."""
    await sleep_plan.restore(application.bot)
    await _start_userbot(application)


def build_app() -> Application:
    # Ma'lumotlar bazasini bir marta tayyorlaymiz (jadvallar, indeks, WAL)
    memory_db.init_db()
    userbot_store.init_db()

    app = (
        Application.builder()
        .token(config.telegram_token)
        .post_init(_post_init)
        .build()
    )
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("menu", menu_command))
    app.add_handler(CommandHandler("screenshot", screenshot_command))
    app.add_handler(CommandHandler("realtimecam", realtime_cam_command))
    app.add_handler(CommandHandler("video", cam_video_command))
    app.add_handler(CommandHandler("power", power_command))
    app.add_handler(CommandHandler("music", music_command))
    app.add_handler(CommandHandler("stats", stats_command))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("dev", dev_help_command))
    app.add_handler(CommandHandler("status", status_command))
    app.add_handler(CommandHandler("router", router_command))
    app.add_handler(CommandHandler("devices", devices_command))
    app.add_handler(CommandHandler("use", use_command))
    app.add_handler(CommandHandler("local", local_command))
    # Fayl brauzeri (/pwd /ls /cd /get /find). Matn handler'idan OLDIN
    # ro'yxatga olinadi - aks holda buyruqlar LLM router'iga tushib ketadi.
    file_browser.register(app)
    # Rasm tushuntirish: foto va rasm-hujjat (reja 8.3). Matn handler'idan
    # OLDIN ulanadi - shunda foto matnli AI zanjiriga tushib ketmaydi.
    image_explainer.register(app)
    # Userbot sozlamalari (/userbot, /sozlamalar va ub_* tugmalari).
    userbot_menu.register(app)
    # Matn, hujjat va ovoz - barchasi qabul qilinadi
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    app.add_handler(MessageHandler(filters.VOICE | filters.AUDIO, handle_voice))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_document))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_error_handler(error_handler)
    return app
