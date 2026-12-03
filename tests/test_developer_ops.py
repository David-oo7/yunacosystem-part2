"""Dasturchi vositalarining xavfsiz lokal testlari."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from tools import developer_ops


class DeveloperOpsTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_search_code_returns_context_and_skips_env(self):
        (self.root / "app.py").write_text("def login_user():\n    return 'ok'\n", encoding="utf-8")
        (self.root / ".env").write_text("API_KEY=do-not-expose-login_user", encoding="utf-8")

        result = developer_ops.search_code(str(self.root), "login_user")
        self.assertIn("app.py", result)
        self.assertNotIn("API_KEY", result)

    def test_sqlite_inspection_never_returns_row_data(self):
        database = self.root / "app.db"
        conn = sqlite3.connect(database)
        try:
            conn.execute("CREATE TABLE users (id INTEGER, secret TEXT)")
            conn.execute("INSERT INTO users VALUES (1, 'private-value')")
            conn.commit()
        finally:
            conn.close()

        result = developer_ops.inspect_sqlite_database(str(database))
        self.assertIn("users", result)
        self.assertIn("secret (TEXT)", result)
        self.assertNotIn("private-value", result)


if __name__ == "__main__":
    unittest.main()
