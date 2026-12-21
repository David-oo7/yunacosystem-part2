"""
Lokal rejim holati: circuit breaker, takrorlanishni oldini olish.

Bitta jarayon ichida ishlaydi (userbot worker). Rejim almashganda egasiga
bir marta xabar yuboriladi - bu qaror `manager.py` da.
"""
from __future__ import annotations

import os
import random
import threading
import time
from collections import deque

MODE_AI = "ai"
MODE_LOCAL = "local"

_guard = threading.Lock()
_state = {
    "mode": MODE_AI,
    "fails": 0,
    "last_error": "",
    "last_error_at": 0.0,
    "last_probe": 0.0,
    "switched_at": 0.0,
}
_recent: dict[int, deque] = {}
_unknown: dict[int, int] = {}


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, "").strip() or default)
    except (TypeError, ValueError):
        return default


def enabled() -> bool:
    """Lokal zaxira yoqilganmi (`USERBOT_LOCAL_FALLBACK=1`)."""
    value = os.getenv("USERBOT_LOCAL_FALLBACK", "1").strip().lower()
    return value not in ("0", "false", "no", "off")


def fail_threshold() -> int:
    return max(1, _env_int("LOCAL_FALLBACK_AFTER_FAILS", 3))


def probe_seconds() -> int:
    return max(10, _env_int("LOCAL_FALLBACK_PROBE_SECONDS", 60))


def ai_timeout() -> float:
    return float(max(5, _env_int("LOCAL_AI_TIMEOUT_SECONDS", 20)))


def mode() -> str:
    with _guard:
        return str(_state["mode"])


def fails() -> int:
    with _guard:
        return int(_state["fails"])


def on_ai_success(now: float | None = None) -> bool:
    """AI ishladi. True -> lokal rejimdan AI rejimga qaytdik."""
    current = time.time() if now is None else now
    with _guard:
        was_local = _state["mode"] == MODE_LOCAL
        _state["mode"] = MODE_AI
        _state["fails"] = 0
        _state["last_probe"] = current
        if was_local:
            _state["switched_at"] = current
        return was_local


def on_ai_failure(reason: str, now: float | None = None) -> bool:
    """AI xatosi. True -> shu xato bilan lokal rejim yoqildi."""
    current = time.time() if now is None else now
    with _guard:
        _state["fails"] = int(_state["fails"]) + 1
        _state["last_error"] = str(reason or "xato")[:200]
        _state["last_error_at"] = current
        if _state["mode"] == MODE_LOCAL:
            return False
        if _state["fails"] >= fail_threshold():
            _state["mode"] = MODE_LOCAL
            _state["switched_at"] = current
            return True
    return False


def probe_due(now: float | None = None) -> bool:
    """Lokal rejimda AI'ni qayta tekshirish vaqti keldimi."""
    current = time.time() if now is None else now
    with _guard:
        if _state["mode"] != MODE_LOCAL:
            return False
        return current - float(_state["last_probe"] or 0) >= probe_seconds()


def mark_probe(now: float | None = None) -> None:
    with _guard:
        _state["last_probe"] = time.time() if now is None else now


def snapshot() -> dict:
    with _guard:
        return {
            "reply_mode": _state["mode"],
            "ai_fail_count": int(_state["fails"]),
            "last_ai_error": _state["last_error"],
            "last_ai_error_at": _state["last_error_at"],
        }


def remember(peer_id: int, text: str) -> None:
    """Oxirgi ishlatilgan variantlar (bir xil gap ketma-ket takrorlanmasin)."""
    with _guard:
        items = _recent.setdefault(int(peer_id), deque(maxlen=8))
        items.append((text or "").strip()[:300])


def recent(peer_id: int) -> list[str]:
    with _guard:
        return list(_recent.get(int(peer_id)) or [])


def unknown_count(peer_id: int) -> int:
    with _guard:
        return int(_unknown.get(int(peer_id)) or 0)


def bump_unknown(peer_id: int) -> int:
    """Noma'lum xabarlar hisoblagichi +1, yangi qiymatni qaytaradi."""
    with _guard:
        key = int(peer_id)
        _unknown[key] = int(_unknown.get(key) or 0) + 1
        return _unknown[key]


def reset_unknown(peer_id: int) -> None:
    with _guard:
        _unknown.pop(int(peer_id), None)


def pick_variant(peer_id: int, variants) -> str:
    """Bir chatda takrorlanmagan variantni tanlaydi (random, recent = 8)."""
    options = [item for item in (variants or []) if item]
    if not options:
        return ""
    used = recent(peer_id)
    used_set = set(used)
    fresh = [item for item in options if item not in used_set]
    pool = fresh or options
    last = used[-1] if used else ""
    if len(pool) > 1 and last:
        pool = [item for item in pool if item != last] or pool
    choice = random.choice(pool) if len(pool) > 1 else pool[0]
    remember(peer_id, choice)
    return choice


def reset() -> None:
    """Testlar uchun holatni tozalaydi."""
    with _guard:
        _state.update(
            mode=MODE_AI, fails=0, last_error="", last_error_at=0.0,
            last_probe=0.0, switched_at=0.0,
        )
        _recent.clear()
        _unknown.clear()
