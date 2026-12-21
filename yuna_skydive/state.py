"""Skydive ON/OFF holati: kompanion va Yuna boti uchun umumiy fayl.

Holat `memory/skydive_state.json` da saqlanadi. Fayl bo'lmasa skydive
yoqilgan hisoblanadi (eski xatti-harakat saqlanadi). Yo'lni
`SKYDIVE_STATE_PATH` env orqali o'zgartirish mumkin (testlar uchun).
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_STATE_PATH = BASE_DIR / "memory" / "skydive_state.json"

_lock = threading.Lock()


def state_path() -> Path:
    override = os.getenv("SKYDIVE_STATE_PATH", "").strip()
    return Path(override) if override else DEFAULT_STATE_PATH


def is_enabled() -> bool:
    """Skydive yoqilganmi. Fayl yo'q yoki buzuq bo'lsa - True."""
    try:
        with open(state_path(), "r", encoding="utf-8") as handle:
            data = json.load(handle) or {}
    except (OSError, ValueError):
        return True
    value = data.get("enabled", True)
    if isinstance(value, str):
        return value.strip().lower() not in ("0", "false", "no", "off", "yo'q", "yoq")
    return bool(value)


def set_enabled(enabled: bool) -> bool:
    """Skydive holatini saqlaydi va yangi qiymatni qaytaradi."""
    value = bool(enabled)
    path = state_path()
    with _lock:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            with open(tmp, "w", encoding="utf-8") as handle:
                json.dump({"enabled": value}, handle)
            os.replace(tmp, path)
        except OSError:
            return is_enabled()
    return value
