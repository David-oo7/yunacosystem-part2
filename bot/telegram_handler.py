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
)
from telegram.error import BadRequest, Conflict, NetworkError, RetryAfter, TimedOut
from telegram.ext import (
    Application,
    ApplicationHandlerStop,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    TypeHandler,
    filters,
)

from core.config import config
from core import orchestrator, safety, lock_request
# Vositalar: lokal registry YOKI laptop agent (cloud). Windows tool modullari
# faqat kerak bo'lganda yuklanadi - shu tufayli bu fayl Linux'da ham ochiladi.
from core.tool_bridge import execute as execute_tool


def _tool_module(name: str):
    """Windows tool modulini kech yuklaydi (cloud'da bunday modul yo'q)."""
    from importlib import import_module

    return import_module(f"tools.{name}")


def _local_only_message(action: str, exc: Exception) -> str:
    """Cloud rejimda kompyuterga bog'liq amal bajarilmasa - tushunarli javob."""
    if isinstance(exc, ImportError) and config.agent_bridge:
        return (
            f"⚠️ «{action}» kompyuterda bajariladi va faylni Telegram'ga yuboradi. "
            "Bot hozir cloud'da ishlayapti, shuning uchun bu tugma ishlamaydi.\n"
            "AI orqali so'rang yoki botni kompyuterda ishga tushiring."
        )
    return f"⚠️ {action} bajarilmadi: {exc}"
from memory import db as memory_db
from bot import file_browser, image_explainer, sleep_plan, userbot_menu
from userbot import manager as userbot_manager, store as userbot_store

MENU_BUTTON = "📋 Menyu"
SCREENSHOT_BUTTON = "📸 Skrinshot"
ANALYZE_SCREEN_BUTTON = "🔍 Ekranni tahlil qil"
CAM_VIDEO_BUTTON = "🎬 Kameradan video"
APPS_BUTTON = "📱 Dasturlar"
POWER_BUTTON = "⏻ Quvvat"
STATS_BUTTON = "📊 Tizim holati"
STATUS_BUTTON = "ℹ️ Holat"
HELP_BUTTON = "❓ Yordam"
MUSIC_BUTTON = "🎵 Musiqa"
USERBOT_BUTTON = "👤 Userbot"

MAIN_KEYBOARD = ReplyKeyboardMarkup(
    [
        [KeyboardButton(MENU_BUTTON), KeyboardButton(USERBOT_BUTTON)],
        [KeyboardButton(SCREENSHOT_BUTTON), KeyboardButton(ANALYZE_SCREEN_BUTTON)],
        [KeyboardButton(CAM_VIDEO_BUTTON), KeyboardButton(MUSIC_BUTTON)],
        [KeyboardButton(STATS_BUTTON), KeyboardButton(POWER_BUTTON)],
        [KeyboardButton(APPS_BUTTON), KeyboardButton(STATUS_BUTTON)],
        [KeyboardButton(HELP_BUTTON)],
    ],
    resize_keyboard=True,
)

TELEGRAM_TEXT_LIMIT = 4096

logger = logging.getLogger(__name__)

# user_id -> True/False: real-time kamera oqimi hozir faolmi

def _allowed(user_id: int) -> bool:
    if not config.allowed_user_ids:
        return False
    return user_id in config.allowed_user_ids


def _model_label() -> str:
    """Joriy provider+modelning qisqa nomi (foydalanuvchiga ko'rsatish uchun)."""
    provider = config.active_provider
    if provider == "groq":
        model = config.groq_model
    else:
        model = config.openrouter_model
    # Legacy Markdown'da "_" italic boshlaydi: "yuna_backend" xabarni buzadi.
    # Nomni bo'sh joy bilan ko'rsatamiz (kod ichidagi model xavfsiz).
    return f"{provider.replace('_', ' ').capitalize()} (`{model}`)"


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
        await _send_text(message, result.text, reply_markup=keyboard, parse_mode="Markdown")
        if result.files:
            await _send_files(update, result.files)
        return
    await _send_text(message, result.text or "(bo'sh javob)", reply_markup=MAIN_KEYBOARD)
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
    await _send_text(
        update.message,
        "Salom, Doston! Men sening shaxsiy AI agentingman 🤖\n\n"
        "Men bilan **oddiygina yoz** — buyruq shart emas.\n"
        "Masalan:\n"
        "• «salom, qalaysan?»\n"
        "• «Chrome ni och»\n"
        "• «D diskdagi report.pdf ni top»\n"
        "• «C dagi Desktop papkasini ko'rsat»\n"
        "• «ekranda nima bor?»\n"
        "• «ertaga 7:30 da uyg'onib, botni ishga tushir»\n"
        "• «loyihani ko'rsat» / «fayllarni top»\n\n"
        f"Model: {_model_label()}\n"
        "Pastdagi tugmalardan ham foydalanishing mumkin.",
        reply_markup=MAIN_KEYBOARD,
        parse_mode="Markdown",
    )


