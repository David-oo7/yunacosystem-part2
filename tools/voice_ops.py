"""
Ovozli xabarlarni matnga aylantirish (Telegram voice note -> text).
Asosiy usul: Groq Whisper (GROQ_API_KEY .env'da bo'lsa) - tez va bepul.
Zaxira usul: faol provider o'zi transkripsiya qo'llab-quvvatlasa (masalan Gemini).
Ikkalasi ham bo'lmasa - tushunarli xato xabari.
"""
from __future__ import annotations

import shutil
from pathlib import Path

# Groq Whisper qo'llaydigan kengaytmalar
_SUPPORTED_EXTS = {".flac", ".mp3", ".mp4", ".mpeg", ".mpga", ".m4a", ".ogg", ".wav", ".webm"}


def _prepare_audio(audio_path: str) -> str:
    """.oga (Telegram voice) -> .oga.ogg nusxasi: ba'zi serverlar .oga kengaytmasini
    tan olmaydi, .ogg esa standart. Fayl kichik bo'lgani uchun nusxalash arzon."""
    p = Path(audio_path)
    if p.suffix.lower() in _SUPPORTED_EXTS:
        return audio_path
    if p.suffix.lower() == ".oga":
        target = p.with_suffix(".oga.ogg")
        shutil.copy2(p, target)
        return str(target)
    return audio_path


def transcribe(audio_path: str) -> str:
    """Ovozli faylni matnga aylantiradi. Xato bo'lsa tushunarli o'zbekcha xabar."""
    from core.config import config

    path = _prepare_audio(audio_path)

    # 1-usul: Groq Whisper (GROQ_API_KEY bo'lsa)
    if config.groq_api_key:
        try:
            from openai import OpenAI

            client = OpenAI(api_key=config.groq_api_key, base_url="https://api.groq.com/openai/v1")
            with open(path, "rb") as f:
                transcript = client.audio.transcriptions.create(
                    model="whisper-large-v3",
                    file=f,
                )
            return transcript.text or ""
        except Exception as e:
            return f"Xato: Groq Whisper transkripsiyasida muammo: {e}"

    # 2-usul: faol provider o'zi qo'llab-quvvatlasa
    from providers.factory import get_active_provider

    provider = get_active_provider()
    try:
        return provider.transcribe_audio(path)
    except NotImplementedError:
        return (
            "Xato: ovozli xabarlarni matnga aylantirish hali sozlanmagan.\n"
            "Tavsiya: .env fayliga GROQ_API_KEY qo'shing (https://console.groq.com "
            "- bepul) - ovozli xabarlar Whisper orqali matnga aylanadi."
        )
    except Exception as e:
        return f"Xato: transkripsiyada muammo: {e}"
