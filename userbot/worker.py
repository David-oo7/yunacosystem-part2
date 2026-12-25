"""
Userbot worker — doimiy serverda (Render va h.k.) userbotni yurgizadi.

Nega alohida jarayon: to'liq `bot/telegram_handler.py` Windows'ga xos
tool'larni (mss, cv2, pycaw) import qiladi va Linux serverda ko'tarilmaydi.
Bu worker faqat quyidagilarni bajaradi:

  - `/userbot` va `/sozlamalar` menyusi (`bot/userbot_menu.py`)
  - Telethon userbot (javoblar, pauza, qoidalar — `userbot/manager.py`)
  - `/health` HTTP endpoint (Render health check va UptimeRobot uchun)

Ishga tushirish:
    python -m userbot.worker

Muhim: bir vaqtda laptopdagi bot ham polling qilmasligi kerak (Telegram
"Conflict" beradi). Serverga o'tkazganda lokal botni to'xtating.
"""
from __future__ import annotations

import asyncio
import hmac
import json
import logging
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from bot import userbot_menu
from core.config import config
from core.logging_setup import setup_logging
from userbot import manager
from userbot import remote_store
from userbot import store as userbot_store
from userbot.local_reply import state as local_reply_state

setup_logging()
logger = logging.getLogger(__name__)

# --- Lokal bot lease'i -----------------------------------------------------
# Lokal bot ishlab turganda Render'dagi bot polling qilmasligi kerak (bitta
# token - bitta poller; aks holda Telegram "Conflict" beradi). Lokal bot
# /control/pause ga heartbeat yuboradi, lease tugagach polling o'zi qaytadi.
_LEASE_LOCK = threading.Lock()
_LEASE_UNTIL = 0.0
LEASE_DEFAULT_SECONDS = 15
LEASE_CHECK_SECONDS = 1.0


def _set_lease(ttl_seconds: int) -> float:
    """Lease'ni `ttl_seconds` ga uzaytiradi va tugash vaqtini qaytaradi."""
    global _LEASE_UNTIL
    ttl = max(0, min(int(ttl_seconds), 3600))
    with _LEASE_LOCK:
        _LEASE_UNTIL = time.time() + ttl
        return _LEASE_UNTIL


def _clear_lease() -> None:
    """Lease'ni darhol bekor qiladi."""
    global _LEASE_UNTIL
    with _LEASE_LOCK:
        _LEASE_UNTIL = 0.0


def _lease_active() -> bool:
    with _LEASE_LOCK:
        return time.time() < _LEASE_UNTIL


STATE = {
    "started_at": time.time(),
    "userbot": "starting",  # starting | connected | not_linked | api_missing | owner_missing
}


def _status_payload() -> dict:
    payload = {
        "status": "ok",
        "worker": True,
        "userbot": STATE["userbot"],
        "running": manager.running(),
        "bot_paused": _lease_active(),
        "uptime_seconds": int(time.time() - float(STATE["started_at"])),
    }
    # reply_mode / ai_fail_count / last_ai_error - lokal zaxira holati.
    payload.update(local_reply_state.snapshot())
    # Kuzatuv holati (/status va tashqi tekshiruv uchun).
    try:
        from cloud import watchdog

        payload["watchdog"] = watchdog.status_snapshot()
    except Exception:  # noqa: BLE001 - holat javobi hech qachon yiqilmasin
        payload["watchdog"] = {"enabled": False}
    return payload


