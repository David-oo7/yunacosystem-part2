"""Bitta jarayon kafolati (single-instance lock).

Telegram boti bir token bilan IKKI marta polling qilsa Telegram
"Conflict: terminated by other getUpdates request" xatosini beradi va log
shu xato bilan to'lib ketadi (avtostart sikli + qo'ldan ishga tushirilgan
eski nusxa). Buni oldini olish uchun hub ishga tushishdan OLDIN fayl-qulf
ushlab turiladi: qulf band bo'lsa - ikkinchi nusxa chiqib ketadi.

Ishlash tartibi:
  acquire("bot")  -> memory/.bot.lock faylini ochib, msvcrt/fcntl bilan
  NO-BLOCK exclusive qulf qo'yadi. Qulf jarayon o'lganda (yoki laptop
  o'chganda) avtomatik bo'shashadi - "o'lik" qulf qolib ketmaydi.

  Qulf mexanizmi ishlamasa (tarmoq papkasi, OneDrive qulfi) FAIL-OPEN
  qilinadi: True qaytaradi. Maqsad botni to'xtatib qo'ymaslik.
"""
from __future__ import annotations

import logging
from pathlib import Path

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent
LOCK_DIR = BASE_DIR / "memory"

# Fayl handle'lari shu dict'da ushlab turiladi - handle yopilsa qulf ham
# tushadi. Shuning uchun global ro'yxat kerak (GC yutib yubormasligi uchun).
_holders: dict[str, object] = {}


def _lock_path(tag: str) -> Path:
    return LOCK_DIR / f".{tag}.lock"


def acquire(tag: str = "bot") -> bool:
    """Ushbu jarayon uchun `tag` qulfini oladi. True -> yagona nusxamiz.
    False -> qulf band (boshqa nusxa ishlayapti), chiqib ketish kerak."""
    if tag in _holders:          # bir jarayon ichida takroriy chaqiruv
        return True
    path = _lock_path(tag)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(path, "a+", encoding="utf-8")
    except OSError as e:
        logger.warning("Qulf faylini ochib bo'lmadi (%s) - davom etamiz", e)
        return True

    try:
        import msvcrt  # Windows
        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
    except ImportError:
        try:
            import fcntl  # Linux/macOS
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (ImportError, OSError) as e:
            fh.close()
            logger.warning("Qulf mexanizmi ishlamadi (%s) - davom etamiz", e)
            return True
    except OSError:
        fh.close()
        return False

    _holders[tag] = fh
    try:
        fh.seek(0)
        fh.truncate()
        fh.write(str(Path(__file__).resolve()))
        fh.flush()
    except OSError:
        pass
    return True


def release(tag: str = "bot") -> None:
    """Qulfni qo'yib yuboradi (test'lar va to'g'ri yopilish uchun)."""
    fh = _holders.pop(tag, None)
    if fh is None:
        return
    try:
        import msvcrt
        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
    except (ImportError, OSError):
        pass
    try:
        fh.close()
    except OSError:
        pass


def is_held(tag: str = "bot") -> bool:
    """Bu jarayon qulfni ushlab turibdimi (faqat tekshiruv/test uchun)."""
    return tag in _holders
