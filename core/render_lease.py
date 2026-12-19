"""Lokal bot ishlayotganda Render'dagi botni "kutish" rejimiga o'tkazadi.

Bitta Telegram bot tokeniga bir vaqtda faqat bitta `getUpdates` poller
ruxsat etiladi. Ikki nusxa poll qilsa Telegram `Conflict` qaytaradi.

Shu modul lokal bot ishga tushganda Render worker'ga lease (ijara) yuboradi:
  - Render bot polling'ni to'xtatadi va kutadi;
  - lokal bot heartbeat yuborib turadi (har 4 soniya, lease 15 soniya);
  - lokal bot normal yopilsa darhol `resume` yuboriladi;
  - majburiy to'xtasa (kill/crash) heartbeat to'xtaydi, lease 15 soniyada
    tugaydi va Render bot o'zi qayta ishlaydi.

Sozlash (lokal `.env`):
    RENDER_BOT_URL=https://yuna-userbot.onrender.com
    BACKEND_API_KEY=<Render worker bilan bir xil kalit>

Kalit bo'sh bo'lsa modul hech narsa qilmaydi (xavfsiz no-op).
"""
from __future__ import annotations

import atexit
import logging
import os
import threading
import time

logger = logging.getLogger(__name__)

DEFAULT_URL = "https://yuna-userbot.onrender.com"
DEFAULT_TTL = 15
HEARTBEAT_SECONDS = 4
REQUEST_TIMEOUT = 5.0
# Lease qabul qilingandan keyin Render polling'ni to'xtatishini kutamiz.
# Render har 5 soniyada tekshiradi; 6 soniya "Conflict"siz start uchun yetadi.
SETTLE_SECONDS = 6

_started = False
_stop_event: threading.Event | None = None
_atexit_registered = False


def _settings() -> tuple[str, str]:
    """(url, api_key) - har chaqiruvda env'dan o'qiladi (test uchun qulay)."""
    url = os.getenv("RENDER_BOT_URL", DEFAULT_URL).strip().rstrip("/")
    key = os.getenv("BACKEND_API_KEY", "").strip()
    return url, key


def _post(path: str, payload: dict | None = None) -> bool:
    """Render worker'ga bitta boshqaruv so'rovi. Xato bo'lsa False."""
    url, key = _settings()
    if not url or not key:
        return False
    try:
        import httpx

        with httpx.Client(timeout=REQUEST_TIMEOUT) as client:
            response = client.post(
                url + path,
                json=payload or {},
                headers={"X-API-Key": key},
            )
        if response.status_code != 200:
            logger.warning(
                "Render bot boshqaruvi javob bermadi: %s -> %s",
                path,
                response.status_code,
            )
            return False
        return True
    except Exception as exc:  # noqa: BLE001 - tarmoq xatosi botni to'xtatmasin
        logger.warning("Render bot boshqaruvi xatosi (%s): %s", path, exc)
        return False


def pause(ttl_seconds: int = DEFAULT_TTL) -> bool:
    """Render botni `ttl_seconds` davomida kutish rejimiga o'tkazadi."""
    return _post("/control/pause", {"ttl_seconds": int(ttl_seconds)})


def resume() -> bool:
    """Render botni darhol qayta ishga tushirishga ruxsat beradi."""
    return _post("/control/resume")


def _heartbeat() -> None:
    event = _stop_event
    if event is None:
        return
    while not event.wait(HEARTBEAT_SECONDS):
        pause()


def start() -> None:
    """Lease yuborishni boshlaydi. Lokal bot polling'dan oldin chaqiradi."""
    global _started, _stop_event, _atexit_registered
    if _started:
        return
    url, key = _settings()
    if not url or not key:
        logger.info(
            "Render bot boshqaruvi o'chirilgan (RENDER_BOT_URL yoki BACKEND_API_KEY yo'q)."
        )
        return
    _started = True
    _stop_event = threading.Event()
    if not _atexit_registered:
        atexit.register(stop)
        _atexit_registered = True
    # Birinchi lease darhol: lokal poller ishga tushishidan oldin Render to'xtasin.
    if pause():
        time.sleep(SETTLE_SECONDS)
    threading.Thread(target=_heartbeat, name="render-bot-lease", daemon=True).start()
    logger.info("Render bot kutish rejimiga o'tkazildi (%s).", url)


def stop() -> None:
    """Lease'ni bekor qiladi: Render bot darhol qayta ishlashi mumkin."""
    global _started, _stop_event
    if not _started:
        return
    _started = False
    if _stop_event is not None:
        _stop_event.set()
        _stop_event = None
    resume()
    logger.info("Render bot uchun lease bekor qilindi.")
