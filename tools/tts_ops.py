"""AI-free TTS: matn -> audio fayl (Windows SAPI + audio kesh + kutubxona).

Online neural TTS (edge-tts) ishlatilmaydi. Batafsil: `speech/tts_manager.py`.
"""
from __future__ import annotations

import logging
import re

from speech.tts_manager import (
    SpeechError,
    VoiceUnavailableError,
    synthesize_to_file as _synthesize,
    voice_status as _voice_status,
)

logger = logging.getLogger(__name__)


def _clean_for_speech(text: str) -> str:
    """Ovozli o'qish uchun matnni tozalaydi (markdown belgilari, ortiqcha bo'shliqlar)."""
    text = re.sub(r"```.*?```", " ", text or "", flags=re.S)
    text = re.sub(r"[*_`#>\[\]]+", "", text)
    text = re.sub(r"https?://\S+", "havola", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def synthesize_to_file(text: str, output_path: str | None = None,
                       voice: str | None = None) -> str:
    """Matnni audio faylga aylantiradi va fayl yo'lini qaytaradi."""
    return _synthesize(text, output_path=output_path, voice=voice)


def voice_status() -> str:
    """Diagnostika uchun: qaysi ovoz ishlatilmoqda."""
    return _voice_status()


__all__ = [
    "SpeechError",
    "VoiceUnavailableError",
    "_clean_for_speech",
    "synthesize_to_file",
    "voice_status",
]
