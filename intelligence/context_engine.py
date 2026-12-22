"""Context Engine: foydalanuvchi suhbat holati (oxirgi intent, entitylar, kutilayotgan tanlov).

Holat `memory/intelligence_context.json` da saqlanadi. AI/ML yo'q - faqat
strukturali ma'lumot. `INTELLIGENCE_CONTEXT_PATH` bilan yo'lni almashtirish mumkin.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_PATH = BASE_DIR / "memory" / "intelligence_context.json"
TTL_SECONDS = 30 * 60
MAX_USERS = 2000
MAX_HISTORY = 10


class ContextEngine:
    def __init__(self, path: str | Path | None = None, *, persist: bool = True):
        env_path = os.getenv("INTELLIGENCE_CONTEXT_PATH", "").strip()
        self._path = Path(path or env_path or DEFAULT_PATH)
        self._persist = persist and env_path != ":memory:"
        self._lock = threading.Lock()
        self._users: dict[str, dict] = {}
        self._dirty = False
        self._load()

    # ---- fayl ----
    def _load(self) -> None:
        if not self._persist or not self._path.is_file():
            return
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(data, dict) and isinstance(data.get("users"), dict):
            self._users = data["users"]

    def _save(self) -> None:
        if not self._persist or not self._dirty:
            return
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            payload = {"version": 1, "users": self._users}
            self._path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8"
            )
            self._dirty = False
        except OSError:
            pass

    def _entry(self, user_id: int) -> dict:
        key = str(int(user_id))
        entry = self._users.get(key)
        if entry is None:
            entry = {"last_intent": "", "entities": {}, "pending": {}, "history": [], "updated": 0.0}
            self._users[key] = entry
        return entry

    def get(self, user_id: int, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        with self._lock:
            entry = self._entry(user_id)
            if entry.get("updated") and now - float(entry["updated"]) > TTL_SECONDS:
                entry = {"last_intent": "", "entities": {}, "pending": {}, "history": [], "updated": 0.0}
                self._users[str(int(user_id))] = entry
            return json.loads(json.dumps(entry))

    def update(self, user_id: int, intent: str, entities: dict | None = None,
               pending: dict | None = None, now: float | None = None) -> None:
        now = time.time() if now is None else now
        with self._lock:
            entry = self._entry(user_id)
            entry["last_intent"] = intent
            if entities is not None:
                entry["entities"] = dict(entities)
            entry["pending"] = dict(pending or {})
            history = list(entry.get("history") or [])
            history.append({"intent": intent, "at": now})
            entry["history"] = history[-MAX_HISTORY:]
            entry["updated"] = now
            if len(self._users) > MAX_USERS:
                oldest = sorted(self._users, key=lambda k: self._users[k].get("updated", 0))
                for key in oldest[: len(self._users) - MAX_USERS]:
                    self._users.pop(key, None)
            self._dirty = True
            self._save()

    def set_pending(self, user_id: int, pending: dict, now: float | None = None) -> None:
        now = time.time() if now is None else now
        with self._lock:
            entry = self._entry(user_id)
            entry["pending"] = dict(pending)
            entry["updated"] = now
            self._dirty = True
            self._save()

    def reset(self) -> None:
        with self._lock:
            self._users = {}
            self._dirty = True
            self._save()

    def stats(self) -> dict:
        with self._lock:
            return {"users": len(self._users), "path": str(self._path), "ttl_seconds": TTL_SECONDS}


_engine: ContextEngine | None = None


def get_context() -> ContextEngine:
    global _engine
    if _engine is None:
        _engine = ContextEngine()
    return _engine


def reset_for_tests() -> None:
    global _engine
    _engine = ContextEngine(path=":memory:", persist=False)
