"""Kompanion uchun lokal javob (egasiga, Yuki / Dinora uslubida).

Bank: companion_desktop/local_replies/*.json
Dvigatel: core.local_reply.engine.LocalReplyEngine (umumiy)
"""
from __future__ import annotations

from core.local_reply.bank import COMPANION_DIR, Bank
from core.local_reply.engine import LocalReply, LocalReplyEngine
from core.local_reply.state import StateStore

_bank = Bank(COMPANION_DIR)
_state = StateStore(enabled_env="COMPANION_LOCAL_FALLBACK")
_engine = LocalReplyEngine(bank_obj=_bank, state_obj=_state)


def get_companion_reply(
    text: str,
    peer_id: int = 0,
    now: float | None = None,
) -> LocalReply | None:
    """Kompanion bankidan lokal javob qaytaradi (None -> javob yo'q)."""
    return _engine.get_local_reply(
        text, peer_id=peer_id, now=now, owner_id=peer_id or None
    )


def last_user_text(messages: list[dict] | None) -> str:
    """Suhbat xabarlari ro'yxatidan oxirgi foydalanuvchi matnini oladi."""
    for message in reversed(messages or []):
        if not isinstance(message, dict) or message.get("role") != "user":
            continue
        content = message.get("content")
        if isinstance(content, str):
            text = content.strip()
        elif isinstance(content, list):
            parts = [
                str(part.get("text") or "")
                for part in content
                if isinstance(part, dict) and part.get("type") == "text"
            ]
            text = " ".join(p for p in parts if p).strip()
        else:
            text = ""
        if text:
            return text
    return ""


def local_reply_for_messages(messages: list[dict] | None) -> LocalReply | None:
    """AI xato berganda ChatWorker ishlatadigan lokal javob."""
    text = last_user_text(messages)
    if not text:
        return None
    return get_companion_reply(text)


def reset_state() -> None:
    """Testlar uchun kompanion holatini tozalaydi."""
    _state.reset()


def clear_cache() -> None:
    _bank.clear_cache()
