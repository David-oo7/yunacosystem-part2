"""Log tozalash va xato turini aniqlash testlari (tarmoqsiz)."""
import unittest

from cloud import log_sanitizer


class ScrubTestCase(unittest.TestCase):
    def test_api_keys_are_removed(self):
        text = (
            "key=AIzaSyA1234567890abcdefghijklmnop "
            "token=sk-abcdefghijklmnopqrstuvwxyz "
            "groq=gsk_abcdefghijklmnopqrstuvwxyz"
        )
        out = log_sanitizer.scrub(text)
        self.assertNotIn("AIza", out)
        self.assertNotIn("sk-abc", out)
        self.assertNotIn("gsk_", out)

    def test_phone_and_card_are_removed(self):
        out = log_sanitizer.scrub("tel +998 90 123 45 67 karta 8600 1234 5678 9012")
        self.assertNotIn("998", out)
        self.assertNotIn("8600", out)

    def test_bearer_and_password(self):
        out = log_sanitizer.scrub("Authorization: Bearer abcdef1234567890 password=hunter2")
        self.assertNotIn("abcdef1234567890", out)
        self.assertNotIn("hunter2", out)

    def test_hex_secret(self):
        out = log_sanitizer.scrub("SESSION_ENCRYPTION_KEY=" + "a1b2" * 12)
        self.assertNotIn("a1b2a1b2", out)


class ExcerptTestCase(unittest.TestCase):
    def test_only_important_lines(self):
        text = "INFO started\nINFO job\nERROR boom\nINFO done"
        out = log_sanitizer.excerpt(text)
        self.assertIn("ERROR boom", out)
        self.assertNotIn("INFO job", out)

    def test_limit(self):
        text = "\n".join(f"ERROR line {i}" for i in range(500))
        out = log_sanitizer.excerpt(text, limit=10)
        self.assertEqual(len(out.splitlines()), 10)

    def test_secrets_removed_from_excerpt(self):
        out = log_sanitizer.excerpt("ERROR bad key AIzaSyA1234567890abcdefghijklmnop")
        self.assertNotIn("AIza", out)


class ClassifyTestCase(unittest.TestCase):
    def test_conflict(self):
        info = log_sanitizer.classify("Telegram Conflict: terminated by other getUpdates")
        self.assertEqual(info["kind"], "conflict")

    def test_auth(self):
        self.assertEqual(log_sanitizer.classify("HTTP 402 Payment Required")["kind"], "auth")
        self.assertEqual(log_sanitizer.classify("401 Unauthorized")["kind"], "auth")

    def test_module(self):
        info = log_sanitizer.classify("ModuleNotFoundError: No module named 'rapidfuzz'")
        self.assertEqual(info["kind"], "module")

    def test_build_and_memory_and_code(self):
        self.assertEqual(log_sanitizer.classify("build failed: pip error")["kind"], "build")
        self.assertEqual(log_sanitizer.classify("Killed: Out of memory")["kind"], "memory")
        self.assertEqual(log_sanitizer.classify("Traceback (most recent call last):")["kind"], "code")

    def test_network_and_unknown(self):
        self.assertEqual(log_sanitizer.classify("connect timeout")["kind"], "network")
        self.assertEqual(log_sanitizer.classify("hammasi joyida")["kind"], "unknown")


if __name__ == "__main__":
    unittest.main()
