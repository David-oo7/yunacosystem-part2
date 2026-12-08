"""Userbot: sessiya shifrlash, sozlamalar, chat qoidalari va javob filtrlari."""
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path

from core.config import config
from userbot import logic, rules, store


class UserbotStoreTestCase(unittest.TestCase):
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

    def test_session_is_encrypted_in_db(self):
        store.save_account(1, "+998901234567", "SESSION-STRING-PLAIN", "yuna_user")
        conn = sqlite3.connect(config.db_path)
        try:
            session_enc, phone_enc = conn.execute(
                "SELECT session_enc, phone_enc FROM userbot_accounts WHERE owner_tg_id = 1"
            ).fetchone()
        finally:
            conn.close()
        self.assertNotIn("SESSION-STRING-PLAIN", session_enc)
        self.assertNotIn("998901234567", phone_enc)

        account = store.get_account(1)
        self.assertEqual(account["session"], "SESSION-STRING-PLAIN")
        self.assertEqual(account["phone"], "+998901234567")

    def test_public_account_hides_session(self):
        store.save_account(1, "+998901234567", "SECRET", "")
        public = store.get_account_public(1)
        self.assertNotIn("session", public)
        self.assertNotIn("phone", public)

    def test_settings_defaults_and_update(self):
        account_id = store.save_account(1, "+998901234567", "s", "")
        settings = store.get_settings(account_id)
        self.assertTrue(settings["replies_enabled"])
        self.assertTrue(settings["only_private_chats"])
        self.assertEqual(settings["pause_minutes_after_my_reply"], 15)

        store.update_settings(account_id, replies_enabled=False,
                              pause_minutes_after_my_reply=5)
        settings = store.get_settings(account_id)
        self.assertFalse(settings["replies_enabled"])
        self.assertEqual(settings["pause_minutes_after_my_reply"], 5)

    def test_rules_roundtrip_and_delete(self):
        account_id = store.save_account(1, "+998901234567", "s", "")
        store.set_rule(account_id, 555, "deny")
        self.assertEqual(store.list_rules(account_id), {555: "deny"})
        store.delete_rule(account_id, 555)
        self.assertEqual(store.list_rules(account_id), {})
        with self.assertRaises(ValueError):
            store.set_rule(account_id, 555, "nonsense")

    def test_delete_account_removes_session_and_rules(self):
        account_id = store.save_account(1, "+998901234567", "s", "")
        store.set_rule(account_id, 555, "deny")
        store.delete_account(1)
        self.assertIsNone(store.get_account_public(1))
        self.assertEqual(store.list_rules(account_id), {})

    def test_pause_and_intro_state(self):
        account_id = store.save_account(1, "+998901234567", "s", "")
        store.set_paused_until(account_id, 42, time.time() + 60)
        state = store.get_chat_state(account_id, 42)
        self.assertGreater(state["paused_until"], time.time())
        self.assertEqual(state["intro_sent"], 0)
        store.mark_intro_sent(account_id, 42)
        self.assertEqual(store.get_chat_state(account_id, 42)["intro_sent"], 1)

    def test_history_roundtrip_and_trim(self):
        account_id = store.save_account(1, "+998901234567", "s", "")
        store.add_history(account_id, 42, "user", "salom")
        store.add_history(account_id, 42, "assistant", "salom, eshitaman")
        history = store.get_history(account_id, 42)
        self.assertEqual([m["role"] for m in history], ["user", "assistant"])
        self.assertEqual(history[1]["content"], "salom, eshitaman")

        for i in range(store.HISTORY_LIMIT * 3):
            store.add_history(account_id, 42, "user", f"xabar {i}")
        self.assertLessEqual(len(store.get_history(account_id, 42)), store.HISTORY_LIMIT)
        self.assertEqual(store.get_history(account_id, 42)[-1]["content"],
                         f"xabar {store.HISTORY_LIMIT * 3 - 1}")
        # Boshqa chat tarixi aralashmaydi.
        self.assertEqual(store.get_history(account_id, 43), [])

    def test_delete_account_removes_history(self):
        account_id = store.save_account(1, "+998901234567", "s", "")
        store.add_history(account_id, 42, "user", "salom")
        store.delete_account(1)
        self.assertEqual(store.get_history(account_id, 42), [])


