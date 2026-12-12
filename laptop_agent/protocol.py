"""
Cloud va laptop agent o'rtasidagi xabar protokoli.

Har so'rov imzolanadi (HMAC-SHA256) va 90 soniyadan keyin eskiradi. Shu tufayli
tarmoqda ushlangan eski so'rovni keyin qayta yuborib bo'lmaydi, imzoni esa
maxfiy kalitsiz yasab bo'lmaydi.

So'rov:   {v, type:"tool", id, tool, args, ts, sig}
Javob:    {v, type:"result", id, ok, result, ts, sig}
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
import uuid

PROTOCOL_VERSION = 1
MAX_AGE_SECONDS = 90


class ProtocolError(ValueError):
    """Xabar formati, imzo yoki muddat bo'yicha rad etildi."""


def new_request_id() -> str:
    return uuid.uuid4().hex


def canonical(payload: dict) -> bytes:
    """Imzolanadigan barqaror bayt ko'rinishi (kalitlar tartiblangan)."""
    return json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def _signature(payload: dict, secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), canonical(payload), hashlib.sha256).hexdigest()


def _signed(body: dict, secret: str) -> dict:
    return {**body, "sig": _signature(body, secret)}


def sign_request(
    tool: str, args: dict, secret: str, request_id: str | None = None, ts: int | None = None
) -> dict:
    """Cloud tomonda so'rovni imzolaydi."""
    body = {
        "v": PROTOCOL_VERSION,
        "type": "tool",
        "id": request_id or new_request_id(),
        "tool": str(tool),
        "args": dict(args or {}),
        "ts": int(time.time() if ts is None else ts),
    }
    return _signed(body, secret)


def sign_response(
    request_id: str, ok: bool, result: str, secret: str, ts: int | None = None
) -> dict:
    """Agent tomonda natijani imzolaydi."""
    body = {
        "v": PROTOCOL_VERSION,
        "type": "result",
        "id": str(request_id),
        "ok": bool(ok),
        "result": str(result),
        "ts": int(time.time() if ts is None else ts),
    }
    return _signed(body, secret)


def _check_payload(message: dict, secret: str, expected_type: str, now: int | None) -> dict:
    if not isinstance(message, dict):
        raise ProtocolError("xabar obyekt emas")
    if int(message.get("v") or 0) != PROTOCOL_VERSION:
        raise ProtocolError("protokol versiyasi mos emas")
    if message.get("type") != expected_type:
        raise ProtocolError("xabar turi noto'g'ri")
    if not str(message.get("id") or ""):
        raise ProtocolError("id yo'q")
    try:
        ts = int(message.get("ts") or 0)
    except (TypeError, ValueError) as exc:
        raise ProtocolError("ts noto'g'ri") from exc
    current = int(time.time() if now is None else now)
    if abs(current - ts) > MAX_AGE_SECONDS:
        raise ProtocolError("so'rov muddati o'tgan")
    body = {key: value for key, value in message.items() if key != "sig"}
    expected = _signature(body, secret)
    if not hmac.compare_digest(expected, str(message.get("sig") or "")):
        raise ProtocolError("imzo noto'g'ri")
    return body


def verify_request(message: dict, secret: str, now: int | None = None) -> dict:
    """Agent tomonda so'rovni tekshiradi. Xato bo'lsa ProtocolError."""
    if not secret:
        raise ProtocolError("maxfiy kalit sozlanmagan")
    body = _check_payload(message, secret, "tool", now)
    if not str(body.get("tool") or ""):
        raise ProtocolError("tool nomi yo'q")
    if not isinstance(body.get("args"), dict):
        raise ProtocolError("args obyekt emas")
    return body


def verify_response(
    message: dict, secret: str, expected_id: str | None = None, now: int | None = None
) -> dict:
    """Cloud tomonda agent javobini tekshiradi."""
    body = _check_payload(message, secret, "result", now)
    if expected_id is not None and body.get("id") != expected_id:
        raise ProtocolError("javob boshqa so'rovga tegishli")
    return body
