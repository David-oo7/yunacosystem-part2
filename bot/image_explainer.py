"""
Rasm orqali tushuntirish (image_explainer) - RASM_TUSHUNTIRISH_REJASI.txt.

Oqim:
  1. Telegram'dan eng katta foto (yoki rasm-hujjat) baytlar ko'rinishida olinadi;
  2. xotirada ~IMAGE_MAX_SIDE px gacha kichraytiriladi (diskka yozilmaydi);
  3. izoh (caption) savol sifatida vision modelga yuboriladi;
  4. javob o'zbek tilida, reja 6-bosqich tuzilishida qaytariladi;
  5. oxirgi rasm IMAGE_MEMORY_MINUTES daqiqa eslab qolinadi - shu vaqt ichida
     matnli savol kelsa, javob o'sha rasmga tayanib beriladi.

Xavfsizlik (reja 7-bosqich):
  - rasm diskka va bazaga saqlanmaydi (faqat jarayon xotirasida);
  - loglarga faqat texnik ma'lumot yoziladi (hajm, davomiylik, xato) -
    rasm mazmuni yoki izoh matni emas;
  - faqat ALLOWED_USER_IDS dagi foydalanuvchilar ishlata oladi;
  - parol/karta raqami kabi ma'lumotlar takrorlanmasligi promptda qat'iy
    aytilgan, tibbiy/huquqiy/moliyaviy rasmlarga eslatma qo'shiladi;
  - API kalitlari faqat .env dan o'qiladi.

Router tartibi: `register(app)` matnli AI router'dan OLDIN chaqiriladi
(reja 8.3) - shunda foto matn zanjiriga tushib ketmaydi.
"""
from __future__ import annotations

import asyncio
import io
import logging
import time
from dataclasses import dataclass

from telegram import Update
from telegram.ext import ContextTypes, MessageHandler, filters

from core.config import config
from memory import db as memory_db
from providers.vision import describe

logger = logging.getLogger(__name__)

TEXT_SAFE_LIMIT = 4000
MAX_DOWNLOAD_BYTES = 20 * 1024 * 1024  # Bot API yuklab olish chegarasi
JPEG_QUALITY = 85
MAX_SUMMARY_FOR_HISTORY = 3000

# Modelga beriladigan tizim ko'rsatmasi (reja 3.4, 4.2, 6.1-6.3, 7.3-7.6).
SYSTEM_PROMPT = (
    "Sen Yuna — 22 yoshli o'zbek qiz, ochiq-oydin AI yordamchisan.\n"
    "Vazifang: foydalanuvchi yuborgan rasmda nima borligini O'ZBEK tilida "
    "qisqa va tushunarli tushuntirish.\n\n"
    "Qoidalar:\n"
    "1. Faqat rasmda haqiqatan ko'ringan narsani ayt. Ko'rinmagan narsani "
    "o'ylab topma va taxminni fakt sifatida yozma.\n"
    "2. Ishonching komil bo'lmasa: «aniq ayta olmayman, taxminan ...» deb yoz.\n"
    "3. Foydalanuvchi rasmda qizil yoki boshqa rangli doira, strelka yoki "
    "qalam bilan biror narsani belgilagan bo'lishi mumkin. Belgi bo'lsa, "
    "javob aynan shu belgilangan narsa haqida bo'lsin.\n"
    "4. Javob tuzilishi: birinchi jumla — rasmda nima borligi; keyingi 2-5 "
    "jumla — ko'rsatilgan narsa haqida asosiy ma'lumot. Oxirida savol faqat "
    "zarur bo'lsa qo'shiladi.\n"
    "5. Matnli rasm bo'lsa (skrinshot, e'lon, hujjat, xato oynasi) matnni "
    "o'qib, qisqacha mazmunini ayt va kerak bo'lsa tarjima qil.\n"
    "6. Rasmdagi parol, karta raqami, hujjat raqami yoki boshqa maxfiy "
    "ma'lumotni takrorlab yozma — faqat «rasmda maxfiy ma'lumot ko'rinmoqda» "
    "deb ayt.\n"
    "7. Boshqa odamlarning rasmi yoki shaxsiy suhbat skrinshoti bo'lsa, "
    "ehtiyotkor va hurmatli ohangda yoz.\n"
    "8. Tibbiy, huquqiy yoki moliyaviy rasm bo'lsa (tahlil natijasi, "
    "shartnoma, hisob), oxirida eslatib qo'y: «Bu taxminiy tushuntirish, "
    "mutaxassis o'rnini bosmaydi.»\n"
    "9. Ortiqcha kirish gap va umumiy gaplarsiz, to'g'ridan-to'g'ri javob ber. "
    "Javob 4096 belgidan oshmasin."
)

