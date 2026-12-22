"""Lokal javob dvigateli: guard -> injection -> niyat -> profil -> LRN -> unknown.

Dvigatel bank, holat va profildan parametrlanadi: userbot va kompanion
o'z banklari bilan bir xil mantiqdan foydalanadi. LRN (4000 javob, 20
kategoriya) mavjud banklar yonida ishlaydi va ularni almashtirmaydi.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

from core.local_reply import bank, guard, intents, lrn, profile, state
from core.local_reply.normalize import detect_language, normalize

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


class LocalReplyEngine:
    """Guard -> niyat -> profil -> LRN -> unknown zanjiri (bank/holat bilan)."""

    def __init__(self, bank_obj=None, state_obj=None):
        self.bank = bank_obj or bank
        self.state = state_obj or state

    def _local_reply(self, peer_id: int, key: str, lang: str, intent: str,
                     kind: str = "local", notify: bool = False,
                     norm: str = "", fallback: bool | None = None) -> LocalReply | None:
        # Ingliz tili uchun o'zbekcha bankka qaytmaymiz: LRN dinamik shabloni ishlaydi.
        if fallback is None:
            fallback = lang != "en"
        options = self.bank.variants(key, lang, fallback=fallback)
        if not options:
            return None
        choice = self.state.pick_variant(peer_id, options)
        return LocalReply(kind, _format(choice, norm), intent, notify)

    def _lrn_reply(
        self, peer_id: int, body: str, now: float | None, lang: str
    ) -> LocalReply | None:
        try:
            result = lrn.respond(
                body, peer_id=peer_id, now=now, lang=lang, learn=False
            )
        except Exception:  # noqa: BLE001 - LRN xatosi lokal javobni to'xtatmasin
            return None
        if result is None or not result.text:
            return None
        return LocalReply("local", result.text, result.intent, False)

    def get_local_reply(
        self,
        text: str,
        peer_id: int = 0,
        now: float | None = None,
        owner_id: int | None = None,
        *,
        is_private: bool = False,
    ) -> LocalReply | None:
        """Lokal javob qaytaradi. None -> javob berilmaydi (jim qolamiz)."""
        if not self.state.enabled():
            return None

        body = (text or "").strip()
        if not body:
            return None

        lang = detect_language(body)
        is_owner = bool(owner_id and peer_id and int(peer_id) == int(owner_id))

        # Uslub o'rganish: xabar tahlili barcha lokal yo'llar uchun (bir marta).
        try:
            lrn.observe(peer_id, body, is_private=is_private, now=now)
        except Exception:  # noqa: BLE001 - kuzatuv xatosi javobga ta'sir qilmasin
            pass

        reason = guard.blocked_reason(body)
        if reason:
            if reason in guard.CRISIS_KINDS:
                reply = self._local_reply(
                    peer_id, f"crisis_{reason}", lang, f"crisis_{reason}",
                    notify=True, norm=normalize(body), fallback=True,
                )
                if reply is not None:
                    return reply
            elif not (reason == "sensitive" and is_owner):
                return LocalReply(
                    "hold",
                    guard.hold_text(peer_id, lang, bank_obj=self.bank, state_obj=self.state),
                    reason,
                    notify=True,
                )

        if guard.injection_attempt(body):
            reply = self._local_reply(
                peer_id, "injection_refused", lang, "injection_refused",
                notify=True, norm=normalize(body), fallback=True,
            )
            if reply is not None:
                return reply

        custom = self.bank.custom_reply(body)
        if custom:
            _key, answer = custom
            self.state.remember(peer_id, answer)
            return LocalReply("local", answer, "custom")

        norm = normalize(body)
        intent, _score = intents.match_intent(body)
        if intent != "unknown":
            key = _greeting_key(norm, now) if intent == "greeting" else intent
            reply = self._local_reply(peer_id, key, lang, intent, norm=norm)
            if reply is None and key != intent:
                reply = self._local_reply(peer_id, intent, lang, intent, norm=norm)
            if reply is not None:
                return reply

        fact = profile.match_fact(norm)
        if fact:
            allowed = profile.is_allowed_contact(peer_id)
            answer = profile.answer_for(fact, is_owner=is_owner, allowed=allowed)
            if answer:
                answer = _format(answer, norm)
                self.state.remember(peer_id, answer)
                return LocalReply("local", answer, f"profile_{fact.id}")
            if fact.visibility == "yopiq":
                reply = self._local_reply(
                    peer_id, "closed_refusal", lang, "closed_refusal",
                    notify=True, norm=norm, fallback=True,
                )
                if reply is not None:
                    return reply
            reply = self._local_reply(
                peer_id, "limited_refusal", lang, "limited_refusal", norm=norm,
                fallback=True,
            )
            if reply is not None:
                return reply

        if profile.is_owner_question(norm):
            reply = self._local_reply(
                peer_id, "absent_fact", lang, "absent_fact", norm=norm,
                fallback=True,
            )
            if reply is not None:
                return reply

        # LRN: 4000 statik javob, dinamik shablonlar va kontekstli javoblar.
        reply = self._lrn_reply(peer_id, body, now, lang)
        if reply is not None:
            self.state.reset_unknown(peer_id)
            return reply

        count = self.state.bump_unknown(peer_id)
        key = "unknown" if count <= 2 else "unknown_after"
        reply = self._local_reply(
            peer_id, key, lang, key, kind="hold", norm=norm, fallback=True
        )
        if reply is not None:
            return reply
        return LocalReply(
            "hold",
            guard.hold_text(peer_id, lang, bank_obj=self.bank, state_obj=self.state),
            "unknown",
        )

    def status_text(self) -> str:
        """Menyu uchun qisqa holat matni."""
        info = self.state.snapshot()
        mode = "Lokal (zaxira)" if info["reply_mode"] == state.MODE_LOCAL else "AI"
        lines = [
            "🧩 Lokal javoblar",
            f"Rejim: {mode}",
            f"Ketma-ket AI xatolari: {info['ai_fail_count']}",
        ]
        if info["last_ai_error"]:
            lines.append(f"Oxirgi xato: {info['last_ai_error'][:120]}")
        enabled_text = "ha" if self.state.enabled() else "yo'q"
        lines.append(f"Yoqilgan: {enabled_text}")
        try:
            lines.append(lrn.status_text())
        except Exception:  # noqa: BLE001 - holat matni yiqilmasin
            pass
        return "\n".join(lines)


_engine: LocalReplyEngine | None = None


def get_engine() -> LocalReplyEngine:
    global _engine
    if _engine is None:
        _engine = LocalReplyEngine()
    return _engine


def get_local_reply(
    text: str,
    peer_id: int = 0,
    now: float | None = None,
    owner_id: int | None = None,
) -> LocalReply | None:
    """Standart (userbot) bank bilan lokal javob."""
    return get_engine().get_local_reply(
        text, peer_id=peer_id, now=now, owner_id=owner_id
    )


def status_text() -> str:
    return get_engine().status_text()