class _HealthHandler(BaseHTTPRequestHandler):
    """UptimeRobot va Render health check uchun javob (sekretsiz)."""

    server_version = "YunaUserbot/1.0"

    def _allowed(self) -> bool:
        return self.path.split("?", 1)[0] in ("/", "/health", "/healthz")

    def do_GET(self):  # noqa: N802 (http.server API)
        if not self._allowed():
            self.send_error(404)
            return
        body = json.dumps(_status_payload()).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_HEAD(self):  # noqa: N802
        if not self._allowed():
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()

    def _send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self) -> bool:
        """Boshqaruv so'rovlari BACKEND_API_KEY bilan himoyalangan."""
        expected = config.backend_api_key
        supplied = self.headers.get("X-API-Key", "")
        return bool(expected) and bool(supplied) and hmac.compare_digest(supplied, expected)

    def do_POST(self):  # noqa: N802
        """Lokal bot uchun pause/resume: `/control/pause`, `/control/resume`."""
        path = self.path.split("?", 1)[0]
        if path not in ("/control/pause", "/control/resume"):
            self.send_error(404)
            return
        if not self._authorized():
            self.send_error(401)
            return
        if path == "/control/pause":
            ttl = LEASE_DEFAULT_SECONDS
            try:
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length > 0 else b"{}"
                data = json.loads(raw or b"{}") or {}
                ttl = int(data.get("ttl_seconds", LEASE_DEFAULT_SECONDS))
            except (ValueError, TypeError, json.JSONDecodeError):
                self.send_error(400)
                return
            until = _set_lease(ttl)
            logger.info("Lokal bot lease olindi: %s soniya", ttl)
            self._send_json(200, {"ok": True, "paused_until": until})
        else:
            _clear_lease()
            logger.info("Lokal bot lease bekor qilindi")
            self._send_json(200, {"ok": True, "paused": False})

    def log_message(self, fmt, *args):  # noqa: A003
        logger.debug("health: " + fmt, *args)


def start_health_server() -> ThreadingHTTPServer:
    port = int(os.getenv("PORT", "").strip() or 10000)
    server = ThreadingHTTPServer(("0.0.0.0", port), _HealthHandler)
    threading.Thread(target=server.serve_forever, name="health", daemon=True).start()
    logger.info("Health server: 0.0.0.0:%s/health", port)
    return server


def start_keepalive_loop(url: str, interval: int = 600) -> None:
    """Render free rejimi 15 daqiqa kiruvchi trafik bo'lmasa jarayonni to'xtatadi.

    Bunda bot uxlab qoladi va kelgan xabarlarga javob kechikadi. Shu thread
    o'zining public `/health` manzilini muntazam chaqirib, servisni doim
    uyg'oq ushlab turadi (tashqi UptimeRobot shart emas).
    """

    def _loop() -> None:
        import urllib.request

        time.sleep(45)  # port/health server ko'tarilib bo'lsin
        while True:
            try:
                with urllib.request.urlopen(url, timeout=30) as resp:
                    logger.info("keep-alive: %s", getattr(resp, "status", "?"))
            except Exception as exc:  # noqa: BLE001 (tarmoq xatosi jarayonni o'ldirmasin)
                logger.warning("keep-alive ping xatosi: %s", exc)
            time.sleep(interval)

    threading.Thread(target=_loop, name="keepalive", daemon=True).start()
    logger.info("Keep-alive yoqildi: %s (har %s soniya)", url, interval)


def _is_owner(update: Update) -> bool:
    user = update.effective_user
    return bool(config.owner_id) and user is not None and user.id == config.owner_id


def _notify_owner(owner: int, text: str) -> None:
    """`manager` o'z thread'idan chaqiradi — alohida, qisqa bot sessiyasi."""

    async def _send():
        from telegram import Bot

        try:
            async with Bot(config.telegram_token) as bot:
                await bot.send_message(chat_id=owner, text=text)
        except Exception:
            logger.warning("Userbot ogohlantirishini yuborib bo'lmadi")

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    # Ichki oqimda `asyncio.run` ishlamaydi (coroutine bajarilmay qoladi).
    if loop is not None:
        loop.create_task(_send())
        return
    try:
        asyncio.run(_send())
    except Exception:
        logger.warning("Userbot ogohlantirishini yuborib bo'lmadi")


async def _start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _is_owner(update):
        return
    await update.message.reply_text(
        "🟢 Yuna userbot serverda ishlayapti.\n\n"
        "Akkauntni ulash va sozlamalar: /userbot"
    )


