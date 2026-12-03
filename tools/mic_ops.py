"""
Mikrofondan ovoz yozib olish (faqat desktop ilova uchun - Telegram voice note
alohida yo'l bilan keladi va bunga muhtoj emas).
"""
import tempfile
import threading
import numpy as np
import sounddevice as sd
from scipy.io import wavfile

SAMPLE_RATE = 16000


class MicRecorder:
    """Boshlash/to'xtatish tugmasi bilan ishlaydigan yozib oluvchi."""

    def __init__(self):
        self._frames = []
        self._stream = None
        self._recording = False
        self._lock = threading.Lock()

    def start(self):
        if self._recording:
            return
        self._frames = []
        self._recording = True

        def callback(indata, frames, _time_info, status):
            with self._lock:
                self._frames.append(indata.copy())

        self._stream = sd.InputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="int16", callback=callback
        )
        self._stream.start()

    def stop(self) -> str:
        """Yozishni to'xtatadi va vaqtinchalik .wav faylga saqlab, yo'lini qaytaradi."""
        if not self._recording:
            return ""
        self._recording = False
        self._stream.stop()
        self._stream.close()

        with self._lock:
            if not self._frames:
                return ""
            audio = np.concatenate(self._frames, axis=0)

        tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        wavfile.write(tmp.name, SAMPLE_RATE, audio)
        return tmp.name

    @property
    def is_recording(self) -> bool:
        return self._recording
