"""
Tests for the local response layer:
- text normalization (case, punctuation, apostrophes, Cyrillic, slang)
- intent matching (exact, phrase, fuzzy, typo) and action intents
- local actions: time, date, battery, calculator, open app
- SQLite semantic cache: scoping, TTL, sensitivity, similarity
- orchestrator integration: local/cache short-circuit before LLM
"""
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from core.config import config
from core.local_responses import LocalResponseEngine
from core.orchestrator import AgentResult, process_message
from core.text_normalize import normalize, similarity
from memory import local_cache


class TestNormalization(unittest.TestCase):
    def test_lowercase_and_punctuation(self):
        self.assertEqual(normalize("  Salom, YUNA!!! "), "salom yuna")

    def test_apostrophe_variants(self):
        self.assertEqual(normalize("O\u2018zbekiston"), "o'zbekiston")
        self.assertEqual(normalize("bo\u02bcli"), "bo'li")

    def test_cyrillic_to_latin(self):
        self.assertEqual(normalize("Салом, Юна!"), "salom yuna")
        self.assertEqual(normalize("қаердасан"), "qayerdasan")

    def test_slang_and_typos(self):
        self.assertEqual(normalize("qalesan"), "qalaysan")
        self.assertEqual(normalize("slom yuna"), "salom yuna")
        self.assertEqual(normalize("nma gap"), "nima gap")

    def test_similarity(self):
        self.assertGreater(similarity("qalaysan", "qalaysanmi"), 0.85)
        self.assertLess(similarity("salom", "botareya"), 0.5)


class TestIntentMatching(unittest.TestCase):
    def setUp(self):
        self.engine = LocalResponseEngine()

    def test_greeting_exact_and_phrase(self):
        self.assertEqual(self.engine.respond("salom").intent, "greeting")
        self.assertEqual(self.engine.respond("salom yuna").intent, "greeting")

    def test_typo_is_understood(self):
        self.assertEqual(self.engine.respond("sallom yuna").intent, "greeting")

    def test_long_unrelated_text_is_not_hijacked(self):
        reply = self.engine.respond("yuna telegramni och")
        self.assertEqual(reply.intent, "system_open_app")

    def test_unknown_text_falls_through(self):
        self.assertIsNone(self.engine.respond("kvant fizikasi haqida gapirib ber"))

    def test_identity(self):
        self.assertEqual(self.engine.respond("sen kimsan").intent, "identity")


class TestLocalActions(unittest.TestCase):
    def setUp(self):
        self.engine = LocalResponseEngine()

    def test_time(self):
        reply = self.engine.respond("soat necha", now=datetime(2026, 12, 1, 9, 5))
        self.assertEqual(reply.intent, "time_query")
        self.assertIn("09:05", reply.text)

    def test_date(self):
        reply = self.engine.respond("bugun qaysi sana", now=datetime(2026, 12, 1))
        self.assertEqual(reply.intent, "date_query")
        self.assertIn("01.12.2026", reply.text)
        self.assertIn("seshanba", reply.text)

    def test_battery(self):
        with patch.object(self.engine, "_battery_level", return_value=77):
            reply = self.engine.respond("zaryad necha foiz")
        self.assertEqual(reply.intent, "battery_status")
        self.assertIn("77", reply.text)

    def test_calculator_words(self):
        reply = self.engine.respond("1250 ko'paytiruv 48 nechchi bo'ladi")
        self.assertEqual(reply.intent, "calculate")
        self.assertIn("60000", reply.text)

    def test_calculator_symbols(self):
        reply = self.engine.respond("10 / 2 nechchi")
        self.assertEqual(reply.intent, "calculate")
        self.assertIn("5", reply.text)

    def test_calculator_rejects_bad_expression(self):
        self.assertIsNone(self.engine.respond("5 / 0 nechchi"))

    def test_open_app_via_action(self):
        reply = self.engine.respond("telegramni och")
        self.assertEqual(reply.action, "open_app")
        self.assertEqual(reply.action_args, {"app_name_or_path": "telegram"})

    def test_open_browser_alias(self):
        reply = self.engine.respond("brauzerni och")
        self.assertEqual(reply.action, "open_app")
        self.assertIn("http", reply.action_args["app_name_or_path"])

    def test_unknown_app_delegates_to_llm(self):
        self.assertIsNone(self.engine.respond("och foobar2000"))


class TestSemanticCache(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._original_data = config._data
        config._data = {
            **config._data,
            "db_path": str(Path(self.tmp.name) / "cache-test.db"),
            "local_cache_enabled": True,
            "local_cache_threshold": 0.88,
        }

    def tearDown(self):
        config._data = self._original_data
        self.tmp.cleanup()

    def test_store_and_lookup_exact(self):
        query = "Python nima?"
        self.assertTrue(local_cache.store(1, query, "Python - dasturlash tili."))
        self.assertEqual(local_cache.lookup(1, query), "Python - dasturlash tili.")

    def test_similar_question_hits(self):
        local_cache.store(1, "Python nima?", "Python - dasturlash tili.")
        self.assertIsNotNone(local_cache.lookup(1, "python nima"))

    def test_unrelated_misses(self):
        local_cache.store(1, "Python nima?", "Python - dasturlash tili.")
        self.assertIsNone(local_cache.lookup(1, "Mars qanchalik uzoq?"))

    def test_user_isolation(self):
        local_cache.store(1, "Python nima?", "Python - dasturlash tili.")
        self.assertIsNone(local_cache.lookup(2, "Python nima?"))

    def test_ttl_expiry(self):
        self.assertTrue(local_cache.store(1, "Python nima?", "Javob", ttl_seconds=10, now=1000))
        self.assertIsNone(local_cache.lookup(1, "Python nima?", now=2000))

    def test_sensitive_data_not_cached(self):
        ok = local_cache.store(1, "mening parolim nima?", "parol: sk-abcdefghijklmnop")
        self.assertFalse(ok)

    def test_commands_not_cached(self):
        self.assertFalse(local_cache.should_cache_query("telegramni och"))
        self.assertTrue(local_cache.should_cache_query("Python nima?"))

    def test_clear_per_user(self):
        local_cache.store(1, "Python nima?", "A")
        local_cache.store(2, "Python nima?", "B")
        local_cache.clear(1)
        self.assertIsNone(local_cache.lookup(1, "Python nima?"))
        self.assertEqual(local_cache.lookup(2, "Python nima?"), "B")


class TestOrchestratorIntegration(unittest.TestCase):
    @patch("core.orchestrator._handle_local")
    @patch("core.orchestrator.db")
    def test_local_reply_skips_llm(self, mock_db, mock_local):
        mock_local.return_value = AgentResult(text="Salom!", source="local")
        result = process_message(1, "salom")
        self.assertEqual(result.text, "Salom!")
        self.assertEqual(result.source, "local")

    @patch("core.orchestrator._handle_local", return_value=None)
    @patch("core.orchestrator.local_cache")
    @patch("core.orchestrator.db")
    def test_cache_hit_skips_llm(self, mock_db, mock_cache, _mock_local):
        mock_cache.should_cache_query.return_value = True
        mock_cache.lookup.return_value = "Keshdagi javob"
        result = process_message(1, "Python nima?")
        self.assertEqual(result.text, "Keshdagi javob")
        self.assertEqual(result.source, "cache")


if __name__ == "__main__":
    unittest.main()
