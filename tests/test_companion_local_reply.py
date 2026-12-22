"""Kompanion lokal javob (oflayn rejim) testlari."""
import json
import os
import unittest
from pathlib import Path

from core.local_reply import companion


class CompanionLocalReplyTest(unittest.TestCase):
    def setUp(self):
        companion.reset_state()
        companion.clear_cache()
        self._env = os.environ.get("COMPANION_LOCAL_FALLBACK")
        os.environ["COMPANION_LOCAL_FALLBACK"] = "1"

    def tearDown(self):
        companion.reset_state()
        if self._env is None:
            os.environ.pop("COMPANION_LOCAL_FALLBACK", None)
        else:
            os.environ["COMPANION_LOCAL_FALLBACK"] = self._env

    def test_greeting_bank_has_100_unique(self):
        path = (
            Path(__file__).resolve().parent.parent
            / "companion_desktop"
            / "local_replies"
            / "uz.json"
        )
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(data["greeting"]), 100)
        self.assertEqual(len(data["greeting"]), len(set(data["greeting"])))
        for key, items in data.items():
            self.assertGreaterEqual(len(items), 20, key)

    def test_ai_off_greeting_gets_local_reply(self):
        reply = companion.local_reply_for_messages(
            [
                {"role": "system", "content": "qoida"},
                {"role": "user", "content": "salom"},
            ]
        )
        self.assertIsNotNone(reply)
        self.assertEqual(reply.kind, "local")
        self.assertEqual(reply.intent, "greeting")
        self.assertTrue(reply.text)

    def test_two_banks_are_separate(self):
        from core.local_reply.engine import get_local_reply

        userbot_reply = get_local_reply("salom", peer_id=99)
        companion_reply = companion.get_companion_reply("salom", peer_id=99)
        self.assertIsNotNone(userbot_reply)
        self.assertIsNotNone(companion_reply)
        self.assertNotIn(companion_reply.text, ["", userbot_reply.text])


if __name__ == "__main__":
    unittest.main()
