"""
Backend xizmat qatlami: REST/WS marshrutlari va biznes-logika orasidagi ko'prik.

Ikki rejim:
  - **to'liq (lokal/Windows)**: `core.orchestrator` — barcha tool'lar, xotira,
    xavfsizlik tasdiqlari va lokal javoblar tizimi.
  - **cloud (Vercel)**: `core.local_responses` + LLM provider. Windows tool'lari
    yo'q (serverless muhitda ular mavjud emas), lekin suhbat ishlaydi.

Og'ir modullar (orchestrator, tools, hub) ataylab funksiya ichida import
qilinadi — shu tufayli Vercel'da Windows'ga xos kutubxonalar yuklanmaydi.
"""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path

from core.config import config

logger = logging.getLogger(__name__)

_STARTED_AT = time.time()

_CLOUD_SYSTEM_PROMPT = """\
Sen YUNASAN — Dostonning shaxsiy AI yordamchisi. Isming: Yuna.
Sen Dostonning shaxsiy AI yordamchisisan — qisqa, jonli va aniq ohangda gapirasan.
Har doim o'zbek tilida, qisqa va tushunarli javob ber.
Sen sun'iy intellekt ekanligingni yashirmaysan.
Bu cloud rejim: kompyuterni boshqarish (fayl, terminal, dastur) imkoniyati
yo'q. Bunday so'rovda buni ochiq ayt va oddiy maslahat ber.
"""


def _basename_files(files: list[str]) -> list[str]:
    """Mijozga to'liq Windows yo'lini oshkor qilmaymiz."""
    return [Path(path).name for path in files or []]


