"""Deterministik agent yadrosi (AI-Free).

Xabar oqimi:
  lock tekshiruvi -> xotiraga yozish -> Decision Engine
  (local_responses -> intent/entity -> kontekst -> suhbat)
  -> xavfsizlik tekshiruvi (tasdiq) -> tool bajarish -> javob.

Hech qanday LLM, tarmoq modeli yoki ML ishlatilmaydi.
"""
from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as _FutureTimeout
from dataclasses import dataclass, field

from core.config import config
from core.tools_schema import FILE_SEND_TOOLS
from core.tool_bridge import execute as execute_tool
from core import safety
from intelligence.decision_engine import decide
from intelligence.response_engine import from_tool, is_error_result
from intelligence.context_engine import get_context
from memory import db, layered_memory

logger = logging.getLogger(__name__)

# Tool'larni timeout bilan bajarish uchun alohida thread pool
_tool_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="tool")

_TOOL_TIMEOUT_OVERRIDES = {"music_ops": 300}


@dataclass
class AgentResult:
    text: str
    needs_confirmation: dict | None = None
    files: list[str] = field(default_factory=list)
    source: str = "deterministic"


def _execute_tool_with_timeout(name: str, arguments: dict, user_id: int) -> str:
    future = _tool_pool.submit(execute_tool, name, arguments, user_id)
    limit = _TOOL_TIMEOUT_OVERRIDES.get(name) or config.tool_timeout_seconds
    try:
        return future.result(timeout=limit)
    except (TimeoutError, _FutureTimeout):
        logger.error("Tool '%s' %ss ichida tugamadi (timeout)", name, limit)
        return f"Xato: '{name}' tool'i {limit} soniyada tugamadi va bekor qilindi (timeout)."


def _run_tool_for_target(name: str, arguments: dict, user_id: int) -> tuple[str, list[str]]:
    result = _execute_tool_with_timeout(name, arguments, user_id)
    files = (
        [result]
        if name in FILE_SEND_TOOLS and not str(result).startswith("Xato")
        else []
    )
    return result, files


def _confirmation_message(tool_name: str, arguments: dict) -> str:
    args_preview = json.dumps(arguments, ensure_ascii=False)
    if len(args_preview) > 500:
        args_preview = args_preview[:500] + "...(qisqartirildi)"
    return (
        f"⚠️ Xavfli amal so'raldi: `{tool_name}`\n"
        f"Parametrlar: `{args_preview}`\n\n"
        f"Tasdiqlaysanmi?"
    )


def _record_turn(user_id: int, text: str, answer: str) -> None:
    try:
        layered_memory.record_conversation_turn(user_id, text, answer)
    except Exception:
        logger.exception("Kunlik xotiraga yozishda xato")


def _apply_context(user_id: int, decision, result_text: str = "", ok: bool = True) -> None:
    ctx = get_context()
    pending = decision.pending if ok else {}
    entities = decision.entities or {}
    if ok and decision.intent in ("find_file", "more_results"):
        entities = {**entities}
    ctx.update(user_id, decision.intent or "unknown", entities=entities, pending=pending)


def process_message(user_id: int, text: str, origin: str = "telegram") -> AgentResult:
    # Kompanion ekran qulfi ochiq bo'lsa, hech qanday buyruq bajarilmaydi.
    from core import lock_request

    if lock_request.screen_locked():
        return AgentResult(text=lock_request.LOCKED_MESSAGE, source="lock")

    db.add_message(user_id, "user", text)

    decision = decide(user_id, text, owner=True)

    if decision.kind == "tool":
        name = decision.tool
        args = decision.args or {}

        # Xavfli amal: tasdiq so'raymiz (tool hali bajarilmaydi).
        if safety.is_dangerous(name, args):
            confirmation_id = safety.create_pending_confirmation(user_id, name, args)
            msg = _confirmation_message(name, args)
            db.add_message(user_id, "assistant", msg)
            return AgentResult(
                text=msg,
                needs_confirmation={
                    "confirmation_id": confirmation_id,
                    "tool_name": name,
                    "arguments": args,
                },
                source="confirmation",
            )

        result, files = _run_tool_for_target(name, args, user_id)
        db.log_action(user_id, name, args, result)
        response = from_tool(name, result, decision.intent)
        text_out = response.text
        _apply_context(user_id, decision, text_out, ok=response.success)
        db.add_message(user_id, "assistant", text_out)
        _record_turn(user_id, text, text_out)
        return AgentResult(
            text=text_out, files=files, source=response.source
        )

    # Tayyor suhbat javobi.
    text_out = decision.text or ""
    _apply_context(user_id, decision)
    db.add_message(user_id, "assistant", text_out)
    _record_turn(user_id, text, text_out)
    return AgentResult(text=text_out, source=decision.source or "deterministic")


def confirm_action(user_id: int, confirmation_id: str, approved: bool) -> str:
    pending = safety.pop_pending(confirmation_id)
    if not pending:
        return "Bu so'rov muddati o'tgan yoki allaqachon bajarilgan."
    if pending["user_id"] != user_id:
        return "Bu so'rov senga tegishli emas."

    if not approved:
        db.add_message(user_id, "assistant", "Bekor qilindi.")
        return "❌ Bekor qilindi."

    tool_name = pending["tool_name"]
    arguments = pending["arguments"]
    result, tool_files = _run_tool_for_target(tool_name, arguments, user_id)
    db.log_action(user_id, tool_name, arguments, result)
    if tool_files:
        result = f"{result}\n\nFayllar: {', '.join(tool_files)}"

    # Kontekst: oxirgi fayl yo'li (keyingi buyruqlar uchun).
    if isinstance(arguments, dict) and arguments.get("path"):
        try:
            get_context().update(user_id, "confirmed", entities={"last_file": arguments["path"]})
        except Exception:
            pass

    final = f"✅ Bajarildi.\n\n{result}" if not is_error_result(result) else result
    db.add_message(user_id, "assistant", f"[{tool_name} bajarildi]: {result}")
    return final
