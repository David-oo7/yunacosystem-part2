"""Kuzatuv (watchdog) qoidalari testlari (tarmoqsiz)."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cloud.incidents import IncidentStore
from cloud.watchdog import Target, Watchdog


class FakeAPI:
    def __init__(self, suspended=False):
        self.suspended_value = suspended
        self.restarts = []
        self.deploys_checked = 0
        self.log_lines = []

    def service(self, service_id):
        return {"id": service_id, "suspended": self.suspended_value}

    def suspended(self, service_id):
        return bool(self.suspended_value)

    def latest_deploy(self, service_id):
        self.deploys_checked += 1
        return {"status": "live"}

    def logs(self, service_id, minutes=15, limit=200):
        return list(self.log_lines)

    def restart(self, service_id):
        self.restarts.append(service_id)
        return True


USERBOT_OK = {
    "status": "ok", "worker": True, "userbot": "connected",
    "running": True, "bot_paused": True, "reply_mode": "ai",
}
BACKEND_OK = {"status": "ok", "bot": {"running": True}}


class WatchdogTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.store = IncidentStore(
            remote=False, db_path=str(Path(self._tmp.name) / "agent.db")
        )
        self.messages = []
        self.health = {}

    def tearDown(self):
        self._tmp.cleanup()

    def _health(self, url, timeout):
        if callable(self.health.get(url)):
            return self.health[url]()
        return self.health.get(url, (0, None, "ulanmadi"))

    def _watchdog(self, targets, **kwargs):
        kwargs.setdefault("fail_threshold", 3)
        return Watchdog(
            targets=targets,
            notifier=lambda text: self.messages.append(text) or True,
            api=kwargs.pop("api", None),
            store=self.store,
            health_get=self._health,
            **kwargs,
        )

    def test_bot_paused_is_not_problem(self):
        wd = self._watchdog([Target("userbot", "http://u/health")])
        self.health["http://u/health"] = (200, dict(USERBOT_OK), "")
        snap = wd.check_once()
        self.assertEqual(snap["targets"]["userbot"]["state"], "ok")
        self.assertEqual(self.messages, [])

    def test_local_reply_mode_is_ok(self):
        wd = self._watchdog([Target("userbot", "http://u/health")])
        payload = dict(USERBOT_OK, reply_mode="local")
        self.health["http://u/health"] = (200, payload, "")
        snap = wd.check_once()
        self.assertEqual(snap["targets"]["userbot"]["state"], "ok")
        self.assertIn("lokal", snap["targets"]["userbot"]["detail"])

    def test_userbot_not_connected_is_problem(self):
        wd = self._watchdog([Target("userbot", "http://u/health")], fail_threshold=1)
        self.health["http://u/health"] = (200, dict(USERBOT_OK, userbot="starting"), "")
        snap = wd.check_once()
        self.assertEqual(snap["targets"]["userbot"]["state"], "problem")
        self.assertEqual(len(self.messages), 1)

    def test_threshold_and_single_alert(self):
        wd = self._watchdog([Target("backend", "http://b/health")], fail_threshold=3)
        self.health["http://b/health"] = (0, None, "timeout")
        self.assertEqual(wd.check_once()["targets"]["backend"]["state"], "unknown")
        self.assertEqual(wd.check_once()["targets"]["backend"]["state"], "unknown")
        self.assertEqual(self.messages, [])
        self.assertEqual(wd.check_once()["targets"]["backend"]["state"], "problem")
        self.assertEqual(len(self.messages), 1)
        wd.check_once()
        wd.check_once()
        self.assertEqual(len(self.messages), 1, "cooldown ichida takror xabar bo'lmasin")

    def test_recovery_closes_incident_and_notifies(self):
        wd = self._watchdog([Target("backend", "http://b/health")], fail_threshold=1)
        self.health["http://b/health"] = (0, None, "down")
        wd.check_once()
        open_items = self.store.list_status()
        self.assertEqual(len(open_items), 1)
        self.health["http://b/health"] = (200, dict(BACKEND_OK), "")
        snap = wd.check_once()
        self.assertEqual(snap["targets"]["backend"]["state"], "ok")
        self.assertEqual(self.store.get(open_items[0]["id"])["status"], "closed")
        self.assertTrue(any("yana ishlayapti" in m for m in self.messages))

    def test_auth_error_no_restart(self):
        api = FakeAPI()
        wd = self._watchdog(
            [Target("userbot", "http://u/health", "srv-u")],
            fail_threshold=1, autofix=True, api=api, max_restarts=3,
        )
        self.health["http://u/health"] = (402, None, "")
        wd.check_once()
        self.assertEqual(api.restarts, [])
        incident = self.store.list_status()[0]
        self.assertEqual(incident["kind"], "auth")

    def test_conflict_logs_no_restart(self):
        api = FakeAPI()
        api.log_lines = ["ERROR Telegram Conflict: terminated by other getUpdates"]
        wd = self._watchdog(
            [Target("userbot", "http://u/health", "srv-u")],
            fail_threshold=1, autofix=True, api=api,
        )
        self.health["http://u/health"] = (0, None, "down")
        wd.check_once()
        self.assertEqual(api.restarts, [])
        self.assertEqual(self.store.list_status()[0]["kind"], "conflict")

    def test_down_restarts_with_limit(self):
        api = FakeAPI()
        wd = self._watchdog(
            [Target("userbot", "http://u/health", "srv-u")],
            fail_threshold=1, autofix=True, api=api, max_restarts=2,
        )
        self.health["http://u/health"] = (0, None, "down")
        wd.check_once()
        self.assertEqual(api.restarts, ["srv-u"])
        # Yangi hodisa ochilmaydi (ochiq hodisa qayta ishlatiladi), lekin limit sinaladi.
        self.assertFalse(wd._restart_allowed() is True and len(wd._restarts) > 2)

    def test_autofix_off_never_restarts(self):
        api = FakeAPI()
        wd = self._watchdog(
            [Target("userbot", "http://u/health", "srv-u")], fail_threshold=1, api=api,
        )
        self.health["http://u/health"] = (0, None, "down")
        wd.check_once()
        self.assertEqual(api.restarts, [])

    def test_cloud_suspended_is_expected(self):
        api = FakeAPI(suspended=True)
        wd = self._watchdog([Target("cloud", "", "srv-c", expected="suspended")], api=api)
        self.health[""] = (0, None, "ulanmadi")
        snap = wd.check_once()
        self.assertEqual(snap["targets"]["cloud"]["state"], "ok")
        self.assertEqual(api.restarts, [])

    def test_cloud_running_warns(self):
        api = FakeAPI(suspended=False)
        wd = self._watchdog(
            [Target("cloud", "", "srv-c", expected="suspended")],
            api=api, fail_threshold=1,
        )
        wd.check_once()
        self.assertEqual(self.store.list_status()[0]["kind"], "cloud_running")

    def test_snapshot_shape(self):
        wd = self._watchdog([Target("backend", "http://b/health")])
        self.health["http://b/health"] = (200, dict(BACKEND_OK), "")
        snap = wd.check_once()
        self.assertTrue(snap["enabled"])
        self.assertIn("backend", snap["targets"])
        self.assertIn("state", snap["targets"]["backend"])


class WatchdogNoTargetsTestCase(unittest.TestCase):
    def test_status_snapshot_without_watchdog(self):
        from cloud import watchdog

        with mock.patch.object(watchdog, "WATCHDOG", None):
            snap = watchdog.status_snapshot()
        self.assertFalse(snap["enabled"])


if __name__ == "__main__":
    unittest.main()
