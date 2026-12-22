"""Decision Engine: xabar -> intent -> entity -> kontekst -> qaror.

Tool bajarilmaydi bu yerda (xavfsizlik tekshiruvi va bajarish orchestrator'da).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from core.local_reply.normalize import detect_language
from intelligence import conversation_engine, entity_engine, intent_engine, response_engine
from intelligence.context_engine import get_context

# Intent -> majburiy parametr(lar)
_REQUIRED: dict[str, tuple[str, ...]] = {
    "open_app": ("app_name_or_path",),
    "close_app": ("process_name",),
    "kill_process": ("process_name",),
    "window_minimize": ("title_part",),
    "window_maximize": ("title_part",),
    "window_close": ("title_part",),
    "focus_window": ("title_part",),
    "find_file": (),
    "read_file": ("path",),
    "send_file": ("path",),
    "delete_file": ("path",),
    "delete_folder": ("path",),
    "music_search": ("query",),
    "music_play_number": ("target",),
    "save_memory": ("content",),
    "search_memories": ("query",),
    "delete_memory": ("memory_id",),
    "clipboard_write": ("text",),
    "notification": ("message",),
    "open_url": ("url",),
    "read_url": ("url",),
    "web_search": ("query",),
    "terminal": ("command",),
}


@dataclass
class Decision:
    """Qaror natijasi.

    kind: 'tool' (tool bajarilishi kerak) yoki 'reply' (tayyor matn).
    """

    kind: str
    text: str = ""
    source: str = "deterministic"
    intent: str = ""
    confidence: float = 0.0
    tool: str = ""
    args: dict = field(default_factory=dict)
    entities: dict = field(default_factory=dict)
    pending: dict = field(default_factory=dict)


def _missing(intent: str, args: dict) -> bool:
    required = _REQUIRED.get(intent)
    if not required:
        return False
    for key in required:
        value = args.get(key)
        if value is None:
            return True
        if isinstance(value, str) and not value.strip():
            return True
        if key in ("memory_id",) and not value:
            return True
    return False


def _is_choice(text: str) -> str:
    """'2', '2 ni qo'y', 'ikkinchisini' -> '2' (mos bo'lmasa '')."""
    from intelligence.matching_engine import normalize

    norm = normalize(text)
    if norm.isdigit():
        return norm
    import re

    match = re.fullmatch(r"(\d{1,2})\s*(?:ni)?\s*(?:qo'y|ijro et|tanla|bo'lsin)?", norm)
    if match:
        return match.group(1)
    words = {
        "birinchi": "1", "ikkinchi": "2", "uchinchi": "3", "tortinchi": "4",
        "beshinchi": "5", "oltinchi": "6", "yettinchi": "7", "sakkizinchi": "8",
    }
    for word, digit in words.items():
        if word in norm.split():
            return digit
    return ""


def _tool_decision(intent: str, raw_text: str, context: dict, *, confidence: float = 1.0) -> Decision:
    match = intent_engine.detect(raw_text)
    tool = match.tool if match else ""
    forced = dict(match.forced_args) if match else {}
    if match is not None and match.source == "raw_rules":
        # Raw qoidalar entity_engine'dan qayta aniqlanadi (intent nomi raw intent).
        pass
    args = entity_engine.extract(intent, raw_text, context)
    # forced args ustun (masalan volume action=set yoki music search source=youtube)
    args.update(forced)
    args.pop("_intent", None)
    return Decision(
        kind="tool",
        text="",
        source="commands",
        intent=intent,
        confidence=confidence,
        tool=tool,
        args=args,
    )


def _apply_context_followup(text: str, context: dict) -> Decision | None:
    """Kutilayotgan tanlov (musiqa ro'yxati raqami) yoki 'yana ko'rsat'."""
    last_intent = context.get("last_intent") or ""
    pending = context.get("pending") or {}
    if pending.get("kind") == "music_search":
        choice = _is_choice(text)
        if choice and 1 <= int(choice) <= 10:
            return Decision(
                kind="tool",
                source="context",
                intent="music_play_number",
                confidence=0.95,
                tool="music_ops",
                args={"action": "play", "target": choice},
            )
    from intelligence.matching_engine import normalize

    norm = normalize(text)
    if last_intent == "find_file" and norm in (
        "yana korsat", "davomini korsat", "keyingi natijalar", "davomini top", "yana",
    ):
        entities = context.get("entities") or {}
        args = {k: v for k, v in entities.items() if k in (
            "name_or_pattern", "drive", "extension", "search_content",
            "modified_after", "modified_before", "min_size", "max_size",
        )}
        args["page"] = int(entities.get("page") or 1) + 1
        args["page_size"] = int(entities.get("page_size") or 50)
        return Decision(
            kind="tool", source="context", intent="more_results", confidence=0.95,
            tool="find_file", args=args,
        )
    return None


def decide(user_id: int, text: str, *, owner: bool = True) -> Decision:
    """Asosiy qaror oqimi."""
    raw = (text or "").strip()
    lang = detect_language(raw)
    if not raw:
        return Decision(kind="reply", text="Xabar bo'sh.", source="local", intent="empty")

    context = get_context().get(user_id)

    # 1) Local response engine: faqat action bo'lsa darhol tool qarori
    # (masalan "Chrome ni och"). Matnli tayyor javob keyinroq suhbat sifatida
    # olinadi - u buyruqni "o'g'irlab" qolmasin.
    try:
        from core import local_responses

        local = local_responses.respond(raw)
    except Exception:
        local = None
    if local is not None and local.action:
        return Decision(
            kind="tool",
            source="local_responses",
            intent=local.intent,
            confidence=1.0,
            tool=local.action,
            args=dict(local.action_args or {}),
        )

    # 2) Kontekstli davom (musiqa tanlovi, keyingi fayl natijalari).
    follow = _apply_context_followup(raw, context)
    if follow is not None:
        return follow

    # 3) Qoida asosidagi intent.
    match = intent_engine.detect(raw)
    if match is not None:
        intent = match.intent
        if intent == "music_play_number":
            # Raqam faqat musiqa ro'yxati kutilayotganda ijro etiladi.
            if not (context.get("pending") or {}).get("kind") == "music_search":
                match = None
        if match is not None:
            decision = _tool_decision(intent, raw, context, confidence=match.confidence)
            args = decision.args
            if intent != "more_results" and _missing(intent, args):
                return Decision(
                    kind="reply",
                    text=response_engine.missing_argument(intent, lang),
                    source="clarify",
                    intent=intent,
                    confidence=match.confidence,
                )
            # Kontekst uchun entitylar.
            if intent in ("find_file", "more_results"):
                entities = dict(decision.args)
                entities["page"] = int(entities.get("page") or 1)
                decision.entities = entities
            elif intent in ("read_file", "send_file", "delete_file", "music_save"):
                path = decision.args.get("path") or decision.args.get("target") or ""
                if path:
                    decision.entities = {"last_file": path}
            elif intent == "music_search":
                decision.pending = {"kind": "music_search"}
            return decision

    # 4) Suhbat (local_responses, FAQ, LRN, kompanion bank, unknown).
    conv = conversation_engine.respond(raw, user_id=user_id, owner=owner)
    if conv.action:
        return Decision(
            kind="tool", source=conv.source, intent=conv.intent,
            confidence=conv.confidence, tool=conv.action, args=dict(conv.action_args or {}),
        )
    return Decision(
        kind="reply",
        text=conv.text,
        source=conv.source,
        intent=conv.intent,
        confidence=conv.confidence,
    )
