"""Telegram orqali haqiqiy rasm sinovi (deploydan keyin).

Nima qiladi:
  1. Test rasmini bot orqali foydalanuvchi chatiga yuklaydi -> haqiqiy
     Telegram file_id oladi (fayl Telegram serverida saqlanadi);
  2. Shu file_id bilan Update yasab, botning haqiqiy handler'iga uzatadi;
  3. Handler faylni Telegram'dan yuklab oladi, kichraytiradi, backend
     /api/v1/vision orqali tahlil qiladi va chatga javob yuboradi.

Ya'ni Telegram fayli, handler kodi, tarmoq va yuborilgan javob haqiqiy;
faqat Update konverti skript tomonidan yasaladi (foydalanuvchi o'rniga).
"""
from __future__ import annotations

import asyncio
import io
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PIL import Image, ImageDraw  # noqa: E402
from telegram import (  # noqa: E402
    Chat,
    InputFile,
    Message,
    PhotoSize,
    Update,
    User,
)
from telegram.ext import Application  # noqa: E402

from bot import image_explainer  # noqa: E402
from core.config import config  # noqa: E402


def make_image() -> bytes:
    img = Image.new("RGB", (800, 600), (245, 245, 240))
    d = ImageDraw.Draw(img)
    d.rectangle([80, 90, 380, 330], fill=(210, 60, 50))       # qizil to'rtburchak
    d.ellipse([430, 120, 700, 390], fill=(50, 120, 210))      # ko'k doira
    d.ellipse([130, 400, 240, 510], fill=(240, 195, 40))      # sariq doira
    d.polygon([(400, 560), (470, 440), (540, 560)], fill=(40, 150, 90))
    d.ellipse([300, 200, 470, 370], outline=(20, 20, 20), width=8)  # belgi: doira
    d.line([(470, 285), (600, 285)], fill=(20, 20, 20), width=8)    # belgi: strelka
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=88)
    return buf.getvalue()


class _Ctx:
    """handle_followup uchun minimal context (faqat bot kerak)."""

    def __init__(self, bot):
        self.bot = bot


async def main() -> int:
    token = config.telegram_token
    user_id = next(iter(config.allowed_user_ids), 0)
    if not token or not user_id:
        print("token yoki allowed_user_ids yo'q")
        return 1
    print(f"chat: {user_id}, backend: {config.yuna_backend_url}")

    app = Application.builder().token(token).build()
    image_explainer.register(app)
    await app.initialize()

    raw = make_image()
    caption = "Bu rasmda nima bor? Belgilangan narsani tushuntir."
    try:
        sent = await app.bot.send_photo(
            chat_id=user_id,
            photo=InputFile(io.BytesIO(raw), filename="vision_test.jpg"),
            caption="[test] vision zanjiri sinovi",
        )
        photo = sent.photo[-1]
        print(f"yuklandi: message_id={sent.message_id} file_id={photo.file_id[:24]}…")

        message = Message(
            message_id=sent.message_id,
            date=sent.date,
            chat=Chat(id=user_id, type=Chat.PRIVATE),
            from_user=User(id=user_id, first_name="David", is_bot=False),
            photo=[PhotoSize(
                file_id=photo.file_id,
                file_unique_id=photo.file_unique_id,
                width=photo.width,
                height=photo.height,
            )],
            caption=caption,
        )
        message.set_bot(app.bot)  # reply_text shortcut ishlashi uchun
        update = Update(update_id=int(time.time()), message=message)

        started = time.monotonic()
        await app.process_update(update)
        print(f"handler tugadi: {time.monotonic() - started:.1f}s")

        # 2-qadam: 30 daqiqalik rasm xotirasi - matnli savol shu rasmga tayanadi.
        question = "Rasmda nechta doira bor va ular qanday rangda?"
        followup = Message(
            message_id=sent.message_id + 1,
            date=sent.date,
            chat=Chat(id=user_id, type=Chat.PRIVATE),
            from_user=User(id=user_id, first_name="David", is_bot=False),
            text=question,
        )
        followup.set_bot(app.bot)
        followup_update = Update(update_id=int(time.time()) + 1, message=followup)
        started = time.monotonic()
        answered = await image_explainer.handle_followup(
            followup_update, _Ctx(app.bot), question
        )
        print(
            f"followup: answered={answered} {time.monotonic() - started:.1f}s"
        )
    finally:
        await app.shutdown()
    print("javob chatga yuborildi (yuqoridagi xabarlarga qarang)")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
