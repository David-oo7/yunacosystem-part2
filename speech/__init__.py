"""AI-free Speech Engine.

TTS zanjiri: audio kutubxona -> audio kesh -> Windows SAPI (System.Speech).
Online neural TTS (edge-tts) va ML ovoz modellari ishlatilmaydi.
"""
from speech.tts_manager import SpeechError, VoiceUnavailableError, synthesize_to_file, voice_status

__all__ = [
    "SpeechError",
    "VoiceUnavailableError",
    "synthesize_to_file",
    "voice_status",
]
