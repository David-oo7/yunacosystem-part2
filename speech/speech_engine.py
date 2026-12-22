"""Speech engine: matn -> TTS -> platforma chiqishi (Windows yoki Telegram)."""
from __future__ import annotations

from speech.tts_manager import synthesize_to_file, voice_status
from speech.audio_cache import clear as clear_cache
from speech.audio_library import find as find_library_clip


class SpeechEngine:
    """Yagona kirish nuqtasi."""

    def synthesize(self, text: str, output_path: str | None = None,
                   voice: str | None = None) -> str:
        return synthesize_to_file(text, output_path=output_path, voice=voice)

    def status(self) -> str:
        return voice_status()

    def clear_cache(self) -> None:
        clear_cache()

    def library_clip(self, text: str):
        return find_library_clip(text)


_engine = SpeechEngine()


def get_speech_engine() -> SpeechEngine:
    return _engine
