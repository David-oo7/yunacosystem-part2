"""
Tests for core.orchestrator:
- _build_messages: context limit, memory injection, mobile prompt injection, long message trimming
- _select_tools: regex dynamic routing, core tools fallback
- AgentResult dataclass
- _merge_tools: merging dynamic tool calls
- confirm_action: approved and rejected flows
"""
import unittest
from unittest.mock import MagicMock, patch
from core.orchestrator import (
    AgentResult,
    _build_messages,
    _select_tools,
    _merge_tools,
    _CORE_TOOLS,
    confirm_action,
)
from core.tools_registry import TOOLS_SCHEMA


class TestOrchestratorBasics(unittest.TestCase):
    def test_agent_result_defaults(self):
        res = AgentResult(text="Salom")
        self.assertEqual(res.text, "Salom")
        self.assertIsNone(res.needs_confirmation)
        self.assertEqual(res.files, [])

    def test_merge_tools(self):
        t1 = [TOOLS_SCHEMA[0]]
        fake_response = MagicMock()
        fake_call = MagicMock()
        fake_call.name = TOOLS_SCHEMA[1]["function"]["name"]
        fake_response.tool_calls = [fake_call]

        merged = _merge_tools(t1, fake_response)
        names = [t["function"]["name"] for t in merged]
        self.assertEqual(len(names), 2)
        self.assertIn(TOOLS_SCHEMA[0]["function"]["name"], names)
        self.assertIn(TOOLS_SCHEMA[1]["function"]["name"], names)

    @patch("core.orchestrator.db")
    def test_build_messages_standard(self, mock_db):
        mock_db.get_history.return_value = [
            {"role": "user", "content": "Oddiy xabar"},
            {"role": "assistant", "content": "X" * 1000},  # should be trimmed
        ]
        mock_db.search_memories.return_value = []

        msgs = _build_messages(user_id=123, query="test", origin="telegram")
        self.assertTrue(len(msgs) >= 2)
        self.assertEqual(msgs[0]["role"], "system")
        self.assertNotIn("# MOBIL REJIM", msgs[0]["content"])
        self.assertTrue(msgs[-1]["content"].endswith("... [qisqartirildi]"))
        self.assertTrue(len(msgs[-1]["content"]) < 850)

    @patch("core.orchestrator.db")
    def test_build_messages_with_memories_and_mobile(self, mock_db):
        mock_db.get_history.return_value = []
        mock_db.search_memories.return_value = [
            {"id": 1, "category": "shaxsiy", "content": "Dostonning sevimli tili Python"}
        ]

        msgs = _build_messages(user_id=123, query="Python", origin="mobile")
        self.assertEqual(msgs[0]["role"], "system")
        self.assertIn("Foydalanuvchi haqida tegishli saqlangan ma'lumotlar", msgs[0]["content"])
        self.assertIn("Dostonning sevimli tili Python", msgs[0]["content"])
        self.assertIn("# MOBIL REJIM (TELEFON)", msgs[0]["content"])
        mock_db.mark_memories_used.assert_called_once_with(123, [1])


class TestOrchestratorToolRouting(unittest.TestCase):
    def test_select_tools_core_fallback(self):
        tools = _select_tools("Oddiy suhbat, hech qanday texnik kalit so'z yo'q")
        names = {t["function"]["name"] for t in tools}
        for core_name in _CORE_TOOLS:
            self.assertIn(core_name, names)



class TestOrchestratorActions(unittest.TestCase):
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
    @patch("core.orchestrator.get_active_provider")
    @patch("core.orchestrator.db")
    def test_confirm_action_approved(self, mock_db, mock_provider_fn, mock_run, mock_safety):
        mock_safety.pop_pending.return_value = {
            "user_id": 100,
            "tool_name": "delete_file",
            "arguments": {"path": "test.txt"},
        }
        mock_run.return_value = ("Fayl o'chirildi.", [])
        mock_provider = MagicMock()
        mock_provider_fn.return_value = mock_provider

        with patch("core.orchestrator._chat_with_retry") as mock_chat:
            mock_chat.return_value = MagicMock(text="Fayl o'chirildi, xo'jayin.")
            res_text = confirm_action(user_id=100, confirmation_id="abc12345", approved=True)

        mock_run.assert_called_once_with("delete_file", {"path": "test.txt"}, 100)
        self.assertIn("Fayl o'chirildi, xo'jayin.", res_text)
        self.assertIn("Fayl o'chirildi.", res_text)


if __name__ == "__main__":
    unittest.main()
