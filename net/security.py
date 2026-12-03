"""Xavfsizlik: qurilmalar ro'yxati (pairing) + SECURITY_LOG (P7).

Hub admin (laptop) qurilmalarni kuzatadi: birinchi marta to'g'ri token bilan
ulanagan qurilma "paired" deb yozib qo'yiladi. Ma'mur istalgan qurilmani
"revoke" (bekor) qilishi mumkin - keyingi HELLO'da rad etiladi va ulanish
yopiladi. Barcha sezgir voqealar (ulanish/uzilish/token xato/revoke) oddiy
matnli SECURITY_LOG fayliga yoziladi.

Saqlash joyi DB bilan bir papkada (config.db_path buynortasida):
  security.json      - {paired: {device_id: {...}}, revoked: [device_id,...]}
  security_log.txt   - [timestamp] EVENT - detail
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

_lock = threading.Lock()


def _base_dir() -> Path:
    """DB fayli joylashgan papka (security fayllari shu yerda turadi)."""
    try:
        from core.config import config
        return Path(config.db_path).parent
    except Exception:  # noqa: BLE001 - config bo'lmasa joriy papkaga tushamiz
        return Path(".")


def _registry_path() -> Path:
    return _base_dir() / "security.json"


def _log_path() -> Path:
    return _base_dir() / "security_log.txt"


# ---------------- SECURITY_LOG ----------------

def log_event(event: str, detail: str = "") -> None:
    """Bitta xavfsizlik hodisasini log fayliga qo'shadi (append, xavfsiz)."""
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {event}"
    if detail:
        line += f" - {detail}"
    try:
        p = _log_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        with _lock:
            with open(p, "a", encoding="utf-8") as f:
                f.write(line + "\n")
    except Exception:  # noqa: BLE001 - log muvaffaqiyatsiz ishga to'sqinlik qilmasin
        pass


def recent_logs(limit: int = 100) -> list[str]:
    """Oxirgi [limit] ta log yozuvini (yangi -> eski) qaytaradi."""
    try:
        p = _log_path()
        if not p.exists():
            return []
        lines = [ln.rstrip("\n") for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]
        return list(reversed(lines[-limit:]))
    except Exception:  # noqa: BLE001
        return []


# ---------------- Qurilmalar registry ----------------

def _load() -> dict:
    try:
        p = _registry_path()
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        pass
    return {"paired": {}, "revoked": []}


def _save(data: dict) -> None:
    try:
        p = _registry_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(p)
    except Exception:  # noqa: BLE001
        pass


def is_revoked(device_id: str) -> bool:
    with _lock:
        data = _load()
    return device_id in set(data.get("revoked", []))


def register_device(device_id: str, name: str, role: str) -> None:
    """Qurilmani paired ro'yxatga qo'shadi (yoki mavjudini yangilaydi)."""
    with _lock:
        data = _load()
        info = data["paired"].get(device_id, {})
        info.update({
            "name": name,
            "role": role,
            "first_seen": info.get("first_seen") or time.time(),
            "last_seen": time.time(),
        })
        data["paired"][device_id] = info
        # Qayta pairing: revoked ro'yxatidan olib tashlash - ma'mur roziligi bilan.
        _save(data)


def list_paired() -> list[dict]:
    """[{device_id, name, role, last_seen, revoked}] - revoke belgisi bilan."""
    with _lock:
        data = _load()
    revoked = set(data.get("revoked", []))
    out = []
    for dev_id, info in data.get("paired", {}).items():
        out.append({
            "device_id": dev_id,
            "name": info.get("name", ""),
            "role": info.get("role", "agent"),
            "last_seen": info.get("last_seen", 0),
            "revoked": dev_id in revoked,
        })
    out.sort(key=lambda x: x["last_seen"], reverse=True)
    return out


def revoke_device(device_id: str) -> bool:
    """Qurilmani bekor qiladi: keyingi HELLO rad etiladi. True => o'zgardi."""
    with _lock:
        data = _load()
        revoked = set(data.get("revoked", []))
        if device_id in revoked:
            return False
        revoked.add(device_id)
        data["revoked"] = sorted(revoked)
        _save(data)
    log_event("DEVICE_REVOKED", device_id)
    return True


def approve_device(device_id: str) -> bool:
    """Revoke'ni bekor qiladi (qayta ruxsat). True => o'zgardi."""
    with _lock:
        data = _load()
        revoked = set(data.get("revoked", []))
        if device_id not in revoked:
            return False
        revoked.discard(device_id)
        data["revoked"] = sorted(revoked)
        _save(data)
    log_event("DEVICE_APPROVED", device_id)
    return True
