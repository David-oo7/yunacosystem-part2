"""
Vosita ko'prigi: cloud jarayoni tool'ni qayerda bajarishni shu yerdan biladi.

Ikki holat:
  - **lokal** (standart): `core.tools_registry.execute_tool` — tool shu
    kompyuterda bajariladi (Windows bot, kompanion).
  - **masofaviy** (`AGENT_BRIDGE=1` + agent ulangan): so'rov WebSocket orqali
    laptop agentga yuboriladi va natija qaytadi.

Cloud kod `core.tools_registry` ni to'g'ridan-to'g'ri import qilmaydi, chunki u
mss/cv2 kabi Windows kutubxonalarini yuklaydi. Shu sababli bitta kirish nuqtasi
— `execute()`.
"""
from __future__ import annotations

import logging
from typing import Callable

logger = logging.getLogger(__name__)

# (tool, arguments, user_id) -> natija matni
_remote: Callable[[str, dict, int | None], str] | None = None


def set_remote(executor: Callable[[str, dict, int | None], str] | None) -> None:
    """Masofaviy bajaruvchini o'rnatadi (None -> lokal rejim)."""
    global _remote
    _remote = executor
    logger.info("Vosita rejimi: %s", "laptop agent" if executor else "lokal")


def remote_active() -> bool:
    return _remote is not None


def execute(name: str, arguments: dict, user_id: int | None = None) -> str:
    """Tool'ni joriy rejimda bajaradi va natija matnini qaytaradi."""
    executor = _remote
    if executor is None:
        from core.tools_registry import execute_tool  # Windows tool'lari shu yerda

        return execute_tool(name, arguments, user_id)
    try:
        return executor(name, arguments, user_id)
    except Exception as exc:  # noqa: BLE001 - bot yiqilmasin
        logger.warning("Masofaviy tool xatosi (%s): %s", name, exc)
        return f"Xato ({name}): {exc}"
