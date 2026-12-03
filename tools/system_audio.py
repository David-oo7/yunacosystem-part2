"""
Tizim audio chiqishini "eshitish" (Windows WASAPI loopback).

Laptop nimani ijro etayotganini (musiqa/kino) kompanion ham birga
tinglashi uchun chiqish audiosining RMS (balandlik) qiymatini o'lchaydi.
Bu faqat TINISH — hech narsa yozib saqlanmaydi.
"""
import time

import numpy as np

try:
    import pyaudiowpatch as pyaudio
    LOOPBACK_OK = True
except Exception:  # pragma: no cover - kutubxona bo'lmasa funksiya None qaytaradi
    LOOPBACK_OK = False


def _loopback_device(p):
    """Default dinamiklarga mos [Loopback] qurilmasini topadi."""
    wasapi_info = p.get_host_api_info_by_type(pyaudio.paWASAPI)
    speakers = p.get_device_info_by_index(wasapi_info["defaultOutputDevice"])
    if speakers.get("isLoopbackDevice"):
        return speakers
    for lb in p.get_loopback_device_info_generator():
        if speakers["name"] in lb["name"]:
            return lb
    return None


def _capture(seconds: float):
    """(rms, mono_int16 numpy, sample_rate) qaytaradi.
    Xato/loopback yo'q bo'lsa (None, None, 0)."""
    if not LOOPBACK_OK or seconds <= 0:
        return None, None, 0
    p = pyaudio.PyAudio()
    try:
        dev = _loopback_device(p)
        if dev is None:
            return None, None, 0
        chunk = 1024
        rate = int(dev["defaultSampleRate"])
        channels = max(1, int(dev["maxInputChannels"]))
        stream = p.open(format=pyaudio.paInt16, channels=channels, rate=rate,
                        input=True, input_device_index=dev["index"],
                        frames_per_buffer=chunk)
        frames = []
        try:
            deadline = time.time() + seconds
            while time.time() < deadline:
                # MUHIM: WASAPI loopback tizim JIM bo'lganda kadr
                # yubormaydi — shuning uchun bloklanuvchi read o'rniga
                # mavjud kadrlarni so'raymiz (aks holda abadiy qotadi).
                if stream.get_read_available() >= chunk:
                    data = stream.read(chunk, exception_on_overflow=False)
                    frames.append(np.frombuffer(data, dtype=np.int16))
                else:
                    time.sleep(0.05)
        finally:
            stream.stop_stream()
            stream.close()
        if not frames:
            return 0.0, np.zeros(0, dtype=np.int16), rate   # mutlaq jimlik
        audio = np.concatenate(frames)
        if channels > 1:                      # stereo -> mono aralashma
            audio = audio.reshape(-1, channels).mean(axis=1).astype(np.int16)
        rms = float(np.sqrt(np.mean((audio.astype(np.float32) / 32768.0) ** 2)))
        return rms, audio, rate
    except Exception:
        return None, None, 0
    finally:
        p.terminate()


def system_audio_capture(seconds: float = 3.0):
    """Chiqish (loopback) audiosini yozib, (rms, mono_int16, rate) qaytaradi.
    Loopback mavjud bo'lmasa yoki xato bo'lsa (None, None, 0)."""
    return _capture(seconds)


def save_wav(path: str, chunks, rate: int) -> str:
    """int16 mono numpy bo'laklari ro'yxatini WAV faylga yozadi."""
    import wave
    mono = np.concatenate(list(chunks)).astype(np.int16)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(rate))
        wf.writeframes(mono.tobytes())
    return path
