"""Yurnalik (hygiene) test'lari: ikki nusxa kafolati va xato shovqini.

Bular "xatolik ko'p berayotgan" qismlarni tuzatish uchun qo'shilgan:
  - core.singleton: Telegram'dagi "Conflict: terminated by other getUpdates"
    xatosi ikki bot ishlaganda chiqadi - endi ikkinchi nusxa qulf tufayli
    ishga tushmaydi.
  - bot.telegram_handler.is_transient_error: tarmoq uzilganda butun
    traceback o'rniga bitta WARNING yoziladi (jurnal shovqini kamayadi).
Hech qanday tarmoq/mikrofon talab qilmaydi.
"""
import asyncio
import sys
import unittest
from unittest.mock import MagicMock

from core import singleton

LOCK_TAG = "pytesthygiene"


class TestSingleton(unittest.TestCase):
    def tearDown(self):
        singleton.release(LOCK_TAG)
        p = singleton._lock_path(LOCK_TAG)
        try:
            if p.exists():
                p.unlink()
        except OSError:
            pass

    def test_acquire_then_held_and_idempotent(self):
        self.assertTrue(singleton.acquire(LOCK_TAG))
        self.assertTrue(singleton.is_held(LOCK_TAG))
        # Bir jarayon ichida takroriy chaqiruv qulfni buzmaydi.
        self.assertTrue(singleton.acquire(LOCK_TAG))

    def test_second_handle_is_blocked(self):
        """Boshqa 'jarayon' (alohida fayl handle) qulfga kira olmaydi."""
        self.assertTrue(singleton.acquire(LOCK_TAG))
        path = singleton._lock_path(LOCK_TAG)
        self.assertTrue(path.exists(), "qulf fayli yaratilmadi")
        fh = open(path, "a+", encoding="utf-8")
        try:
            if sys.platform == "win32":
                import msvcrt
                fh.seek(0)
                with self.assertRaises(OSError):
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                with self.assertRaises(OSError):
                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            fh.close()

    def test_release_lets_other_handle_in(self):
        self.assertTrue(singleton.acquire(LOCK_TAG))
        singleton.release(LOCK_TAG)
        self.assertFalse(singleton.is_held(LOCK_TAG))
        path = singleton._lock_path(LOCK_TAG)
        fh = open(path, "a+", encoding="utf-8")
        try:
            if sys.platform == "win32":
                import msvcrt
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)  # xato chiqmasligi kerak
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        finally:
            fh.close()

    def test_lock_path_under_memory(self):
        self.assertEqual(singleton._lock_path("x").parent, singleton.LOCK_DIR)
        self.assertEqual(singleton._lock_path("x").name, ".x.lock")


class TestTransientErrorFilter(unittest.TestCase):
    def _handler_mod(self):
        from bot import telegram_handler as th
        return th

    def test_network_errors_are_transient(self):
        from telegram.error import Conflict, NetworkError, RetryAfter, TimedOut
        th = self._handler_mod()
        for err in (NetworkError("no route"), TimedOut("timeout"),
                    Conflict("terminated by other getUpdates"),
                    RetryAfter("too many")):
            self.assertTrue(th.is_transient_error(err), f"{type(err).__name__} transient bo'lsin")

    def test_real_bugs_are_not_transient(self):
        th = self._handler_mod()
        for err in (ValueError("bodd"), KeyError("x"), RuntimeError("hub"), None):
            self.assertFalse(th.is_transient_error(err))

    def test_bad_request_is_not_transient(self):
        """BadRequest NetworkError'dan meros oladi, lekin tarmoq xatosi emas."""
        from telegram.error import BadRequest
        th = self._handler_mod()
        self.assertFalse(
            th.is_transient_error(BadRequest("Can't parse entities"))
        )

    def test_model_label_has_no_markdown_underscore(self):
        """Yuna_backend nomi Markdown xabarini buzmasligi kerak."""
        th = self._handler_mod()
        original = th.config.active_provider
        try:
            th.config.active_provider = "yuna_backend"
            label = th._model_label()
        finally:
            th.config.active_provider = original
        head = label.split("(", 1)[0]
        self.assertNotIn("_", head, label)

    def test_httpx_transport_error_is_transient(self):
        th = self._handler_mod()
        try:
            import httpx
        except ImportError:
            self.skipTest("httpx o'rnatilmagan")
        self.assertTrue(th.is_transient_error(httpx.ReadError("boom")))

    def test_handler_logs_warning_not_exception_for_transient(self):
        th = self._handler_mod()
        from telegram.error import NetworkError
        th._last_transient_at = 0.0
        ctx = MagicMock()
        ctx.error = NetworkError("getaddrinfo failed")
        with self.assertLogs("bot.telegram_handler", level="WARNING") as cap:
            asyncio.run(th.error_handler(None, ctx))
        self.assertEqual(len(cap.output), 1, f"bitta qator bo'lsin: {cap.output}")
        self.assertIn("Aloqa uzildi", cap.output[0])
        self.assertNotIn("Traceback", cap.output[0])

    def test_handler_rate_limits_repeated_transient(self):
        th = self._handler_mod()
        from telegram.error import NetworkError
        th._last_transient_at = 0.0
        ctx = MagicMock()
        ctx.error = NetworkError("wifi yo'q")
        with self.assertLogs("bot.telegram_handler", level="WARNING") as cap:
            asyncio.run(th.error_handler(None, ctx))     # birinchi yoziladi
            asyncio.run(th.error_handler(None, ctx))     # 60s ichida - jim
        self.assertEqual(len(cap.output), 1, f"takror yozilmasin: {cap.output}")

    def test_handler_still_traces_real_bug(self):
        th = self._handler_mod()
        ctx = MagicMock()
        ctx.error = ValueError("ichki xato")
        update = MagicMock()
        update.effective_message = None
        with self.assertLogs("bot.telegram_handler", level="ERROR") as cap:
            asyncio.run(th.error_handler(update, ctx))
        self.assertIn("Kutilmagan xato yuz berdi", cap.output[0])


class TestMainHubGuard(unittest.TestCase):
    def test_run_hub_refuses_second_instance(self):
        """main._run_hub() qulf band bo'lsa hech narsa ochmasligi kerak."""
        import importlib
        main = importlib.import_module("main")
        orig = singleton.acquire

        def fake_acquire(tag="bot"):
            return False
        singleton.acquire = fake_acquire
        try:
            with self.assertLogs(level="WARNING") as cap:
                main._run_hub()
        finally:
            singleton.acquire = orig
        self.assertTrue(any(".bot.lock" in line for line in cap.output),
                        f"ogohlantirish kutildi: {cap.output}")


if __name__ == "__main__":
    unittest.main()
