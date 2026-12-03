"""
Userbot holatini Supabase'da saqlash (ixtiyoriy, doimiy serverlar uchun).

Render'ning free planida fayl tizimi efemer: har deploy/restartda
`memory/agent.db` tozalanadi va akkauntni qaytadan ulashga to'g'ri keladi.
Bu modul sessiya, sozlamalar va chat qoidalarini Supabase (PostgREST)
jadvaliga yozadi va jarayon ishga tushganda tiklaydi.

Xavfsizlik:
  - Butun snapshot `SESSION_ENCRYPTION_KEY` bilan Fernet orqali shifrlanadi,
    shuning uchun Supabase'da sessiya matni ochiq holda ko'rinmaydi.
  - Faqat `USERBOT_REMOTE_STORE=1` bo'lganda ishlaydi: laptopdagi bot bilan
    bir vaqtda yozib, sessiyani chalkashtirib yubormasligi uchun sukut
    bo'yicha o'chirilgan.
  - `SUPABASE_URL` + `SUPABASE_SERVICE_ROLE_KEY` (yoki anon) + `AE_OWNER_UID`
    kerak.

Jadval: `migrations/003_userbot_snapshot.sql`.
"""
from __future__ import annotations

import json
import logging
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from core.config import config
from userbot import store

logger = logging.getLogger(__name__)

TABLE = "userbot_snapshots"
TIMEOUT = 15
DEFAULT_SYNC_SECONDS = 60

_autosync_started = False


def enabled() -> bool:
    """Remote saqlash yoqilganmi (env + Supabase sozlamalari)."""
    return bool(config.userbot_remote_store and config.supabase_configured)


def _key() -> str:
    return (config.supabase_service_role or config.supabase_anon_key or "").strip()


def _request(method: str, params: dict | None = None, body=None,
             prefer: str | None = None):
    """Bitta PostgREST so'rovi (memory/cloud.py bilan bir xil uslub)."""
    base = config.supabase_url.rstrip("/") + "/rest/v1/" + TABLE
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
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            raw = resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:300]
        logger.error("userbot snapshot %s -> HTTP %s: %s", method, e.code, detail)
        raise
    return json.loads(raw) if raw else []


# ---- Yozish / o'qish ----

def save(owner: int) -> bool:
    """Joriy holatni shifrlab Supabase'ga yozadi (upsert)."""
    if not enabled():
        return False
    snapshot = store.export_snapshot(int(owner))
    if snapshot is None:
        return clear(owner)
    payload = store.encrypt(json.dumps(snapshot, ensure_ascii=False, sort_keys=True))
    _request(
        "POST",
        params={"on_conflict": "owner_id"},
        body=[{
            "owner_id": int(owner),
            "payload": payload,
            "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }],
        prefer="resolution=merge-duplicates,return=minimal",
    )
    logger.info("Userbot holati Supabase'ga yozildi (owner=%s)", owner)
    return True


def load(owner: int) -> dict | None:
    """Supabase'dagi shifrlangan snapshot'ni o'qib, ochadi."""
    rows = _request(
        "GET",
        params={"owner_id": f"eq.{int(owner)}", "select": "payload", "limit": "1"},
    )
    if not rows:
        return None
    payload = rows[0].get("payload") if isinstance(rows[0], dict) else None
    if not payload:
        return None
    return json.loads(store.decrypt(payload))


def restore(owner: int, force: bool = False) -> bool:
    """Sessiyani Supabase'dan lokal bazaga tiklaydi.

    `force=False` bo'lsa lokal akkaunt allaqachon bor bo'lsa hech narsa
    qilmaydi (lokal ma'lumot ustuvor).
    """
    if not enabled():
        return False
    if not force and store.get_account_public(int(owner)) is not None:
        return False
    data = load(int(owner))
    if not data:
        return False
    store.import_snapshot(int(owner), data)
    logger.info("Userbot sessiyasi Supabase'dan tiklandi (owner=%s)", owner)
    return True


def clear(owner: int) -> bool:
    """Supabase'dagi yozuvni o'chiradi (akkaunt uzilganda)."""
    if not enabled():
        return False
    _request("DELETE", params={"owner_id": f"eq.{int(owner)}"}, prefer="return=minimal")
    logger.info("Userbot holati Supabase'dan o'chirildi (owner=%s)", owner)
    return True


# ---- Fon rejimida sinxronlash ----

def _safe_save(owner: int):
    try:
        save(owner)
    except Exception:
        logger.warning("Userbot holatini Supabase'ga yozib bo'lmadi", exc_info=False)


def schedule_save(owner: int) -> None:
    """Login/uzish kabi muhim hodisalardan keyin darhol (fon thread'da) yozadi."""
    if not enabled():
        return
    threading.Thread(
        target=_safe_save, args=(int(owner),), name="userbot-sync", daemon=True
    ).start()


def start_autosync(owner: int, interval: int | None = None) -> bool:
    """Har N sekundda holatni yozib turadi (sozlama/qoidalar o'zgarishini qoplaydi)."""
    global _autosync_started
    if not enabled() or _autosync_started:
        return False
    _autosync_started = True
    try:
        seconds = int(interval or config.userbot_sync_seconds)
    except (TypeError, ValueError):
        seconds = DEFAULT_SYNC_SECONDS
    seconds = max(15, seconds)

    def _loop():
        while True:
            _safe_save(owner)
            time.sleep(seconds)

    threading.Thread(target=_loop, name="userbot-autosync", daemon=True).start()
    logger.info("Supabase avtosinxronizatsiyasi yoqildi (%s sekund)", seconds)
    return True
