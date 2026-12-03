"""Supabase (PostgREST) orqali xotira backendi.

`memory/db.py` ning cloud-mode realizatsiyasi. To'g'ridan-to'g'ri chaqirilmaydi -
`db.py` `config.supabase_configured` bo'lganda shu modulga yo'naltiradi. Shu
sabab funksiya imzolari va qaytaradigan dict shakllari `db.py` bilan bir xil.

Xavfsizlik: laptop/server `service_role` kalitini ishlatadi (RLS'ni aylanib
o'tadi) va barcha qatorlarni bitta `AE_OWNER_UID` ostida yozadi. Bu muhitda
`user_id` (eski Telegram int id) hisobga olinMAYDI - single-owner modeli.

Ma'lumot saqlashda AI/LLM qatnashMAYDI - faqat PostgREST CRUD.
"""
from __future__ import annotations

import json
import logging
import urllib.error
import urllib.parse
import urllib.request
import uuid

from core.config import config
from memory.db import (
    MAX_MEMORY_CHARS,
    MEMORY_CATEGORIES,
    _contains_sensitive_memory_data,
    _score_memories,
)

logger = logging.getLogger(__name__)

T_MEM = "ae_memories"
T_FACT = "ae_facts"
T_MSG = "ae_messages"

_TIMEOUT = 15


def _key() -> str:
    return config.supabase_service_role or config.supabase_anon_key


def _owner() -> str:
    return config.ae_owner_uid


def _request(method: str, table: str, params: dict | None = None,
             body=None, prefer: str | None = None):
    """Bitta PostgREST so'rovini bajaradi. Javobni (JSON) list/dict qaytaradi."""
    base = config.supabase_url.rstrip("/") + "/rest/v1/" + table
    if params:
        base += "?" + urllib.parse.urlencode(params)
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(base, data=data, method=method)
    key = _key()
    req.add_header("apikey", key)
    req.add_header("Authorization", f"Bearer {key}")
    req.add_header("Content-Type", "application/json")
    if prefer:
        req.add_header("Prefer", prefer)
    try:
        with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
            raw = resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:  # xato matnini logga yozib, qayta ko'taramiz
        detail = e.read().decode("utf-8", "replace")[:400]
        logger.error("cloud %s %s -> HTTP %s: %s", method, table, e.code, detail)
        raise
    return json.loads(raw) if raw else []


def _normalize_content(content: str) -> str:
    return " ".join((content or "").split())


# ---- init ----

def init_db():
    """Cloud rejimda sxema dashboard'da yaratilgan - bu yerda no-op."""
    return None


# ---- Suhbat tarixi ----

def add_message(user_id: int, role: str, content: str):
    _request("POST", T_MSG, body=[{
        "id": str(uuid.uuid4()),
        "owner_id": _owner(),
        "role": str(role)[:16],
        "content": content,
    }])


def get_history(user_id: int, limit: int) -> list[dict]:
    rows = _request("GET", T_MSG, params={
        "owner_id": f"eq.{_owner()}",
        "select": "role,content",
        "order": "created_at.desc",
        "limit": int(limit),
    })
    return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]


# ---- Faktlar (KV) ----

def remember_fact(user_id: int, key: str, value: str):
    _request("POST", T_FACT,
             params={"on_conflict": "owner_id,key"},
             prefer="resolution=merge-duplicates,return=minimal",
             body=[{"owner_id": _owner(), "key": key.strip(),
                    "value": value.strip(), "deleted": False}])


def forget_fact(user_id: int, key: str) -> bool:
    rows = _request("DELETE", T_FACT, params={
        "owner_id": f"eq.{_owner()}", "key": f"eq.{key.strip()}",
    }, prefer="return=representation")
    return len(rows) > 0


def get_facts(user_id: int) -> list[dict]:
    rows = _request("GET", T_FACT, params={
        "owner_id": f"eq.{_owner()}", "deleted": "eq.false",
        "select": "key,value", "order": "key.asc",
    })
    return [{"key": r["key"], "value": r["value"]} for r in rows]


# ---- Uzoq muddatli xotira ----

