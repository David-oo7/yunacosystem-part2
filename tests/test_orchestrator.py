"""Deterministik orchestrator testlari (AI'siz)."""
import unittest
from unittest.mock import patch

from core.orchestrator import AgentResult, confirm_action, process_message
from intelligence.decision_engine import Decision


class TestOrchestratorBasics(unittest.TestCase):
    def test_agent_result_defaults(self):
        res = AgentResult(text="Salom")
        self.assertEqual(res.text, "Salom")
        self.assertIsNone(res.needs_confirmation)
        self.assertEqual(res.files, [])
        self.assertEqual(res.source, "deterministic")


class TestProcessMessage(unittest.TestCase):
    @patch("core.orchestrator._record_turn")
    @patch("core.orchestrator.db")
    @patch("core.orchestrator.decide")
    def test_reply_decision_saved(self, mock_decide, mock_db, _mock_turn):
        mock_decide.return_value = Decision(
            kind="reply", text="Salom!", source="local_responses", intent="greeting"
        )
        res = process_message(1, "salom")
        self.assertEqual(res.text, "Salom!")
        self.assertEqual(res.source, "local_responses")
        mock_db.add_message.assert_any_call(1, "user", "salom")
        mock_db.add_message.assert_any_call(1, "assistant", "Salom!")

    @patch("core.orchestrator._record_turn")
    @patch("core.orchestrator.db")
    @patch("core.orchestrator._run_tool_for_target")
    @patch("core.orchestrator.decide")
    def test_tool_decision_executes(self, mock_decide, mock_run, mock_db, _mock_turn):
        mock_decide.return_value = Decision(
            kind="tool", tool="get_system_stats", args={}, intent="system_stats"
        )
        mock_run.return_value = ("CPU: 10%", [])
        res = process_message(1, "tizim holati")
        mock_run.assert_called_once_with("get_system_stats", {}, 1)
        self.assertIn("CPU", res.text)
        self.assertEqual(res.source, "tool")

    @patch("core.orchestrator._record_turn")
    @patch("core.orchestrator.db")
    @patch("core.orchestrator._run_tool_for_target")
    @patch("core.orchestrator.decide")
    def test_dangerous_tool_needs_confirmation(self, mock_decide, mock_run, mock_db, _mock_turn):
        mock_decide.return_value = Decision(
            kind="tool", tool="delete_file", args={"path": "a.txt"}, intent="delete_file"
        )
        res = process_message(1, "a.txt faylini o'chir")
        self.assertIsNotNone(res.needs_confirmation)
        self.assertEqual(res.needs_confirmation["tool_name"], "delete_file")
        mock_run.assert_not_called()


class TestConfirmAction(unittest.TestCase):
    @patch("core.orchestrator.safety")
    @patch("core.orchestrator.db")
    def test_confirm_action_rejected(self, mock_db, mock_safety):
        mock_safety.pop_pending.return_value = {
            "user_id": 100,
            "tool_name": "delete_file",
            "arguments": {"path": "test.txt"},
        }
        res_text = confirm_action(user_id=100, confirmation_id="abc12345", approved=False)
        self.assertIn("bekor qilindi", res_text.lower())
        mock_db.add_message.assert_called_once_with(100, "assistant", "Bekor qilindi.")

    @patch("core.orchestrator.safety")
    @patch("core.orchestrator._run_tool_for_target")
    @patch("core.orchestrator.db")
    def test_confirm_action_approved(self, mock_db, mock_run, mock_safety):
        mock_safety.pop_pending.return_value = {
            "user_id": 100,
            "tool_name": "delete_file",
            "arguments": {"path": "test.txt"},
        }
        mock_run.return_value = ("Fayl o'chirildi.", [])
        res_text = confirm_action(user_id=100, confirmation_id="abc12345", approved=True)
        mock_run.assert_called_once_with("delete_file", {"path": "test.txt"}, 100)
        self.assertIn("Fayl o'chirildi.", res_text)
        self.assertIn("Bajarildi", res_text)


if __name__ == "__main__":
    unittest.main()