# Matnli savol rasmga tegishlimi? Faqat savolga o'xshash matn ushlanadi -
# aks holda «Chrome ni och» kabi buyruqlar 30 daqiqa davomida rasmga
# bog'lanib qolardi.
_FOLLOWUP_HINTS = (
    "nima",
    "qanday",
    "qancha",
    "nega",
    "nimaga",
    "kim",
    "qayer",
    "qaysi",
    "tushuntir",
    "ma'lumot ber",
    "aytib ber",
)


@dataclass
class LastImage:
    """Chat bo'yicha vaqtincha eslab qolinadigan oxirgi rasm."""

    data: bytes
    created_at: float


# user_id -> LastImage (faqat xotirada, diskka yozilmaydi)
_LAST: dict[int, LastImage] = {}


# --------------------------------------------------------------------------
# Ruxsat, vaqt va texnik log
# --------------------------------------------------------------------------


def _now() -> float:
    return time.time()


def allowed(user_id: int) -> bool:
    """Faqat ruxsat etilgan foydalanuvchilar (reja 7.5)."""
    return user_id in config.allowed_user_ids


def _log_analysis(user_id: int, size: int, caption: str, elapsed: float, ok: bool) -> None:
    """Faqat texnik ma'lumot: hajm, vaqt, xato bor-yo'qligi (reja 7.2)."""
    logger.info(
        "rasm tahlili: user=%s hajm=%dKB izoh=%s holat=%s %.1fs",
        user_id,
        max(0, size) // 1024,
        "bor" if caption else "yo'q",
        "ok" if ok else "xato",
        elapsed,
    )


# --------------------------------------------------------------------------
# Rasmni xotirada tayyorlash (reja 2.1-2.4)
# --------------------------------------------------------------------------


def prepare_image(raw: bytes, max_side: int | None = None) -> bytes:
    """Rasmni xotirada kichraytirib JPEG baytlarini qaytaradi.

    Telefonda burilib qolgan rasmlar EXIF bo'yicha to'g'rilanadi, shaffof
    PNG esa oq fon bilan JPEG'ga aylantiriladi.
    """
    from PIL import Image, ImageOps

    limit = max_side or config.image_max_side
    with Image.open(io.BytesIO(raw)) as source:
        image = ImageOps.exif_transpose(source)
        if image.mode not in ("RGB", "L"):
            if image.mode in ("RGBA", "LA", "P"):
                background = Image.new("RGB", image.size, (255, 255, 255))
                rgba = image.convert("RGBA")
                background.paste(rgba, mask=rgba.split()[-1])
                image = background
            else:
                image = image.convert("RGB")
        if max(image.size) > limit:
            image.thumbnail((limit, limit), Image.LANCZOS)
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=JPEG_QUALITY, optimize=True)
        return buffer.getvalue()


# --------------------------------------------------------------------------
# Prompt (reja 3.4, 4.1, 4.2, 5.2)
# --------------------------------------------------------------------------


def build_prompt(caption: str = "") -> str:
    question = (caption or "").strip()
    if question:
        return f"{SYSTEM_PROMPT}\n\nFoydalanuvchi savoli: {question}"
    return f"{SYSTEM_PROMPT}\n\nIzoh berilmagan — rasmni umumiy tushuntir."


def build_followup_prompt(question: str) -> str:
    return (
        f"{SYSTEM_PROMPT}\n\n"
        "Foydalanuvchi avval yuborgan rasm haqida savol berdi: "
        f"{(question or '').strip()}"
    )


def is_followup(text: str) -> bool:
    value = (text or "").strip().lower()
    if not value:
        return False
    if "?" in value:
        return True
    return any(hint in value for hint in _FOLLOWUP_HINTS)


# --------------------------------------------------------------------------
# Oxirgi rasm xotirasi (reja 5.1-5.3)
# --------------------------------------------------------------------------


def remember(user_id: int, data: bytes) -> None:
    _LAST[user_id] = LastImage(data=data, created_at=_now())


def recent(user_id: int) -> LastImage | None:
    """TTL ichidagi oxirgi rasm; muddat o'tgan bo'lsa unutiladi."""
    minutes = config.image_memory_minutes
    item = _LAST.get(user_id)
    if item is None:
        return None
    if minutes <= 0 or _now() - item.created_at > minutes * 60:
        _LAST.pop(user_id, None)
        return None
    return item


# --------------------------------------------------------------------------
# Yuborish yordamchilari
# --------------------------------------------------------------------------


def _split_text(text: str, limit: int = TEXT_SAFE_LIMIT) -> list[str]:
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


async def _send(message, text: str) -> None:
    for part in _split_text(text):
        try:
            await message.reply_text(part, parse_mode=None)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Rasm javobini yuborib bo'lmadi: %s", str(exc)[:160])
            return


async def _typing(chat_id: int, context: ContextTypes.DEFAULT_TYPE, stop: asyncio.Event):
    while not stop.is_set():
        try:
            await context.bot.send_chat_action(chat_id=chat_id, action="typing")
        except Exception:  # noqa: BLE001 - indikator muhim emas
            pass
        await asyncio.sleep(4)


