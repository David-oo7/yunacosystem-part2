"""Telegram uchun audio javob: WAV -> OGG/Opus (ffmpeg bo'lsa), aks holda WAV."""
from __future__ import annotations

import subprocess
from pathlib import Path

from speech import audio_cache
from speech.platform import windows_tts


def synthesize_voice(text: str, voice: str = "", lang: str = "") -> str:
    """Ovozli javob faylini qaytaradi (OGG yoki WAV)."""
    info = windows_tts.select_voice(voice, lang)
    if info is None:
        raise windows_tts.WindowsTTSError(
            "Mos Windows SAPI ovozi topilmadi (o'zbekcha ovoz o'rnatilmagan)."
        )
    cached = audio_cache.get(text, info["name"])
    wav_path = cached
    if wav_path is None:
        tmp = Path(audio_cache.cache_dir())
        tmp.mkdir(parents=True, exist_ok=True)
        raw = tmp / f"ttg_{audio_cache.key_for(text, info['name'])}.wav"
        windows_tts.synthesize(text, str(raw), voice=info["name"])
        wav_path = audio_cache.put(text, raw, info["name"])
        try:
            raw.unlink(missing_ok=True)
        except OSError:
            pass
    ogg = _to_ogg(wav_path)
    return str(ogg or wav_path)


def _to_ogg(wav_path: Path) -> Path | None:
    """ffmpeg (imageio-ffmpeg yoki PATH) orqali OGG/Opus yasaydi. Bo'lmasa None."""
    ffmpeg = None
    try:
        import imageio_ffmpeg  # type: ignore

        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        ffmpeg = "ffmpeg"
    target = wav_path.with_suffix(".ogg")
    if target.is_file() and target.stat().st_size > 100:
        return target
    try:
        proc = subprocess.run(
            [ffmpeg, "-y", "-i", str(wav_path), "-c:a", "libopus", "-b:a", "48k", str(target)],
            capture_output=True,
            timeout=60,
        )
    except Exception:
        return None
    if proc.returncode == 0 and target.is_file() and target.stat().st_size > 100:
        return target
    return None
