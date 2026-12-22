"""Eski import yo'li: holat endi core/local_reply/state.py da."""
from __future__ import annotations

from core.local_reply import state as _core
from core.local_reply.state import MODE_AI, MODE_LOCAL, StateStore  # noqa: F401


def enabled() -> bool:
    return _core.enabled()


def fail_threshold() -> int:
    return _core.fail_threshold()


def probe_seconds() -> int:
    return _core.probe_seconds()


def ai_timeout() -> float:
    return _core.ai_timeout()


def mode() -> str:
    return _core.mode()


def fails() -> int:
    return _core.fails()


def on_ai_success(now=None) -> bool:
    return _core.on_ai_success(now)


def on_ai_failure(reason: str, now=None) -> bool:
    return _core.on_ai_failure(reason, now)


def probe_due(now=None) -> bool:
    return _core.probe_due(now)


def mark_probe(now=None) -> None:
    _core.mark_probe(now)


def snapshot() -> dict:
    return _core.snapshot()


def remember(peer_id: int, text: str) -> None:
    _core.remember(peer_id, text)


def recent(peer_id: int) -> list[str]:
    return _core.recent(peer_id)


def unknown_count(peer_id: int) -> int:
    return _core.unknown_count(peer_id)


def bump_unknown(peer_id: int) -> int:
    return _core.bump_unknown(peer_id)


def reset_unknown(peer_id: int) -> None:
    _core.reset_unknown(peer_id)


def pick_variant(peer_id: int, variants) -> str:
    return _core.pick_variant(peer_id, variants)


def reset() -> None:
    _core.reset()
