"""Audio keshi: bir xil matn qayta sintez qilinmaydi.

Fayllar `memory/audio_cache/<hash>.wav` da saqlanadi. Kesh o'lchami cheklangan:
eng eski fayllar o'chiriladi.
"""
from __future__ import annotations

import hashlib
import os
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
CACHE_DIR = BASE_DIR / "memory" / "audio_cache"
MAX_FILES = 200


def cache_dir() -> Path:
    override = os.getenv("SPEECH_CACHE_DIR", "").strip()
    return Path(override) if override else CACHE_DIR


def key_for(text: str, voice: str = "", rate: str = "1.0") -> str:
    raw = f"{voice}|{rate}|{text}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:32]


def get(text: str, voice: str = "", rate: str = "1.0") -> Path | None:
    path = cache_dir() / f"{key_for(text, voice, rate)}.wav"
    return path if path.is_file() and path.stat().st_size > 100 else None


def put(text: str, source_path: str | Path, voice: str = "", rate: str = "1.0") -> Path:
    directory = cache_dir()
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"{key_for(text, voice, rate)}.wav"
    data = Path(source_path).read_bytes()
    target.write_bytes(data)
    _cleanup(directory)
    return target


def _cleanup(directory: Path) -> None:
    try:
        files = sorted(directory.glob("*.wav"), key=lambda p: p.stat().st_mtime)
    except OSError:
        return
    for path in files[:-MAX_FILES]:
        try:
            path.unlink()
        except OSError:
            pass


def clear() -> None:
    directory = cache_dir()
    if not directory.is_dir():
        return
    for path in directory.glob("*.wav"):
        try:
            path.unlink()
        except OSError:
            pass


def stats() -> dict:
    directory = cache_dir()
    files = list(directory.glob("*.wav")) if directory.is_dir() else []
    size = sum(p.stat().st_size for p in files)
    return {"dir": str(directory), "files": len(files), "bytes": size, "max_files": MAX_FILES}
