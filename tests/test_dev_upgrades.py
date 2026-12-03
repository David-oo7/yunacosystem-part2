"""Dasturchi blo'kining kengaytirilmagan qismlari testi (Git, indeks, dev-server)."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from core import orchestrator, safety
from core.tools_registry import DISPATCH, TOOLS_SCHEMA
from tools import code_index, developer_ops, git_workflow


def _git(args: list[str], cwd: Path) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)


class CodeIndexTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "app").mkdir()
        (self.root / "app" / "service.py").write_text(
            "class PaymentService:\n    def charge(self):\n        return 'ok'\n",
            encoding="utf-8",
        )
        (self.root / "app" / "utils.py").write_text(
            "def format_amount(value):\n    return round(value, 2)\n", encoding="utf-8"
        )
        (self.root / ".env").write_text("TOKEN=secret-charge-value", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def test_build_then_symbol_lookup(self):
        report = code_index.build_index(str(self.root))
        self.assertIn("fayllar: 2", report)
        found = code_index.find_symbol(str(self.root), "format_amount", refresh=False)
        self.assertIn("app/utils.py", found.replace("\\", "/"))
        self.assertIn("def", found)

    def test_summary_is_compact(self):
        code_index.build_index(str(self.root))
        summary = code_index.index_summary(str(self.root))
        self.assertIn("Loyiha:", summary)
        self.assertLess(len(summary), 600)

    def test_text_paths_mode_returns_line_references_only(self):
        code_index.build_index(str(self.root))
        result = code_index.search_text(str(self.root), "round", mode="paths")
        self.assertIn("app/utils.py:2", result.replace("\\", "/"))
        self.assertNotIn("def format_amount(value):", result)

    def test_search_never_leaks_env_files(self):
        code_index.build_index(str(self.root))
        for mode in ("paths", "snippet"):
            self.assertNotIn("secret-charge-value", code_index.search_text(str(self.root), "secret", mode=mode))

    def test_run_action_rejects_unknown_action(self):
        self.assertIn("Xato", code_index.run_action("bogus", str(self.root)))


class ReadCodeWindowTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "big.py").write_text("\n".join(f"line {i}" for i in range(1, 201)), encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def test_window_returns_requested_slice(self):
        result = developer_ops.read_code_window(str(self.root), "big.py", 150, 10)
        self.assertIn("150: line 150", result)
        self.assertIn("159: line 159", result)
        self.assertNotIn("line 149", result)
        self.assertIn("200 qator", result)

    def test_window_rejects_path_outside_project(self):
        self.assertIn("Xato", developer_ops.read_code_window(str(self.root), "../outside.py", 1, 5))


class TestFrameworkDetectionTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_detects_pytest_jest_and_go(self):
        self.assertEqual(developer_ops._detect_framework(self.root), "unittest")
        (self.root / "pytest.ini").write_text("[pytest]", encoding="utf-8")
        self.assertEqual(developer_ops._detect_framework(self.root), "pytest")
        (self.root / "pytest.ini").unlink()
        (self.root / "package.json").write_text('{"devDependencies": {"jest": "^29"}}', encoding="utf-8")
        self.assertEqual(developer_ops._detect_framework(self.root), "jest")

    def test_unknown_framework_returns_error(self):
        result = developer_ops.run_project_tests(str(self.root), framework="ruby")
        self.assertTrue(result.startswith("Xato"))


@unittest.skipUnless(shutil.which("git"), "git o'rnatilmagan")
class GitWorkflowTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _git(["init", "-q"], self.root)
        _git(["config", "user.email", "bot@test.local"], self.root)
        _git(["config", "user.name", "Bot"], self.root)
        (self.root / "a.txt").write_text("bir\n", encoding="utf-8")
        _git(["add", "a.txt"], self.root)
        _git(["commit", "-q", "-m", "init"], self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def test_commit_and_log(self):
        (self.root / "a.txt").write_text("bir\neki\n", encoding="utf-8")
        out = git_workflow.git_ops("commit", str(self.root), message="qator qo'shildi", mode="all")
        self.assertIn("[branch:", out)
        self.assertIn("qator qo'shildi", developer_ops.git_log(str(self.root), 5))

    def test_patch_save_then_rollback_and_reapply(self):
        (self.root / "a.txt").write_text("bir\neki\nuch\n", encoding="utf-8")
        saved = git_workflow.git_ops("patch_save", str(self.root), message="kattalashtirish")
        self.assertIn("Patch saqlandi", saved)
        rolled = git_workflow.git_ops("rollback_all", str(self.root))
        self.assertIn("Rollback nuqtasi", rolled)
        self.assertEqual((self.root / "a.txt").read_text(encoding="utf-8"), "bir\n")
        listing = git_workflow.git_ops("patch_list", str(self.root))
        patch_name = Path(listing.splitlines()[0].split(" (")[0]).name
        applied = git_workflow.git_ops("patch_apply", str(self.root), target=patch_name)
        self.assertIn("Patch qo'llandi", applied)
        self.assertIn("uch", (self.root / "a.txt").read_text(encoding="utf-8"))

    def test_restore_files_and_branch(self):
        (self.root / "a.txt").write_text("o'zgardi\n", encoding="utf-8")
        self.assertIn("branch", git_workflow.git_ops("branch_create", str(self.root), target="dev", mode="checkout"))
        self.assertIn("dev", developer_ops.git_status(str(self.root)))
        git_workflow.git_ops("restore_files", str(self.root), paths="a.txt")
        self.assertEqual((self.root / "a.txt").read_text(encoding="utf-8"), "bir\n")

    def test_unknown_action_lists_actions(self):
        out = git_workflow.git_ops("nima", str(self.root))
        self.assertIn("rollback_all", out)

    def test_non_repo_is_rejected(self):
        other = tempfile.TemporaryDirectory()
        self.addCleanup(other.cleanup)
        plain = Path(other.name) / "plain"
        plain.mkdir()
        self.assertIn("Git repository emas", git_workflow.git_ops("stash_list", str(plain)))


class DevServerMonitoringTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        developer_ops.stop_dev_server("quick")
        self._tmp.cleanup()

    def test_start_then_report_shows_exit_state(self):
        started = developer_ops.start_dev_server(
            "quick", f'"{sys.executable}" -c "print(\'salom\')"', str(self.root)
        )
        self.assertIn("ishga tushdi", started)
        report = developer_ops.dev_server_doctor("quick")
        self.assertIn("quick", report)
        listing = developer_ops.list_dev_servers()
        self.assertIn("quick", listing)
        log = developer_ops.read_dev_server_log("quick", 10)
        self.assertIn("salom", log)

    def test_unknown_server_names(self):
        self.assertIn("Xato", developer_ops.restart_dev_server("yoq"))
        self.assertIn("topilmadi", developer_ops.dev_server_doctor("yoq"))


class SafetyAndRoutingTestCase(unittest.TestCase):
    def test_action_aware_confirmation(self):
        self.assertTrue(safety.is_dangerous("git_ops", {"action": "commit"}))
        self.assertFalse(safety.is_dangerous("git_ops", {"action": "branch_list"}))
        self.assertTrue(safety.is_dangerous("power_ops", {"action": "shutdown"}))
        self.assertFalse(safety.is_dangerous("power_ops", {"action": "status"}))
        self.assertFalse(safety.is_dangerous("code_index", {"action": "build"}))
        # Eski imzo (arguments siz) xuddi avvalgidek xavfli deb hisoblaydi
        self.assertTrue(safety.is_dangerous("git_ops"))

    def test_dev_tools_are_reachable_by_routing(self):
        routed: set[str] = set()
        for _, toolset in orchestrator._TOOL_ROUTES:
            routed |= toolset
        dev_pool = orchestrator._DEV_TOOL_POOL
        self.assertTrue(dev_pool, "dasturchi tool'lari bo'sh")
        missing = dev_pool - routed
        self.assertFalse(missing, f"Yo'naltirilmagan tool'lar: {missing}")

    def test_plain_chat_does_not_load_dev_schemas(self):
        names = {t["function"]["name"] for t in orchestrator._select_tools("salom, qalaysan?")}
        self.assertFalse(names & orchestrator._DEV_TOOL_POOL)

    def test_git_message_loads_only_git_group(self):
        names = {t["function"]["name"] for t in orchestrator._select_tools("git commit qilish kerak")}
        self.assertIn("git_ops", names)
        self.assertFalse(names & orchestrator._DEBUG_TOOLS)
        self.assertFalse(names & orchestrator._SERVER_TOOLS)

    def test_dev_request_payload_stays_small(self):
        """Har bir dasturchi xabari cheklangan hajmda sxema yuboradi."""
        for message in ("git statusni ko'rsat", "testlarni ishga tushir",
                        "server loglarini ko'rsat", "loyihani indeksla"):
            payload = json.dumps(orchestrator._select_tools(message), ensure_ascii=False)
            self.assertLess(len(payload), 8000, message)

    def test_sticky_route_keeps_previous_dev_tools(self):
        orchestrator._STICKY_DEV_TOOLS.clear()
        orchestrator._update_sticky_tools(777, {"git_ops", "take_camera_photo"})
        names = {t["function"]["name"] for t in
                 orchestrator._select_tools("ha")}
        merged = orchestrator._apply_sticky_tools(777, names)
        self.assertIn("git_ops", merged)
        self.assertNotIn("take_camera_photo", merged)
        orchestrator._STICKY_DEV_TOOLS.clear()

    def test_registry_invariant_holds_for_new_tools(self):
        schema_names = {s["function"]["name"] for s in TOOLS_SCHEMA}
        for name in ("git_ops", "search_code", "read_code_window",
                     "list_dev_servers", "restart_dev_server"):
            self.assertIn(name, schema_names)
            self.assertIn(name, DISPATCH)
        # Ortigcha/takrorlanuvchi/xavfli deb registry'dan olib tashlangan tool'lar:
        for removed in ("git_restore_file", "docker_status", "list_ci_configs",
                        "docker_ops", "ci_ops", "disconnect_wifi", "get_display_info",
                        "code_index", "dev_server_doctor", "forget_all_memories",
                        "search_web", "open_youtube", "get_project_tree",
                        "read_project_file", "write_project_file", "get_battery_status",
                        "get_active_window", "click_at", "drag_mouse", "scroll_at",
                        "list_startup_programs", "add_startup_program",
                        "remove_startup_program", "get_env_var", "set_env_var",
                        "list_scheduled_tasks", "create_scheduled_task",
                        "delete_scheduled_task"):
            self.assertNotIn(removed, schema_names)
            self.assertNotIn(removed, DISPATCH)


if __name__ == "__main__":
    unittest.main()
