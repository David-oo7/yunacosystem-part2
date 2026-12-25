"""AI-free regressiya tekshiruvlari.

Backenddagi OpenRouter oqimi faqat `origin=userbot` uchun ruxsat etilgan;
dastur va Companion yo'llari AI'siz qolishi kerak.
"""
import os
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE_DIRS = ["core", "intelligence", "speech", "knowledge", "server", "bot", "userbot", "tools", "companion_desktop", "laptop_agent", "memory", "main.py"]
FORBIDDEN_TEXT = [
    "import openai", "from openai", "import edge_tts", "from edge_tts",
    "import google.generativeai", "import insightface", "import onnxruntime",
    "import resemblyzer", "import whisper", "providers.factory",
]
FORBIDDEN_ENV = ["OPENROUTER_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY", "MISTRAL_API_KEY", "OPENAI_API_KEY", "AI_FALLBACK"]


class AIFreeTests(unittest.TestCase):
    def test_no_forbidden_imports(self):
        # Foydalanuvchi talabi bilan faqat tanlangan TTS modullarida ruxsat etilgan.
        allowed = {
            ("speech/platform/onnx_uzbek_tts.py", "import onnxruntime"),
            ("speech/platform/edge_tts_engine.py", "import edge_tts"),
            ("speech/tts_manager.py", "import edge_tts"),
        }
        found = []
        for rel in SOURCE_DIRS:
            p = ROOT / rel
            files = [p] if p.is_file() else list(p.rglob("*.py"))
            for f in files:
                rel_path = f.relative_to(ROOT).as_posix()
                text = f.read_text(encoding="utf-8", errors="ignore")
                for bad in FORBIDDEN_TEXT:
                    if bad in text and (rel_path, bad) not in allowed:
                        found.append(f"{rel_path}: {bad}")
        self.assertEqual(found, [], "\n".join(found))

    def test_no_forbidden_env_in_code(self):
        allowed = {
            ("server/service.py", "OPENROUTER_API_KEY"),
        }
        found = []
        for rel in SOURCE_DIRS:
            p = ROOT / rel
            files = [p] if p.is_file() else list(p.rglob("*.py"))
            for f in files:
                text = f.read_text(encoding="utf-8", errors="ignore")
                for bad in FORBIDDEN_ENV:
                    rel_path = f.relative_to(ROOT).as_posix()
                    if bad in text and (rel_path, bad) not in allowed:
                        found.append(f"{rel_path}: {bad}")
        self.assertEqual(found, [], "\n".join(found))

    def test_no_provider_directory(self):
        self.assertFalse((ROOT / "providers").exists())


if __name__ == "__main__":
    unittest.main()
