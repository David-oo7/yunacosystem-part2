"""
Matnni ovozga aylantirish — faqat edge-tts.

edge-tts Microsoft neural ovozlaridan foydalanadi (internet kerak, API kalit
kerak emas, o'zbek tilini qo'llab-quvvatlaydi: uz-UZ-MadinaNeural). Ovoz va
tezlik `config.yaml`/`.env` dan olinadi.

DIQQAT: edge-tts'ning eski versiyalari (masalan 6.1.12) Microsoft serveridan
403 "Invalid response status" oladi - shuning uchun requirements'da versiya
7.3.1+ talab qilinadi.
"""
import asyncio
import logging
import re
import tempfile
from pathlib import Path

import edge_tts

from core.config import config

logger = logging.getLogger(__name__)

# ---- Bitta urinish uchun maximal vaqt (UI qotmasligi uchun) ----
_TIMEOUT_SECONDS = 45
# Tarmoq xatosida qancha marta qayta urinamiz
_ATTEMPTS = 2


def _clean_for_speech(text: str) -> str:
    """Ovozli o'qish uchun matnni tozalaydi (markdown belgilari, ortiqcha bo'shliqlar)."""
    text = re.sub(r"```.*?```", " ", text or "", flags=re.S)
    text = re.sub(r"[*_`#>\[\]]+", "", text)
    text = re.sub(r"https?://\S+", "havola", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


# Prosodiya sozlamalari — 18-19 yoshli yumshoq qiz ovozi uchun moslashtirilgan.
# MadinaNeural + ko'tarilgan pitch + sekinroq sur'at + biroz past volume
# birgalikda yosh, mayinroq va yaqin gapirish hissini beradi.
_RATE = "-6%"      # sekinroq — shoshilmagan, yumshoq (tezlik 1.0 dagi baza)
_PITCH = "+15Hz"   # ingichka, yosh ohang
_VOLUME = "-6%"    # biroz past — yaqin, shivirlovchi effekt


def _edge_rate() -> str:
    """`tts_speed` (0.5-2.0) ni edge-tts foiziga aylantiradi.

    Baza -6%: tezlik 1.0 bo'lsa ovoz avvalgidek qoladi, shuning uchun mavjud
    sozlama buzilmaydi. 1.2 -> +14%, 0.8 -> -26%.
    """
    try:
        percent = int(round(-6 + (float(config.tts_speed) - 1.0) * 100))
    except Exception:  # noqa: BLE001
        percent = -6
    percent = max(-50, min(100, percent))
    return f"{percent:+d}%"


async def _communicate_save(text: str, output_path: str, voice: str, prosody: bool):
    if prosody:
        communicate = edge_tts.Communicate(
            text, voice, rate=_edge_rate(), pitch=_PITCH, volume=_VOLUME)
    else:
        communicate = edge_tts.Communicate(text, voice)
    await asyncio.wait_for(communicate.save(output_path), timeout=_TIMEOUT_SECONDS)


def _run_edge_tts(text: str, output_path: str) -> None:
    """edge-tts bilan mp3 yasash. Xato bo'lsa exception ko'tariladi."""
    voice = config.tts_voice
    loop = asyncio.new_event_loop()
    try:
        last_error: Exception | None = None
        for attempt in range(1, _ATTEMPTS + 1):
            # Avval tabiiy prosodiya bilan urinish; bo'lmasa oddiy rejim.
            for prosody in (True, False):
                try:
                    loop.run_until_complete(
                        _communicate_save(text, output_path, voice, prosody))
                    if Path(output_path).is_file() and Path(output_path).stat().st_size > 512:
                        return
                    raise RuntimeError("bo'sh fayl")
                except Exception as e:  # noqa: BLE001
                    last_error = e
        raise RuntimeError(str(last_error))
    finally:
        loop.close()


def synthesize_to_file(text: str, output_path: str | None = None) -> str:
    """Matnni audio faylga aylantiradi va fayl yo'lini qaytaradi (edge-tts)."""
    clean_text = _clean_for_speech(text)
    if not clean_text:
        clean_text = "Javob bo'sh."

    if output_path is None:
        tmp = tempfile.NamedTemporaryFile(suffix=".mp3", delete=False)
        output_path = tmp.name
        tmp.close()

    try:
        _run_edge_tts(clean_text, output_path)
        return output_path
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(
            f"Ovoz yaratib bo'lmadi (edge-tts: {str(e)[:180]}). "
            "Internet aloqasini tekshirib ko'ring."
        ) from e


def voice_status() -> str:
    """Diagnostika uchun: qaysi ovoz ishlatilmoqda."""
    return (
        f"provider=edge voice={config.tts_voice} "
        f"edge_tts={getattr(edge_tts, '__version__', '?')} "
        f"volume={config.tts_volume} urinishlar={_ATTEMPTS} "
        f"timeout={_TIMEOUT_SECONDS}s"
    )