async def menu_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not _allowed(user_id):
        return
    await _send_text(
        update.message,
        f"⚙️ **Sozlamalar**\n"
        f"Model: {_model_label()}\n\n"
        f"Ovozli javob o'chirilgan. Faqat matn orqali yozing.\n\n"
        f"👤 Userbot — shaxsiy akkauntni ulash, javoblar va chat qoidalari.",
        reply_markup=MAIN_KEYBOARD,
        parse_mode="Markdown",
    )


async def screenshot_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _allowed(update.effective_user.id):
        return
    await update.message.reply_text("📸 Skrinshot olinmoqda...")
    try:
        path = _tool_module("screenshot_ops").capture_screenshot()
        await update.message.reply_photo(
            photo=open(path, "rb"), reply_markup=MAIN_KEYBOARD
        )
    except Exception as exc:  # noqa: BLE001 - cloud/nosozlik: bot yiqilmasin
        await update.message.reply_text(
            _local_only_message("Skrinshot", exc), reply_markup=MAIN_KEYBOARD
        )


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
    server_status = ""
    try:
        server_status = userbot_menu.status_text()
    except Exception:  # noqa: BLE001 - holat olinmasa bot yiqilmasin
        logger.exception("Server holatini olib bo'lmadi")
    await _send_text(
        update.message,
        f"ℹ️ **Agent holati**\n\n"
        f"• Model: {_model_label()}\n"
        f"• Ovozli javob: o'chiq\n\n{server_status}",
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
        "• /cd — Ish stoli (faqat ish stolidagi fayllar) · /cd «nom|raqam|..» — papkaga kirish\n"
        "• /get «nom|raqam» — faylni shu chatga yuborish (49 MB gacha)\n"
        "• /find «so'z» — hozirgi papka ichidan nom bo'yicha qidirish\n"
        "• Faqat FILE_ROOTS dagi papkalar; .env, kalitlar va sessiyalar yuborilmaydi.\n\n"
        "**Tugmalar:**\n"
        "📋 Menyu — sozlamalar\n"
        "📸 Skrinshot — tezkor skrinshot\n"
        "🔍 Ekranni tahlil qil — ekranni AI bilan tahlil qilish\n"
        "🎬 Kameradan video — kameradan 5 yoki 15 soniyalik video olish\n"
        "📊 Tizim holati — CPU/RAM/disk/batareya\n"
        "⏻ Quvvat — sleep/lock/hibernate + uyg'onish (wake) rejasi\n"
        "📱 Dasturlar — tezkor dastur ochish\n"
        "🎵 Musiqa — YouTube'dan qo'shiq topib ijro etish, lokal kutubxona\n"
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
        camera_ops = _tool_module("camera_ops")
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
                InlineKeyboardButton("🔓 Qulfni och", callback_data="pw_unlock"),
            ],
            [
                InlineKeyboardButton("🖥 Win qulfi", callback_data="pw_win_lock"),
                InlineKeyboardButton("🔑 Qulf paroli", callback_data="pw_passcode"),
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
    "• 🔒 Bloklash (lock) - LOYIHA qulfini yoqadi (Windows qulfi emas)\n"
    "• 🖥 Win qulfi - Windows qulfi (Win+L), tizim paroli bilan ochiladi.\n"
    "  Avval tasdiq so'raydi. Ochish botdan emas, Windows paroli bilan\n"
    "• 🔑 Qulf paroli - loyiha qulfining parolini o'zgartiradi (/passcode)\n"
    "• 🔓 Qulfni och - loyiha parolini so'raydi, to'g'ri bo'lsa ochadi.\n"
    "  «qulfni och» deb yozsangiz ham bo'ladi\n"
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


# Loyiha qulfi: botdan qulflash va parol bilan ochish.
UNLOCK_WORDS = {
    "qulfni och", "qulfni ochish", "qulf och", "qulfni ochib yubor",
    "ekran qulfini och", "unlock",
}
# «Kompyuterni qulfla» - LOYIHA qulfi (LLM'siz ham ishlaydi).
LOCK_WORDS = {
    "kompyuterni qulfla", "kompyuterni qulflash", "kompyuterni qulfga sol",
    "laptopni qulfla", "loyihani qulfla", "loyiha qulfini yoq",
    "qulfni yoq", "qulfla", "lock",
}
_PENDING_UNLOCK_KEY = "pending_unlock_password"
UNLOCK_PROMPT = (
    "🔐 Qulfni ochish uchun loyiha parolini yozing (COMPANION_PASSCODE).\n"
    "Bekor qilish: «bekor»."
)


def _request_unlock() -> str:
    """Parol tekshirilgandan keyin ochish so'rovini yozadi."""
    try:
        lock_request.request_unlock()
    except OSError as exc:
        return f"⚠️ Ochish so'rovini yozib bo'lmadi: {exc}"
    return "🔓 Qulf ochilmoqda. Ekran 1-2 soniyada bo'shaydi."


def _unlock_prompt(context) -> str:
    """Parol so'raydi. Parol o'rnatilmagan bo'lsa - darhol ochadi."""
    if not lock_request.passcode():
        return _request_unlock()
    context.user_data[_PENDING_UNLOCK_KEY] = True
    return UNLOCK_PROMPT


async def unlock_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _allowed(update.effective_user.id):
        return
    await update.message.reply_text(
        _unlock_prompt(context), reply_markup=_power_keyboard()
    )


_PENDING_PASSCODE_KEY = "pending_passcode_change"
PASSCODE_PROMPT = (
    "🔑 Yangi qulf parolini yozing (3-64 belgi).\n"
    "Parol yuborilgach xabar chatdan o'chiriladi.\n"
    "Bekor qilish: «bekor»."
)


def _ask_passcode(context) -> str:
    """Yangi qulf parolini so'raydi."""
    context.user_data[_PENDING_PASSCODE_KEY] = True
    return PASSCODE_PROMPT


def _take_pending(context, key: str) -> bool:
    """Kutilayotgan matn turi bo'lsa True; holat darhol tozalanadi."""
    if not context.user_data.get(key):
        return False
    context.user_data.pop(key, None)
    return True


async def _drop_secret_message(update) -> None:
    """Tarkibida parol bo'lgan xabarni chatdan o'chiradi (imkon bo'lsa)."""
    try:
        await update.message.delete()
    except Exception:
        pass


def _is_cancel(text: str) -> bool:
    return text.strip().lower() in _SLEEP_CANCEL_WORDS


async def _handle_passcode_change(update, context, text: str) -> bool:
    """Yangi parol kutilmoqda: `.env` ga yoziladi, xabar o'chiriladi."""
    if not _take_pending(context, _PENDING_PASSCODE_KEY):
        return False
    await _drop_secret_message(update)
    reply = (
        "Bekor qilindi - parol o'zgarmadi."
        if _is_cancel(text)
        else lock_request.set_passcode(text)
    )
    await update.message.reply_text(reply, reply_markup=MAIN_KEYBOARD)
    return True


async def passcode_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _allowed(update.effective_user.id):
        return
    await update.message.reply_text(
        _ask_passcode(context), reply_markup=_power_keyboard()
    )


async def _handle_unlock_password(update, context, text: str) -> bool:
    """Qulf paroli kutilmoqda: to'g'ri bo'lsa qulf ochiladi.

    True - xabar shu yerda ishlatildi (LLM'ga yuborilmaydi).
    """
    if not _take_pending(context, _PENDING_UNLOCK_KEY):
        return False
    await _drop_secret_message(update)
    if _is_cancel(text):
        reply = "Bekor qilindi - qulf ochilmadi."
    elif lock_request.check_passcode(text):
        reply = _request_unlock()
    else:
        reply = "❌ Parol noto'g'ri. Qulf ochilmadi."
    await update.message.reply_text(reply, reply_markup=MAIN_KEYBOARD)
    return True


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
        items = _tool_module("music_ops").results_for(user_id)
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
        files = _tool_module("music_ops").library_files(stripped)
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
            reply_markup=_music_library_keyboard(_tool_module("music_ops").library_files()),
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
        voice_ops = _tool_module("voice_ops")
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
        MENU_BUTTON, SCREENSHOT_BUTTON, ANALYZE_SCREEN_BUTTON,
        CAM_VIDEO_BUTTON, APPS_BUTTON, POWER_BUTTON, STATS_BUTTON, STATUS_BUTTON,
        HELP_BUTTON, MUSIC_BUTTON, USERBOT_BUTTON,
    }
    if text.strip() in _menu_labels:
        for key in (
            _PENDING_SLEEP_KEY,
            _PENDING_MUSIC_KEY,
            _PENDING_UNLOCK_KEY,
            _PENDING_PASSCODE_KEY,
            userbot_menu.STATE_KEY,
        ):
            context.user_data.pop(key, None)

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
    if text == MUSIC_BUTTON:
        await music_command(update, context)
        return

    # Yangi qulf paroli kutilmoqda: xabar o'chiriladi, LLM'ga ketmaydi.
    if await _handle_passcode_change(update, context, text):
        return

    # Qulf paroli kutilmoqda: parol LLM'ga yuborilmaydi.
    if await _handle_unlock_password(update, context, text):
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

    # «Kompyuterni qulfla» -> loyiha qulfi (Windows qulfi emas).
    if text.strip().lower().rstrip("!.") in LOCK_WORDS:
        await update.message.reply_text(
            lock_request.lock_project(), reply_markup=MAIN_KEYBOARD
        )
        return

    # Loyiha qulfini masofadan ochish: avval parol, keyin ochish.
    if text.strip().lower().rstrip("!.") in UNLOCK_WORDS:
        await update.message.reply_text(
            _unlock_prompt(context), reply_markup=MAIN_KEYBOARD
        )
        return

    # Asosiy yo'l: LLM + tool'lar (event loop'ni bloklamaydi)
    await _run_orchestrator(update, context, text)


