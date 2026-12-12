"""Matnni tayyorlash: bir xil niyat har xil yozuvda ham topilsin."""
from __future__ import annotations

import re

from userbot.chat_state import normalize as _base_normalize

_CYRILLIC_RE = re.compile(r"[а-яёўқғҳ]")


def normalize(text: str) -> str:
    """Kichik harf, birlashtirilgan apostrof, takroriy harflar qisqartirilgan."""
    return _base_normalize(text)


def detect_language(text: str) -> str:
    """'ru' — kirill harflari ko'p bo'lsa, aks holda 'uz'."""
    value = text or ""
    cyrillic = len(_CYRILLIC_RE.findall(value.lower()))
    letters = len(re.findall(r"[^\W\d_]", value))
    if letters and cyrillic / letters > 0.4:
        return "ru"
    return "uz"
