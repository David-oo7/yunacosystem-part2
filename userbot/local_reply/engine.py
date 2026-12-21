"""Lokal javob dvigateli: guard -> injection -> niyat -> profil -> unknown."""
from __future__ import annotations

import time
from dataclasses import dataclass

from userbot.local_reply import bank, guard, intents, profile, state
from userbot.local_reply.normalize import detect_language, normalize

# "sen" deb yozganlarga "sen" deb javob beramiz; notanishga - "siz".
_SEN_WORDS = frozenset({
    "sen", "senga", "seni", "sening", "senda", "senchi", "san",
    "qalesan", "qalaysan", "qandaysan", "yaxshimisan", "o'zing", "o'zingni", "o'zingizni",
    "botmisan", "odammisan", "qilyapsan", "berasan", "yozasan", "bolasan",
})

_SIZ_TOKENS = {
    "{siz}": "siz", "{Siz}": "Siz", "{sizni}": "sizni", "{sizga}": "sizga",
    "{sizning}": "sizning", "{Sizning}": "Sizning", "{sizda}": "sizda",
    "{sizchi}": "sizchi", "{o'zingiz}": "o'zingiz", "{O'zingiz}": "O'zingiz",
    "{qandaysiz}": "qandaysiz", "{yaxshimisiz}": "yaxshimisiz",
}
_SEN_TOKENS = {
    "{siz}": "sen", "{Siz}": "Sen", "{sizni}": "seni", "{sizga}": "senga",
    "{sizning}": "sening", "{Sizning}": "Sening", "{sizda}": "senda",
    "{sizchi}": "senchi", "{o'zingiz}": "o'zing", "{O'zingiz}": "O'zing",
    "{qandaysiz}": "qandaysan", "{yaxshimisiz}": "yaxshimisan",
}


@dataclass
class LocalReply:
    """Lokal javob natijasi.

    kind: local (niyatga mos javob), hold (neytral kutish javobi).
    notify: egasiga darhol hisobot kerakmi (guard bloklagan holat).
    """

    kind: str
    text: str
    intent: str = ""
    notify: bool = False


def time_part(ts: float | None = None) -> str:
    """Toshkent (UTC+5) bo'yicha kun qismi: morning/day/evening/night."""
    current = time.time() if ts is None else ts
    hour = time.gmtime(current + 5 * 3600).tm_hour
    if 5 <= hour < 12:
        return "morning"
    if 12 <= hour < 18:
        return "day"
    if 18 <= hour < 23:
        return "evening"
    return "night"


def detect_tone(norm: str) -> str:
    """Matnda "sen" shakli bo'lsa 'sen', aks holda 'siz'."""
    words = set((norm or "").split())
    return "sen" if words & _SEN_WORDS else "siz"


def _format(text: str, norm: str) -> str:
    tokens = _SEN_TOKENS if detect_tone(norm) == "sen" else _SIZ_TOKENS
    result = text or ""
    for key, value in tokens.items():
        result = result.replace(key, value)
    return result


def _greeting_key(norm: str, now: float | None) -> str:
    words = norm.split()
    if "xayrli" in words:
        if "tong" in words:
            part = "morning"
        elif "kun" in words:
            part = "day"
        elif "kech" in words:
            part = "evening"
        elif "tun" in words:
            part = "night"
        else:
            part = time_part(now)
        return f"greeting_{part}"
    return "greeting"


def _local_reply(peer_id: int, key: str, lang: str, intent: str, kind: str = "local",
                 notify: bool = False, norm: str = "") -> LocalReply | None:
    options = bank.variants(key, lang)
    if not options:
        return None
    choice = state.pick_variant(peer_id, options)
    return LocalReply(kind, _format(choice, norm), intent, notify)


def get_local_reply(
    text: str,
    peer_id: int = 0,
    now: float | None = None,
    owner_id: int | None = None,
) -> LocalReply | None:
    """Lokal javob qaytaradi. None -> javob berilmaydi (jim qolamiz)."""
    if not state.enabled():
        return None

    body = (text or "").strip()
    if not body:
        return None

    lang = detect_language(body)
    is_owner = bool(owner_id and peer_id and int(peer_id) == int(owner_id))

    reason = guard.blocked_reason(body)
    if reason:
        if reason in guard.CRISIS_KINDS:
            reply = _local_reply(
                peer_id, f"crisis_{reason}", lang, f"crisis_{reason}",
                notify=True, norm=normalize(body),
            )
            if reply is not None:
                return reply
        elif not (reason == "sensitive" and is_owner):
            return LocalReply("hold", guard.hold_text(peer_id, lang), reason, notify=True)

    if guard.injection_attempt(body):
        reply = _local_reply(
            peer_id, "injection_refused", lang, "injection_refused",
            notify=True, norm=normalize(body),
        )
        if reply is not None:
            return reply

    custom = bank.custom_reply(body)
    if custom:
        _key, answer = custom
        state.remember(peer_id, answer)
        return LocalReply("local", answer, "custom")

    norm = normalize(body)
    intent, _score = intents.match_intent(body)
    if intent != "unknown":
        key = _greeting_key(norm, now) if intent == "greeting" else intent
        reply = _local_reply(peer_id, key, lang, intent, norm=norm)
        if reply is None and key != intent:
            reply = _local_reply(peer_id, intent, lang, intent, norm=norm)
        if reply is not None:
            return reply

    fact = profile.match_fact(norm)
    if fact:
        allowed = profile.is_allowed_contact(peer_id)
        answer = profile.answer_for(fact, is_owner=is_owner, allowed=allowed)
        if answer:
            answer = _format(answer, norm)
            state.remember(peer_id, answer)
            return LocalReply("local", answer, f"profile_{fact.id}")
        if fact.visibility == "yopiq":
            reply = _local_reply(peer_id, "closed_refusal", lang, "closed_refusal",
                                 notify=True, norm=norm)
            if reply is not None:
                return reply
        reply = _local_reply(peer_id, "limited_refusal", lang, "limited_refusal", norm=norm)
        if reply is not None:
            return reply

    if profile.is_owner_question(norm):
        reply = _local_reply(peer_id, "absent_fact", lang, "absent_fact", norm=norm)
        if reply is not None:
            return reply

    count = state.bump_unknown(peer_id)
    key = "unknown" if count <= 2 else "unknown_after"
    reply = _local_reply(peer_id, key, lang, key, kind="hold", norm=norm)
    if reply is not None:
        return reply
    return LocalReply("hold", guard.hold_text(peer_id, lang), "unknown")


def status_text() -> str:
    """Menyu uchun qisqa holat matni."""
    info = state.snapshot()
    mode = "Lokal (zaxira)" if info["reply_mode"] == state.MODE_LOCAL else "AI"
    lines = [
        "🧩 Lokal javoblar",
        f"Rejim: {mode}",
        f"Ketma-ket AI xatolari: {info['ai_fail_count']}",
    ]
    if info["last_ai_error"]:
        lines.append(f"Oxirgi xato: {info['last_ai_error'][:120]}")
    enabled_text = "ha" if state.enabled() else "yo'q"
    lines.append(f"Yoqilgan: {enabled_text}")
    return "\n".join(lines)
