"""LRN Engine: Response Router + to'liq javob oqimi.

Oqim:
  Message Analyzer -> Intent Detector -> Context Manager -> Response Selector
  -> Personality Filter -> Response Router (lokal yoki AI fallback).

Mavjud AI fallback saqlanadi: LRN ishonchli niyat topmasa yoki savol murakkab
bo'lsa `None` qaytaradi va odatdagi AI oqimi ishlaydi.
"""
from __future__ import annotations

import os
import re
import threading
import time
from dataclasses import dataclass

from core.local_reply.analyzer import MessageAnalysis, analyze, time_part
from core.local_reply.lrn_context import ContextManager, get_context
from core.local_reply.lrn_intents import (
    INTENT_PHRASES,
    MATCH_THRESHOLD,
    IntentMatch,
    detect_intent,
)
from core.local_reply.lrn_selector import (
    TEMPLATES,
    ResponseSelector,
    get_bank,
    get_selector,
    personality_filter,
)
from core.local_reply.normalize import detect_language

_COMPLEX_RE = re.compile(
    r"(?:nima uchun|nega|qanday qilib|hisobla|taqqosla|tahlil qil|"
    r"tushuntirib ber|farqini ayt|isbotla|"
    r"why|explain|calculate|compare|prove|"
    r"pochemu|obyasni|poschitay|sravni)",
    re.I,
)


@dataclass(frozen=True)
class LRNReply:
    """LRN javobi."""

    text: str
    intent: str
    category: str
    lang: str
    layer: str
    response_id: str = ""
    confidence: float = 0.0
    style: str = ""


class ResponseRouter:
    """Lokal javob yoki AI fallback yo'lini tanlaydi."""

    def is_complex_question(self, analysis: MessageAnalysis) -> bool:
        if not analysis.is_question and analysis.words < 6:
            return False
        return bool(_COMPLEX_RE.search(analysis.raw or ""))

    def route(self, analysis: MessageAnalysis, match: IntentMatch) -> str:
        """'local' yoki 'ai_fallback'."""
        if not analysis.raw:
            return "ai_fallback"
        if match.intent == "unknown" or match.confidence < MATCH_THRESHOLD:
            return "ai_fallback"
        if self.is_complex_question(analysis):
            # Murakkab/fakt talab qiladigan savol AI ga ketadi.
            return "ai_fallback"
        return "local"


