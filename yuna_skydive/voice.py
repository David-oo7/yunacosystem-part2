"""Ovozli buyruq (ixtiyoriy): push-to-talk va Gemini audio transkripsiyasi.

Yoqish: `.env` da `SKYDIVE_VOICE=true`.
- Ctrl+Alt+V ushlab turganda mikrofon yozadi, qo'yib yuborilganda to'xtaydi.
- Audio xotirada (WAV baytlar) saqlanadi, diskka YOZILMAYDI.
- Mikrofon yo'q yoki ruxsat yo'q bo'lsa, tushunarli xabar bilan o'chadi.
"""
from __future__ import annotations

import io
import logging
import threading
import wave

logger = logging.getLogger("yuna_skydive")

_SAMPLE_RATE = 16000
_CHANNELS = 1
_CHUNK = 1024


class VoiceError(Exception):
    """Ovoz bilan bog'liq xato."""


def pcm_to_wav_bytes(frames: bytes, rate: int = _SAMPLE_RATE, channels: int = _CHANNELS) -> bytes:
    """Xom PCM (16-bit) baytlarini WAV fayl baytlariga o'giradi (xotirada)."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(channels)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(frames)
    return buffer.getvalue()


def transcribe_audio(
    audio_bytes: bytes,
    *,
    api_key: str,
    model: str = "gemini-3.5-flash-lite",
    mime_type: str = "audio/wav",
    client=None,
    language: str = "uz",
) -> str:
    """Audio baytlarni matnga o'giradi (Gemini). Audio diskka yozilmaydi."""
    if not audio_bytes:
        raise VoiceError("Audio bo'sh.")
    try:
        if client is None:
            from google import genai

            client = genai.Client(api_key=api_key)
        from google.genai import types

        part = types.Part.from_bytes(data=audio_bytes, mime_type=mime_type)
        prompt = (
            "Transcribe this short voice command exactly. The speaker may use Uzbek, "
            "Russian or English. Return only the transcribed text, nothing else."
        )
        response = client.models.generate_content(
            model=model,
            contents=[prompt, part],
        )
        text = (getattr(response, "text", None) or "").strip()
        if not text:
            raise VoiceError("Ovoz matnga aylanmadi (bo'sh natija).")
        return text
    except VoiceError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise VoiceError(f"Ovozni matnga o'girib bo'lmadi: {exc}") from exc