# --------------------------------------------------------------------------
# Handler'lar
# --------------------------------------------------------------------------


async def _download(context: ContextTypes.DEFAULT_TYPE, file_id: str) -> bytes:
    tg_file = await context.bot.get_file(file_id)
    size = getattr(tg_file, "file_size", 0) or 0
    if size > MAX_DOWNLOAD_BYTES:
        raise ValueError(f"rasm juda katta: {size} bayt")
    data = await tg_file.download_as_bytearray()
    raw = bytes(data)
    if len(raw) > MAX_DOWNLOAD_BYTES:
        raise ValueError("rasm juda katta")
    return raw


async def _analyze(update: Update, context: ContextTypes.DEFAULT_TYPE, file_id: str, caption: str) -> None:
    user_id = update.effective_user.id
    message = update.effective_message
    started = time.monotonic()
    stop = asyncio.Event()
    typing_task = asyncio.create_task(_typing(update.effective_chat.id, context, stop))
    try:
        raw = await _download(context, file_id)
        data = await asyncio.to_thread(prepare_image, raw)
        text = await asyncio.to_thread(describe, data, build_prompt(caption))
    except Exception as exc:  # noqa: BLE001 - foydalanuvchiga ochiq xabar
        _log_analysis(user_id, 0, caption, time.monotonic() - started, ok=False)
        logger.warning("Rasm tahlili bajarilmadi: %s", str(exc)[:200])
        await _send(
            message,
            "⚠️ Rasmni hozir tahlil qila olmadim. Birozdan so'ng qayta urinib ko'ring.",
        )
        return
    finally:
        stop.set()
        typing_task.cancel()

    remember(user_id, data)
    _log_analysis(user_id, len(data), caption, time.monotonic() - started, ok=True)
    try:
        memory_db.add_message(user_id, "user", f"[Rasm yubordi] {caption or '(izohsiz)'}")
        memory_db.add_message(user_id, "assistant", text[:MAX_SUMMARY_FOR_HISTORY])
    except Exception as exc:  # noqa: BLE001 - tarix javobni bloklamasin
        logger.warning("Rasm javobini tarixga yozib bo'lmadi: %s", str(exc)[:160])
    await _send(message, text)


async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Foto yuborilganda eng katta nusxani tahlil qiladi (reja 2.1-2.2)."""
    if not allowed(update.effective_user.id):
        return
    photos = update.message.photo
    if not photos:
        return
    caption = (update.message.caption or "").strip()
    await _analyze(update, context, photos[-1].file_id, caption)


async def handle_image_document(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Rasm hujjat sifatida kelsa ham qabul qilinadi (reja 2.3)."""
    if not allowed(update.effective_user.id):
        return
    document = update.message.document
    if document is None:
        return
    if (document.file_size or 0) > MAX_DOWNLOAD_BYTES:
        await _send(
            update.effective_message,
            "⚠️ Rasm juda katta (20 MB dan oshiq). Kichraytirib yuboring.",
        )
        return
    caption = (update.message.caption or "").strip()
    await _analyze(update, context, document.file_id, caption)


async def handle_followup(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str) -> bool:
    """Rasm xotirada bo'lsa, matnli savolga o'sha rasmga tayanib javob beradi.

    True qaytsa javob berilgan (oddiy LLM zanjiri ishlamaydi), False bo'lsa
    odatdagi matn oqimi davom etadi (reja 5.2).
    """
    user_id = update.effective_user.id
    if not allowed(user_id):
        return False
    last = recent(user_id)
    if last is None or not is_followup(text):
        return False

    stop = asyncio.Event()
    typing_task = asyncio.create_task(_typing(update.effective_chat.id, context, stop))
    try:
        answer = await asyncio.to_thread(
            describe, last.data, build_followup_prompt(text)
        )
    except Exception as exc:  # noqa: BLE001 - oddiy zanjirga qaytamiz
        logger.warning("Rasmga tayanib javob berilmadi: %s", str(exc)[:200])
        return False
    finally:
        stop.set()
        typing_task.cancel()

    logger.info("rasm xotirasi: user=%s savolga rasm bilan javob berildi", user_id)
    try:
        memory_db.add_message(user_id, "user", text)
        memory_db.add_message(user_id, "assistant", answer[:MAX_SUMMARY_FOR_HISTORY])
    except Exception as exc:  # noqa: BLE001
        logger.warning("Rasm javobini tarixga yozib bo'lmadi: %s", str(exc)[:160])
    await _send(update.effective_message, answer)
    return True


def register(app) -> None:
    """Rasm handler'larini qo'shadi (matn handler'idan OLDIN, reja 8.3)."""
    app.add_handler(MessageHandler(filters.PHOTO, handle_photo))
    app.add_handler(MessageHandler(filters.Document.IMAGE, handle_image_document))
