"""Doston haqidagi bilimlar bazasi: yuklash, qidirish, ochiqlik nazorati.

Ma'lumotlar `data/owner_profile.json` faylida saqlanadi (kodda emas).
Fayl tahrirlansa, keyingi so'rovda avtomatik qayta yuklanadi (mtime bo'yicha)
yoki `reload()` chaqiriladi.

Har bir fakt:
  id, mavzu (kalit so'zlar ro'yxati), javob_matni, ochiqlik
  ochiqlik: "ochiq" (hammaga) | "cheklangan" (ruxsatli kontakt/egasi yoki
  umumiy javob) | "yopiq" (faqat egasi; boshqalarga rad javobi).
"""
from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path

from userbot.local_reply.normalize import normalize

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DEFAULT_PROFILE_PATH = BASE_DIR / "data" / "owner_profile.json"
VALID_VISIBILITY = {"ochiq", "cheklangan", "yopiq"}


@dataclass(frozen=True)
class Fact:
    """Bitta profil fakti."""

    id: str
    keywords: tuple[str, ...]
    answer: str
    visibility: str
    general_answer: str = ""


_cache: dict = {"path": "", "mtime": 0.0, "facts": []}


def profile_path() -> Path:
    """Profil fayli yo'li (`USERBOT_OWNER_PROFILE` bilan o'zgartiriladi)."""
    override = os.getenv("USERBOT_OWNER_PROFILE", "").strip()
    return Path(override) if override else DEFAULT_PROFILE_PATH


def _keywords(raw) -> tuple[str, ...]:
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, (list, tuple)):
        return ()
    result: list[str] = []
    for item in raw:
        norm = normalize(str(item or ""))
        if norm and norm not in result:
            result.append(norm)
    return tuple(result)


def _parse_facts(data) -> list[Fact]:
    if not isinstance(data, list):
        return []
    facts: list[Fact] = []
    for index, item in enumerate(data):
        if not isinstance(item, dict):
            continue
        fact_id = str(item.get("id") or f"fact_{index}").strip()
        visibility = str(item.get("ochiqlik") or "ochiq").strip().lower()
        if visibility not in VALID_VISIBILITY:
            logger.warning("Profil fakti ochiqligi noto'g'ri, o'tkazildi: %s", fact_id)
            continue
        keywords = _keywords(item.get("mavzu"))
        answer = str(item.get("javob_matni") or "").strip()
        if not keywords or not answer:
            logger.warning("Profil fakti to'liq emas, o'tkazildi: %s", fact_id)
            continue
        general = str(item.get("umumiy_javob") or "").strip()
        facts.append(
            Fact(
                id=fact_id,
                keywords=keywords,
                answer=answer,
                visibility=visibility,
                general_answer=general,
            )
        )
    return facts


def _load(force: bool = False) -> list[Fact]:
    path = profile_path()
    try:
        mtime = path.stat().st_mtime
    except OSError:
        if force or _cache["path"] != str(path):
            _cache.update(path=str(path), mtime=0.0, facts=[])
        return list(_cache["facts"])
    if (
        not force
        and _cache["path"] == str(path)
        and _cache["mtime"] == mtime
    ):
        return list(_cache["facts"])
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle) or {}
        facts = _parse_facts(data.get("facts"))
    except (OSError, ValueError) as exc:
        logger.warning("Profil faylini o'qib bo'lmadi: %s", exc)
        facts = []
    _cache.update(path=str(path), mtime=mtime, facts=facts)
    return list(facts)


def facts(force: bool = False) -> list[Fact]:
    """Barcha faktlar ro'yxati."""
    return _load(force=force)


def reload() -> None:
    """Profilni qayta yuklaydi."""
    _cache.update(path="", mtime=0.0, facts=[])
    _load(force=True)


def match_fact(norm_text: str) -> Fact | None:
    """Normallashtirilgan matndan eng mos faktni topadi."""
    text = (norm_text or "").strip()
    if not text:
        return None
    best: Fact | None = None
    best_score = 0
    for fact in facts():
        for keyword in fact.keywords:
            if keyword and keyword in text:
                score = len(keyword)
                if score > best_score:
                    best = fact
                    best_score = score
    return best


def is_owner_question(norm_text: str) -> bool:
    """Savol Doston haqidami (javob bazada bo'lmasa ham)?"""
    text = norm_text or ""
    markers = ("doston", "david", "rozimboyev")
    return any(marker in text for marker in markers)


def allowed_contacts() -> set[int]:
    """Cheklangan faktlarni ko'ra oladigan kontaktlar (`USERBOT_LOCAL_CONTACTS`)."""
    raw = os.getenv("USERBOT_LOCAL_CONTACTS", "")
    result: set[int] = set()
    for part in raw.replace(";", ",").replace(" ", ",").split(","):
        part = part.strip()
        if part.lstrip("-").isdigit():
            result.add(int(part))
    return result


def is_allowed_contact(peer_id) -> bool:
    try:
        return int(peer_id) in allowed_contacts()
    except (TypeError, ValueError):
        return False


def answer_for(fact: Fact, is_owner: bool = False, allowed: bool = False) -> str:
    """Ochiqlik darajasiga ko'ra javobni qaytaradi.

    Bo'sh matn -> ko'rsatish mumkin emas (rad javobi ishlatiladi).
    """
    if fact.visibility == "ochiq":
        return fact.answer
    if is_owner:
        return fact.answer
    if fact.visibility == "cheklangan" and allowed:
        return fact.answer
    if fact.visibility == "cheklangan":
        return fact.general_answer
    return ""
