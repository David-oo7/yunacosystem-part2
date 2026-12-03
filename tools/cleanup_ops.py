"""
memory/screenshots va memory/camera papkalari cheksiz o'sib ketmasligi uchun
avtomatik tozalash. Real Time Cam rejimi har 2 soniyada bitta rasm saqlaydi -
buni oldin hech kim tozalamagani uchun uzoq ishlatilsa gigabaytlab joy
band qilishi mumkin edi.

Har bir yangi rasm/skrinshot saqlanganda chaqiriladi va shu papkada
`keep_last` dan ortiq fayl qolsa, eng eskilarini o'chiradi.
"""
import logging
from pathlib import Path

logger = logging.getLogger(__name__)


def cleanup_dir(directory: Path, keep_last: int = 200, pattern: str = "*") -> int:
    """`directory` ichidagi `pattern`ga mos fayllardan eng eskilarini o'chiradi,
    faqat oxirgi `keep_last` tasini qoldiradi. O'chirilgan fayllar sonini
    qaytaradi. Xatolarda jim davom etadi - tozalash muvaffaqiyatsiz bo'lishi
    asosiy funksiyani (skrinshot olish va h.k.) to'xtatmasligi kerak."""
    try:
        files = sorted(
            (p for p in directory.glob(pattern) if p.is_file()),
            key=lambda p: p.stat().st_mtime,
        )
    except OSError:
        return 0

    excess = files[: max(0, len(files) - keep_last)]
    removed = 0
    for p in excess:
        try:
            p.unlink()
            removed += 1
        except OSError as e:
            logger.warning("Eski faylni o'chirib bo'lmadi %s: %s", p, e)
    if removed:
        logger.info("%s papkasidan %d ta eski fayl tozalandi", directory, removed)
    return removed