def _memory_rows() -> list[dict]:
    """Owner'ning faol xotiralarini db.py shaklidagi dict'lar qaytaradi."""
    rows = _request("GET", T_MEM, params={
        "owner_id": f"eq.{_owner()}",
        "deleted": "eq.false",
        "select": "id,content,category,importance,created_at,updated_at",
        "order": "created_at.desc",
    })
    out = []
    for r in rows:
        out.append({
            "id": r.get("id"),
            "content": r.get("content", ""),
            "category": r.get("category", "other"),
            "importance": int(r.get("importance", 3) or 3),
            "created_at": r.get("created_at"),
            "last_used_at": None,
            "expires_at": None,
        })
    return out


def save_memory(user_id: int, content: str, category: str = "other",
                importance: int = 3, expires_at: str | None = None) -> dict:
    content = _normalize_content(content)
    category = (category or "other").strip().lower()
    if not content:
        raise ValueError("Xotira matni bo'sh.")
    if len(content) > MAX_MEMORY_CHARS:
        raise ValueError(f"Xotira {MAX_MEMORY_CHARS} belgidan oshmasligi kerak.")
    if category not in MEMORY_CATEGORIES:
        raise ValueError("category: preference, project, fact, decision, task yoki other bo'lishi kerak.")
    if _contains_sensitive_memory_data(content):
        raise ValueError("Maxfiy ma'lumot (kalit, token, parol yoki karta raqami) xotiraga saqlanmaydi.")
    try:
        importance = int(importance)
    except (TypeError, ValueError) as exc:
        raise ValueError("importance 1 dan 5 gacha bo'lgan son bo'lishi kerak.") from exc
    if not 1 <= importance <= 5:
        raise ValueError("importance 1 dan 5 gacha bo'lgan son bo'lishi kerak.")

    mid = str(uuid.uuid4())
    _request("POST", T_MEM,
             params={"on_conflict": "owner_id,content"},
             prefer="resolution=merge-duplicates,return=minimal",
             body=[{"id": mid, "owner_id": _owner(), "content": content,
                    "category": category, "importance": importance, "deleted": False}])
    return {"id": mid, "content": content, "category": category, "importance": importance}


def save_memory_if_new(user_id: int, content: str, category: str = "other",
                       importance: int = 3) -> bool:
    content = _normalize_content(content)
    if not content or _contains_sensitive_memory_data(content):
        return False
    category = (category or "other").strip().lower()
    if category not in MEMORY_CATEGORIES:
        category = "other"
    try:
        importance = int(importance)
    except (TypeError, ValueError):
        importance = 3
    try:
        resp = _request("POST", T_MEM,
                        params={"on_conflict": "owner_id,content"},
                        prefer="resolution=ignore-duplicates,return=representation",
                        body=[{"id": str(uuid.uuid4()), "owner_id": _owner(),
                               "content": content, "category": category,
                               "importance": importance, "deleted": False}])
    except urllib.error.HTTPError:
        return False
    return len(resp) > 0


def delete_memory_by_content(user_id: int, content: str) -> bool:
    content = _normalize_content(content)
    if not content:
        return False
    rows = _request("DELETE", T_MEM, params={
        "owner_id": f"eq.{_owner()}", "content": f"eq.{content}",
    }, prefer="return=representation")
    return len(rows) > 0


def delete_memory(user_id: int, memory_id) -> bool:
    rows = _request("DELETE", T_MEM, params={
        "owner_id": f"eq.{_owner()}", "id": f"eq.{memory_id}",
    }, prefer="return=representation")
    return len(rows) > 0


def mark_memories_used(user_id: int, memory_ids: list[int]):
    """Cloud rejimda recency-belgisi lokalda emas - no-op (sinxron uchun zarur emas)."""
    return None


def forget_all_memories(user_id: int, category: str | None = None) -> int:
    category = (category or "").strip().lower()
    if category and category not in MEMORY_CATEGORIES:
        raise ValueError("Noma'lum category.")
    params = {"owner_id": f"eq.{_owner()}"}
    if category:
        params["category"] = f"eq.{category}"
    rows = _request("DELETE", T_MEM, params=params, prefer="return=representation")
    return len(rows)


def search_memories(user_id: int, query: str = "", limit: int = 5,
                    category: str | None = None) -> list[dict]:
    return _score_memories(_memory_rows(), query=query, limit=limit, category=category)


def list_memories(user_id: int, category: str | None = None, limit: int = 50) -> list[dict]:
    return search_memories(user_id, query="", limit=limit, category=category)
