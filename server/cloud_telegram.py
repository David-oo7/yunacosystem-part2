"""
Cloud (serverless) rejim uchun minimal Telegram webhook ishlovchisi.

Nima uchun python-telegram-bot emas: Vercel kabi muhitda bot jarayoni
uzluksiz ishlamaydi. Shuning uchun Telegram `setWebhook` orqali har bir
yangilanishni HTTP POST qiladi, biz esa uni shu yerda qayta ishlaymiz.

To'liq (Windows) rejimda bu modul ishlatilmaydi — u yerda `BotRunner` va
python-telegram-bot to'liq quvvatda ishlaydi.
"""
from __future__ import annotations

import logging

import httpx

from core.config import config
from server import service

logger = logging.getLogger(__name__)

_TELEGRAM_TEXT_LIMIT = 4000


def _send_message(chat_id: int, text: str) -> None:
    token = config.telegram_token
    if not token:
        return
    text = (text or "")[:_TELEGRAM_TEXT_LIMIT]
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        httpx.post(
            url,
            json={"chat_id": chat_id, "text": text, "disable_web_page_preview": True},
            timeout=20.0,
        )
    except httpx.HTTPError:
        logger.exception("Telegram sendMessage xatosi (cloud)")


def handle_update(payload: dict) -> dict:
    """Bitta Telegram Update'ini qayta ishlaydi (webhook uchun)."""
    message = payload.get("message") or payload.get("edited_message") or {}
    chat = message.get("chat") or {}
    sender = message.get("from") or {}
    chat_id = chat.get("id")
    user_id = sender.get("id")
    text = (message.get("text") or "").strip()
    if not chat_id or not user_id or not text:
        return {"ok": True, "skipped": True}

    if config.allowed_user_ids and int(user_id) not in config.allowed_user_ids:
        return {"ok": True, "skipped": True}

    if text.startswith("/start"):
        answer = "Salom! Men Yuna — cloud rejimdagi yordamchingizman. Savolingizni yozing."
    elif text.startswith("/status"):
        answer = "Cloud rejim faol. Kompyuterni boshqarish amallari bu rejimda mavjud emas."
    else:
        answer = service.chat(int(user_id), text, origin="telegram")["text"]

    _send_message(int(chat_id), answer)
    return {"ok": True}


def set_webhook(public_base_url: str) -> dict:
    """Telegram'ga webhook manzilini o'rnatadi (deploydan keyin bir marta)."""
    token = config.telegram_token
    if not token:
        return {"ok": False, "reason": "TELEGRAM_BOT_TOKEN yo'q"}
    url = (
        public_base_url.rstrip("/")
        + f"/api/v1/telegram/webhook/{config.telegram_webhook_secret}"
    )
    response = httpx.post(
        f"https://api.telegram.org/bot{token}/setWebhook",
        json={"url": url, "secret_token": config.telegram_webhook_secret},
        timeout=20.0,
    )
    try:
        return response.json()
    except ValueError:
        return {"ok": False, "reason": response.text}


def delete_webhook() -> dict:
    token = config.telegram_token
    if not token:
        return {"ok": False, "reason": "TELEGRAM_BOT_TOKEN yo'q"}
    response = httpx.post(
        f"https://api.telegram.org/bot{token}/deleteWebhook", timeout=20.0
    )
    try:
        return response.json()
    except ValueError:
        return {"ok": False, "reason": response.text}
