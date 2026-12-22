"""
Lokal rejim holati: circuit breaker, takrorlanishni oldini olish.

`StateStore` alohida nusxa sifatida yaratiladi (userbot va kompanion uchun
alohida). Modul darajasidagi funksiyalar standart (userbot) nusxasi bilan
ishlaydi — eski importlar buzilmaydi.
"""
from __future__ import annotations

import os
import random
import threading
import time
from collections import deque

MODE_AI = "ai"
MODE_LOCAL = "local"


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, "").strip() or default)
    except (TypeError, ValueError):
        return default


class StateStore:
    """Bitta jarayon uchun lokal rejim holati."""

    def __init__(self, enabled_env: str = "USERBOT_LOCAL_FALLBACK"):
        self.enabled_env = enabled_env
        self._guard = threading.Lock()
        self._state = {
            "mode": MODE_AI,
            "fails": 0,
            "last_error": "",
            "last_error_at": 0.0,
            "last_probe": 0.0,
            "switched_at": 0.0,
        }
        self._recent: dict[int, deque] = {}
        self._unknown: dict[int, int] = {}

    def enabled(self) -> bool:
        value = os.getenv(self.enabled_env, "1").strip().lower()
        return value not in ("0", "false", "no", "off")

    def fail_threshold(self) -> int:
        return max(1, _env_int("LOCAL_FALLBACK_AFTER_FAILS", 3))

    def probe_seconds(self) -> int:
        return max(10, _env_int("LOCAL_FALLBACK_PROBE_SECONDS", 60))

    def ai_timeout(self) -> float:
        return float(max(5, _env_int("LOCAL_AI_TIMEOUT_SECONDS", 20)))

    def mode(self) -> str:
        with self._guard:
            return str(self._state["mode"])

    def fails(self) -> int:
        with self._guard:
            return int(self._state["fails"])

    def on_ai_success(self, now: float | None = None) -> bool:
        """AI ishladi. True -> lokal rejimdan AI rejimga qaytdik."""
        current = time.time() if now is None else now
        with self._guard:
            was_local = self._state["mode"] == MODE_LOCAL
            self._state["mode"] = MODE_AI
            self._state["fails"] = 0
            self._state["last_probe"] = current
            if was_local:
                self._state["switched_at"] = current
            return was_local

    def on_ai_failure(self, reason: str, now: float | None = None) -> bool:
        """AI xatosi. True -> shu xato bilan lokal rejim yoqildi."""
        current = time.time() if now is None else now
        with self._guard:
            self._state["fails"] = int(self._state["fails"]) + 1
            self._state["last_error"] = str(reason or "xato")[:200]
            self._state["last_error_at"] = current
            if self._state["mode"] == MODE_LOCAL:
                return False
            if self._state["fails"] >= self.fail_threshold():
                self._state["mode"] = MODE_LOCAL
                self._state["switched_at"] = current
                return True
        return False

    def probe_due(self, now: float | None = None) -> bool:
        """Lokal rejimda AI'ni qayta tekshirish vaqti keldimi."""
        current = time.time() if now is None else now
        with self._guard:
            if self._state["mode"] != MODE_LOCAL:
                return False
            return current - float(self._state["last_probe"] or 0) >= self.probe_seconds()

    def mark_probe(self, now: float | None = None) -> None:
        with self._guard:
            self._state["last_probe"] = time.time() if now is None else now

    def snapshot(self) -> dict:
        with self._guard:
            return {
                "reply_mode": self._state["mode"],
                "ai_fail_count": int(self._state["fails"]),
                "last_ai_error": self._state["last_error"],
                "last_ai_error_at": self._state["last_error_at"],
            }

    def remember(self, peer_id: int, text: str) -> None:
        """Oxirgi ishlatilgan variantlar (bir xil gap ketma-ket takrorlanmasin)."""
        with self._guard:
            items = self._recent.setdefault(int(peer_id), deque(maxlen=50))
            items.append((text or "").strip()[:300])

    def recent(self, peer_id: int) -> list[str]:
        with self._guard:
            return list(self._recent.get(int(peer_id)) or [])

    def unknown_count(self, peer_id: int) -> int:
        with self._guard:
            return int(self._unknown.get(int(peer_id)) or 0)

    def bump_unknown(self, peer_id: int) -> int:
        """Noma'lum xabarlar hisoblagichi +1, yangi qiymatni qaytaradi."""
        with self._guard:
            key = int(peer_id)
            self._unknown[key] = int(self._unknown.get(key) or 0) + 1
            return self._unknown[key]

    def reset_unknown(self, peer_id: int) -> None:
        with self._guard:
            self._unknown.pop(int(peer_id), None)

    def pick_variant(self, peer_id: int, variants) -> str:
        """Bir chatda takrorlanmagan variantni tanlaydi (random, recent = 50)."""
        options = [item for item in (variants or []) if item]
        if not options:
            return ""
        used = self.recent(peer_id)
        used_set = set(used)
        fresh = [item for item in options if item not in used_set]
        pool = fresh or options
        last = used[-1] if used else ""
        if len(pool) > 1 and last:
            pool = [item for item in pool if item != last] or pool
        choice = random.choice(pool) if len(pool) > 1 else pool[0]
        self.remember(peer_id, choice)
        return choice

    def reset(self) -> None:
        """Testlar uchun holatni tozalaydi."""
        with self._guard:
            self._state.update(
                mode=MODE_AI, fails=0, last_error="", last_error_at=0.0,
                last_probe=0.0, switched_at=0.0,
            )
            self._recent.clear()
            self._unknown.clear()


_default = StateStore()


def enabled() -> bool:
    return _default.enabled()


def fail_threshold() -> int:
    return _default.fail_threshold()


def probe_seconds() -> int:
    return _default.probe_seconds()


def ai_timeout() -> float:
    return _default.ai_timeout()


def mode() -> str:
    return _default.mode()


def fails() -> int:
    return _default.fails()


def on_ai_success(now: float | None = None) -> bool:
    return _default.on_ai_success(now)


def on_ai_failure(reason: str, now: float | None = None) -> bool:
    return _default.on_ai_failure(reason, now)


def probe_due(now: float | None = None) -> bool:
    return _default.probe_due(now)


def mark_probe(now: float | None = None) -> None:
    _default.mark_probe(now)


def snapshot() -> dict:
    return _default.snapshot()


def remember(peer_id: int, text: str) -> None:
    _default.remember(peer_id, text)


def recent(peer_id: int) -> list[str]:
    return _default.recent(peer_id)


def unknown_count(peer_id: int) -> int:
    return _default.unknown_count(peer_id)


def bump_unknown(peer_id: int) -> int:
    return _default.bump_unknown(peer_id)


def reset_unknown(peer_id: int) -> None:
    _default.reset_unknown(peer_id)


def pick_variant(peer_id: int, variants) -> str:
    return _default.pick_variant(peer_id, variants)


def reset() -> None:
    _default.reset()
