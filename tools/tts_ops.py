"""
Matnni ovozga aylantirish.

Asosiy yo'l — VoiceLab (voicelab.uz, o'zbek ayol ovozi, API kalit kerak).
Kalit `.env` dagi VOICELAB_API_KEY orqali beriladi; ovoz, til, tezlik va model
`config.yaml`/`.env` dan olinadi (tools/voicelab_tts.py).

Zaxira yo'llar (VoiceLab sozlanmagan yoki xato bergan bo'lsa):
  1) edge-tts — Microsoft neural ovozlari (internet kerak, kalit kerak emas,
     o'zbek tilini qo'llab-quvvatlaydi: uz-UZ-MadinaNeural);
  2) Windows'ning o'z SAPI ovozi (System.Speech orqali, PowerShell chaqiruv).

Shu tarzda bitta xizmat ishlamasa ham ovozli javob o'lib qolmaydi.

DIQQAT: edge-tts'ning eski versiyalari (masalan 6.1.12) Microsoft serveridan
403 "Invalid response status" oladi - shuning uchun requirements'da versiya
7.3.1+ talab qilinadi.
"""
import asyncio
import logging
import os
import re
import subprocess
import tempfile
from pathlib import Path

import edge_tts

from core.config import config
from tools import voicelab_tts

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


def _voicelab_enabled() -> bool:
    """VoiceLab asosiy yo'l sifatida ishlatiladimi?

    Shartlar: provider `edge` ga majburan o'rnatilmagan VA VoiceLab kaliti
    hamda voice_id mavjud. Kalit bo'lmasa xatti-harakat avvalgidek qoladi
    (edge-tts -> Windows SAPI).
    """
    try:
        if config.tts_provider == "edge":
            return False
        return voicelab_tts.is_configured()
    except Exception as exc:  # noqa: BLE001 - sozlama o'qilmasa VoiceLab o'chiq
        logger.debug("VoiceLab holatini aniqlab bo'lmadi: %s", exc)
        return False


def _run_voicelab(text: str, output_path: str) -> str:
    """VoiceLab bilan WAV yasaydi va haqiqiy fayl yo'lini qaytaradi.

    `tools/voicelab_tts.py` matnni 5000 belgidan bo'laklaydi, tezlikni
    0.5-2.0 oralig'ida qisqartiradi va bo'laklarni bitta WAV ga birlashtiradi.
    """
    wav_path = str(Path(output_path).with_suffix(".wav"))
    result = voicelab_tts.synthesize_to_file(text, wav_path)
    if not Path(result).is_file() or Path(result).stat().st_size < 512:
        raise RuntimeError("VoiceLab bo'sh audio fayl qaytardi")
    return result


_POWERSHELL_FALLBACK = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$src = Get-Content -Raw -Encoding UTF8 '%TXT%'
$dst = '%WAV%'
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$synth.Rate = -1
$synth.Volume = 95
$synth.SetOutputToWaveFile($dst)
$synth.Speak($src)
$synth.Dispose()
"""


def _run_sapi_fallback(text: str, output_path: str) -> None:
    """Internet/edge-tts ishlamasa: Windows SAPI ovozi bilan wav yasaymiz."""
    txt_path = Path(output_path).with_suffix(".tts.txt")
    txt_path.write_text(text, encoding="utf-8")
    script = _POWERSHELL_FALLBACK.replace(
        "%TXT%", str(txt_path).replace("'", "''")).replace(
        "%WAV%", str(output_path).replace("'", "''"))
    ps_script = Path(tempfile.gettempdir()) / "aelira_tts_fallback.ps1"
    ps_script.write_text(script, encoding="utf-8")
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
             "-File", str(ps_script)],
            timeout=90, check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"SAPI zaxira ovozi: {e}") from e
    finally:
        try:
            txt_path.unlink(missing_ok=True)
            ps_script.unlink(missing_ok=True)
        except OSError:
            pass
    if not Path(output_path).is_file() or Path(output_path).stat().st_size < 512:
        raise RuntimeError("SAPI zaxira ovozi ham fayl yozmadi")


def synthesize_to_file(text: str, output_path: str | None = None) -> str:
    """Matnni audio faylga aylantiradi va fayl yo'lini qaytaradi.

    Tartib: VoiceLab (wav, o'zbek ovozi) -> edge-tts (mp3, neural) ->
    Windows SAPI (wav). VoiceLab sozlanmagan bo'lsa darhol edge-tts.
    """
    clean_text = _clean_for_speech(text)
    if not clean_text:
        clean_text = "Javob bo'sh."

    if output_path is None:
        tmp = tempfile.NamedTemporaryFile(suffix=".mp3", delete=False)
        output_path = tmp.name
        tmp.close()

    # 1) VoiceLab — asosiy yo'l (agar kalit/voice_id sozlangan bo'lsa).
    voicelab_error: Exception | None = None
    if _voicelab_enabled():
        try:
            wav_path = _run_voicelab(clean_text, output_path)
            if wav_path != output_path and Path(output_path).exists():
                try:
                    os.remove(output_path)   # bo'sh mp3 izi qolmasin
                except OSError:
                    pass
            return wav_path
        except Exception as e:  # noqa: BLE001
            voicelab_error = e
            logger.warning("VoiceLab ishlamadi, edge-tts ga qaytamiz: %s", e)
            try:
                Path(output_path).with_suffix(".wav").unlink(missing_ok=True)
            except OSError:
                pass

    # 2) edge-tts (mp3, neural).
    edge_error: Exception | None = None
    try:
        _run_edge_tts(clean_text, output_path)
        return output_path
    except Exception as e:  # noqa: BLE001
        edge_error = e

    # 3) Zaxira: SAPI (wav) - mp3 kengaytmasini wav'ga almashtiramiz, chunki
    # MCI/pleyer fayl turini kengaytmadan aniqlaydi.
    fallback_path = str(Path(output_path).with_suffix(".wav"))
    try:
        _run_sapi_fallback(clean_text, fallback_path)
        if fallback_path != output_path and Path(output_path).exists():
            try:
                os.remove(output_path)   # yarim yozilgan mp3 qolmasin
            except OSError:
                pass
        return fallback_path
    except Exception as sapi_error:  # noqa: BLE001
        parts = []
        if voicelab_error is not None:
            parts.append(f"VoiceLab: {str(voicelab_error)[:150]}")
        parts.append(f"edge-tts: {str(edge_error)[:180]}")
        parts.append(f"Windows ovozi: {str(sapi_error)[:120]}")
        raise RuntimeError(
            "Ovoz yaratib bo'lmadi. " + "; ".join(parts) + ". "
            "Internet/alohida sozlamani tekshirib ko'ring."
        ) from sapi_error


def voice_status() -> str:
    """Diagnostika uchun: qaysi ovoz va qaysi yo'l ishlatilmoqda."""
    provider = config.tts_provider
    if provider == "edge":
        vl = "o'chirilgan (tts_provider=edge)"
    elif voicelab_tts.is_configured():
        vl = (f"tayyor voice={config.voicelab_voice_id} "
              f"lang={config.voicelab_language} speed={config.tts_speed}")
    else:
        vl = "kalit yo'q (VOICELAB_API_KEY)"
    return (
        f"provider={provider} voicelab={vl} voice={config.tts_voice} "
        f"edge_tts={getattr(edge_tts, '__version__', '?')} "
        f"volume={config.tts_volume} fallback=edge_tts->windows_sapi "
        f"urinishlar={_ATTEMPTS} timeout={_TIMEOUT_SECONDS}s"
    )
