"""Uzoq muddatli xotiraning SQLite va xavfsizlik testlari."""
import tempfile
import unittest
from pathlib import Path

from core.config import config
from core import safety
from memory import db


class MemoryTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp_dir = tempfile.TemporaryDirectory()
        self._original_data = dict(config._data)
        config._data["db_path"] = str(Path(self._tmp_dir.name) / "memory.db")
        db.init_db()

    def tearDown(self):
        config._data = self._original_data
        self._tmp_dir.cleanup()

    def test_user_isolation(self):
        db.save_memory(1, "React loyihasida Vite ishlataman", "project", 4)
        db.save_memory(2, "Python uchun FastAPI ishlataman", "project", 4)

        self.assertEqual(len(db.list_memories(1)), 1)
        self.assertIn("React", db.list_memories(1)[0]["content"])
        self.assertEqual(db.search_memories(2, "React"), [])

    def test_sensitive_values_are_not_saved(self):
        with self.assertRaisesRegex(ValueError, "Maxfiy"):
            db.save_memory(1, "Mening API key: gsk_12345678901234567890", "fact")
        self.assertEqual(db.list_memories(1), [])

    def test_search_returns_relevant_memories_only(self):
        db.save_memory(1, "React admin panelida TypeScript ishlatiladi", "project", 5)
        db.save_memory(1, "Django loyihasi PostgreSQL bilan ishlaydi", "project", 5)

        found = db.search_memories(1, "React TypeScript")
        self.assertEqual(len(found), 1)
        self.assertIn("React", found[0]["content"])

    def test_context_query_never_returns_more_than_five(self):
        for index in range(8):
            db.save_memory(1, f"Python loyiha eslatmasi {index}", "project", 3)
        self.assertEqual(len(db.search_memories(1, "Python", limit=5)), 5)

    def test_memory_deletion_tools_require_confirmation(self):
        self.assertTrue(safety.is_dangerous("delete_memory"))

    def test_input_and_file_write_tools_require_confirmation(self):
        for tool in ("type_text", "press_key", "press_hotkey", "write_file"):
            self.assertTrue(safety.is_dangerous(tool), tool)
        self.assertNotIn("forget_all_memories", config.dangerous_tools)


if __name__ == "__main__":
    unittest.main()