async def _text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _is_owner(update):
        return
    handled = await userbot_menu.handle_pending(update, context, update.message.text or "")
    if not handled:
        await update.message.reply_text(
            "Bu server faqat userbot menyusini boshqaradi — /userbot"
        )


async def _post_init(application: Application) -> None:
    # Userbotning ishchi bazasi Render'da SQLite bo'lsin. Sessiya va sozlamalar
    # USERBOT_REMOTE_STORE orqali Supabase snapshot'iga sinxronlanadi; alohida
    # Postgres DSN noto'g'ri bo'lsa, worker startup'ini buzmasligi kerak.
    if os.getenv("USERBOT_STORAGE", "sqlite").strip().lower() == "sqlite":
        import memory.pg_compat as pg_compat

        for key in pg_compat.PG_ENV_KEYS:
            os.environ.pop(key, None)
    try:
        userbot_store.init_db()
    except Exception:
        # Render'da noto'g'ri yoki vaqtincha ishlamagan Postgres URL butun
        # worker'ni yiqitmasin. Userbot ma'lumotlari remote snapshot bilan
        # saqlanishi mumkin, shuning uchun avval lokal SQLite fallback'ni
        # sinaymiz.
        logger.exception("Userbot Postgres bazasini tayyorlab bo'lmadi; SQLite fallback sinanadi")
        try:
            import memory.pg_compat as pg_compat

            for key in pg_compat.PG_ENV_KEYS:
                os.environ.pop(key, None)
            userbot_store.init_db()
            logger.warning("Userbot SQLite fallback ishlatmoqda")
        except Exception:
            STATE["userbot"] = "storage_error"
            logger.exception("Userbot SQLite fallback ham ishga tushmadi")
            return
    manager.set_notifier(_notify_owner)

    owner = config.owner_id
    if not owner:
        STATE["userbot"] = "owner_missing"
        logger.critical("OWNER_ID (yoki ALLOWED_USER_IDS) bo'sh — menyu hech kimga ishlamaydi")
        return
    if not manager.api_configured():
        STATE["userbot"] = "api_missing"
        logger.warning("TG_API_ID/TG_API_HASH yo'q — akkaunt ulash mumkin emas")
        return

    # Render kabi efemer fayl tizimida sessiya Supabase'dan tiklanadi.
    if remote_store.enabled():
        try:
            restored = await asyncio.to_thread(remote_store.restore, owner)
        except Exception:
            # Snapshot tiklanmasa userbot akkauntni qayta ulash imkonini
            # beramiz; bitta Supabase xatosi butun worker'ni yiqitmasin.
            restored = False
            logger.exception("Supabase'dan userbot sessiyasini tiklab bo'lmadi")
        logger.info(
            "Supabase'dan sessiya tiklandi" if restored
            else "Supabase'da saqlangan sessiya yo'q (yoki lokal akkaunt ustuvor)"
        )

    started = await asyncio.to_thread(manager.start, owner)
    STATE["userbot"] = "connected" if started else "not_linked"
    if started:
        logger.info("Userbot ulandi (owner=%s)", owner)
        remote_store.start_autosync(owner)
    else:
        logger.info("Userbot hali ulanmagan — /userbot orqali akkauntni ulang")


def build_application() -> Application:
    app = (
        Application.builder()
        .token(config.telegram_token)
        .post_init(_post_init)
        .build()
    )
    app.add_handler(CommandHandler(["start", "help"], _start_command))
    # /userbot, /sozlamalar va barcha ub_* callback'lari.
    userbot_menu.register(app)
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, _text_handler))
    return app


