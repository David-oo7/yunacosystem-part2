"""
Telegram bot'ni backend server ichida ishga tushiruvchi menejer.

`python main.py` (AELIRA_ROLE=server) yoki `python -m server` ishga tushganda
FastAPI lifespan shu klassni chaqiradi — bot alohida jarayon emas, aynan
serverning event loop'ida ishlaydi.

Rejimlar:
  - **polling** (standart, lokal/Windows): `updater.start_polling()`.
  - **webhook** (`TELEGRAM_WEBHOOK_URL` berilgan bo'lsa): Telegram yangilanishlari
    `/api/v1/telegram/webhook/{secret}` orqali keladi.
"""
from __future__ import annotations

import asyncio
import logging

from core.config import config

logger = logging.getLogger(__name__)


class BotRunner:
    def __init__(self) -> None:
        self._app = None
        self._mode = "off"
        self._lock = asyncio.Lock()
        self.last_error: str | None = None

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def running(self) -> bool:
        return self._mode in ("polling", "webhook") and self._app is not None

    def status(self) -> dict:
        return {
            "running": self.running,
            "mode": self._mode,
            "error": self.last_error,
        }

    async def start(self) -> None:
        if self.running:
            return
        if not config.telegram_token:
            logger.warning("TELEGRAM_BOT_TOKEN yo'q - bot ishga tushmaydi.")
            self._mode = "off"
            return
        if not config.bot_autostart:
            logger.info("BOT_AUTOSTART o'chirilgan - bot ishga tushmaydi.")
            self._mode = "off"
            return

        async with self._lock:
            if self.running:
                return
            # Windows'ga xos tool'larni faqat shu yerda yuklaymiz.
            from bot.telegram_handler import build_app

            application = build_app()
            try:
                await application.initialize()
                # `initialize()` post_init'ni chaqirmaydi (faqat run_polling
                # chaqiradi). Usiz userbot va uyqu rejasi tiklanmaydi.
                if application.post_init is not None:
                    await application.post_init(application)
                await application.start()
                if config.telegram_webhook_url:
                    url = (
                        config.telegram_webhook_url
                        + f"/api/v1/telegram/webhook/{config.telegram_webhook_secret}"
                    )
                    await application.bot.set_webhook(
                        url=url,
                        secret_token=config.telegram_webhook_secret,
                        drop_pending_updates=False,
                    )
                    self._mode = "webhook"
                    logger.info("Telegram bot webhook rejimida: %s", url)
                else:
                    await application.updater.start_polling(
                        drop_pending_updates=True,
                        allowed_updates=None,
                    )
                    self._mode = "polling"
                    logger.info("Telegram bot polling rejimida ishga tushdi.")
                self._app = application
                self.last_error = None
            except Exception as exc:  # noqa: BLE001
                self.last_error = str(exc)
                self._mode = "error"
                logger.exception("Telegram bot'ni ishga tushirib bo'lmadi")
                try:
                    await application.shutdown()
                except Exception:
                    pass

    async def stop(self) -> None:
        app = self._app
        self._app = None
        self._mode = "off"
        if app is None:
            return
        try:
            if app.updater and app.updater.running:
                await app.updater.stop()
        except Exception:
            logger.exception("Bot updater'ini to'xtatishda xato")
        try:
            await app.stop()
        except Exception:
            logger.exception("Bot application'ini to'xtatishda xato")
        try:
            await app.shutdown()
        except Exception:
            logger.exception("Bot application shutdown xatosi")

    async def process_update(self, payload: dict) -> None:
        """Webhook'dan kelgan bitta Telegram Update'ini qayta ishlaydi."""
        if not self.running or self._app is None:
            raise RuntimeError("Bot ishga tushmagan")
        from telegram import Update

        update = Update.de_json(payload, self._app.bot)
        if update is None:
            return
        await self._app.process_update(update)
