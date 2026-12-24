"""Backend xizmat qatlami.

Barcha rejimlarda yagona deterministik yadro ishlatiladi:
  - to'liq (lokal/Windows): `core.orchestrator.process_message` + Windows tool'lari.
  - cloud: `intelligence.decision_engine` (tool'lar faqat laptop agent orqali).
Oddiy backend oqimi deterministik; OpenRouter faqat userbot origin'i uchun yoqiladi.
"""
from __future__ import annotations

import logging
import json
import os
import time
from pathlib import Path

import httpx

from core.config import config

logger = logging.getLogger(__name__)

_STARTED_AT = time.time()


class LLMUnavailableError(RuntimeError):
    """Eski interfeys uchun saqlangan xato (LLM endi ishlatilmaydi)."""


def _userbot_openrouter_chat(user_id: int, text: str) -> dict:
    """Userbot uchun alohida OpenRouter oqimi.

    Bu yo'l faqat ``origin=userbot`` bo'lganda ishlaydi. Model majburan bepul
    routerga cheklanadi; kalit backend muhitida qoladi va userbotga berilmaydi.
    """
    api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        return {"text": "", "user_id": user_id, "source": "ai_unavailable"}

    model = os.getenv("OPENROUTER_USERBOT_MODEL", "openrouter/free").strip()
    if model != "openrouter/free" and not model.endswith(":free"):
        logger.warning("Userbot OpenRouter modeli bepul emas: %s", model)
        return {"text": "", "user_id": user_id, "source": "ai_unavailable"}

    prompt_path = Path(__file__).resolve().parent.parent / "userbot" / "prompt.json"
    try:
        prompt_data = json.loads(prompt_path.read_text(encoding="utf-8"))
        system_prompt = "\n".join(
            [str(prompt_data.get("identity", ""))]
            + [str(item) for item in prompt_data.get("system", [])]
            + [str(prompt_data.get("output", ""))]
        )
    except Exception:
        logger.exception("Userbot prompt.json o'qilmadi")
        return {"text": "", "user_id": user_id, "source": "ai_unavailable"}
    try:
        response = httpx.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://yuna-backend-suc3.onrender.com",
                "X-Title": "Yuna userbot",
            },
            json={
                "model": model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": text},
                ],
                "temperature": 0.7,
                "max_tokens": 220,
            },
            timeout=25.0,
        )
        response.raise_for_status()
        data = response.json()
        answer = str(
            (((data.get("choices") or [{}])[0].get("message") or {}).get("content"))
            or ""
        ).strip()
        lowered = answer.lower()
        forbidden = ("traceback", "exception", "api error", "xatolik:", "failed to")
        if answer and not answer.startswith("{") and not any(x in lowered for x in forbidden):
            return {"text": answer, "user_id": user_id, "source": "openrouter_free"}
    except Exception:  # noqa: BLE001 - userbot lokal zaxiraga o'tadi
        logger.exception("Userbot OpenRouter javobi olinmadi")
    return {"text": "", "user_id": user_id, "source": "ai_unavailable"}


def _basename_files(files: list[str]) -> list[str]:
    """Mijozga to'liq Windows yo'lini oshkor qilmaymiz."""
    return [Path(path).name for path in files or []]


def _result_payload(result, user_id: int) -> dict:
    return {
        "text": result.text or "",
        "user_id": user_id,
        "source": getattr(result, "source", "deterministic"),
        "needs_confirmation": getattr(result, "needs_confirmation", None),
        "files": _basename_files(getattr(result, "files", [])),
    }


def chat(user_id: int, text: str, origin: str = "api") -> dict:
    """Bitta suhbat xabarini qayta ishlaydi va API javobini qaytaradi."""
    text = (text or "").strip()
    if not text:
        return {
            "text": "Xabar bo'sh.",
            "user_id": user_id,
            "source": "local",
            "needs_confirmation": None,
            "files": [],
        }
    if origin.strip().lower() == "userbot":
        return _userbot_openrouter_chat(user_id, text)
    if config.cloud_mode and not config.agent_bridge:
        return _cloud_chat(user_id, text, origin)

    from core.orchestrator import process_message

    return _result_payload(process_message(user_id, text, origin=origin), user_id)


def _cloud_chat(user_id: int, text: str, origin: str = "api") -> dict:
    """Cloud rejim: faqat matnli deterministik javob (Windows tool'lari yo'q)."""
    from intelligence.decision_engine import decide

    decision = decide(user_id, text, owner=True)
    if decision.kind == "tool":
        # Tool cloud'da mavjud emas (laptop agent ulanmagan).
        return {
            "text": (
                "Bu amal kompyuterda bajariladi, lekin hozir laptop agent ulanmagan. "
                "Laptop agentni ishga tushiring yoki buyruqni lokal botga yozing."
            ),
            "user_id": user_id,
            "source": "local",
            "needs_confirmation": None,
            "files": [],
            "unsupported_action": decision.tool,
        }
    try:
        from memory import layered_memory

        layered_memory.record_conversation_turn(user_id, text, decision.text or "")
    except Exception:
        logger.exception("Cloud kunlik xotiraga yozish xatosi")
    return {
        "text": decision.text or "",
        "user_id": user_id,
        "source": decision.source or "deterministic",
        "needs_confirmation": None,
        "files": [],
    }


def confirm(user_id: int, confirmation_id: str, approved: bool) -> str:
    if config.cloud_mode and not config.agent_bridge:
        return "Cloud rejimda tasdiqlanadigan amallar mavjud emas."
    from core.orchestrator import confirm_action

    return confirm_action(user_id, confirmation_id, approved)


def history(user_id: int, limit: int = 20) -> list[dict]:
    from memory import db

    return db.get_history(user_id, max(1, min(int(limit), 100)))


def memory_rollup(batch_size: int = 15, target_date: str | None = None) -> dict:
    from memory import layered_memory

    return layered_memory.rollup_and_cleanup(
        batch_size=batch_size, target_date=target_date
    )


def get_daily_memory(user_id: int, memory_date: str | None = None) -> dict | None:
    from memory import layered_memory

    return layered_memory.get_daily_memory(user_id, memory_date=memory_date)


def delete_daily_memory(user_id: int, memory_date: str) -> bool:
    from memory import layered_memory

    return layered_memory.delete_daily_memory(user_id, memory_date)


def list_monthly_memories(user_id: int, limit: int = 12) -> list[dict]:
    from memory import layered_memory

    return layered_memory.list_monthly_memories(user_id, limit=limit)


def delete_monthly_memory(user_id: int, year: int, month: int) -> bool:
    from memory import layered_memory

    return layered_memory.delete_monthly_memory(user_id, year, month)


def health() -> dict:
    payload = {
        "status": "ok",
        "service": "yuna-backend",
        "mode": "cloud" if config.cloud_mode else "full",
        "uptime_seconds": round(time.time() - _STARTED_AT, 1),
        "engine": "deterministic",
        "ai": False,
        "local_engine": bool(config.local_engine_enabled),
        "local_cache": bool(config.local_cache_enabled),
        "bot_expected": bool(config.telegram_token and config.bot_autostart),
    }
    if config.cloud_mode:
        payload["bot_mode"] = "webhook" if config.telegram_token else "off"
    return payload
