"""Yuna Skydive - ekranni ko'rib boshqaradigan agent.

Asosiy kirish nuqtasi (Yuna va CLI uchun):
    run_task(task, dry_run=False) -> o'zbekcha natija matni
    update_task(task) -> joriy vazifa matnini o'zgartiradi
    stop_task() -> ishlayotgan agentni to'xtatadi
"""
from __future__ import annotations

import threading

from . import state
from .agent import SkydiveAgent, TaskResult
from .config import ConfigError, SkydiveConfig, load_config

__all__ = [
    "run_task",
    "update_task",
    "stop_task",
    "state",
    "SkydiveAgent",
    "TaskResult",
    "SkydiveConfig",
    "ConfigError",
]

# Hozir ishlayotgan agent (update_task / stop_task uchun).
_CURRENT_AGENT: SkydiveAgent | None = None
_CURRENT_LOCK = threading.Lock()


def run_task(task: str, *, dry_run: bool = False) -> str:
    """Vazifani butunlay bajaradi va qisqa o'zbekcha natija matnini qaytaradi.

    Xato bo'lsa ham agent yiqilmaydi - tushunarli matn qaytadi.
    """
    global _CURRENT_AGENT
    try:
        config = load_config(require_api_key=not dry_run, dry_run=dry_run)
    except ConfigError as exc:
        return str(exc)
    except Exception as exc:  # noqa: BLE001 - foydalanuvchiga sababni ko'rsatamiz
        return f"⚠️ Skydive sozlamasida xato: {exc}"

    overlay = None
    try:
        from .overlay import SkydiveOverlay

        if SkydiveOverlay.available():
            overlay = SkydiveOverlay()
    except Exception:  # noqa: BLE001 - overlay ixtiyoriy
        overlay = None

    agent = SkydiveAgent(config, overlay=overlay)
    with _CURRENT_LOCK:
        _CURRENT_AGENT = agent
    try:
        result = agent.run(task)
    except Exception as exc:  # noqa: BLE001 - agent yiqilib qolmasin
        result = TaskResult(status="error", steps=0, message=f"Xato: {exc}")
    finally:
        with _CURRENT_LOCK:
            if _CURRENT_AGENT is agent:
                _CURRENT_AGENT = None
    return result.message


def update_task(task: str) -> None:
    """Ishlayotgan agentga yangi vazifa matnini beradi."""
    with _CURRENT_LOCK:
        agent = _CURRENT_AGENT
    if agent is not None:
        agent.update_task(task)


def stop_task() -> None:
    """Ishlayotgan agentni xavfsiz to'xtatadi."""
    with _CURRENT_LOCK:
        agent = _CURRENT_AGENT
    if agent is not None:
        agent.stop()
