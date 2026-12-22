"""Windows SAPI (System.Speech) orqali AI-free TTS.

Internet, API kalit va ML model kerak emas. PowerShell `System.Speech` dan
foydalanadi (Windows tarkibida mavjud).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_PS = "powershell.exe" if sys.platform == "win32" else "powershell"

_SYNTH_SCRIPT = r"""
param([string]$TextFile, [string]$OutFile, [string]$VoiceName, [int]$Rate, [int]$Volume)
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
if ($VoiceName -ne '') {
  try { $s.SelectVoice($VoiceName) } catch { }
}
$s.Rate = $Rate
$s.Volume = $Volume
$text = [System.IO.File]::ReadAllText($TextFile, [System.Text.Encoding]::UTF8)
$s.SetOutputToWaveFile($OutFile)
$s.Speak($text)
$s.Dispose()
"""

_VOICES_SCRIPT = r"""
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$items = @()
foreach ($v in $s.GetInstalledVoices()) {
  $info = $v.VoiceInfo
  $items += @{ name = $info.Name; culture = $info.Culture.Name; gender = $info.Gender.ToString() }
}
$s.Dispose()
$items | ConvertTo-Json -Compress
"""


class WindowsTTSError(RuntimeError):
    """SAPI sintezi muvaffaqiyatsiz."""


def available() -> bool:
    return sys.platform == "win32"


def list_voices() -> list[dict]:
    """O'rnatilgan SAPI ovozlari ro'yxati."""
    if not available():
        return []
    try:
        proc = subprocess.run(
            [_PS, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", _VOICES_SCRIPT],
            capture_output=True,
            text=True,
            timeout=15,
            creationflags=CREATE_NO_WINDOW,
        )
    except Exception:
        return []
    raw = (proc.stdout or "").strip()
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except ValueError:
        return []
    if isinstance(data, dict):
        data = [data]
    return [item for item in data if isinstance(item, dict) and item.get("name")]


def select_voice(requested: str = "", lang: str = "") -> dict | None:
    """Matn tiliga mos SAPI ovozini tanlaydi.

    `requested` o'rnatilgan ovoz nomiga teng bo'lsa - o'sha olinadi.
    Til bo'yicha qidirilganda avval ayol ovozi afzal ko'riladi.
    """
    voices = list_voices()
    if not voices:
        return None
    if requested:
        for voice in voices:
            if voice.get("name", "").lower() == requested.lower():
                return voice
    lang = (lang or "").lower()
    if lang in ("ru", "en"):
        matches = [v for v in voices if str(v.get("culture", "")).lower().startswith(lang)]
        if matches:
            female = [v for v in matches if str(v.get("gender", "")).lower() == "female"]
            return (female or matches)[0]
    return None


def synthesize(text: str, output_path: str, voice: str = "", speed: float = 1.0,
               volume: int = 100) -> str:
    """Matnni WAV faylga sintez qiladi. Xatoda WindowsTTSError ko'taradi."""
    if not available():
        raise WindowsTTSError("Windows SAPI faqat Windows'da ishlaydi.")
    if not (text or "").strip():
        raise WindowsTTSError("Matn bo'sh.")
    try:
        rate = int(round((float(speed) - 1.0) * 10))
    except (TypeError, ValueError):
        rate = 0
    rate = max(-10, min(10, rate))
    try:
        vol = max(0, min(100, int(volume)))
    except (TypeError, ValueError):
        vol = 100

    workdir = Path(tempfile.mkdtemp(prefix="yuna_tts_"))
    text_file = workdir / "text.txt"
    script_file = workdir / "synth.ps1"
    try:
        text_file.write_text(text, encoding="utf-8")
        script_file.write_text(_SYNTH_SCRIPT, encoding="utf-8")
        proc = subprocess.run(
            [
                _PS, "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", str(script_file),
                "-TextFile", str(text_file),
                "-OutFile", str(output_path),
                "-VoiceName", voice or "",
                "-Rate", str(rate),
                "-Volume", str(vol),
            ],
            capture_output=True,
            text=True,
            timeout=60,
            creationflags=CREATE_NO_WINDOW,
        )
        out = Path(output_path)
        if proc.returncode != 0 or not out.is_file() or out.stat().st_size < 100:
            detail = (proc.stderr or proc.stdout or "").strip()[:200]
            raise WindowsTTSError(f"SAPI sintezi xatosi: {detail or 'bo\'sh fayl'}")
        return str(out)
    except subprocess.TimeoutExpired as exc:
        raise WindowsTTSError("SAPI sintezi vaqt tugadi.") from exc
    except OSError as exc:
        raise WindowsTTSError(f"PowerShell ishga tushmadi: {exc}") from exc
    finally:
        for path in (text_file, script_file):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        try:
            workdir.rmdir()
        except OSError:
            pass


def available_voices_text() -> str:
    voices = list_voices()
    if not voices:
        return "(o'rnatilgan SAPI ovozi topilmadi)"
    return ", ".join(f"{v['name']} ({v.get('culture', '?')})" for v in voices)
