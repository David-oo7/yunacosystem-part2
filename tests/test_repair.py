"""Tuzatuvchi agent qoidalari testlari (git/CLI mock, tarmoqsiz)."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cloud.incidents import IncidentStore
from laptop_agent import repair


class ScopeTestCase(unittest.TestCase):
    def test_allowed_files(self):
        ok, reason, extra = repair.check_scope(["userbot/manager.py"], 20)
        self.assertTrue(ok)
        self.assertEqual(reason, "")
        self.assertFalse(extra)

    def test_forbidden_env(self):
        ok, reason, _ = repair.check_scope([".env"], 1)
        self.assertFalse(ok)
        self.assertIn(".env", reason)

    def test_forbidden_safety_and_rules(self):
        for path in ("core/safety.py", "userbot/rules.py", "launcher_app/app.kt"):
            ok, _reason, _ = repair.check_scope([path], 1)
            self.assertFalse(ok, path)

    def test_too_many_files(self):
        files = [f"userbot/f{i}.py" for i in range(6)]
        ok, reason, _ = repair.check_scope(files, 10)
        self.assertFalse(ok)
        self.assertIn("fayl", reason)

    def test_too_many_lines(self):
        ok, reason, _ = repair.check_scope(["userbot/manager.py"], 151)
        self.assertFalse(ok)
        self.assertIn("satr", reason)

    def test_requirements_needs_extra_approval(self):
        ok, _reason, extra = repair.check_scope(["requirements.txt"], 5)
        self.assertTrue(ok)
        self.assertTrue(extra)


class RepairProposeTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.store = IncidentStore(
            remote=False, db_path=str(Path(self._tmp.name) / "agent.db")
        )
        self.worktree = tempfile.mkdtemp()
        self.messages = []
        self.worker = repair.RepairWorker(
            repo_root=self._tmp.name,
            store=self.store,
            enabled=True,
            runner=lambda prompt, workdir: {"ok": True, "name": "opencode"},
            notifier=lambda text, markup=None: self.messages.append(text) or True,
        )

    def tearDown(self):
        import shutil

        shutil.rmtree(self.worktree, ignore_errors=True)
        self._tmp.cleanup()

    def _prepared(self, incident):
        patches = [
            mock.patch.object(self.worker, "fixers_available", return_value=["opencode"]),
            mock.patch.object(
                self.worker, "_new_worktree", return_value=("fix/auto-test", self.worktree)
            ),
            mock.patch.object(repair, "changed_files", return_value=["userbot/manager.py"]),
            mock.patch.object(repair, "changed_lines", return_value=12),
            mock.patch.object(self.worker, "_gate", return_value=(True, "ok")),
            mock.patch.object(repair, "_git", return_value=(0, "", "")),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def test_no_fixers_writes_diagnosis_only(self):
        incident = self.store.open("backend", "code", "Traceback")
        with mock.patch.object(self.worker, "fixers_available", return_value=[]):
            result = self.worker.propose(incident)
        self.assertFalse(result["ok"])
        got = self.store.get(incident["id"])
        self.assertEqual(got["status"], "failed")
        self.assertIn("topilmadi", got["result"])
        self.assertIn("kod tegilmadi", self.messages[0].lower())

    def test_success_creates_proposal(self):
        incident = self.store.open("backend", "code", "Traceback boom")
        self._prepared(incident)
        result = self.worker.propose(incident)
        self.assertTrue(result["ok"])
        got = self.store.get(incident["id"])
        self.assertEqual(got["status"], "proposed")
        self.assertEqual(got["branch"], "fix/auto-test")
        self.assertIn("1 fayl", got["diff_stat"])
        self.assertTrue(self.messages)

    def test_forbidden_file_rejected(self):
        incident = self.store.open("backend", "code", "Traceback")
        self._prepared(incident)
        with mock.patch.object(repair, "changed_files", return_value=["core/safety.py"]):
            result = self.worker.propose(incident)
        self.assertFalse(result["ok"])
        self.assertEqual(self.store.get(incident["id"])["status"], "failed")

    def test_gate_failure_rejected(self):
        incident = self.store.open("backend", "code", "Traceback")
        self._prepared(incident)
        with mock.patch.object(self.worker, "_gate", return_value=(False, "pytest yiqildi")):
            result = self.worker.propose(incident)
        self.assertFalse(result["ok"])
        self.assertIn("pytest", self.store.get(incident["id"])["result"])

    def test_no_changes_rejected(self):
        incident = self.store.open("backend", "code", "Traceback")
        self._prepared(incident)
        with mock.patch.object(repair, "changed_files", return_value=[]):
            result = self.worker.propose(incident)
        self.assertFalse(result["ok"])

    def test_disabled_tick_does_nothing(self):
        self.worker.enabled = False
        self.assertEqual(self.worker.tick()["reason"], "FIXER_ENABLED=0")

    def test_tick_picks_code_incident(self):
        self.store.open("backend", "auth", "401")
        incident = self.store.open("backend", "code", "Traceback")
        self._prepared(incident)
        result = self.worker.tick()
        self.assertTrue(result["ok"])
        self.assertEqual(self.store.get(incident["id"])["status"], "proposed")


class RepairApplyRejectTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.store = IncidentStore(
            remote=False, db_path=str(Path(self._tmp.name) / "agent.db")
        )
        self.messages = []
        self.worker = repair.RepairWorker(
            repo_root=self._tmp.name,
            store=self.store,
            enabled=True,
            notifier=lambda text, markup=None: self.messages.append(text) or True,
        )

    def tearDown(self):
        self._tmp.cleanup()

    def test_apply_merges_and_pushes(self):
        incident = self.store.open("backend", "code", "x")
        self.store.set_status(incident["id"], "proposed", branch="fix/auto-1")
        with mock.patch.object(repair, "_git", return_value=(0, "", "")) as m:
            result = self.worker.apply(incident["id"])
        self.assertTrue(result["ok"])
        self.assertEqual(self.store.get(incident["id"])["status"], "applied")
        self.assertTrue(any("merge" in str(call) for call in m.call_args_list))

    def test_apply_requires_branch(self):
        incident = self.store.open("backend", "code", "x")
        result = self.worker.apply(incident["id"])
        self.assertFalse(result["ok"])

    def test_reject(self):
        incident = self.store.open("backend", "code", "x")
        self.store.set_status(incident["id"], "proposed", branch="fix/auto-2")
        with mock.patch.object(repair, "_git", return_value=(0, "", "")):
            result = self.worker.reject(incident["id"])
        self.assertTrue(result["ok"])
        self.assertEqual(self.store.get(incident["id"])["status"], "rejected")

    def test_proposal_keyboard(self):
        keys = repair.proposal_keyboard("abc")["inline_keyboard"]
        flat = [btn["callback_data"] for row in keys for btn in row]
        self.assertIn("fx_apply:abc", flat)
        self.assertIn("fx_reject:abc", flat)


if __name__ == "__main__":
    unittest.main()
