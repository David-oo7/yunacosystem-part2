"""Oldindan yozilgan o'zbekcha audio javoblar kutubxonasi.

AI/ML ishlatilmaydi: `speech/audio_library/manifest.json` da yozilgan matnlar
va WAV fayllar qo'lda joylashtiriladi. `find(text)` aynan mos klipni qaytaradi.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DIR = BASE_DIR / "audio_library"
MANIFEST_NAME = "manifest.json"


def library_dir() -> Path:
    override = os.getenv("SPEECH_LIBRARY_DIR", "").strip()
    return Path(override) if override else DEFAULT_DIR


def _normalize(text: str) -> str:
    text = (text or "").lower().replace("’", "'").replace("`", "'")
    text = re.sub(r"[^\w'\s]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def load_manifest() -> dict:
    """Manifest: `{"clips": [{"text": "...", "file": "clip.wav"}]}`."""
    path = library_dir() / MANIFEST_NAME
    if not path.is_file():
        return {"clips": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"clips": []}
    if isinstance(data, dict) and isinstance(data.get("clips"), list):
        return data
    if isinstance(data, dict):
        # Eski uslub: {"matn": "fayl.wav"}
        clips = [
            {"text": str(k), "file": str(v)}
            for k, v in data.items()
            if isinstance(v, str)
        ]
        return {"clips": clips}
    return {"clips": []}


def find(text: str) -> Path | None:
    """Matnga aynan mos keladigan tayyor WAV faylini qaytaradi."""
    key = _normalize(text)
    if not key:
        return None
    root = library_dir()
    for clip in load_manifest().get("clips", []):
        if not isinstance(clip, dict):
            continue
        if _normalize(str(clip.get("text", ""))) != key:
            continue
        path = root / str(clip.get("file", ""))
        if path.is_file() and path.stat().st_size > 100:
            return path
    return None


def stats() -> dict:
    root = library_dir()
    clips = load_manifest().get("clips", [])
    available = 0
    for clip in clips:
        if not isinstance(clip, dict):
            continue
        path = root / str(clip.get("file", ""))
        if path.is_file() and path.stat().st_size > 100:
            available += 1
    return {
        "dir": str(root),
        "clips": len(clips),
        "available": available,
    }
