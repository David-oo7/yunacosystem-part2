"""Orchestrator qurilma marshrutlash (_run_tool_for_target) testlari."""
import os
import tempfile
import unittest
from unittest import mock

from core.config import config
from core import orchestrator
import net.hub_server as hs


class DeviceRoutingTestCase(unittest.TestCase):
    def setUp(self):
        self._orig_role = config.role
        self._orig_data = dict(config._data)
        self._tmp = tempfile.TemporaryDirectory()
        config._data["incoming_files_dir"] = self._tmp.name
        orchestrator._user_target.clear()

    def tearDown(self):
        config.role = self._orig_role
        config._data = self._orig_data
        orchestrator._user_target.clear()
        self._tmp.cleanup()

    def test_default_target_is_local(self):
        self.assertEqual(orchestrator.get_target(999), "local")

    def test_set_and_get_target(self):
        orchestrator.set_target(1, "agent-office")
        self.assertEqual(orchestrator.get_target(1), "agent-office")
        self.assertEqual(orchestrator.current_targets()[1], "agent-office")

    def test_local_file_tool_returns_local_path(self):
        config.role = "hub"
        orchestrator.set_target(1, "local")
        with mock.patch.object(
            orchestrator, "_execute_tool_with_timeout", return_value="/tmp/shot.png"
        ) as ex:
            result, files = orchestrator._run_tool_for_target(
                "take_and_send_screenshot", {}, 1
            )
        ex.assert_called_once()
        self.assertEqual(files, ["/tmp/shot.png"])
        self.assertEqual(result, "/tmp/shot.png")

    def test_local_non_file_tool_returns_no_files(self):
        config.role = "hub"
        orchestrator.set_target(1, "local")
        with mock.patch.object(
            orchestrator, "_execute_tool_with_timeout", return_value="CPU 42%"
        ):
            result, files = orchestrator._run_tool_for_target(
                "get_system_stats", {}, 1
            )
        self.assertEqual(files, [])
        self.assertEqual(result, "CPU 42%")

    def test_local_file_tool_error_not_treated_as_file(self):
        config.role = "hub"
        orchestrator.set_target(1, "local")
        with mock.patch.object(
            orchestrator, "_execute_tool_with_timeout", return_value="Xato:Camera yok"
        ):
            _result, files = orchestrator._run_tool_for_target(
                "take_and_send_screenshot", {}, 1
            )
        self.assertEqual(files, [])

    def test_remote_dispatch_saves_files(self):
        config.role = "hub"
        orchestrator.set_target(1, "agent-office")
        fake_hub = mock.Mock()
        fake_hub.dispatch_tool.return_value = (
            "skrinshot olindi", [("shot.png", b"PNGDATA123")]
        )
        with mock.patch.object(hs, "get_hub", return_value=fake_hub):
            result, files = orchestrator._run_tool_for_target(
                "take_and_send_screenshot", {"x": 1}, 1
            )
        fake_hub.dispatch_tool.assert_called_once_with(
            "agent-office", "take_and_send_screenshot", {"x": 1}, 1
        )
        self.assertEqual(len(files), 1)
        self.assertTrue(os.path.isfile(files[0]))
        with open(files[0], "rb") as f:
            self.assertEqual(f.read(), b"PNGDATA123")
        # natija matni saqlangan yo'lni o'z ichiga olmagan holda qaytadi (loop qo'shadi)
        self.assertEqual(result, "skrinshot olindi")

    def test_remote_non_file_tool_returns_agent_text(self):
        config.role = "hub"
        orchestrator.set_target(1, "agent-office")
        fake_hub = mock.Mock()
        fake_hub.dispatch_tool.return_value = ("CPU 7% agentda", [])
        with mock.patch.object(hs, "get_hub", return_value=fake_hub):
            result, files = orchestrator._run_tool_for_target(
                "get_system_stats", {}, 1
            )
        self.assertEqual(result, "CPU 7% agentda")
        self.assertEqual(files, [])

    def test_remote_dispatch_failure_returns_error(self):
        config.role = "hub"
        orchestrator.set_target(1, "agent-office")
        fake_hub = mock.Mock()
        fake_hub.dispatch_tool.side_effect = RuntimeError("offline")
        with mock.patch.object(hs, "get_hub", return_value=fake_hub):
            result, files = orchestrator._run_tool_for_target(
                "get_system_stats", {}, 1
            )
        self.assertTrue(result.startswith("Xato"))
        self.assertEqual(files, [])

    def test_agent_role_always_local(self):
        # role=agent bo'lsa, target agent bo'lsa ham mahalliy bajariladi
        config.role = "agent"
        orchestrator.set_target(1, "agent-office")
        with mock.patch.object(
            orchestrator, "_execute_tool_with_timeout", return_value="mahalliy"
        ) as ex:
            with mock.patch.object(hs, "get_hub") as get_hub:
                result, files = orchestrator._run_tool_for_target(
                    "get_system_stats", {}, 1
                )
        ex.assert_called_once()
        get_hub.assert_not_called()
        self.assertEqual(result, "mahalliy")
        self.assertEqual(files, [])


if __name__ == "__main__":
    unittest.main()