class VoiceController:
    """Push-to-talk ovozli boshqaruv.

    `on_text(matn)` - tayyor matn agentga uzatiladi (agent.run yoki update_task).
    """

    def __init__(
        self,
        config,
        on_text,
        recorder=None,
        transcriber=None,
        input_fn=None,
    ):
        self.config = config
        self.on_text = on_text
        self._recorder = recorder or self._default_recorder
        self._transcriber = transcriber or self._default_transcriber
        self._listener = None
        self._recording = False
        self._frames: list[bytes] = []
        self._pressed: set[str] = set()
        self._lock = threading.Lock()
        self._target = self._parse_hotkey(getattr(config, "voice_hotkey", "ctrl+alt+v"))
        self._enabled = False

    @staticmethod
    def _parse_hotkey(hotkey: str) -> set[str]:
        parts = [p.strip().lower() for p in (hotkey or "").split("+") if p.strip()]
        aliases = {"control": "ctrl", "cmd": "win"}
        return {aliases.get(p, p) for p in parts}

    # ---- Standart yozish / transkripsiya ----

    def _default_recorder(self) -> bytes:
        """Mikrofonni to'xtatilguncha yozadi va WAV baytlarini qaytaradi."""
        try:
            import pyaudiowpatch as pyaudio
        except Exception:  # noqa: BLE001
            try:
                import pyaudio  # type: ignore[no-redef]
            except Exception as exc:  # noqa: BLE001
                raise VoiceError(
                    "Mikrofon kutubxonasi topilmadi (pyaudiowpatch o'rnatilmagan)."
                ) from exc
        try:
            audio = pyaudio.PyAudio()
        except Exception as exc:  # noqa: BLE001
            raise VoiceError(f"Mikrofon ochilmadi: {exc}") from exc
        stream = None
        frames: list[bytes] = []
        try:
            stream = audio.open(
                format=pyaudio.paInt16,
                channels=_CHANNELS,
                rate=_SAMPLE_RATE,
                input=True,
                frames_per_buffer=_CHUNK,
            )
            while self._recording:
                try:
                    frames.append(stream.read(_CHUNK, exception_on_overflow=False))
                except Exception:  # noqa: BLE001
                    break
        except Exception as exc:  # noqa: BLE001
            raise VoiceError(f"Mikrofon ruxsat bermadi yoki ishlamaydi: {exc}") from exc
        finally:
            if stream is not None:
                try:
                    stream.stop_stream()
                    stream.close()
                except Exception:  # noqa: BLE001
                    pass
            try:
                audio.terminate()
            except Exception:  # noqa: BLE001
                pass
        if not frames:
            raise VoiceError("Ovoz yozilmadi (mikrofon jim).")
        return pcm_to_wav_bytes(b"".join(frames))

    def _default_transcriber(self, audio_bytes: bytes) -> str:
        return transcribe_audio(
            audio_bytes,
            api_key=getattr(self.config, "gemini_api_key", ""),
            model=getattr(self.config, "model", "gemini-3.5-flash-lite"),
            language=getattr(self.config, "voice_language", "uz"),
        )

    # ---- Callbacklar ----

    def handle_transcript(self, text: str) -> None:
        """Tayyor matnni agentga uzatadi."""
        clean = (text or "").strip()
        if not clean:
            return
        logger.info("Ovozli buyruq: %s", clean)
        try:
            self.on_text(clean)
        except Exception:  # noqa: BLE001
            logger.exception("Ovozli buyruqni agentga uzatishda xato")

    def _finish_recording(self, audio_bytes: bytes) -> None:
        try:
            if not audio_bytes:
                return
            text = self._transcriber(audio_bytes)
        except VoiceError as exc:
            logger.warning("Ovozli buyruq xatosi: %s", exc)
            return
        except Exception as exc:  # noqa: BLE001
            logger.warning("Ovozli buyruqni o'girishda xato: %s", exc)
            return
        self.handle_transcript(text)

    # ---- Tugmalar ----

    def _key_name(self, key) -> str:
        char = getattr(key, "char", None)
        if char:
            return str(char).lower()
        name = getattr(key, "name", None)
        return str(name or "").lower()

    def _on_press(self, key) -> None:
        with self._lock:
            self._pressed.add(self._key_name(key))
            if not self._recording and self._target <= self._pressed:
                self._recording = True
                self._frames = []
                threading.Thread(
                    target=self._record_worker, name="skydive-voice-rec", daemon=True
                ).start()

    def _on_release(self, key) -> None:
        with self._lock:
            self._pressed.discard(self._key_name(key))
            if self._recording and not (self._target <= self._pressed):
                self._recording = False

    def _record_worker(self) -> None:
        try:
            audio = self._recorder()
        except VoiceError as exc:
            logger.warning("%s", exc)
            return
        except Exception as exc:  # noqa: BLE001
            logger.warning("Ovoz yozishda xato: %s", exc)
            return
        self._finish_recording(audio)

    def start(self, listen: bool = True) -> bool:
        """Ovozli boshqaruvni yoqadi. Mikrofon/ruxsat bo'lmasa False."""
        if not getattr(self.config, "voice_enabled", False):
            logger.info("Ovozli boshqaruv o'chirilgan (SKYDIVE_VOICE=false)")
            return False
        if listen:
            try:
                from pynput import keyboard
            except Exception as exc:  # noqa: BLE001
                logger.warning("pynput topilmadi - ovozli buyruq o'chirildi: %s", exc)
                return False
            try:
                self._listener = keyboard.Listener(
                    on_press=self._on_press, on_release=self._on_release
                )
                self._listener.daemon = True
                self._listener.start()
            except Exception as exc:  # noqa: BLE001
                logger.warning("Ovoz tinglovchisini yoqib bo'lmadi: %s", exc)
                return False
        self._enabled = True
        return True

    def stop(self) -> None:
        self._enabled = False
        with self._lock:
            self._recording = False
        listener = self._listener
        self._listener = None
        if listener is not None:
            try:
                listener.stop()
            except Exception:  # noqa: BLE001
                pass
