"""
Markazlashtirilgan logging sozlamasi.

Ilgari dastur faqat `print()` ishlatardi - xato yuz berganda u konsol
yopilishi bilan yo'qolib ketardi va README'da tilga olingan
`memory/bot.log` fayli aslida hech qachon yaratilmasdan qolgan edi.
Bu modul:
  - konsolga (agar ko'rinadigan terminal bo'lsa) va
  - memory/bot.log fayliga (avtomatik aylanuvchi, ~2MB x 3 nusxa)
bir vaqtda yozadigan logger sozlaydi.
"""
import logging
import logging.handlers
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
LOG_DIR = BASE_DIR / "memory"
LOG_FILE = LOG_DIR / "bot.log"


def _make_file_handler(path: Path, fmt: logging.Formatter):
    """Berilgan joyda RotatingFileHandler yaratishga urinadi. Muvaffaqiyatsiz
    bo'lsa None qaytaradi (istisno chiqarmaydi) - chaqiruvchi boshqa joy bilan
    qayta urinishi yoki fayl logisiz davom etishi mumkin."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(
            path, maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"
        )
        handler.setFormatter(fmt)
        return handler
    except OSError:
        return None


def setup_logging(level: int = logging.INFO) -> None:
    root = logging.getLogger()
    if root.handlers:
        # Ikki marta chaqirilsa (masalan testlarda), handler'larni takrorlamaymiz.
        return
    root.setLevel(level)

    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(fmt)
    root.addHandler(console_handler)

    # Fayl logi ixtiyoriy - agar loyiha OneDrive/tarmoq papkasida bo'lsa yoki
    # antivirus faylni vaqtincha qulflab qo'ysa, PermissionError/OSError
    # chiqishi mumkin. Bunday holda butun dastur yiqilmasligi kerak -
    # shunchaki konsolga yozish bilan davom etamiz va bitta ogohlantirish
    # beramiz. Avval loyiha ichidagi memory/bot.log'ni, u chiqmasa tizimning
    # vaqtinchalik (temp) papkasini sinaymiz.
    file_handler = _make_file_handler(LOG_FILE, fmt)
    used_path = LOG_FILE
    if file_handler is None:
        fallback_path = Path(tempfile.gettempdir()) / "ai_bot_agent_bot.log"
        file_handler = _make_file_handler(fallback_path, fmt)
        used_path = fallback_path

    if file_handler is not None:
        root.addHandler(file_handler)
        if used_path != LOG_FILE:
            logging.getLogger(__name__).warning(
                "memory/bot.log'ga yozib bo'lmadi (ruxsat/qulf muammosi bo'lishi "
                "mumkin, masalan OneDrive papkasida). Log fayli o'rniga shu yerga "
                "yozilmoqda: %s", used_path,
            )
    else:
        logging.getLogger(__name__).warning(
            "Log faylini yaratib bo'lmadi (na %s, na %s). Faqat konsolga "
            "yoziladi.", LOG_FILE, fallback_path,
        )

    # Juda ko'p, foydasiz "shovqin" chiqaradigan kutubxonalarni jimlatamiz.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("telegram").setLevel(logging.WARNING)
