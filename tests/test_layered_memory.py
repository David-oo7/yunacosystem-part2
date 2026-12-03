"""
Tests for YUNA Daily Memory & Monthly Memory System:
1. Daily Memory yangi kun uchun yaratilishi (Asia/Tashkent)
2. Muhim suhbatlar yozilishi, takrorsiz saqlash, maxfiy ma'lumotlarni bloklash
3. Kunlik xotiradan oylik mazmun yaratilishi
4. Oylik xotiraning bir necha kun davomida yangilanishi (oldingi kunlar saqlanishi)
5. 24 soatdan keyin kunlik xotiraning tozalanishi
6. Cron / AI muvaffaqiyatsiz bo'lganda ma'lumotlar saqlanishi va qayta urinish
7. Idempotency: bir kunlik xotira 2 marta qo'shilmasligi
8. Turli foydalanuvchilarning xotiralari aralashmasligi
9. Cloud mode (OpenRouter/Android) va Orchestrator xotiradan foydalanishi
10. Vercel Cron endpoint autentifikatsiyasi va memory CRUD endpointlari
"""
from datetime import datetime, timedelta
import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from core.config import config
from memory import layered_memory
from providers.base import LLMResponse
from server.app import create_app


class TestLayeredMemory(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._orig_db = config.db_path
        config._data = {**config._data, "db_path": os.path.join(self._tmp.name, "test_layered.db")}
        # Testlarda Postgres env bo'lsa ham lokal SQLite bilan deterministik ishlaymiz
        self._env_patch = patch.dict(os.environ, {"DATABASE_URL": "", "POSTGRES_URL": "", "NEON_DATABASE_URL": ""})
        self._env_patch.start()
        layered_memory.ensure_schema()

    def tearDown(self):
        self._env_patch.stop()
        config._data = {**config._data, "db_path": self._orig_db}
        self._tmp.cleanup()

    def test_1_daily_memory_created_with_tashkent_date(self):
        # 2026-12-03 21:15 UTC = 2026-12-04 02:15 Asia/Tashkent
        utc_dt = datetime.fromisoformat("2026-12-03T21:15:00+00:00")
        rec = layered_memory.record_conversation_turn(
            101,
            "Ertaga soat 10:00 da YUNA loyihasi bo'yicha uchrashuv bor.",
            now=utc_dt,
        )
        self.assertIsNotNone(rec)
        self.assertEqual(rec["memory_date"], "2026-12-04")
        self.assertIn("[02:15]", rec["content"])

        got = layered_memory.get_daily_memory(101, "2026-12-04", now=utc_dt)
        self.assertIsNotNone(got)
        self.assertIn("uchrashuv", got["content"])

    def test_2_filters_trivial_sensitive_and_deduplicates(self):
        now = datetime.fromisoformat("2026-12-03T14:00:00+05:00")
        # Oddiy salomlashuv yozilmaydi
        self.assertIsNone(layered_memory.record_conversation_turn(101, "Salom!", now=now))
        # Maxfiy kalit yozilmaydi
        self.assertIsNone(
            layered_memory.record_conversation_turn(
                101, "Mening api_key=sk-secret1234567890123456 eslab qol", now=now
            )
        )
        # Muhim gap yoziladi, takrori esa qo'shilmaydi
        layered_memory.record_conversation_turn(
            101, "Bugun Neon PostgreSQL migratsiyasini tugatishim kerak.", now=now
        )
        layered_memory.record_conversation_turn(
            101, "Bugun Neon PostgreSQL migratsiyasini tugatishim kerak.", now=now + timedelta(minutes=5)
        )
        daily = layered_memory.get_daily_memory(101, "2026-12-03", now=now)
        self.assertEqual(len(daily["content"].splitlines()), 1)

    def test_3_and_4_monthly_rollup_accumulates_across_days(self):
        d1 = datetime.fromisoformat("2026-12-01T18:00:00+05:00")
        d2 = datetime.fromisoformat("2026-12-02T19:00:00+05:00")
        layered_memory.append_daily_memory(101, "YUNA xotira tizimi arxitekturasi tuzildi.", now=d1)
        layered_memory.append_daily_memory(101, "Vercel Cron endpointi himoyalandi.", now=d2)

        def fake_llm(existing, daily, year, month, m_date):
            if not existing:
                return f"{year}-yil dekabr: {daily}"
            return f"{existing} Shuningdek ({m_date}): {daily}"

        r1 = layered_memory.summarize_daily_to_monthly(101, "2026-12-01", llm_fn=fake_llm, now=d1)
        r2 = layered_memory.summarize_daily_to_monthly(101, "2026-12-02", llm_fn=fake_llm, now=d2)
        self.assertEqual(r1["status"], "summarized")
        self.assertEqual(r2["status"], "summarized")

        monthly = layered_memory.get_monthly_memory(101, 2026, 12)
        self.assertIn("arxitekturasi", monthly["summary"])
        self.assertIn("Vercel Cron", monthly["summary"])

    def test_5_cleanup_after_24_hours(self):
        d1 = datetime.fromisoformat("2026-12-01T10:00:00+05:00")
        layered_memory.append_daily_memory(101, "Yangi reja tuzildi.", now=d1)

        # 25 soat o'tgach rollup + cleanup
        later = d1 + timedelta(hours=25)
        res = layered_memory.rollup_and_cleanup(
            llm_fn=lambda ex, dy, y, m, md: f"{y}-yil dekabr: {dy}",
            now=later,
        )
        self.assertEqual(res["summarized"], 1)
        self.assertEqual(res["cleaned"], 1)
        self.assertIsNone(layered_memory.get_daily_memory(101, "2026-12-01", include_expired=True))

    def test_6_failed_rollup_preserves_daily_memory_and_retries(self):
        d1 = datetime.fromisoformat("2026-12-01T10:00:00+05:00")
        layered_memory.append_daily_memory(101, "Muhim qaror: SQLite fallback saqlanadi.", now=d1)
        later = d1 + timedelta(hours=25)

        def broken_llm(*_args):
            raise RuntimeError("AI timeout")

        res_fail = layered_memory.rollup_and_cleanup(llm_fn=broken_llm, now=later)
        self.assertEqual(res_fail["failed"], 1)
        self.assertEqual(res_fail["cleaned"], 0)
        # Kunlik xotira o'chirilmagan bo'lishi shart!
        still_there = layered_memory.get_daily_memory(101, "2026-12-01", include_expired=True)
        self.assertIsNotNone(still_there)
        self.assertEqual(still_there["summary_status"], "failed")

        # Qayta urinishda muvaffaqiyatli yakunlanadi
        res_ok = layered_memory.rollup_and_cleanup(
            llm_fn=lambda ex, dy, y, m, md: "2026-yil dekabr: SQLite fallback qarori.",
            now=later,
        )
        self.assertEqual(res_ok["summarized"], 1)
        self.assertEqual(res_ok["cleaned"], 1)

    def test_7_idempotency_prevents_double_rollup(self):
        d1 = datetime.fromisoformat("2026-12-01T10:00:00+05:00")
        layered_memory.append_daily_memory(101, "Loyiha boshlandi.", now=d1)
        calls = {"n": 0}

        def counting_llm(ex, dy, y, m, md):
            calls["n"] += 1
            return "2026-yil dekabr: Loyiha boshlandi."

        first = layered_memory.summarize_daily_to_monthly(101, "2026-12-01", llm_fn=counting_llm, now=d1)
        second = layered_memory.summarize_daily_to_monthly(101, "2026-12-01", llm_fn=counting_llm, now=d1)
        self.assertEqual(first["status"], "summarized")
        self.assertEqual(second["status"], "already_summarized")
        self.assertEqual(calls["n"], 1)

    def test_8_user_isolation(self):
        now = datetime.fromisoformat("2026-12-03T12:00:00+05:00")
        layered_memory.append_daily_memory(101, "User 101 maxfiy rejasi.", now=now)
        layered_memory.append_daily_memory(202, "User 202 rejasi.", now=now)
        layered_memory.upsert_monthly_memory(101, 2026, 12, "User 101 oylik xotira", now=now)

        ctx_202 = layered_memory.build_memory_context(202, "Bu oy nimalar qildik?", now=now)
        self.assertIn("User 202 rejasi", ctx_202)
        self.assertNotIn("User 101", ctx_202)

    def test_9_cloud_mode_uses_memory_context_and_records(self):
        now = layered_memory.tashkent_now()
        layered_memory.upsert_monthly_memory(
            555, now.year, now.month, "2026-yil dekabr: YUNA backend Vercelga joylandi.", now=now
        )
        captured = {}

        class FakeProvider:
            def chat(self, messages, tools=None, max_tokens=None):
                captured["messages"] = messages
                return LLMResponse(text="Bu oy YUNA backend Vercelga joylandi.")

        with patch.dict(os.environ, {"YUNA_CLOUD_MODE": "1"}), patch(
            "providers.factory.get_provider", return_value=FakeProvider()
        ):
            from server import service

            res = service.chat(555, "Bu oy qanday ishlarni bajardim?", origin="android")

        self.assertIn("YUNA backend Vercelga joylandi", captured["messages"][0]["content"])
        self.assertIn("Vercelga", res["text"])

    def test_10_cron_and_memory_endpoints_auth(self):
        with patch.dict(
            os.environ,
            {
                "CRON_SECRET": "cron-top-secret",
                "BACKEND_API_KEY": "api-top-secret",
            },
        ), patch.object(config, "allowed_user_ids", [101]):
            app = create_app()
            client = TestClient(app)

            # Ruxsatsiz cron -> 401
            r_unauth = client.get("/api/v1/cron/memory-rollup")
            self.assertEqual(r_unauth.status_code, 401)

            # To'g'ri CRON_SECRET -> 200
            r_ok = client.get(
                "/api/v1/cron/memory-rollup",
                headers={"Authorization": "Bearer cron-top-secret"},
            )
            self.assertEqual(r_ok.status_code, 200)
            self.assertTrue(r_ok.json()["ok"])

            # Memory GET/DELETE endpoints
            layered_memory.append_daily_memory(101, "API orqali tekshiriladigan reja.")
            r_daily = client.get(
                "/api/v1/memory/daily?user_id=101",
                headers={"X-API-Key": "api-top-secret"},
            )
            self.assertEqual(r_daily.status_code, 200)
            self.assertIn("API orqali", r_daily.json()["daily_memory"]["content"])

            today = layered_memory.tashkent_today()
            r_del = client.delete(
                f"/api/v1/memory/daily?user_id=101&date={today}",
                headers={"X-API-Key": "api-top-secret"},
            )
            self.assertEqual(r_del.status_code, 200)
            self.assertTrue(r_del.json()["deleted"])


if __name__ == "__main__":
    unittest.main()
