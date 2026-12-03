"""
Userbot menyusining oflayn integratsion tekshiruvi (tarmoqqa chiqmaydi).

Haqiqiy handler'lar chaqiriladi: /userbot menyusi, «Akkaunt ulash» tugmasi
(kalitlar yo'qligida ogohlantirish) va telefon kutilayotgan holat.
"""
import asyncio
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.config import config  # noqa: E402
from bot import userbot_menu  # noqa: E402
from userbot import store  # noqa: E402


class FakeMessage:
    def __init__(self):
        self.sent = []
        self.deleted = False

    async def reply_text(self, text, reply_markup=None, parse_mode=None):
        self.sent.append((text, reply_markup))
        return self

    async def delete(self):
        self.deleted = True


class FakeQuery:
    def __init__(self, data="ub_menu"):
        self.data = data
        self.from_user = SimpleNamespace(id=config.owner_id)
        self.message = FakeMessage()
        self.edited = []

    async def answer(self, *a, **kw):
        pass

    async def edit_message_text(self, text, reply_markup=None, parse_mode=None):
        self.edited.append((text, reply_markup))


def labels(markup) -> list[str]:
    if not markup:
        return []
    return [b.text for row in markup.inline_keyboard for b in row]


async def main() -> int:
    tmp = tempfile.TemporaryDirectory()
    original_data = dict(config._data)
    original_key = config.userbot_session_key
    config._data["db_path"] = str(Path(tmp.name) / "memory.db")
    config.userbot_session_key = "check-key"
    store.init_db()

    failures = []

    # 1) /userbot menyusi
    msg = FakeMessage()
    update = SimpleNamespace(
        effective_user=SimpleNamespace(id=config.owner_id),
        message=msg,
        callback_query=None,
    )
    ctx = SimpleNamespace(user_data={})
    await userbot_menu.userbot_command(update, ctx)
    if not msg.sent:
        failures.append("/userbot javob bermadi")
    text, markup = msg.sent[-1] if msg.sent else ("", None)
    if "Userbot" not in text:
        failures.append("menyu matni noto'g'ri")
    if "➕ Akkaunt ulash" not in labels(markup):
        failures.append("«Akkaunt ulash» tugmasi yo'q")
    print("[1] /userbot menyusi:", labels(markup))

    # 2) begona odam menyuni ko'rmaydi
    stranger = FakeMessage()
    await userbot_menu.userbot_command(
        SimpleNamespace(effective_user=SimpleNamespace(id=1), message=stranger,
                        callback_query=None),
        SimpleNamespace(user_data={}),
    )
    if stranger.sent:
        failures.append("begona odamga menyu ko'rindi")

    # 3) «Akkaunt ulash» — API kalitlari yo'q bo'lsa ogohlantirish
    query = FakeQuery("ub_connect")
    with patch.object(config, "tg_api_id", 0), patch.object(config, "tg_api_hash", ""):
        await userbot_menu.handle_callback(
            SimpleNamespace(
                callback_query=query,
                effective_user=SimpleNamespace(id=config.owner_id),
            ),
            SimpleNamespace(user_data={}),
        )
    warning = query.message.sent[-1][0] if query.message.sent else ""
    if "TG_API_ID" not in warning:
        failures.append("kalit yo'qligida ogohlantirish chiqmadi")
    print("[2] kalit yo'q:", warning.splitlines()[0] if warning else "(bo'sh)")

    # 4) telefon kutilayotgan holat noto'g'ri raqamni rad etadi
    ctx = SimpleNamespace(user_data={userbot_menu.STATE_KEY: ("phone", "")})
    phone_msg = FakeMessage()
    consumed = await userbot_menu.handle_pending(
        SimpleNamespace(effective_user=SimpleNamespace(id=config.owner_id),
                        message=phone_msg),
        ctx,
        "abc",
    )
    if not consumed:
        failures.append("telefon holati ishlamadi")
    print("[3] noto'g'ri raqam:", (phone_msg.sent[-1][0] if phone_msg.sent else "")[:60])
    if not phone_msg.deleted:
        failures.append("maxfiy xabar o'chirilmadi")

    config._data = original_data
    config.userbot_session_key = original_key
    tmp.cleanup()

    if failures:
        print("\nXATOLAR:")
        for f in failures:
            print(" -", f)
        return 1
    print("\nOK: userbot menyusi va oqim ishlaydi")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