class LRNEngine:
    """Local Response Network dvigateli."""

    def __init__(
        self,
        bank=None,
        context: ContextManager | None = None,
        selector: ResponseSelector | None = None,
        router: ResponseRouter | None = None,
    ):
        self.bank = bank or get_bank()
        self.context = context or get_context()
        self.selector = selector or ResponseSelector(self.bank)
        self.router = router or ResponseRouter()

    @staticmethod
    def enabled() -> bool:
        value = os.getenv("LRN_ENABLED", "1").strip().lower()
        return value not in ("0", "false", "no", "off")

    def observe(
        self,
        peer_id: int,
        text: str,
        *,
        is_private: bool = False,
        learn: bool = True,
        now: float | None = None,
    ) -> MessageAnalysis | None:
        """Uslub o'rganish uchun xabarni kuzatadi (javob yubormaydi)."""
        if not self.enabled():
            return None
        analysis = analyze(text, now=now)
        if not analysis.raw:
            return analysis
        if learn:
            self.context.observe(
                peer_id, analysis, is_private=is_private, learn=True, now=now
            )
        return analysis

    def _resolve_lang(
        self,
        analysis: MessageAnalysis,
        profile: dict,
        explicit: str | None,
    ) -> str:
        lang = explicit or analysis.lang or "uz"
        if lang == "uz" and analysis.lang_confidence == "low":
            previous = profile.get("lang") or ""
            if previous in ("ru", "en"):
                return previous
        return lang

    def respond(
        self,
        text: str,
        peer_id: int = 0,
        now: float | None = None,
        lang: str | None = None,
        *,
        is_private: bool = False,
        learn: bool = True,
    ) -> LRNReply | None:
        """Lokal javob qaytaradi. None -> AI fallback (yoki jim)."""
        if not self.enabled():
            return None
        body = (text or "").strip()
        if not body:
            return None

        analysis = analyze(body, now=now)
        if not analysis.norm:
            return None
        self.context.observe(
            peer_id, analysis, is_private=is_private, learn=learn, now=now
        )

        match = detect_intent(body)
        if self.router.route(analysis, match) != "local":
            return None

        profile = self.context.style(peer_id)
        resolved_lang = self._resolve_lang(analysis, profile, lang)
        recent_ids = self.context.recent_ids(peer_id)
        recent_texts = self.context.recent_texts(peer_id)
        last_intent = self.context.last_intent(peer_id)
        turns = self.context.turns(peer_id)
        category = self.bank.stats().get("category_titles", {}).get(
            match.intent, match.intent
        )

        selection = None
        # Bir xil intent ketma-ket takrorlansa — contextual qatlam.
        if last_intent == match.intent and turns > 0:
            selection = self.selector.select_contextual(
                match.intent, analysis, resolved_lang, profile,
                set(recent_ids), set(recent_texts), last_intent, now=now,
            )
        if selection is None:
            selection = self.selector.select(
                match.intent,
                analysis,
                lang=resolved_lang,
                profile=profile,
                recent_ids=recent_ids,
                recent_texts=recent_texts,
                last_intent=last_intent,
                context_turns=turns,
                now=now,
            )
        if selection is None or not selection.text:
            return None

        reply_text = personality_filter(selection.text, analysis, profile)
        style = analysis.tone
        self.context.record_response(
            peer_id,
            intent=match.intent,
            response_id=selection.response_id,
            category=category,
            lang=resolved_lang,
            style=style,
            layer=selection.layer,
            text=reply_text,
            now=now,
        )
        return LRNReply(
            text=reply_text,
            intent=match.intent,
            category=category,
            lang=resolved_lang,
            layer=selection.layer,
            response_id=selection.response_id,
            confidence=match.confidence,
            style=style,
        )

    def stats(self) -> dict:
        bank_stats = self.bank.stats()
        return {
            "enabled": self.enabled(),
            "bank": bank_stats,
            "languages": ["uz", "ru", "en"],
            "templates": {
                lang: len(TEMPLATES.get(lang) or {}) for lang in ("uz", "ru", "en")
            },
            "threshold": MATCH_THRESHOLD,
            "intents": len(INTENT_PHRASES),
            "context": self.context.stats(),
        }

    def status_text(self) -> str:
        info = self.stats()
        bank = info["bank"]
        total = int(bank.get("total") or 0)
        categories = int(bank.get("categories") or 0)
        return (
            f"🧠 LRN: {total} javob · {categories} kategoriya · "
            f"tillar: uz, ru, en"
        )


_lock = threading.Lock()
_default: LRNEngine | None = None


def get_lrn() -> LRNEngine:
    global _default
    with _lock:
        if _default is None:
            _default = LRNEngine()
        return _default


def observe(
    peer_id: int,
    text: str,
    *,
    is_private: bool = False,
    learn: bool = True,
    now: float | None = None,
) -> MessageAnalysis | None:
    return get_lrn().observe(
        peer_id, text, is_private=is_private, learn=learn, now=now
    )


def respond(
    text: str,
    peer_id: int = 0,
    now: float | None = None,
    lang: str | None = None,
    *,
    is_private: bool = False,
    learn: bool = True,
) -> LRNReply | None:
    return get_lrn().respond(
        text, peer_id=peer_id, now=now, lang=lang,
        is_private=is_private, learn=learn,
    )


def stats() -> dict:
    return get_lrn().stats()


def status_text() -> str:
    return get_lrn().status_text()


def reset_for_tests(path=None) -> None:
    """Testlar uchun LRN holati va xotirasini tozalaydi."""
    engine = get_lrn()
    engine.context.reset()
    engine.bank.reload()
    if path is not None:
        engine.context._explicit_path = path
        engine.context.reload()