async def _serve() -> None:
    """Bot polling'ini lease holatiga qarab boshqaradi.

    Lease faol bo'lsa (lokal bot ishlayapti) polling to'xtatiladi va kutadi.
    Lease tugagach yoki `/control/resume` kelgach polling qayta boshlanadi.
    """
    # Telegram API vaqtincha DNS/ulanish xatosi bersa, Render health check
    # 503 ko'rmasligi uchun health serverni tirik qoldirib qayta urinib turamiz.
    application = None
    while application is None:
        candidate = build_application()
        try:
            await candidate.initialize()
            application = candidate
        except Exception:
            logger.exception("Telegram ilovasini boshlashda xato - 15s dan keyin qayta urinadi")
            try:
                await candidate.shutdown()
            except Exception:
                pass
            await asyncio.sleep(15)
    # `initialize()` post_init'ni chaqirmaydi (faqat run_polling/run_webhook
    # chaqiradi). Usiz userbot (Telethon) ishga tushmay qoladi.
    if application.post_init is not None:
        await application.post_init(application)
    await application.start()
    updater = application.updater
    polling = False
    try:
        while True:
            if _lease_active():
                if polling:
                    await updater.stop()
                    polling = False
                    logger.info("Lokal bot faol - Render bot polling to'xtatildi")
            elif not polling:
                try:
                    # Kutilayotgan xabarlar yo'qolmasin: lokal bot to'xtagan
                    # paytda yozilgan xabarlar ham keyin javob olishi kerak.
                    await updater.start_polling(drop_pending_updates=False)
                    polling = True
                    logger.info("Render bot polling boshlandi")
                except Exception:  # noqa: BLE001 - 15s dan keyin qayta urinamiz
                    logger.exception("Polling'ni boshlab bo'lmadi - 15s dan keyin qayta")
                    await asyncio.sleep(15)
                    continue
            await asyncio.sleep(LEASE_CHECK_SECONDS)
    finally:
        if polling:
            try:
                await updater.stop()
            except Exception:  # noqa: BLE001
                logger.exception("Updater'ni to'xtatishda xato")
        try:
            await application.stop()
        except Exception:  # noqa: BLE001
            logger.exception("Application'ni to'xtatishda xato")
        try:
            await application.shutdown()
        except Exception:  # noqa: BLE001
            logger.exception("Application shutdown xatosi")


def main() -> int:
    # Backend userbot so'rovini tanishi va o'z local_responses'ini
    # ishlatmasligi uchun.
    os.environ.setdefault("YUNA_BACKEND_ORIGIN", "userbot")
    if not config.telegram_token:
        logger.critical("TELEGRAM_BOT_TOKEN bo'sh — menyuni boshqarib bo'lmaydi")
        return 1

    server = start_health_server()

    # Kuzatuv: userbot backend'ni kuzatadi (o'zini restart qilmaydi).
    from cloud import watchdog as watchdog_module

    watchdog_module.start_watchdog()

    logger.info(
        "Userbot worker ishga tushdi (owner=%s, provider=%s)",
        config.owner_id or "yo'q",
        # AI providerlar olib tashlangan; userbot lokal yadrodan foydalanadi.
        os.getenv("YUNA_ACTIVE_PROVIDER", "local").strip() or "local",
    )

    # Uxlab qolmaslik uchun o'z-o'zini ping (Render `RENDER_EXTERNAL_URL` beradi).
    external = os.getenv("RENDER_EXTERNAL_URL", "").strip()
    if external:
        start_keepalive_loop(external.rstrip("/") + "/health")
    else:
        logger.info("RENDER_EXTERNAL_URL yo'q — keep-alive o'chirilgan (lokal rejim)")

    # Backend ham uxlab qolmasin: userbotning AI javoblari shu yerga boradi.
    # Uyqudan keyingi birinchi so'rov 55s kutishda uzilib, odamlar bir xil
    # "javob bera olmayapman" matnini olardi.
    backend = os.getenv("YUNA_BACKEND_URL", "").strip().rstrip("/")
    if backend:
        start_keepalive_loop(backend + "/health")
    else:
        logger.info("YUNA_BACKEND_URL yo'q — backend keep-alive o'chirilgan")
    try:
        asyncio.run(_serve())
    except KeyboardInterrupt:
        pass
    finally:
        try:
            from cloud import watchdog as watchdog_module

            watchdog_module.stop_watchdog()
        except Exception:  # noqa: BLE001
            pass
        manager.stop()
        server.shutdown()
        logger.info("Userbot worker to'xtadi")
    return 0


if __name__ == "__main__":
    sys.exit(main())
