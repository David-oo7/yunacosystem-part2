"""Quvvat, loyiha qulfi va parol menyusi (telegram_handler dan ajratilgan)."""
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from core import lock_request
from bot import sleep_plan


def _allowed(user_id: int) -> bool:
    from bot import telegram_handler as h
    return h._allowed(user_id)


def _main_keyboard():
    from bot import telegram_handler as h
    return h.MAIN_KEYBOARD


def _sleep_cancel_words():
    from bot import telegram_handler as h
    return h._SLEEP_CANCEL_WORDS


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
    return text.strip().lower() in _sleep_cancel_words()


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
    await update.message.reply_text(reply, reply_markup=_main_keyboard())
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
    await update.message.reply_text(reply, reply_markup=_main_keyboard())
    return True


async def power_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _allowed(update.effective_user.id):
        return
    await update.message.reply_text(
        POWER_HELP_TEXT + "\n\n" + sleep_plan.plan_text(),
        reply_markup=_power_keyboard(),
        parse_mode=None,
    )


