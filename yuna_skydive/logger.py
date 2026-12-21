"""Yuna Skydive logger sozlamasi: fayl (aylanuvchi) + konsol.

Maxfiy qiymatlar (API kalit, parol, token) logga tushmasligi uchun maskalanadi.
Skrinshotlar logga yozilmaydi.
"""
from __future__ import annotations

import logging
import re
from datetime import date
from logging.handlers import RotatingFileHandler
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_LOG_DIR = BASE_DIR / "logs"
LOGGER_NAME = "yuna_skydive"
MAX_BYTES = 5 * 1024 * 1024
BACKUP_COUNT = 3

_MASK_PATTERNS = [
    re.compile(
        r"(?i)\b(api[_-]?key|gemini_api_key|token|access[_-]?token|parol|password|"
        r"passcode|secret|authorization)\b\s*[:=]\s*([^\s,;\"']+)"
    ),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{10,}\b"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]+"),
]


def mask_secrets(text: str) -> str:
    """Matndagi kalit/parolga o'xshash qiymatlarni yashiradi."""
    if not text:
        return text
    masked = str(text)
    for pattern in _MASK_PATTERNS:
        if pattern.groups >= 2:
            masked = pattern.sub(r"\1=<yashirildi>", masked)
        else:
            masked = pattern.sub("<yashirildi>", masked)
    return masked


class _MaskFilter(logging.Filter):
    """Log yozuvlari matnini maskalaydi."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
            record.msg = mask_secrets(message)
            record.args = ()
        except Exception:  # noqa: BLE001 - log yozish hech qachon yiqilmasin
            pass
        return True


def log_path_for(day: date | None = None, log_dir: Path | None = None) -> Path:
    """Kunlik log fayli yo'li: logs/skydive_YYYY-MM-DD.log."""
    day = day or date.today()
    directory = Path(log_dir) if log_dir else DEFAULT_LOG_DIR
    return directory / f"skydive_{day.strftime('%Y-%m-%d')}.log"


def setup_logger(
    log_dir: Path | None = None,
    name: str = LOGGER_NAME,
    level: int = logging.INFO,
    console: bool = True,
    force: bool = False,
) -> logging.Logger:
    """Logger'ni tayyorlaydi va log fayli yo'lini qaytaradi (`logger` ga ham)."""
    directory = Path(log_dir) if log_dir else DEFAULT_LOG_DIR
    directory.mkdir(parents=True, exist_ok=True)
    path = log_path_for(log_dir=directory)

    logger = logging.getLogger(name)
    logger.setLevel(level)
    logger.propagate = False

    if force:
        for handler in list(logger.handlers):
            logger.removeHandler(handler)
            try:
                handler.close()
            except Exception:  # noqa: BLE001
                pass

    marker = getattr(logger, "_skydive_log_file", None)
    if marker != str(path):
        for handler in list(logger.handlers):
            if getattr(handler, "_skydive_file", False):
                logger.removeHandler(handler)
                try:
                    handler.close()
                except Exception:  # noqa: BLE001
                    pass
        file_handler = RotatingFileHandler(
            path, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding="utf-8"
        )
        file_handler._skydive_file = True  # type: ignore[attr-defined]
        fmt = logging.Formatter(
            "%(asctime)s [%(levelname)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S"
        )
        file_handler.setFormatter(fmt)
        file_handler.addFilter(_MaskFilter())
        logger.addHandler(file_handler)
        logger._skydive_log_file = str(path)  # type: ignore[attr-defined]

    has_console = any(
        getattr(handler, "_skydive_console", False) for handler in logger.handlers
    )
    if console and not has_console:
        stream = logging.StreamHandler()
        stream._skydive_console = True  # type: ignore[attr-defined]
        stream.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
        stream.addFilter(_MaskFilter())
        logger.addHandler(stream)

    logger._skydive_log_path = str(path)  # type: ignore[attr-defined]
    return logger


def get_logger() -> logging.Logger:
    """Tayyor logger (sozlanmagan bo'lsa, standart joy bilan sozlaydi)."""
    logger = logging.getLogger(LOGGER_NAME)
    if not logger.handlers:
        setup_logger()
    return logger


def current_log_path() -> str:
    """Hozirgi log fayli yo'li."""
    logger = get_logger()
    return str(
        getattr(logger, "_skydive_log_path", log_path_for())  # type: ignore[arg-type]
    )