# Quvvat menyusi tugmalari -> tool nomlari
_POWER_ACTIONS = {
    "pw_sleep": ("sleep", "⏾ uyqu rejimi (sleep)"),
    "pw_hibernate": ("hibernate", "🌙 hibernate"),
    "pw_logoff": ("logoff", "🚪 sessiyadan chiqish (logoff)"),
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

    # Loyiha qulfi: qulflash va parol bilan ochish (tasdiq so'ramaydi).
    if data == "pw_win_lock":
        # Windows qulfi tavsirli - avval tasdiq so'raymiz.
        confirmation_id = safety.create_pending_confirmation(
            user_id, "power_ops", {"action": "win_lock"}
        )
        await query.message.reply_text(
            "⚠️ Windows qulfi (Win+L) yoqilsinmi?\n"
            "U faqat Windows paroli bilan ochiladi - botdan ochilmaydi.",
            reply_markup=_confirm_keyboard(confirmation_id),
        )
        return

    if data == "pw_passcode":
        await query.message.reply_text(
            _ask_passcode(context), reply_markup=_power_keyboard()
        )
        return

    if data == "pw_lock":
        await query.message.reply_text(
            lock_request.lock_project(), reply_markup=_power_keyboard()
        )
        return

    if data == "pw_unlock":
        await query.message.reply_text(
            _unlock_prompt(context), reply_markup=_power_keyboard()
        )
        return

    # Quvvat menyusi: xavfli amallar to'g'ridan-to'g'ri tasdiq so'raydi (LLM'siz,
    # ishonchli va tez). Tasdiqlanganda confirm_action bajaradi.
    if data in _POWER_ACTIONS:
        action, pretty = _POWER_ACTIONS[data]
        confirmation_id = safety.create_pending_confirmation(
            user_id, "power_ops", {"action": action}
        )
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
    # PTB'da BadRequest NetworkError'dan meros oladi, lekin bu tarmoq xatosi
    # emas: Telegram so'rovni rad etdi (masalan, Markdown formati buzuq).
    # Buni "aloqa uzildi" deb yashirmaslik kerak.
    if isinstance(err, BadRequest):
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
    if isinstance(err, BadRequest):
        logger.warning("Telegram so'rovni rad etdi (BadRequest): %s", str(err)[:200])
        return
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
            # Egasi uchun qisqa sabab ham ko'rsatiladi (to'liq traceback jurnalda).
            detail = ""
            if err is not None and _allowed(update.effective_user.id if update.effective_user else 0):
                detail = f"\n\nSabab: {type(err).__name__}: {str(err)[:300]}"
            await update.effective_message.reply_text(
                "⚠️ Kutilmagan ichki xato yuz berdi. Qayta urinib ko'ring." + detail
            )
    except Exception:
        pass


async def _start_userbot(application: Application) -> None:
    """Bazada ulangan akkaunt bo'lsa userbotni avtomatik ishga tushiradi (9.3)."""
    if not config.userbot_available or not config.owner_id:
        return

    # Cloud'da disk efemer: sessiya Supabase'dan tiklanadi. Aks holda lokal baza
    # bo'sh bo'lib, ulangan akkaunt "yo'q" deb hisoblanadi.
    if config.userbot_remote_store:
        from userbot import remote_store

        try:
            restored = await asyncio.to_thread(
                remote_store.restore, config.owner_id
            )
            logger.info(
                "Supabase sessiyasi: %s",
                "tiklandi" if restored else "topilmadi",
            )
        except Exception:
            logger.exception("Sessiyani Supabase'dan tiklab bo'lmadi")

    if userbot_store.get_account_public(config.owner_id) is None:
        logger.info("Userbot: akkaunt ulanmagan (/userbot orqali ulanadi)")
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
            if config.userbot_remote_store:
                from userbot import remote_store

                await asyncio.to_thread(remote_store.start_autosync, config.owner_id)
    except Exception as e:
        logger.error("Userbot avtomatik ishga tushmadi: %s", e)


async def _post_init(application: Application) -> None:
    """Bot ishga tushganda saqlangan uyqu rejasini va userbotni tiklaydi."""
    await sleep_plan.restore(application.bot)
    await _start_userbot(application)


async def _locked_gate(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Kompanion ekran qulfi ochiq bo'lsa barcha buyruqlarni to'xtatadi.

    Faqat qulfni ochish oqimi (/unlock, «qulfni och» va uning paroli) o'tadi.
    """
    if not lock_request.screen_locked():
        return
    message = getattr(update, "message", None)
    if message is not None:
        text = (message.text or "").strip().lower()
        if (
            text.startswith("/unlock")
            or text.rstrip("!.") in UNLOCK_WORDS
            or (context.user_data or {}).get(_PENDING_UNLOCK_KEY)
        ):
            return
    query = getattr(update, "callback_query", None)
    if query is not None:
        try:
            await query.answer("🔒 Ekran qulfda", show_alert=False)
        except Exception:
            pass
    target = update.effective_message
    if target is not None:
        try:
            await target.reply_text(
                lock_request.LOCKED_MESSAGE, reply_markup=MAIN_KEYBOARD
            )
        except Exception:
            pass
    raise ApplicationHandlerStop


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
    app.add_handler(TypeHandler(Update, _locked_gate), group=-1)
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("menu", menu_command))
    app.add_handler(CommandHandler("screenshot", screenshot_command))
    app.add_handler(CommandHandler("video", cam_video_command))
    app.add_handler(CommandHandler("power", power_command))
    app.add_handler(CommandHandler("unlock", unlock_command))
    app.add_handler(CommandHandler("passcode", passcode_command))
    app.add_handler(CommandHandler("music", music_command))
    app.add_handler(CommandHandler("stats", stats_command))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("status", status_command))
    app.add_handler(CommandHandler("router", router_command))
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
