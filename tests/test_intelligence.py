"""Intelligence engine deterministik testlari."""
import unittest
from intelligence.decision_engine import Decision, decide
from intelligence.entity_engine import extract


class DecisionEngineTests(unittest.TestCase):
    def test_decision_kind_reply(self):
        d = Decision(kind="reply", text="Salom!", source="local_responses", intent="greeting", confidence=1.0)
        self.assertEqual(d.kind, "reply")

    def test_decision_kind_tool(self):
        d = Decision(kind="tool", tool="get_system_stats", args={}, source="local_responses", intent="system_stats")
        self.assertEqual(d.kind, "tool")

    def test_decide_greeting(self):
        d = decide(1, "salom")
        self.assertEqual(d.kind, "reply")
        self.assertTrue(d.text)

    def test_decide_time(self):
        d = decide(1, "soat necha")
        self.assertEqual(d.kind, "reply")
        self.assertIn(":", d.text)


class EntityEngineTests(unittest.TestCase):
    def test_extract_filename(self):
        entities = extract("find_file", "D diskdan hisobot.pdf faylini top")
        # extract returns dict with name_or_pattern, drive, extension
        self.assertIn("drive", entities)
        self.assertEqual(entities.get("drive"), "D")

    def test_extract_returns_dict(self):
        self.assertIsInstance(extract("greeting", "Hello world"), dict)


if __name__ == "__main__":
    unittest.main()
