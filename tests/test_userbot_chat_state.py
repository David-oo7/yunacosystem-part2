"""Suhbat holati: niyat, salomlashish va "xabar kutish" qoidalari."""
import tempfile
import time
import unittest
from pathlib import Path

from core.config import config
from userbot import chat_state, store


class NormalizeTestCase(unittest.TestCase):
    def test_typos_and_letters(self):
        self.assertEqual(chat_state.normalize("Xaabrim"), "xabrim")
        self.assertEqual(chat_state.normalize("СРОЧНО!"), "srochno")
        self.assertEqual(chat_state.normalize("bo‘sh  vaqt"), "bo'sh vaqt")


class IntentTestCase(unittest.TestCase):
    def test_owner_message_intent(self):
        self.assertEqual(
            chat_state.detect_owner_intent("dostonni shoshilich xaabrim bor"), "urgent"
        )
        self.assertEqual(chat_state.detect_owner_intent("Dostonga xabarim bor"), "message")
        self.assertEqual(chat_state.detect_owner_intent("salom, qalaysan"), "")

    def test_cyrillic_urgent(self):
        self.assertEqual(chat_state.detect_owner_intent("срочно, важно"), "urgent")


class GreetingTestCase(unittest.TestCase):
    def test_is_greeting(self):
        self.assertTrue(chat_state.is_greeting("Salom!"))
        self.assertTrue(chat_state.is_greeting("assalomu alaykum"))
        self.assertFalse(chat_state.is_greeting("xabarim bor"))

    def test_repeat_greeting_window(self):
        now = 10_000.0
        self.assertTrue(chat_state.greeted_recently(now - 60, now))
        self.assertFalse(chat_state.greeted_recently(now - 3600, now))
        self.assertFalse(chat_state.greeted_recently(0, now))

    def test_strip_greeting_and_filler(self):
        self.assertEqual(
            chat_state.strip_greeting("Salom! Xabaringizni yozing."),
            "Xabaringizni yozing.",
        )
        cleaned = chat_state.post_check(
            "Salom! Hammasi joyida. Yangiliklar bormi?", greeted=True
        )
        self.assertNotIn("Salom", cleaned)
        self.assertNotIn("Yangiliklar", cleaned)

    def test_style_hint_mentions_no_repeat(self):
        hint = chat_state.style_hint(True)
        self.assertIn("Qayta salom berma", hint)
        self.assertIn("cho'zadigan savol", hint)


class ChatStateStoreTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp_dir = tempfile.TemporaryDirectory()
        self._original_data = dict(config._data)
        self._original_key = config.userbot_session_key
        config._data["db_path"] = str(Path(self._tmp_dir.name) / "memory.db")
        config.userbot_session_key = "test-session-key"
        store.init_db()

    def tearDown(self):
        config._data = self._original_data
        config.userbot_session_key = self._original_key
        self._tmp_dir.cleanup()

    def test_awaiting_state_roundtrip(self):
        account_id = store.save_account(1, "+998901234567", "s", "")
        until = time.time() + chat_state.AWAITING_TTL
        store.update_chat_state(
            account_id, 77, state=chat_state.STATE_AWAITING,
            state_until=until, forwarded=1,
        )
        state = store.get_chat_state(account_id, 77)
        self.assertEqual(state["state"], chat_state.STATE_AWAITING)
        self.assertGreater(state["state_until"], time.time())
        self.assertEqual(state["forwarded"], 1)
        store.update_chat_state(
            account_id, 77, state=chat_state.STATE_IDLE, state_until=0, forwarded=0
        )
        self.assertEqual(store.get_chat_state(account_id, 77)["state"], chat_state.STATE_IDLE)

    def test_unanswered_list(self):
        account_id = store.save_account(1, "+998901234567", "s", "")
        store.add_unanswered(account_id, 5, "tushunarsiz xabar")
        items = store.list_unanswered(5)
        self.assertEqual(items[0]["text"], "tushunarsiz xabar")
        self.assertEqual(store.count_unanswered(), 1)


if __name__ == "__main__":
    unittest.main()