def _result_payload(result, user_id: int) -> dict:
    return {
        "text": result.text or "",
        "user_id": user_id,
        "source": getattr(result, "source", "llm"),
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
    if config.cloud_mode:
        return _cloud_chat(user_id, text, origin)

    from core.orchestrator import process_message

    return _result_payload(process_message(user_id, text, origin=origin), user_id)


def _cloud_chat(user_id: int, text: str, origin: str = "api") -> dict:
    """Serverless (Vercel) rejim: lokal javob yoki to'g'ridan-to'g'ri LLM."""
    from core import local_responses

    try:
        reply = local_responses.respond(text)
    except Exception:
        logger.exception("Lokal javob moduli xatosi (cloud)")
        reply = None
    if reply is not None:
        return {
            "text": reply.text,
            "user_id": user_id,
            "source": "local",
            "needs_confirmation": None,
            "files": [],
            # Dastur ochish cloud'da bajarilmaydi.
            "unsupported_action": reply.action,
        }

    from core.rules import YUNA_RULES
    from core import response_controller
    from memory import layered_memory
    from providers.factory import get_provider

    mem_ctx = ""
    try:
        mem_ctx = layered_memory.build_memory_context(user_id, text)
    except Exception:
        logger.exception("Cloud kunlik/oylik xotira yuklash xatosi")

    plan = response_controller.plan_response(text)
    sys_prompt = YUNA_RULES + "\n\n" + _CLOUD_SYSTEM_PROMPT + mem_ctx + plan.directive

    provider = get_provider()
    try:
        try:
            response = provider.chat(
                [
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": text},
                ],
                tools=None,
                max_tokens=plan.max_tokens,
            )
        except TypeError:
            response = provider.chat(
                [
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": text},
                ],
                tools=None,
            )
        answer = response_controller.refine_response(
            (response.text or "").strip(), plan=plan
        )
        if answer:
            try:
                layered_memory.record_conversation_turn(user_id, text, answer)
            except Exception:
                logger.exception("Cloud kunlik xotiraga yozish xatosi")
    except Exception as exc:  # noqa: BLE001
        logger.exception("Cloud LLM chaqiruvi muvaffaqiyatsiz")
        answer = (
            "⚠️ Cloud model bilan aloqada muammo chiqdi. "
            f"Birozdan so'ng qayta urinib ko'ring. (Xato: {exc})"
        )
    return {
        "text": answer or "(bo'sh javob)",
        "user_id": user_id,
        "source": "llm",
        "needs_confirmation": None,
        "files": [],
    }


# ---------------------------------------------------------------------------
# OpenAI-mos ko'prik (/v1/chat/completions)
#
# Android ilova "Maxsus" AI provayder sifatida shu backend'ga ulanadi:
#   base URL = https://<loyiha>.vercel.app/v1
#   model    = yuna
#   kalit    = BACKEND_API_KEY
# Windows ilovasi ham xuddi shu yo'l orqali ishlaydi
# (providers/yuna_backend_provider.py).
# ---------------------------------------------------------------------------


def _content_to_text(content) -> str:
    """OpenAI `content` (matn yoki content-part ro'yxati) -> oddiy matn."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict) and part.get("type") == "text":
                parts.append(str(part.get("text") or ""))
        return " ".join(p for p in parts if p)
    return ""


def _last_user_text(messages: list[dict]) -> str:
    for message in reversed(messages or []):
        if isinstance(message, dict) and message.get("role") == "user":
            text = _content_to_text(message.get("content")).strip()
            if text:
                return text
    return ""


def _normalize_messages(messages: list[dict]) -> list[dict]:
    """Faqat ruxsat etilgan maydonlarni qoldirib, xabarlarni tozalaydi."""
    normalized: list[dict] = []
    for message in messages or []:
        if not isinstance(message, dict):
            continue
        role = str(message.get("role") or "user").lower()
        if role not in ("system", "user", "assistant", "tool", "function"):
            role = "user"
        item: dict = {"role": role, "content": message.get("content", "")}
        for key in ("name", "tool_call_id", "tool_calls"):
            if message.get(key) is not None:
                item[key] = message[key]
        normalized.append(item)
    return normalized


def describe_image(image_data_url: str, prompt: str = "") -> str:
    """Backend tomonida data-URL rasmini vision model bilan tahlil qiladi.

    Cloud (Vercel) rejimida ham ishlaydi: `providers.vision` OpenRouter/Gemini
    vision modellarini tanlaydi, `yuna_backend` o'z-o'ziga murojaat qilmaydi.
    Xato bo'lsa RuntimeError/ValueError ko'tariladi - HTTP qatlami buni 502
    qilib qaytaradi, mijoz esa keyingi modelga o'tadi.
    """
    import base64

    from providers import vision

    header, _, encoded = (image_data_url or "").partition(",")
    if not header.startswith("data:image/") or not encoded:
        raise ValueError("rasm data-URL formati noto'g'ri")
    try:
        image = base64.b64decode(encoded, validate=True)
    except Exception as exc:  # noqa: BLE001
        raise ValueError("rasmni dekodlab bo'lmadi") from exc

    question = (prompt or "").strip() or (
        "Bu rasmda nima bor? O'zbek tilida qisqa va tushunarli tushuntir."
    )
    # Vercel funksiyasining 60s limitidan oldin tugashi uchun 45s.
    return vision.describe(image, question, timeout=45.0)


def _openai_tool_calls(tool_calls) -> list[dict]:
    result = []
    for index, call in enumerate(tool_calls or []):
        result.append(
            {
                "id": getattr(call, "call_id", "") or f"call_{index}",
                "type": "function",
                "function": {
                    "name": getattr(call, "name", ""),
                    "arguments": json.dumps(
                        getattr(call, "arguments", {}) or {}, ensure_ascii=False
                    ),
                },
            }
        )
    return result


def _cloud_openai_completion(
    messages: list[dict],
    text: str,
    tools: list[dict] | None,
    model: str,
    user_id: int = 0,
) -> dict:
    """Serverless rejimda OpenAI-mos so'rovni bajaradi."""
    from core.rules import YUNA_RULES
    from core import response_controller
    from memory import layered_memory
    from providers.factory import get_provider

    mem_ctx = ""
    try:
        mem_ctx = layered_memory.build_memory_context(user_id, text)
    except Exception:
        logger.exception("OpenAI ko'prigi xotira yuklash xatosi")

    provider = get_provider()

    # Tool'li rejim: model o'zi qaror qilsin (lokal intent aralashmaydi).
    if tools:
        if not any(m.get("role") == "system" for m in messages):
            messages = [{"role": "system", "content": YUNA_RULES + mem_ctx}, *messages]
        elif mem_ctx:
            messages = [
                {**m, "content": str(m.get("content") or "") + mem_ctx}
                if i == 0 and m.get("role") == "system"
                else m
                for i, m in enumerate(messages)
            ]
        try:
            response = provider.chat(messages, tools=tools)
        except Exception as exc:  # noqa: BLE001
            logger.exception("Cloud tool-LLM chaqiruvi muvaffaqiyatsiz")
            return {
                "text": f"⚠️ Cloud model bilan aloqada muammo: {exc}",
                "tool_calls": [],
                "model": model,
                "source": "llm",
            }
        return {
            "text": (response.text or "").strip(),
            "tool_calls": _openai_tool_calls(getattr(response, "tool_calls", [])),
            "model": getattr(response, "model", "") or model,
            "source": "llm",
        }

    # Oddiy suhbat: birinchi xabar bo'lsa lokal javob tezroq va bepul.
    user_turns = sum(1 for m in messages if m.get("role") == "user")
    if user_turns <= 1:
        from core import local_responses

        try:
            reply = local_responses.respond(text)
        except Exception:
            logger.exception("Lokal javob moduli xatosi (openai bridge)")
            reply = None
        if reply is not None:
            return {
                "text": reply.text,
                "tool_calls": [],
                "model": model,
                "source": "local",
            }

    prior_hist = [m for m in messages[:-1] if m.get("role") in ("user", "assistant")]
    plan = response_controller.plan_response(text, history=prior_hist)
    extra_ctx = mem_ctx + plan.directive
    if not any(m.get("role") == "system" for m in messages):
        messages = [
            {"role": "system", "content": YUNA_RULES + "\n\n" + _CLOUD_SYSTEM_PROMPT + extra_ctx},
            *messages,
        ]
    else:
        messages = [
            {**m, "content": str(m.get("content") or "") + extra_ctx}
            if i == 0 and m.get("role") == "system"
            else m
            for i, m in enumerate(messages)
        ]
    try:
        try:
            response = provider.chat(messages, tools=None, max_tokens=plan.max_tokens)
        except TypeError:
            response = provider.chat(messages, tools=None)
        answer = response_controller.refine_response(
            (response.text or "").strip(), plan=plan, history=prior_hist
        )
        if answer and text:
            try:
                layered_memory.record_conversation_turn(user_id, text, answer)
            except Exception:
                logger.exception("OpenAI ko'prigi kunlik xotira yozish xatosi")
    except Exception as exc:  # noqa: BLE001
        logger.exception("Cloud LLM chaqiruvi muvaffaqiyatsiz (openai bridge)")
        answer = (
            "⚠️ Cloud model bilan aloqada muammo chiqdi. "
            f"Birozdan so'ng qayta urinib ko'ring. (Xato: {exc})"
        )
    return {
        "text": answer or "(bo'sh javob)",
        "tool_calls": [],
        "model": getattr(response, "model", "") or model,
        "source": "llm",
    }


def openai_chat(
    messages: list[dict],
    user_id: int = 0,
    tools: list[dict] | None = None,
    model: str = "yuna",
) -> dict:
    """
    Android/Windows uchun OpenAI-mos suhbat ko'prigi.

    Qaytaradi: `{text, tool_calls, model, source}` — HTTP qatlami buni
    OpenAI `chat.completion` javobiga o'raydi.
    """
    normalized = _normalize_messages(messages)
    text = _last_user_text(normalized)
    if not text and not any(m.get("role") == "user" for m in normalized):
        return {"text": "Xabar bo'sh.", "tool_calls": [], "model": model, "source": "local"}

    if config.cloud_mode:
        try:
            return _cloud_openai_completion(normalized, text, tools, model, user_id=user_id)
        except Exception as exc:  # noqa: BLE001
            logger.exception("OpenAI ko'prigi xatosi")
            return {
                "text": f"⚠️ Backend xatosi: {exc}",
                "tool_calls": [],
                "model": model,
                "source": "llm",
            }

    from core.orchestrator import process_message

    result = process_message(user_id, text, origin="openai")
    return {
        "text": getattr(result, "text", "") or "",
        "tool_calls": [],
        "model": model,
        "source": getattr(result, "source", "llm"),
    }


def confirm(user_id: int, confirmation_id: str, approved: bool) -> str:
    if config.cloud_mode:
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


def devices() -> list[dict]:
    if config.cloud_mode:
        return []
    try:
        from net.hub_server import get_hub

        hub = get_hub()
        if hub is None:
            return []
        return [
            {"device_id": did, "name": name, "online": online, "last_seen": last_seen}
            for did, name, online, last_seen in hub.list_devices()
        ]
    except Exception:
        logger.exception("Qurilmalar ro'yxatini olish xatosi")
        return []


def health() -> dict:
    payload = {
        "status": "ok",
        "service": "yuna-backend",
        "mode": "cloud" if config.cloud_mode else "full",
        "uptime_seconds": round(time.time() - _STARTED_AT, 1),
        "provider": config.active_provider,
        "local_engine": bool(config.local_engine_enabled),
        "local_cache": bool(config.local_cache_enabled),
        "bot_expected": bool(config.telegram_token and config.bot_autostart),
    }
    if config.cloud_mode:
        payload["bot_mode"] = "webhook" if config.telegram_token else "off"
    return payload
