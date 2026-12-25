"""Android olib tashlanish testi."""
import os
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

ANDROID_REFERENCES = [
    "launcher_app", "android", "android/", ".android",
    "android.package", "android.ui", "android.widget",
    "androidx", "kotlin", "companion_app",
    "Room", "RoomDatabase", "androidx.room",
    "androidx.compose", "androidx.lifecycle",
    "Android App", "Android Launcher",
    "Android Keyboard", "Android Permission",
]


class AndroidRemovalTests(unittest.TestCase):
    def test_no_android_refs_in_python(self):
        source_dirs = ["core", "intelligence", "speech", "knowledge", "server",
                       "bot", "userbot", "tools", "memory", "main.py"]
        found = []
        allowed = {"server/app.py"}
        for rel in source_dirs:
            p = ROOT / rel
            if not p.exists():
                continue
            for py_file in p.rglob("*.py"):
                text = py_file.read_text(encoding="utf-8", errors="ignore").lower()
                for ref in ANDROID_REFERENCES:
                    rel_path = py_file.relative_to(ROOT).as_posix()
                    if ref.lower() in text and rel_path not in allowed:
                        found.append(f"{rel_path}: {ref}")
        self.assertEqual(
            found, [],
            "\nAndroid referenslari topildi:\n" + "\n".join(found)
        )

    def test_no_android_in_config_yaml(self):
        config = ROOT / "config.yaml"
        if config.exists():
            text = config.read_text(encoding="utf-8").lower()
            self.assertNotIn("android", text)

    def test_no_android_zip(self):
        self.assertFalse((ROOT / "Yuna_loyiha_AI_uchun.zip").exists())

    def test_gitignore_has_runtime_entries(self):
        gitignore = ROOT / ".gitignore"
        if gitignore.exists():
            text = gitignore.read_text(encoding="utf-8").lower()
            self.assertIn("yuna_ai_android_free.zip", text)
            self.assertIn("memory/intelligence_context.json", text)
            self.assertIn("memory/audio_cache/", text)


if __name__ == "__main__":
    unittest.main()
