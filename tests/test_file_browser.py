"""Fayl brauzeri xavfsizligi testlari (rejaning 5.2-bandi).

Tekshiriladi:
  - faqat egasi javob oladi (FILE_OWNER_ID, bo'lmasa ALLOWED_USER_IDS);
  - ".." / mutlaq yo'l orqali oq ro'yxatdan tashqariga chiqib bo'lmaydi;
  - .env, *.pem, *.key, id_rsa, credentials.json, .ssh/... yuborilmaydi;
  - /ls raqamlari /get uchun barqaror;
  - hajm chegarasi Telegram limitidan past.
Hech qanday tarmoq/Telegram talab qilmaydi.
"""
import asyncio
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from bot import file_browser as fb


class FileBrowserTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        (self.root / "docs").mkdir()
        (self.root / "docs" / "report.txt").write_text("salom", encoding="utf-8")
        (self.root / ".env").write_text("SECRET=1", encoding="utf-8")
        (self.root / "id_rsa").write_text("key", encoding="utf-8")
        (self.root / "server.pem").write_text("pem", encoding="utf-8")
        (self.root / ".ssh").mkdir()
        (self.root / ".ssh" / "config").write_text("Host x", encoding="utf-8")

        self._old_roots = fb._ROOTS_CACHE
        fb._ROOTS_CACHE = [self.root]
        fb._STATE.clear()

    def tearDown(self):
        fb._ROOTS_CACHE = self._old_roots
        fb._STATE.clear()
        self._tmp.cleanup()

    # ---- 3.1: egasi ----
    def test_owner_id_wins_over_allowed_list(self):
        with patch.object(fb.config, "file_owner_id", 42), patch.object(
            fb.config, "allowed_user_ids", {1, 42}
        ):
            self.assertTrue(fb.owner_allowed(42))
            self.assertFalse(fb.owner_allowed(1))

    def test_owner_falls_back_to_allowed_list(self):
        with patch.object(fb.config, "file_owner_id", 0), patch.object(
            fb.config, "allowed_user_ids", {1}
        ):
            self.assertTrue(fb.owner_allowed(1))
            self.assertFalse(fb.owner_allowed(2))

    # ---- 3.2: oq ro'yxat ----
    def test_relative_and_allowed_paths_resolve(self):
        self.assertEqual(
            fb.resolve_in_roots("docs/report.txt", base=self.root),
            self.root / "docs" / "report.txt",
        )
        self.assertEqual(fb.resolve_in_roots("..", base=self.root / "docs"), self.root)

    def test_traversal_outside_roots_denied(self):
        outside = os.path.join("..", "..", "Windows", "System32")
        self.assertIsNone(fb.resolve_in_roots(outside, base=self.root))
        self.assertIsNone(fb.resolve_in_roots(str(self.root.parent), base=self.root))
        self.assertIsNone(fb.resolve_in_roots("C:\\Windows\\win.ini", base=self.root))

    # ---- 3.3: sirli fayllar ----
    def test_secret_files_blocked(self):
        for name in (
            ".env",
            ".env.local",
            "id_rsa",
            "server.pem",
            "db.key",
            "tg.session",
            "credentials.json",
        ):
            self.assertTrue(fb.is_blocked(self.root / name), name)
        self.assertTrue(fb.is_blocked(self.root / ".ssh" / "config"))
        self.assertFalse(fb.is_blocked(self.root / "docs" / "report.txt"))

    # ---- 3.4: hajm ----
    def test_size_limit_below_telegram_cap(self):
        self.assertEqual(fb.MAX_FILE_BYTES, 49 * 1024 * 1024)
        self.assertLess(fb.MAX_FILE_BYTES, 50 * 1024 * 1024)

    # ---- /ls raqamlari ----
    def test_listing_numbers_match_state(self):
        entries = fb._entries(self.root)
        fb._STATE[5] = {"cwd": self.root, "entries": entries}
        self.assertEqual(fb._number_from_state(5, "1"), entries[0])
        self.assertIsNone(fb._number_from_state(5, "999"))
        self.assertIsNone(fb._number_from_state(5, "nom"))

        text = fb.format_listing(self.root, entries, 1)
        self.assertIn("Sahifa 1/1", text)
        self.assertIn("📁 docs/", text)
        self.assertIn("🔒 .env", text, "sirli fayl 🔒 bilan belgilansin")

        docs = fb._entries(self.root / "docs")
        self.assertIn("📄 report.txt", fb.format_listing(self.root / "docs", docs, 1))

    # ---- /cd: istalgan papkaga kirish ----
    def _run_cd(self, args):
        update = MagicMock()
        update.effective_user.id = 1
        update.message.reply_text = AsyncMock()
        context = MagicMock()
        context.args = args
        with patch.object(fb, "owner_allowed", return_value=True):
            asyncio.run(fb.cd_command(update, context))
        return update

    def test_cd_allows_folder_outside_roots(self):
        outside = self.root.parent
        update = self._run_cd([str(outside)])
        self.assertEqual(fb._STATE[1]["cwd"], outside)
        text = update.message.reply_text.await_args.args[0]
        self.assertNotIn("Ruxsat yo'q", text)

    def test_cd_dotdot_from_root_goes_outside(self):
        fb._STATE[1] = {"cwd": self.root, "entries": fb._entries(self.root)}
        update = self._run_cd([".."])
        self.assertEqual(fb._STATE[1]["cwd"], self.root.parent)
        text = update.message.reply_text.await_args.args[0]
        self.assertNotIn("Ruxsat yo'q", text)

    def test_cwd_keeps_outside_folder(self):
        fb._STATE[1] = {"cwd": self.root.parent, "entries": []}
        self.assertEqual(fb._cwd(1), self.root.parent)

    def test_cd_still_blocks_secret_folder(self):
        fb._STATE[1] = {"cwd": self.root, "entries": []}
        update = self._run_cd([".ssh"])
        text = update.message.reply_text.await_args.args[0]
        self.assertIn("maxfiy", text)

    # ---- /get: sirli fayl va tashqi yo'l ----
    def _run_get(self, args):
        update = MagicMock()
        update.effective_user.id = 1
        update.message.reply_text = AsyncMock()
        context = MagicMock()
        context.args = args
        with patch.object(fb, "owner_allowed", return_value=True), patch.object(
            fb, "log_transfer"
        ):
            asyncio.run(fb.get_command(update, context))
        return update

    def test_get_refuses_secret_file(self):
        update = self._run_get([".env"])
        message = update.message.reply_text.await_args.args[0]
        self.assertIn("Maxfiy", message)
        update.message.reply_document.assert_not_called()

    def test_get_refuses_outside_path(self):
        update = self._run_get([str(self.root.parent / "outside.txt")])
        message = update.message.reply_text.await_args.args[0]
        self.assertIn("Ruxsat yo'q", message)
        update.message.reply_document.assert_not_called()

    def test_get_allowed_file_is_sent(self):
        fb._STATE[1] = {"cwd": self.root, "entries": fb._entries(self.root)}
        update = MagicMock()
        update.effective_user.id = 1
        update.message.reply_document = AsyncMock()
        context = MagicMock()
        context.args = [str(self.root / "docs" / "report.txt")]
        with patch.object(fb, "owner_allowed", return_value=True), patch.object(
            fb, "log_transfer"
        ):
            asyncio.run(fb.get_command(update, context))
        update.message.reply_document.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
