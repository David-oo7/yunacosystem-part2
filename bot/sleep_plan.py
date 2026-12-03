"""Rejalashtirilgan uyqu (sleep/hibernate) vazifasi.

Foydalanuvchi Telegram'da tayyor tugmani bosadi, so'ng vaqtni yozadi
("22:30", "+45", "2 soat", "ertaga 6:45"). Bu modul reyani faylga saqlaydi
(bot qayta ishga tushsa ham yo'qolmasligi uchun) va asyncio task orqali
o'sha vaqtda laptopni uyquga yuboradi.

Nima uchun fayl + asyncio (Windows Task Scheduler emas):
- uyquga yuborish uchun laptop UYIQ bo'lishi shart emas, aksincha UYIG'Q
  bo'lishi kerak - ya'ni bot ishlab turibdi, demak o'zi bajara oladi;
- bot restart bo'lsa reja JSON'dan tiklanadi (timeout o'tib bo'lgan bo'lsa
  eski reja bajarilmaydi - tasodifiy uyqu xavfli).

Eslatma: uyg'onish (wake) boshqacha - u uyquda turgan mashinani yoqishi
kerak, shu sababli u Task Scheduler orqali (tools/power_ops.py) qilinadi.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import datetime, timedelta
from pathlib import Path

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from core.config import config

logger = logging.getLogger(__name__)

# Uyquga yuborishdan oldin ogohlantirish (soniya). Foydalanuvchi tugma bilan
# "yoqmasa" rejani bekor qila olishi uchun kerak.
WARN_BEFORE = 60

KINDS = {
    "sleep": "⏾ uyqu (sleep)",
    "hibernate": "🌙 hibernate",
}

# Nisbiy vaqt birliklari (so'z tugashidan qat'i nazar: 'soat', 'soatni',
# 'daqiqadan'... ham tushadi). Uzun variantlar birinchi yoziladi.
_HOURS_PAT = re.compile(r"(\d{1,4})\s*(?:soat|song|hour|saati|h)\w*")
_MINUTES_PAT = re.compile(r"(\d{1,4})\s*(?:daqiqa|daq|minut|minute|min|m)\w*")

# Vaqt yozuvidagi keraksiz to'ldiruvchi so'zlar (birliklarni aniqlagandan
# KEYIN olib tashlanadi - aks holda '2 soat' 2 daqiqaga aylanib qoladi).
_FILLER_WORDS = (
    "vaqt", "vaqtda", "vaqtdan", "vaqtiga", "dan", "keyin", "gacha",
    "soat", "soatni", "song", "hour", "daq", "daqiqa", "minut", "min",
    "uyquga", "uyqu", "yubor", "yuborish", "reja", "rejalashtir", "qo'y",
    "qoyish", "qilib", "bo'lsin", "bolsin", "da", "degan", "desangiz", "kerak",
)

CANCEL_KEYBOARD = InlineKeyboardMarkup(
    [[InlineKeyboardButton("❌ Bekor qil", callback_data="pw_sleep_cancel")]]
)


def _store_path() -> Path:
    """Reja fayli joyi (ma'lumotlar bazasi yonida - memory/ papkasi)."""
    return Path(config.db_path).with_name("sleep_plan.json")


# --------------------------- vaqtni tahlil qilish ----------------------------


def parse_time_input(raw: str) -> datetime | None:
    """Foydalanuvchi yozgan matnni absolyut vaqtga aylantiradi.

    Qoplanadi: '22:30', '22.30', 'soat 22:30', '+45', '+45m', '45 daqiqa',
    '2 soat', '+2h', 'ertaga 06:45', '2026-10-20 22:30'.
    'HH:MM' bugun allaqachon o'tib ketgan bo'lsa ertaga qo'yiladi.
    Tushunmasa None qaytadi (chaquvchi xatolik haqida xabar beradi).
    """
    text = (raw or "").strip().lower()
    if not text:
        return None
    now = datetime.now()
    tomorrow = bool(re.search(r"\bertaga\b", text))
    cleaned = re.sub(r"\bertaga\b", " ", text)

    # 1) Birlik so'zi bilan nisbiy vaqt: '2 soat', '45 daqiqadan so'ng'.
    hit = _HOURS_PAT.search(cleaned)
    if hit and int(hit.group(1)):
        return now + timedelta(hours=int(hit.group(1)))
    hit = _MINUTES_PAT.search(cleaned)
    if hit and int(hit.group(1)):
        return now + timedelta(minutes=int(hit.group(1)))

    # 2) To'ldiruvchi so'zlarni tushirib qoldiramiz.
    for word in _FILLER_WORDS:
        cleaned = re.sub(rf"\b{re.escape(word)}\b", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    # 3) Qisqa nisbiy ko'rinish: '+45', '45', '+2h', '+30m' (birliksiz - daqiqa).
    short = re.fullmatch(r"\+?(\d{1,4})\s*([hm])?", cleaned)
    if short:
        amount = int(short.group(1))
        if not amount:
            return None
        unit = short.group(2) or "m"
        return now + (timedelta(hours=amount) if unit == "h" else timedelta(minutes=amount))

    # 4) Soat:daqiqa ko'rinishi.
    clock = re.fullmatch(r"(\d{1,2})[:.](\d{2})(?::\d{2})?", cleaned)
    if clock:
        hour, minute = int(clock.group(1)), int(clock.group(2))
        if not (0 <= hour < 24 and 0 <= minute < 60):
            return None
        target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if tomorrow or target <= now:
            target += timedelta(days=1)
        return target

    # 5) To'liq sana + vaqt.
    for fmt in ("%Y-%m-%d %H:%M", "%d.%m.%Y %H:%M"):
        try:
            target = datetime.strptime(cleaned, fmt)
            return target if target > now else None
        except ValueError:
            continue
    return None


# ------------------------------- saqlash ------------------------------------


def _save(plan: dict | None) -> None:
    path = _store_path()
    try:
        if plan is None:
            path.unlink(missing_ok=True)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    except OSError as e:
        logger.warning("Uyqu rejasini saqlab bo'lmadi: %s", e)


def _load_file() -> dict | None:
    path = _store_path()
    try:
        if not path.exists():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return None
        # Faqat botning o'zi yozgan TO'LIQ reja qabul qilinadi: qo'lda yoki
        # tashqaridan yaratilgan yarim fayl laptopni uxlati olmasin.
        if data.get("kind") not in KINDS:
            return None
        if not data.get("created_iso") or not data.get("chat_id"):
            return None
        datetime.fromisoformat(data["when_iso"])
        datetime.fromisoformat(data["created_iso"])
        return data
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as e:
        logger.warning("Uyqu rejasini o'qib bo'lmadi: %s", e)
        return None


# --------------------------- holat va scheduler ------------------------------

_plan: dict | None = None
_task: asyncio.Task | None = None
_warned = False


def current_plan() -> dict | None:
    return _plan


def plan_text() -> str:
    """Reja holatini bir qator matn qilib qaytaradi (menyu/hozirgi holat)."""
    if not _plan:
        return "Uyqu rejasini sozlash: tugmani bosing va vaqtni yozing (masalan «22:30» yoki «+45»)."
    kind = KINDS.get(_plan.get("kind", "sleep"), "⏾ uyqu (sleep)")
    try:
        when = datetime.fromisoformat(_plan["when_iso"])
    except (KeyError, ValueError):
        return "Uyqu rejasini sozlash: tugmani bosing va vaqtni yozing."
    left = (when - datetime.now()).total_seconds()
    if left <= 0:
        return f"Faol reja: {kind} - {when.strftime('%d.%m.%Y %H:%M')} (vaqti o'tdi, kutilmoqda)"
    return (
        f"Faol reja: {kind} - {when.strftime('%d.%m.%Y %H:%M')} "
        f"(~{left / 60:.0f} daqiqadan so'ng). Bekor qilish: ❌ tugmasi yoki «uyqu rejasini bekor»."
    )


async def set_plan(bot, kind: str, when: datetime, chat_id: int) -> str:
    """Reyani saqlab, scheduler task'ini qayta ishga tushiradi."""
    global _plan, _task, _warned
    if kind not in KINDS:
        return f"Xato: noma'lum tur ({kind}). Boralari: {', '.join(KINDS)}"
    if when <= datetime.now():
        return "Xato: vaqt kelajakda bo'lishi kerak."

    _stop_task()
    _plan = {
        "kind": kind,
        "when_iso": when.isoformat(timespec="seconds"),
        "chat_id": int(chat_id),
        "created_iso": datetime.now().isoformat(timespec="seconds"),
    }
    _save(_plan)
    _warned = False
    _task = asyncio.create_task(_runner(bot))
    left = (when - datetime.now()).total_seconds() / 60
    return (
        f"✅ Reja qo'yildi: laptop {left:.0f} daqiqadan so'ng "
        f"({when.strftime('%d.%m.%Y %H:%M')}) {KINDS[kind]} rejimiga o'tadi.\n"
        f"Bekor qilish: Quvvat menyusidagi «❌ Uyqu rejasini bekor qil» yoki "
        f"xabar yuborish «uyqu rejasini bekor»."
    )


def cancel_plan() -> str:
    """Faol rejani o'chiradi (reja bo'lmasa - xabar bilan qaytadi)."""
    global _plan
    if not _plan:
        return "Uyqu rejasi mavjud emas."
    _stop_task()
    _plan = None
    _save(None)
    return "✅ Uyqu rejasini bekor qildim - laptop o'sha vaqtda uyquga o'tmaydi."


def _stop_task() -> None:
    global _task
    if _task and not _task.done():
        _task.cancel()
    _task = None


async def restore(bot) -> str:
    """Bot qayta ishga tushganda fayldan rejani tiklaydi.

    Vaqti o'tib bo'lgan reja bajarilmaydi - xavfsizlik uchun o'chiriladi,
    aks holda bot ochilishi bilan laptop uxlab qolardi.
    """
    global _plan, _task, _warned
    plan = _load_file()
    if not plan:
        return ""
    chat_id = int(plan.get("chat_id") or 0)
    try:
        when = datetime.fromisoformat(plan["when_iso"])
    except (KeyError, ValueError):
        _plan = None
        _save(None)
        return ""
    if when <= datetime.now():
        _plan = None
        _save(None)
        logger.info("Eski uyqu rejasi (vaqti o'tgan) o'chirildi: %s", plan)
        note = (
            f"⚠️ Bot qayta ishga tushganda uyqu rejasining vaqti o'tib bo'lgani "
            f"uchun ({when.strftime('%d.%m.%Y %H:%M')}) u bajarilmadi va o'chirildi."
        )
        await _notify(bot, chat_id, note)
        return note
    _plan = plan
    _warned = False
    _task = asyncio.create_task(_runner(bot))
    note = (
        f"🔄 Uyqu rejasi tiklandi: {KINDS.get(plan.get('kind', 'sleep'), 'uyqu')} - "
        f"{when.strftime('%d.%m.%Y %H:%M')} (bot qayta ishga tushgan edi)."
    )
    await _notify(bot, chat_id, note)
    return note


async def _runner(bot) -> None:
    """Vaqt yetguncha kutadi, ogohlantiradi va uyquga yuboradi."""
    global _plan, _task, _warned
    me = asyncio.current_task()
    plan = _plan or {}
    chat_id = int(plan.get("chat_id") or 0)
    try:
        while True:
            plan = _plan
            if not plan:
                return
            when = datetime.fromisoformat(plan["when_iso"])
            left = (when - datetime.now()).total_seconds()

            if left <= 0:
                break
            if left <= WARN_BEFORE and not _warned:
                _warned = True
                await _notify(
                    bot, chat_id,
                    f"⏰ {WARN_BEFORE // 60} daqiqadan so'ng laptop "
                    f"{KINDS.get(plan.get('kind', 'sleep'), 'uyqu')} rejimiga o'tadi. "
                    f"To'xtatish uchun quyidagi tugmani bosing.",
                    markup=CANCEL_KEYBOARD,
                )
            # Ogohlantirishgacha yirik qadamlab, keyin nozik qadam bilan yuramiz.
            step = min(max(left - WARN_BEFORE, 1) if not _warned else 1.0, 300.0)
            await asyncio.sleep(step)

        # Bu yerda yana bir tekshiramiz: agar kutish davomida foydalanuvchi
        # reyani bekor qilsa yoki yangisini qo'ysa - eskisi bajarilmaydi.
        if _plan is not plan:
            return
        kind = plan.get("kind", "sleep")
        label = KINDS.get(kind, kind)
        await _notify(bot, chat_id, f"😴 Laptopni {label} rejimiga yuboraman...")
        # Xabar yuborilayotgan orada yangi reja qo'yilgan bo'lishi mumkin -
        # holda uni o'chirmaymiz va eskisini bajarmaymiz.
        if _plan is not plan:
            return
        _plan = None
        _save(None)
        await _execute(kind, chat_id, bot, label)
    except asyncio.CancelledError:
        raise
    except Exception as e:  # noqa: BLE001 - scheduler hech qachon botni yiqitmasin
        logger.exception("Uyqu rejasi ijrosida xato")
        if _plan is plan:
            _plan = None
            _save(None)
        await _notify(bot, chat_id, f"⚠️ Uyqu rejasida xato: {e}")
    finally:
        # Faqat o'zimizning task tugaganini belgilaymiz: yangi reja uchun
        # yaratilgan task'ning manzilini adashib tozalab qo'lmaslik kerak.
        if _task is me:
            _task = None


async def _execute(kind: str, chat_id: int, bot, label: str) -> None:
    """power_ops'ni thread'da chaqirib, natijani xabarga yuboradi."""
    from core.tools_registry import execute_tool

    try:
        result = await asyncio.to_thread(
            execute_tool, "power_ops", {"action": kind}, None
        )
    except Exception as e:  # noqa: BLE001
        result = f"Xato: {e}"
    # Uyquga o'tishda bot bir necha soniya javob bermaydi - xabar baribir
    # navbatda turadi va uyg'ongandan keyin yetib boradi.
    await _notify(bot, chat_id, f"Uyqu rejasining natijasi: {str(result)[:600]}")


async def _notify(bot, chat_id: int, text: str, markup=None) -> None:
    """Telegram'ga xabar yuborish (muvaffaqiyatsizlik scheduler'ni buzmasin)."""
    if not bot or not chat_id:
        return
    try:
        await bot.send_message(chat_id=chat_id, text=text, reply_markup=markup)
    except Exception as e:  # noqa: BLE001
        logger.warning("Uyqu rejasi xabarini yuborib bo'lmadi: %s", e)
