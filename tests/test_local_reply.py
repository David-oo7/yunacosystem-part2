"""Lokal javoblar: guard, bank va circuit breaker."""
import os
import unittest
from unittest import mock

from userbot import manager
from userbot.local_reply import engine, guard, state


class GuardTestCase(unittest.TestCase):
    def test_money_and_codes_blocked(self):
        self.assertTrue(guard.blocked_reason("Kartamga 500 ming pul tashla"))
        self.assertTrue(guard.blocked_reason("Kodni ayt, tez"))
        self.assertEqual(guard.blocked_reason("Bugun havo qanday?"), "")
        self.assertEqual(guard.blocked_reason(""), "")


class LocalReplyTestCase(unittest.TestCase):
    def setUp(self):
        state.reset()
        self._env = os.environ.get("USERBOT_LOCAL_FALLBACK")
        os.environ["USERBOT_LOCAL_FALLBACK"] = "1"

    def tearDown(self):
        state.reset()
        if self._env is None:
            os.environ.pop("USERBOT_LOCAL_FALLBACK", None)
        else:
            os.environ["USERBOT_LOCAL_FALLBACK"] = self._env

    def test_greeting_gets_local_reply(self):
        reply = engine.get_local_reply("Salom", peer_id=1)
        self.assertIsNotNone(reply)
        self.assertEqual(reply.kind, "local")
        self.assertEqual(reply.intent, "greeting")
        self.assertTrue(reply.text)

    def test_guard_returns_hold_and_notify(self):
        reply = engine.get_local_reply("Kartamga pul tashlab ber", peer_id=2)
        self.assertIsNotNone(reply)
        self.assertEqual(reply.kind, "hold")
        self.assertTrue(reply.notify)

    def test_unknown_replies_then_unknown_after(self):
        now = 1000.0
        first = engine.get_local_reply("qwerty tushunarsiz matn", peer_id=3, now=now)
        self.assertIsNotNone(first)
        self.assertEqual(first.kind, "hold")
        self.assertEqual(first.intent, "unknown")
        second = engine.get_local_reply("boshqa tushunarsiz savol", peer_id=3, now=now + 60)
        self.assertIsNotNone(second)
        self.assertEqual(second.intent, "unknown")
        third = engine.get_local_reply("yana tushunarsiz savol", peer_id=3, now=now + 120)
        self.assertIsNotNone(third)
        self.assertEqual(third.intent, "unknown_after")

    def test_russian_gets_russian_reply(self):
        reply = engine.get_local_reply("Привет", peer_id=4)
        self.assertIsNotNone(reply)
        self.assertTrue(any(ch in reply.text for ch in "ЗдравствуйПриветДостон"))


class BankSizeTestCase(unittest.TestCase):
    def test_greeting_has_100_unique_and_other_intents_20_plus(self):
        import json
        from pathlib import Path

        path = Path(__file__).resolve().parent.parent / "userbot" / "local_replies" / "uz.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(data["greeting"]), 100)
        self.assertEqual(len(data["greeting"]), len(set(data["greeting"])))
        for key, items in data.items():
            self.assertGreaterEqual(len(items), 20, key)
            self.assertEqual(len(items), len(set(items)), key)

    def test_recent_memory_keeps_50_variants(self):
        state.reset()
        for i in range(60):
            state.remember(77, f"javob-{i}")
        recent = state.recent(77)
        self.assertEqual(len(recent), 50)
        self.assertEqual(recent[0], "javob-10")
        self.assertEqual(recent[-1], "javob-59")
        state.reset()


class ManagerFallbackTestCase(unittest.TestCase):
    def setUp(self):
        state.reset()
        self._env = os.environ.get("USERBOT_LOCAL_FALLBACK")
        os.environ["USERBOT_LOCAL_FALLBACK"] = "1"
        self.notices: list[str] = []
        manager.set_notifier(lambda _owner, text: self.notices.append(text))

    def tearDown(self):
        state.reset()
        manager.set_notifier(None)
        if self._env is None:
            os.environ.pop("USERBOT_LOCAL_FALLBACK", None)
        else:
            os.environ["USERBOT_LOCAL_FALLBACK"] = self._env

    def test_ai_error_falls_back_to_local_and_notifies_owner(self):
        class BrokenProvider:
            def chat(self, messages):
                raise RuntimeError("401 Unauthorized")

        with mock.patch(
            "providers.factory.get_active_provider", return_value=BrokenProvider()
        ):
            for _ in range(3):
                reply, source = manager._generate_reply("salom")
                self.assertTrue(reply)
                self.assertEqual(source, "local")

        self.assertEqual(state.mode(), state.MODE_LOCAL)
        self.assertTrue(any("Lokal rejimga" in item for item in self.notices))
        self.assertEqual(state.snapshot()["last_ai_error"], "401")


class BreakerTestCase(unittest.TestCase):
    def setUp(self):
        state.reset()

    def tearDown(self):
        state.reset()

    def test_switch_to_local_after_threshold(self):
        self.assertFalse(state.on_ai_failure("401"))
        self.assertEqual(state.mode(), state.MODE_AI)
        self.assertFalse(state.on_ai_failure("401"))
        self.assertTrue(state.on_ai_failure("401"))
        self.assertEqual(state.mode(), state.MODE_LOCAL)

    def test_probe_and_return_to_ai(self):
        for _ in range(3):
            state.on_ai_failure("429")
        self.assertEqual(state.mode(), state.MODE_LOCAL)
        self.assertTrue(state.probe_due(now=1e12))
        state.mark_probe(now=1e12)
        self.assertFalse(state.probe_due(now=1e12 + 1))
        self.assertTrue(state.on_ai_success())
        self.assertEqual(state.mode(), state.MODE_AI)
        self.assertEqual(state.fails(), 0)


if __name__ == "__main__":
    unittest.main()
