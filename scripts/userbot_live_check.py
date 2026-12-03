"""
Userbot menyusini HAQIQIY Telegram chatiga yuborib tekshiradi.

Polling ishlamaydi (bot allaqachon polling qilmoqda - Conflict bo'lmasin):
faqat Bot API orqali egasining chatiga menyu va «Akkaunt ulash» javobi
yuboriladi. Handler'lar haqiqiy, xabar haqiqiy chatga boradi.
"""
import asyncio
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from telegram import Bot, Chat, Message, User, Update  # noqa: E402

from core.config import config  # noqa: E402
from bot import userbot_menu  # noqa: E402


def make_update(bot: Bot, text: str) -> Update:
    owner = User(id=config.owner_id, first_name="Doston", is_bot=False)
    chat = Chat(id=config.owner_id, type=Chat.PRIVATE)
    message = Message(
        message_id=1,
        date=datetime.now(timezone.utc),
        chat=chat,
        from_user=owner,
        text=text,
    )
    message.set_bot(bot)
    return Update(update_id=1, message=message)


async def main() -> int:
    bot = Bot(config.telegram_token)
    async with bot:
        update = make_update(bot, "/userbot")
        ctx = SimpleNamespace(user_data={}, bot=bot, args=[])
        await userbot_menu.userbot_command(update, ctx)
        print("menyu yuborildi")

        query = SimpleNamespace(
            data="ub_connect",
            from_user=User(id=config.owner_id, first_name="Doston", is_bot=False),
            message=update.message,
            answer=lambda *a, **kw: asyncio.sleep(0),
        )
        await userbot_menu.handle_callback(
            SimpleNamespace(callback_query=query, effective_user=query.from_user), ctx
        )
        print("«Akkaunt ulash» javobi yuborildi")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
