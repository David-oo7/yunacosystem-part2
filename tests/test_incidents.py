"""Hodisalar bazasi testlari (lokal SQLite, tarmoqsiz)."""
import tempfile
import time
import unittest
from pathlib import Path

from cloud.incidents import IncidentStore, incident_text


class IncidentStoreTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.store = IncidentStore(
            remote=False, db_path=str(Path(self._tmp.name) / "agent.db")
        )

    def tearDown(self):
        self._tmp.cleanup()

    def test_open_creates_new(self):
        item = self.store.open("userbot", "down", "userbot javob bermayapti")
        self.assertEqual(item["status"], "open")
        self.assertEqual(item["service"], "userbot")
        self.assertTrue(item["id"])

    def test_same_problem_reuses_incident(self):
        first = self.store.open("userbot", "down", "xato")
        second = self.store.open("userbot", "down", "xato")
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(len(self.store.list_status()), 1)

    def test_different_kind_is_new_incident(self):
        self.store.open("userbot", "down", "x")
        self.store.open("userbot", "auth", "y")
        self.assertEqual(len(self.store.list_status()), 2)

    def test_status_transitions(self):
        item = self.store.open("backend", "code", "Traceback")
        self.store.set_status(item["id"], "diagnosing", attempts=1)
        self.store.set_status(item["id"], "proposed", branch="fix/auto-1")
        self.store.set_status(item["id"], "applied")
        self.store.set_status(item["id"], "verified")
        got = self.store.get(item["id"])
        self.assertEqual(got["status"], "verified")
        self.assertEqual(got["attempts"], 1)
        self.assertEqual(got["branch"], "fix/auto-1")

    def test_close_and_result(self):
        item = self.store.open("userbot", "down", "x")
        self.store.close(item["id"], result="tuzaldi")
        got = self.store.get(item["id"])
        self.assertEqual(got["status"], "closed")
        self.assertEqual(got["result"], "tuzaldi")

    def test_unknown_status_rejected(self):
        item = self.store.open("userbot", "down", "x")
        with self.assertRaises(ValueError):
            self.store.set_status(item["id"], "hypothetical")

    def test_alert_cooldown(self):
        item = self.store.open("userbot", "down", "x")
        self.assertTrue(self.store.alert_allowed(item, 30))
        self.store.mark_notified(item["id"])
        item = self.store.get(item["id"])
        self.assertFalse(self.store.alert_allowed(item, 30))

    def test_expire_proposals(self):
        item = self.store.open("backend", "code", "x")
        self.store.set_status(item["id"], "proposed", branch="fix/a")
        self.store.update(item["id"], created_at=time.time() - 48 * 3600)
        self.assertEqual(self.store.expire_proposals(24), 1)
        self.assertEqual(self.store.get(item["id"])["status"], "expired")

    def test_actions_log(self):
        self.store.record_action("userbot", "restart", "yuborildi", "abc")
        actions = self.store.recent_actions(5)
        self.assertEqual(actions[0]["action"], "restart")

    def test_incident_text(self):
        item = self.store.open("userbot", "down", "javob yo'q")
        text = incident_text(item)
        self.assertIn("userbot", text)
        self.assertIn("javob yo'q", text)


if __name__ == "__main__":
    unittest.main()
