"""TTS menejeri: kutubxona -> kesh -> Windows SAPI.

Bu modul AI/ML ishlatmaydi. O'zbekcha matn uchun Windows'da SAPI ovozi
bo'lmasa, `VoiceUnavailableError` qaytadi (yashirin model qo'shilmaydi).
"""
from __future__ import annotations

import os
from pathlib import Path

from speech import audio_cache, audio_library
from speech.platform import onnx_uzbek_tts, windows_tts


class SpeechError(RuntimeError):
    """Umumiy ovoz xatosi."""


class VoiceUnavailableError(SpeechError):
    """Bu til/ovoz uchun AI-free ovoz mavjud emas."""


def _clean(text: str) -> str:
    import re

    text = re.sub(r"```.*?```", " ", text or "", flags=re.S)
    text = re.sub(r"[*_`#>\[\]]+", "", text)
    text = re.sub(r"https?://\S+", "havola", text)
    return re.sub(r"\s+", " ", text).strip()


def _detect_lang(text: str) -> str:
    try:
        from core.local_reply.normalize import detect_language
        return detect_language(text)
    except Exception:
        return "uz"


def _mms_uzbek_available() -> bool:
    """Masofaviy MMS modelini yoqmaymiz.

    `import tts` birinchi chaqiruvda HuggingFace'dan model yuklashga urinishi
    mumkin va Companion'ni uzoq vaqt band qiladi. Lokal ONNX fallback yetarli.
    """
    return False


def voice_status() -> str:
    from core.config import config

    voices = windows_tts.available_voices_text()
    lib = audio_library.stats()
    cache = audio_cache.stats()
    uz_mms = "backup" if _mms_uzbek_available() else "missing"
    return (
        f"provider=windows-sapi uz_mms={uz_mms} voice={config.tts_voice or 'system'} "
        f"installed=[{voices}] library={lib['available']} clips "
        f"cache={cache['files']} files volume={config.tts_volume}"
    )


def synthesize_to_file(text: str, output_path: str | None = None,
                       voice: str | None = None) -> str:
    """Matnni audio faylga aylantiradi va fayl yo'lini qaytaradi."""
    clean = _clean(text) or "Javob bo'sh."
    from core.config import config

    # 1) Oldindan yozilgan audio kutubxona (aynan mos matn).
    clip = audio_library.find(clean)
    if clip is not None:
        if output_path:
            Path(output_path).write_bytes(clip.read_bytes())
            return output_path
        return str(clip)

    lang = _detect_lang(clean)
    requested = (voice if voice is not None else config.tts_voice) or ""

    # Internet TTS ataylab ishlatilmaydi: u tarmoq javobini kutib Companion'ni
    # sekinlashtirishi mumkin. Faqat offline ovoz yo'llari qoladi.
    info = windows_tts.select_voice(requested, lang)

    # 1.5) Meta MMS-TTS (facebook/mms-tts-uzb-script_cyrillic) — asosiy oflayn o'zbekcha ovoz.
    if info is None and lang == "uz" and _mms_uzbek_available():
        voice_tag = "uz-mms-cyrl"
        cached = audio_cache.get(clean, voice_tag, str(config.tts_speed))
        if cached is not None:
            if output_path:
                Path(output_path).write_bytes(cached.read_bytes())
                return output_path
            return str(cached)
        target = output_path or str(
            Path(audio_cache.cache_dir()) / f"tts_{audio_cache.key_for(clean, voice_tag)}.wav"
        )
        Path(target).parent.mkdir(parents=True, exist_ok=True)
        try:
            import tts as _mms_tts

            _mms_tts.gapir(clean, target, volume=config.tts_volume)
            try:
                audio_cache.put(clean, target, voice_tag, str(config.tts_speed))
            except OSError:
                pass
            return target
        except Exception:
            # Zaxira: eski ONNX moduli o'chirilmagan, xatoda unga o'tiladi.
            pass

    # 1.6) Zaxira: offline o'zbekcha ONNX TTS.
    onnx_enabled = os.getenv("YUNA_ENABLE_ONNX_TTS", "0").strip().lower() in (
        "1", "true", "yes", "on"
    )
    if info is None and lang == "uz" and onnx_enabled and onnx_uzbek_tts.is_available():
        voice_tag = "uz-onnx-girl"
        cached = audio_cache.get(clean, voice_tag, str(config.tts_speed))
        if cached is not None:
            if output_path:
                Path(output_path).write_bytes(cached.read_bytes())
                return output_path
            return str(cached)
        target = output_path or str(
            Path(audio_cache.cache_dir()) / f"tts_{audio_cache.key_for(clean, voice_tag)}.wav"
        )
        Path(target).parent.mkdir(parents=True, exist_ok=True)
        onnx_uzbek_tts.synthesize(clean, target, volume=config.tts_volume)
        try:
            audio_cache.put(clean, target, voice_tag, str(config.tts_speed))
        except OSError:
            pass
        return target

    if info is None and lang == "uz" and requested:
        # Sozlamada yozilgan ovoz o'zbekcha bo'lsa-yu, tizimda bo'lmasa:
        # boshqa til ovoziga o'tmaymiz - aniq xabar beramiz.
        raise VoiceUnavailableError(
            f"O'zbekcha ovoz '{requested}' Windows SAPI'da topilmadi. "
            "Oldindan yozilgan audio qo'shing (speech/audio_library) yoki "
            "rus/ingliz matni uchun o'rnatilgan ovozni tanlang. "
            f"Mavjud ovozlar: {windows_tts.available_voices_text()}"
        )
    if info is None:
        info = windows_tts.select_voice("", lang)
    if info is None:
        raise VoiceUnavailableError(
            "Mos Windows SAPI ovozi topilmadi. "
            f"Mavjud ovozlar: {windows_tts.available_voices_text()}"
        )

    # 2) Kesh.
    cached = audio_cache.get(clean, info["name"], str(config.tts_speed))
    if cached is not None:
        if output_path:
            Path(output_path).write_bytes(cached.read_bytes())
            return output_path
        return str(cached)

    # 3) Windows SAPI sintezi.
    target = output_path or str(
        Path(audio_cache.cache_dir()) / f"tts_{audio_cache.key_for(clean, info['name'])}.wav"
    )
    Path(target).parent.mkdir(parents=True, exist_ok=True)
    windows_tts.synthesize(
        clean,
        target,
        voice=info["name"],
        speed=config.tts_speed,
        volume=config.tts_volume,
    )
    try:
        audio_cache.put(clean, target, info["name"], str(config.tts_speed))
    except OSError:
        pass
    return target
