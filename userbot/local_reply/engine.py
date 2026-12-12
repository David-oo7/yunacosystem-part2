"""Lokal javob dvigateli: guard -> niyat -> bank -> "ushlab turish"."""
from __future__ import annotations

from dataclasses import dataclass

from userbot.local_reply import bank, guard, intents, state
from userbot.local_reply.normalize import detect_language, normalize

UNKNOWN_TEXTS = (
    "Hozir band edim, keyinroq yozaman.",
    "Xabaringizni oldim, Dostonga yetkazaman.",
    "Yozganingizni ko'rdim, javobni Dostondan so'rab beraman.",
)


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


def get_local_reply(text: str, peer_id: int = 0, now: float | None = None) -> LocalReply | None:
    """Lokal javob qaytaradi. None -> javob berilmaydi (jim qolamiz)."""
    if not state.enabled():
        return None

    body = (text or "").strip()
    if not body:
        return None

    reason = guard.blocked_reason(body)
    if reason:
        state.mark_hold(peer_id, now)
        return LocalReply("hold", guard.hold_text(peer_id), reason, notify=True)

    custom = bank.custom_reply(body)
    if custom:
        _key, answer = custom
        state.remember(peer_id, answer)
        return LocalReply("local", answer, "custom")

    lang = detect_language(body)
    intent, _score = intents.match_intent(body)
    if intent != "unknown":
        options = bank.variants(intent, lang)
        if options:
            return LocalReply("local", state.pick_variant(peer_id, options), intent)

    # Noma'lum xabar: 3 soatda bir martadan ko'p bo'lmagan "ushlab turish".
    if not state.can_hold(peer_id, now):
        return None
    state.mark_hold(peer_id, now)
    choice = state.pick_variant(peer_id, UNKNOWN_TEXTS)
    return LocalReply("hold", choice, "unknown")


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


def normalize_for_test(text: str) -> str:
    """Testlar uchun qisqa yo'l."""
    return normalize(text)
