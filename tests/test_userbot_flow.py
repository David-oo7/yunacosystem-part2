"""Userbot suhbat oqimi: "xabar bor" -> xabar kutish -> yetkazish."""
import asyncio
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from unittest import mock

from core.config import config
from userbot import chat_state, manager, store


class FakeSender:
    def __init__(self, name="Ali", username="ali"):
        self.first_name = name
        self.last_name = None
        self.username = username
        self.bot = False
        self.is_self = False
        self.id = 555


class FakeMessage:
    def __init__(self, text):
        self.raw_text = text


class FakeEvent:
    def __init__(self, text, chat_id=555):
        self.message = FakeMessage(text)
        self.raw_text = text
        self.chat_id = chat_id
        self.is_private = True
        self.out = False

    async def get_sender(self):
        return FakeSender()


class FakeClient:
    def __init__(self):
        self.sent = []

    async def send_read_acknowledge(self, peer_id):
        return None

    @asynccontextmanager
    async def action(self, peer_id, kind):
        yield

    async def send_message(self, peer_id, text):
        self.sent.append(text)


class FlowTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp_dir = tempfile.TemporaryDirectory()
        self._original_data = dict(config._data)
        self._original_key = config.userbot_session_key
        config._data["db_path"] = str(Path(self._tmp_dir.name) / "memory.db")
        config.userbot_session_key = "test-session-key"
        store.init_db()
        self.account_id = store.save_account(1, "+998901234567", "s", "")
        self.client = FakeClient()
        self.notices: list[str] = []
        self._old_state = dict(manager._state)
        manager._state.update(
            client=self.client, account_id=self.account_id, owner=1
        )

        def notifier(_owner, text):
            self.notices.append(text)
            return True

        manager.set_notifier(notifier)

    def tearDown(self):
        manager._state.clear()
        manager._state.update(self._old_state)
        manager.set_notifier(None)
        config._data = self._original_data
        config.userbot_session_key = self._original_key
        self._tmp_dir.cleanup()

    def _send(self, text):
        asyncio.run(manager._on_incoming(FakeEvent(text)))

    def test_screenshots_conversation(self):
        # 1) Shoshilinch xabar niyati: egasiga darhol ogohlantirish.
        self._send("dostonni shoshilich xaabrim bor")
        self.assertTrue(any("Shoshilinch" in item for item in self.notices))
        self.assertEqual(        self.client.sent[-1].endswith(chat_state.PROMISE_REPLY), True)

        state = store.get_chat_state(self.account_id, 555)
        self.assertEqual(state["state"], chat_state.STATE_AWAITING)

        # 2) Oddiy salom ham xabar sifatida egasiga yetkaziladi.
        before = len(self.notices)
        self._send("salom axvollar qalay")
        self.assertGreater(len(self.notices), before)
        self.assertTrue(any("Dostonga xabar" in item for item in self.notices[-1:]))
        self.assertTrue(self.client.sent[-1].endswith(chat_state.WAITING_REPLY))
        self.assertFalse(self.client.sent[-1].startswith("Salom"))

        # 3) Ikkinchi xabardan keyin "Yetkazdim" va holat idle.
        self._send("xabarim shu, ertaga uchrashuvga kelolmayman")
        self.assertTrue(self.client.sent[-1].endswith(chat_state.DELIVERED_REPLY))
        state = store.get_chat_state(self.account_id, 555)
        self.assertEqual(state["state"], chat_state.STATE_IDLE)

    def test_original_reply_is_reported_and_no_repeat_greeting(self):
        def fake_ai(text, history=None, hint="", peer_id=0, owner=0):
            self.assertIn("Qayta salom berma", hint)
            return "Salom! Hammasi joyida. Yangiliklar bormi?", "ai"

        with mock.patch.object(manager, "_generate_reply", fake_ai):
            self._send("salom")

        # AI javobi salomdan va keraksiz savoldan iborat: tozalanadi.
        state = store.get_chat_state(self.account_id, 555)
        self.assertGreater(state["last_greeting_at"], 0)
        last = self.client.sent[-1]
        self.assertNotIn("Yangiliklar bormi", last)
        self.assertFalse(last.startswith("Salom"))


if __name__ == "__main__":
    unittest.main()
