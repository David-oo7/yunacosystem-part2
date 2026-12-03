"""
Obsidian integratsiyasi uchun testlar.

MUHIM: bu testlar HAR DOIM vaqtinchalik (temporary) Vault papkasida ishlaydi -
haqiqiy foydalanuvchi Vault'iga (agar OBSIDIAN_VAULT_PATH .env'da sozlangan
bo'lsa ham) hech qachon tegilmaydi, chunki monkeypatch orqali
`core.config.config.obsidian_vault_path` shu test uchun yaratilgan temp
papkaga almashtiriladi.

Ishga tushirish: python -m pytest tests/test_obsidian_ops.py -v
(yoki pytest o'rnatilmagan bo'lsa: python tests/test_obsidian_ops.py)
"""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.config import config  # noqa: E402
from tools import obsidian_ops  # noqa: E402


class ObsidianOpsTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp_dir = tempfile.mkdtemp(prefix="obsidian_test_vault_")
        self._orig_vault_path_prop = type(config).obsidian_vault_path
        # Config.obsidian_vault_path .env'ni har safar qayta o'qiydigan
        # property - shuning uchun uni butunlay almashtiramiz, real Vault'ga
        # tegmasligimizni kafolatlash uchun.
        type(config).obsidian_vault_path = property(lambda self: self._test_vault)
        config._test_vault = self._tmp_dir

    def tearDown(self):
        type(config).obsidian_vault_path = self._orig_vault_path_prop
        shutil.rmtree(self._tmp_dir, ignore_errors=True)

    # ---- create / read ----

    def test_create_and_read_note(self):
        res = obsidian_ops.create_note("Programming/Python.md", content="Python haqida.", title="Python")
        self.assertIn("✅", res)

        read = obsidian_ops.read_note("Programming/Python.md")
        self.assertIn("Python haqida.", read)
        self.assertIn("'title': 'Python'", read)

    def test_create_note_no_overwrite_by_default(self):
        obsidian_ops.create_note("Note.md", content="birinchi")
        res = obsidian_ops.create_note("Note.md", content="ikkinchi")
        self.assertIn("Xato", res)
        self.assertIn("mavjud", res)

    def test_create_note_overwrite_explicit(self):
        obsidian_ops.create_note("Note.md", content="birinchi")
        res = obsidian_ops.create_note("Note.md", content="ikkinchi", overwrite=True)
        self.assertIn("✅", res)
        content = obsidian_ops.read_note("Note.md")
        self.assertIn("ikkinchi", content)
        self.assertNotIn("birinchi", content)

    # ---- update: append / prepend / replace ----

    def test_update_append(self):
        obsidian_ops.create_note("Note.md", content="birinchi qator")
        obsidian_ops.update_note("Note.md", "ikkinchi qator", mode="append")
        content = obsidian_ops.read_note("Note.md")
        self.assertIn("birinchi qator", content)
        self.assertIn("ikkinchi qator", content)
        self.assertLess(content.index("birinchi qator"), content.index("ikkinchi qator"))

    def test_update_prepend(self):
        obsidian_ops.create_note("Note.md", content="ikkinchi qator")
        obsidian_ops.update_note("Note.md", "birinchi qator", mode="prepend")
        content = obsidian_ops.read_note("Note.md")
        self.assertLess(content.index("birinchi qator"), content.index("ikkinchi qator"))

    def test_update_replace(self):
        obsidian_ops.create_note("Note.md", content="eski matn")
        obsidian_ops.update_note("Note.md", "yangi matn", mode="replace")
        content = obsidian_ops.read_note("Note.md")
        self.assertIn("yangi matn", content)
        self.assertNotIn("eski matn", content)

    def test_update_missing_note(self):
        res = obsidian_ops.update_note("Yoq.md", "matn")
        self.assertIn("Xato", res)
        self.assertIn("topilmadi", res)

    def test_update_invalid_mode(self):
        obsidian_ops.create_note("Note.md", content="x")
        res = obsidian_ops.update_note("Note.md", "y", mode="boom")
        self.assertIn("Xato", res)

    # ---- search / list ----

    def test_search_notes_by_content(self):
        obsidian_ops.create_note("A.md", content="Django framework haqida")
        obsidian_ops.create_note("B.md", content="Flask haqida")
        res = obsidian_ops.search_notes("Django")
        self.assertIn("A.md", res)
        self.assertNotIn("B.md", res)

    def test_search_notes_empty_result(self):
        obsidian_ops.create_note("A.md", content="Salom")
        res = obsidian_ops.search_notes("mavjud-bolmagan-soz-xxxx")
        self.assertIn("topilmadi", res)

    def test_list_notes(self):
        obsidian_ops.create_note("Folder/A.md", content="a")
        obsidian_ops.create_note("Folder/B.md", content="b")
        res = obsidian_ops.list_notes("Folder")
        self.assertIn("A.md", res)
        self.assertIn("B.md", res)

    # ---- delete + confirmation (confirmation orchestrator/config.yaml darajasida) ----

    def test_delete_note(self):
        obsidian_ops.create_note("ToDelete.md", content="x")
        res = obsidian_ops.delete_note("ToDelete.md")
        self.assertIn("✅", res)
        self.assertFalse((Path(self._tmp_dir) / "ToDelete.md").exists())

    def test_delete_missing_note(self):
        res = obsidian_ops.delete_note("Yoq.md")
        self.assertIn("Xato", res)

    def test_delete_note_is_registered_as_dangerous(self):
        from core import safety
        self.assertTrue(safety.is_dangerous("obsidian_delete_note"))

    # ---- path traversal / xavfsizlik ----

    def test_path_traversal_blocked(self):
        res = obsidian_ops.read_note("../../secret.txt")
        self.assertIn("Xato", res)

    def test_absolute_path_blocked(self):
        res = obsidian_ops.read_note("/etc/passwd")
        self.assertIn("Xato", res)

    def test_symlink_escape_blocked(self):
        outside = tempfile.mkdtemp(prefix="obsidian_outside_")
        try:
            secret = Path(outside) / "secret.md"
            secret.write_text("maxfiy", encoding="utf-8")
            link = Path(self._tmp_dir) / "link_to_outside"
            try:
                link.symlink_to(outside, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("Bu muhitda symlink yaratib bo'lmadi")
            res = obsidian_ops.read_note("link_to_outside/secret.md")
            self.assertIn("Xato", res)
        finally:
            shutil.rmtree(outside, ignore_errors=True)

    # ---- Unicode ----

    def test_unicode_content(self):
        text = "Ozbekcha, Ruscha (Привет) va Inglizcha (Hello) matn 🙂"
        obsidian_ops.create_note("Unicode.md", content=text)
        content = obsidian_ops.read_note("Unicode.md")
        self.assertIn(text, content)

    # ---- missing vault ----

    def test_missing_vault(self):
        type(config).obsidian_vault_path = property(lambda self: "/path/does/not/exist")
        res = obsidian_ops.read_note("Note.md")
        self.assertIn("Xato", res)
        self.assertIn("topilmadi", res)

    def test_empty_vault_path(self):
        type(config).obsidian_vault_path = property(lambda self: "")
        res = obsidian_ops.read_note("Note.md")
        self.assertIn("Xato", res)

    # ---- duplicate ----

    def test_duplicate_note_rejected(self):
        obsidian_ops.create_note("Dup.md", content="1")
        res = obsidian_ops.create_note("Dup.md", content="2")
        self.assertIn("Xato", res)

    # ---- daily note ----

    def test_create_daily_note(self):
        res = obsidian_ops.create_daily_note(content="Bugungi ishlar", date="2026-09-17")
        self.assertIn("✅", res)
        content = obsidian_ops.read_note(f"{config.obsidian_daily_notes_folder}/2026-09-17.md")
        self.assertIn("Bugungi ishlar", content)

    def test_create_daily_note_existing_returns_content(self):
        obsidian_ops.create_daily_note(content="birinchi", date="2026-09-18")
        res = obsidian_ops.create_daily_note(content="ikkinchi", date="2026-09-18")
        self.assertIn("birinchi", res)


if __name__ == "__main__":
    unittest.main()
