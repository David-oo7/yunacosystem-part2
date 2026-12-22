"""Conversation Engine: tayyor javoblar, kontekst va vaqtga moslashgan suhbat.

AI ishlatmaydi. Manbalar:
  1. `core.local_responses` (vaqt, sana, batareya, kalkulyator, salomlashish)
  2. `knowledge/faq/faq.json` (deterministik FAQ)
  3. LRN (`core.local_reply.lrn`) - 4000 statik javob, 20 kategoriya
  4. `core.local_reply.companion` - egaga xos bank va guard
"""
from __future__ import annotations

from dataclasses import dataclass

from core.local_reply.normalize import detect_language
from intelligence.knowledge_engine import get_knowledge
from intelligence.response_engine import unknown_text


@dataclass(frozen=True)
class ConversationReply:
    text: str
    source: str
    intent: str = ""
    confidence: float = 0.0
    action: str | None = None
    action_args: dict | None = None


def respond(text: str, user_id: int = 0, *, owner: bool = True) -> ConversationReply | None:
    lang = detect_language(text)

    # 1) Local response engine (aniq iboralar, action'lar).
    try:
        from core import local_responses

        reply = local_responses.respond(text)
    except Exception:
        reply = None
    if reply is not None:
        return ConversationReply(
            text=reply.text,
            source="local_responses",
            intent=reply.intent,
            confidence=1.0,
            action=reply.action,
            action_args=dict(reply.action_args or {}),
        )

    # 1b) Xotira savoli: kunlik/oylik xotira kontekstini qaytaradi.
    try:
        import re

        from core.text_normalize import normalize

        if user_id and re.search(
            r"(?:bu oy|kecha|oldingi kun|xotiram|nimalar qildim|nima qildim|eslaysanmi|yesterday|this month)",
            normalize(text),
        ):
            from memory import layered_memory

            mem_ctx = layered_memory.build_memory_context(user_id, text)
            if mem_ctx and mem_ctx.strip():
                return ConversationReply(
                    text=mem_ctx.strip(), source="memory", intent="memory_query", confidence=0.9
                )
    except Exception:
        pass

    # 2) FAQ (knowledge base).
    hit = get_knowledge().search(text)
    if hit is not None:
        return ConversationReply(
            text=hit.text, source=hit.source, intent=hit.id, confidence=hit.confidence
        )

    # 3) LRN + kompanion bank (guard, profil, uslub).
    if owner:
        try:
            from core.local_reply.companion import get_companion_reply

            local = get_companion_reply(text, peer_id=user_id or 0)
        except Exception:
            local = None
        if local is not None and local.kind == "local" and local.text:
            return ConversationReply(
                text=local.text, source="lrn", intent=local.intent, confidence=0.9
            )

    # LRN to'g'ridan-to'g'ri (kontekstli va ko'p tilli javoblar).
    try:
        from core.local_reply import lrn

        lrn_reply = lrn.respond(text, peer_id=user_id or 0, lang=lang)
    except Exception:
        lrn_reply = None
    if lrn_reply is not None and lrn_reply.text:
        return ConversationReply(
            text=lrn_reply.text,
            source="lrn",
            intent=lrn_reply.intent,
            confidence=float(lrn_reply.confidence or 0.0),
        )

    # 4) Noma'lum - halol javob.
    if owner:
        try:
            from core.local_reply.companion import get_companion_reply

            local = get_companion_reply(text, peer_id=user_id or 0)
            if local is not None and local.text:
                return ConversationReply(text=local.text, source="lrn", intent=local.intent)
        except Exception:
            pass
    return ConversationReply(text=unknown_text(lang), source="unknown", intent="unknown", confidence=0.0)
