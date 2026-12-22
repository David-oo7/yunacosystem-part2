"""Context Manager, Response Memory va User Style Learning.

Har bir foydalanuvchi uchun alohida profil va javob tarixi saqlanadi:
  - intent, javob ID, vaqt, kategoriya, til, uslub;
  - oxirgi ishlatilgan javoblar (ketma-ket takrorlanmasin);
  - til tanlovi, xabar uzunligi, emoji odati, rasmiy/norasmiy uslub.

Ma'lumot `memory/lrn_context.json` faylida saqlanadi (env `LRN_MEMORY_PATH`).
Maxfiy suhbatlar uslub o'rganishdan chiqariladi: `is_private=True` va
`LRN_LEARN_PRIVATE=0` yoki `LRN_PRIVATE_PEERS` ro'yxatidagi peer ID.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

from core.local_reply.analyzer import MessageAnalysis

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DEFAULT_PATH = BASE_DIR / "memory" / "lrn_context.json"
MAX_HISTORY = 40
MAX_RECENT = 30
MAX_USERS = 5000


def memory_path() -> Path:
    override = os.getenv("LRN_MEMORY_PATH", "").strip()
    return Path(override) if override else DEFAULT_PATH


def _env_bool(name: str, default: bool = True) -> bool:
    value = os.getenv(name, "").strip().lower()
    if not value:
        return default
    return value not in ("0", "false", "no", "off")


def _private_peers() -> set[int]:
    raw = os.getenv("LRN_PRIVATE_PEERS", "")
    result: set[int] = set()
    for part in raw.replace(";", ",").replace(" ", ",").split(","):
        part = part.strip()
        if part.lstrip("-").isdigit():
            result.add(int(part))
    return result


class ContextManager:
    """Foydalanuvchi konteksti, javob xotirasi va uslub profili."""

    def __init__(self, path: Path | str | None = None):
        self._explicit_path = Path(path) if path else None
        self._lock = threading.RLock()
        self._data: dict = {"version": 1, "users": {}}
        self._loaded_path = ""
        self._last_save = 0.0
        self._dirty = False

    # --- fayl bilan ishlash -------------------------------------------------
    def _path(self) -> Path:
        return self._explicit_path or memory_path()

    def _load_locked(self) -> None:
        path = self._path()
        if self._loaded_path == str(path):
            return
        self._loaded_path = str(path)
        self._data = {"version": 1, "users": {}}
        try:
            raw = path.read_text(encoding="utf-8")
            data = json.loads(raw) if raw.strip() else {}
            if isinstance(data, dict) and isinstance(data.get("users"), dict):
                self._data = {"version": 1, "users": data["users"]}
        except FileNotFoundError:
            pass
        except (OSError, ValueError):
            # Buzilgan fayl: yangi xotira bilan boshlaymiz.
            self._data = {"version": 1, "users": {}}
        self._dirty = False

    def _ensure_loaded(self) -> None:
        if self._loaded_path != str(self._path()):
            self._load_locked()

    def _save_locked(self, force: bool = False) -> None:
        path = self._path()
        now = time.time()
        if not force and now - self._last_save < 2.0:
            self._dirty = True
            return
        users = self._data.get("users") or {}
        # Xotira chegarasi: eng eski foydalanuvchilarni qisqartiramiz.
        if len(users) > MAX_USERS:
            ordered = sorted(
                users.items(),
                key=lambda item: float((item[1] or {}).get("updated_at") or 0),
            )
            for key, _value in ordered[: len(users) - MAX_USERS]:
                users.pop(key, None)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(path.suffix + ".tmp")
            tmp.write_text(
                json.dumps(self._data, ensure_ascii=False, separators=(",", ":")),
                encoding="utf-8",
            )
            tmp.replace(path)
        except OSError:
            return
        self._last_save = now
        self._dirty = False

    def flush(self) -> None:
        with self._lock:
            self._ensure_loaded()
            if self._dirty:
                self._save_locked(force=True)

    def reload(self) -> None:
        with self._lock:
            self._loaded_path = ""
            self._ensure_loaded()

    def reset(self) -> None:
        """Testlar uchun xotirani tozalaydi (faylga yozmaydi)."""
        with self._lock:
            self._ensure_loaded()
            self._data = {"version": 1, "users": {}}
            self._dirty = False

    def clear_all(self, persist: bool = True) -> None:
        with self._lock:
            self._ensure_loaded()
            self._data = {"version": 1, "users": {}}
            if persist:
                self._save_locked(force=True)
            else:
                self._dirty = False

    # --- user yozuvlari -----------------------------------------------------
    def _user_locked(self, peer_id: int) -> dict:
        key = str(int(peer_id))
        users = self._data.setdefault("users", {})
        user = users.get(key)
        if not isinstance(user, dict):
            user = {
                "profile": {
                    "total_msgs": 0,
                    "lang_counts": {},
                    "avg_len": 0.0,
                    "emoji_msgs": 0,
                    "tone_counts": {"formal": 0, "informal": 0, "neutral": 0},
                    "short_msgs": 0,
                    "last_lang": "",
                    "updated_at": 0.0,
                },
                "history": [],
                "recent_ids": [],
                "recent_texts": [],
                "last_intent": "",
                "topic": "",
                "turns": 0,
                "updated_at": 0.0,
            }
            users[key] = user
        profile = user.setdefault("profile", {})
        profile.setdefault("total_msgs", 0)
        profile.setdefault("lang_counts", {})
        profile.setdefault("avg_len", 0.0)
        profile.setdefault("emoji_msgs", 0)
        profile.setdefault("tone_counts", {"formal": 0, "informal": 0, "neutral": 0})
        profile.setdefault("short_msgs", 0)
        profile.setdefault("last_lang", "")
        user.setdefault("history", [])
        user.setdefault("recent_ids", [])
        user.setdefault("recent_texts", [])
        user.setdefault("last_intent", "")
        user.setdefault("topic", "")
        user.setdefault("turns", 0)
        return user

    def learning_allowed(self, peer_id: int, is_private: bool = False) -> bool:
        """Uslub o'rganish ruxsatimi (maxfiy suhbatlarni chiqarish mumkin)."""
        if is_private and not _env_bool("LRN_LEARN_PRIVATE", True):
            return False
        try:
            if int(peer_id) in _private_peers():
                return False
        except (TypeError, ValueError):
            return False
        return True

    def observe(
        self,
        peer_id: int,
        analysis: MessageAnalysis,
        is_private: bool = False,
        learn: bool = True,
        now: float | None = None,
    ) -> None:
        """Xabar uslubini o'rganadi: til, uzunlik, emoji, rasmiylik."""
        if not learn or not self.learning_allowed(peer_id, is_private):
            return
        current = time.time() if now is None else float(now)
        with self._lock:
            self._ensure_loaded()
            user = self._user_locked(peer_id)
            profile = user["profile"]
            total = int(profile.get("total_msgs") or 0)
            length = len(analysis.raw or "")
            profile["total_msgs"] = total + 1
            profile["avg_len"] = (
                (float(profile.get("avg_len") or 0.0) * total + length) / (total + 1)
            )
            lang_counts = profile.setdefault("lang_counts", {})
            if analysis.lang_confidence == "high":
                lang_counts[analysis.lang] = int(lang_counts.get(analysis.lang) or 0) + 1
                profile["last_lang"] = analysis.lang
            elif not profile.get("last_lang"):
                profile["last_lang"] = analysis.lang
            if analysis.has_emoji:
                profile["emoji_msgs"] = int(profile.get("emoji_msgs") or 0) + 1
            if analysis.words <= 4:
                profile["short_msgs"] = int(profile.get("short_msgs") or 0) + 1
            tone_counts = profile.setdefault("tone_counts", {})
            tone_key = analysis.tone if analysis.tone in ("formal", "informal") else "neutral"
            tone_counts[tone_key] = int(tone_counts.get(tone_key) or 0) + 1
            profile["updated_at"] = current
            user["updated_at"] = current
            self._dirty = True
            self._save_locked()

    def record_response(
        self,
        peer_id: int,
        *,
        intent: str,
        response_id: str,
        category: str,
        lang: str,
        style: str,
        layer: str,
        text: str,
        now: float | None = None,
    ) -> None:
        """Javob xotirasiga yozadi (intent, ID, vaqt, kategoriya, uslub)."""
        current = time.time() if now is None else float(now)
        with self._lock:
            self._ensure_loaded()
            user = self._user_locked(peer_id)
            history = user.setdefault("history", [])
            history.append({
                "intent": intent,
                "response_id": response_id,
                "category": category,
                "lang": lang,
                "style": style,
                "layer": layer,
                "ts": current,
            })
            if len(history) > MAX_HISTORY:
                del history[: len(history) - MAX_HISTORY]
            recent_ids = user.setdefault("recent_ids", [])
            if response_id:
                recent_ids.append(response_id)
                if len(recent_ids) > MAX_RECENT:
                    del recent_ids[: len(recent_ids) - MAX_RECENT]
            recent_texts = user.setdefault("recent_texts", [])
            if text:
                recent_texts.append(text[:300])
                if len(recent_texts) > MAX_RECENT:
                    del recent_texts[: len(recent_texts) - MAX_RECENT]
            previous = user.get("last_intent") or ""
            user["turns"] = int(user.get("turns") or 0) + 1
            user["last_intent"] = intent
            if intent != previous:
                user["topic"] = category
            user["updated_at"] = current
            self._dirty = True
            self._save_locked()

    # --- o'qish -------------------------------------------------------------
    def profile(self, peer_id: int) -> dict:
        with self._lock:
            self._ensure_loaded()
            user = (self._data.get("users") or {}).get(str(int(peer_id)))
            if not isinstance(user, dict):
                return {}
            return json.loads(json.dumps(user.get("profile") or {}))

    def style(self, peer_id: int) -> dict:
        """Uslub xulosasi: til, qisqalik, emoji, rasmiylik."""
        profile = self.profile(peer_id)
        total = int(profile.get("total_msgs") or 0)
        if total <= 0:
            return {
                "lang": "", "prefers_short": False, "uses_emoji": False,
                "tone": "neutral",
            }
        lang_counts = profile.get("lang_counts") or {}
        lang = profile.get("last_lang") or ""
        if lang_counts:
            lang = max(lang_counts, key=lambda key: int(lang_counts[key] or 0))
        tones = profile.get("tone_counts") or {}
        formal = int(tones.get("formal") or 0)
        informal = int(tones.get("informal") or 0)
        if informal > formal:
            tone = "informal"
        elif formal > informal:
            tone = "formal"
        else:
            tone = "neutral"
        return {
            "lang": lang,
            "prefers_short": (int(profile.get("short_msgs") or 0) * 2) >= total,
            "uses_emoji": (int(profile.get("emoji_msgs") or 0) * 4) >= total,
            "tone": tone,
        }

    def last_lang(self, peer_id: int) -> str:
        return self.style(peer_id).get("lang") or ""

    def recent_ids(self, peer_id: int) -> list[str]:
        with self._lock:
            self._ensure_loaded()
            user = (self._data.get("users") or {}).get(str(int(peer_id))) or {}
            return list(user.get("recent_ids") or [])

    def recent_texts(self, peer_id: int) -> list[str]:
        with self._lock:
            self._ensure_loaded()
            user = (self._data.get("users") or {}).get(str(int(peer_id))) or {}
            return list(user.get("recent_texts") or [])

    def history(self, peer_id: int, limit: int = 20) -> list[dict]:
        with self._lock:
            self._ensure_loaded()
            user = (self._data.get("users") or {}).get(str(int(peer_id))) or {}
            items = list(user.get("history") or [])
            return items[-limit:] if limit else items

    def last_intent(self, peer_id: int) -> str:
        with self._lock:
            self._ensure_loaded()
            user = (self._data.get("users") or {}).get(str(int(peer_id))) or {}
            return str(user.get("last_intent") or "")

    def turns(self, peer_id: int) -> int:
        with self._lock:
            self._ensure_loaded()
            user = (self._data.get("users") or {}).get(str(int(peer_id))) or {}
            return int(user.get("turns") or 0)

    def stats(self) -> dict:
        with self._lock:
            self._ensure_loaded()
            users = self._data.get("users") or {}
            responses = 0
            for user in users.values():
                if isinstance(user, dict):
                    responses += len(user.get("history") or [])
            return {
                "users": len(users),
                "recorded_responses": responses,
                "path": str(self._path()),
            }


_default = ContextManager()


def get_context() -> ContextManager:
    return _default