class UserbotLogicTestCase(unittest.TestCase):
    def test_normalize_code_accepts_separators(self):
        self.assertEqual(logic.normalize_code("1-2-3-4-5"), "12345")
        self.assertEqual(logic.normalize_code("1 2 3 4 5"), "12345")
        self.assertEqual(logic.normalize_code("12345"), "12345")

    def test_mask_phone(self):
        self.assertEqual(logic.mask_phone("+998901234567"), "+998***4567")
        self.assertEqual(logic.mask_phone(""), "***")

    def test_scrub_secrets(self):
        text = "karta 4111 1111 1111 1111 parol: abc123"
        cleaned = logic.scrub_secrets(text)
        self.assertNotIn("4111 1111 1111 1111", cleaned)
        self.assertNotIn("abc123", cleaned)

    def _settings(self, **kw):
        base = {"replies_enabled": True, "only_private_chats": True,
                "pause_minutes_after_my_reply": 15}
        base.update(kw)
        return base

    def _check(self, settings, rules=None, peer=10, private=True, bot=False,
               me=False, paused=0):
        ok, _reason = logic.should_reply(
            settings, rules or {}, peer, is_private=private,
            sender_is_bot=bot, sender_is_self=me,
            now=1000.0, paused_until=paused,
        )
        return ok

    def test_private_only(self):
        self.assertTrue(self._check(self._settings()))
        self.assertFalse(self._check(self._settings(), private=False))
        self.assertTrue(self._check(self._settings(only_private_chats=False), private=False))

    def test_self_bot_and_replies_off(self):
        self.assertFalse(self._check(self._settings(), me=True))
        self.assertFalse(self._check(self._settings(), bot=True))
        self.assertFalse(self._check(self._settings(replies_enabled=False)))

    def test_pause_after_own_message(self):
        self.assertFalse(self._check(self._settings(), paused=2000.0))
        self.assertTrue(self._check(self._settings(), paused=500.0))

    def test_deny_and_whitelist(self):
        self.assertFalse(self._check(self._settings(), rules={10: "deny"}))
        self.assertFalse(self._check(self._settings(), rules={10: "off"}))
        # Oq ro'yxat yoqilgan: boshqa chatga javob yo'q
        self.assertFalse(self._check(self._settings(), rules={99: "allow"}, peer=10))
        self.assertTrue(self._check(self._settings(), rules={10: "allow"}, peer=10))
        self.assertTrue(self._check(self._settings(), rules={10: "on"}, peer=10))

    def test_intro_added_once(self):
        first = logic.with_intro("Salom", intro_sent=False)
        self.assertIn(logic.INTRO_TEXT, first)
        self.assertEqual(logic.with_intro("Salom", intro_sent=True), "Salom")

    def test_split_reply_limits_parts(self):
        parts = logic.split_reply("x" * 10000)
        self.assertEqual(len(parts), logic.MAX_REPLY_PARTS)
        self.assertTrue(all(len(p) <= logic.MAX_REPLY_CHARS for p in parts))
        self.assertEqual(logic.split_reply("qisqa"), ["qisqa"])


class UserbotRulesTestCase(unittest.TestCase):
    def test_prompt_covers_key_rules(self):
        prompt = rules.USERBOT_RULES
        self.assertIn("Dostonning", prompt)
        self.assertIn("siz", prompt)
        self.assertIn("parol", prompt)
        self.assertIn("suitsid", prompt)

    def test_detect_alerts_by_topic(self):
        self.assertIn("money", rules.detect_alerts("Menga 500 ming pul kerak edi"))
        self.assertIn("fraud", rules.detect_alerts("Yutuq yutdingiz! Kod yuboring"))
        self.assertIn("self_harm", rules.detect_alerts("Yashashni xohlamayman"))
        self.assertIn("threat", rules.detect_alerts("Seni o'ldiraman"))
        self.assertIn("meeting", rules.detect_alerts("Ertaga uchrashamizmi?"))
        self.assertIn("urgent", rules.detect_alerts("Shoshilinch savol bor"))
        self.assertEqual(rules.detect_alerts("Bugun havo qanday?"), [])
        self.assertEqual(rules.detect_alerts(""), [])

    def test_report_text_has_context(self):
        text = rules.report_text("Ali (@ali)", "Pul yubor", "Doston o'zi javob beradi",
                                 ["money", "meeting"])
        self.assertIn("Ali (@ali)", text)
        self.assertIn("pul yoki to'lov", text)
        self.assertIn("Doston o'zi javob beradi", text)


if __name__ == "__main__":
    unittest.main()
