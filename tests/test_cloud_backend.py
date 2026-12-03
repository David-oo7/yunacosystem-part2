"""memory/cloud.py (Supabase PostgREST backendi) uchun unit test.

Tarmoq YO'Q: `urllib.request.urlopen` sahte (fake) bilan almashtiriladi. Har
bir so'rovning URL/method/header/body'sini yozib olamiz va oldindan belgilangan
JSON javobni qaytaramiz. Shu bilan:
  - db.py `supabase_configured` bo'lganda cloud'ga yo'naltadi;
  - bo'lmaganda lokal sqlite'ga tushadi (fallback).
"""
import json
import tempfile
import unittest
import urllib.request
from pathlib import Path

from core.config import config
from memory import cloud, db

OWNER = "11111111-1111-1111-1111-111111111111"
USER_ID = 111


class _FakeResp:
    def __init__(self, payload):
        self._data = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class CloudBackendTestCase(unittest.TestCase):
    def setUp(self):
        self._orig = (
            config.supabase_url, config.supabase_anon_key,
            config.supabase_service_role, config.ae_owner_uid,
        )
        config.supabase_url = "https://test.supabase.co"
        config.supabase_anon_key = "anon-key"
        config.supabase_service_role = "svc-key"
        config.ae_owner_uid = OWNER
        self.reqs = []
        self.responses = []
        self._real = urllib.request.urlopen

        def fake(req, *a, **k):
            self.reqs.append(req)
            return _FakeResp(self.responses.pop(0))

        urllib.request.urlopen = fake

    def tearDown(self):
        urllib.request.urlopen = self._real
        # config.supabase_* qiymatlarini QAYTARAMIZ - aks holda cloud rejimi
        # keyingi test'larga (masalan hub/mobile sqlite test'lariga) sizib chiqadi.
        (config.supabase_url, config.supabase_anon_key,
         config.supabase_service_role, config.ae_owner_uid) = self._orig

    # ---- yordamchilar ----

    def _last(self):
        req = self.reqs[-1]
        heads = {k.lower(): v for k, v in req.header_items()}
        body = json.loads(req.data.decode()) if req.data else None
        return req.get_method(), req.full_url, heads, body

    # ---- dispatch ----

    def test_configured_true_when_env_present(self):
        self.assertTrue(config.supabase_configured)

    def test_db_routes_to_cloud(self):
        self.responses.append([])  # POST javobi (return=minimal)
        db.add_message(USER_ID, "user", "salom")
        method, url, heads, body = self._last()
        self.assertEqual(method, "POST")
        self.assertIn("/rest/v1/ae_messages", url)
        self.assertEqual(heads.get("apikey"), "svc-key")
        self.assertEqual(heads.get("authorization"), "Bearer svc-key")
        self.assertEqual(body[0]["owner_id"], OWNER)
        self.assertEqual(body[0]["role"], "user")
        self.assertEqual(body[0]["content"], "salom")

    # ---- facts upsert / select / delete ----

    def test_remember_fact_upsert_on_conflict(self):
        self.responses.append([])
        db.remember_fact(USER_ID, "ism", "Yuna")
        method, url, heads, body = self._last()
        self.assertEqual(method, "POST")
        self.assertIn("on_conflict=owner_id%2Ckey", url)
        self.assertIn("merge-duplicates", heads.get("prefer", ""))
        self.assertEqual(body[0]["key"], "ism")

    def test_get_facts_parses_and_filters(self):
        self.responses.append([{"key": "a", "value": "b"}])
        out = db.get_facts(USER_ID)
        self.assertEqual(out, [{"key": "a", "value": "b"}])
        _, url, _, _ = self._last()
        self.assertIn("/rest/v1/ae_facts", url)
        self.assertIn("deleted=eq.false", url)

    def test_forget_fact_returns_bool(self):
        self.responses.append([{"key": "x"}])  # o'chirilgan qator qaytdi
        self.assertTrue(db.forget_fact(USER_ID, "x"))
        self.responses.append([])              # yo'q edi
        self.assertFalse(db.forget_fact(USER_ID, "y"))

    # ---- memories ----

    def test_save_memory_if_new_true_then_false(self):
        self.responses.append([{"id": "u1"}])  # ignore-duplicates -> inserted
        self.assertTrue(db.save_memory_if_new(USER_ID, "yangi xotira", "fact", 4))
        self.responses.append([])              # duplicate -> []
        self.assertFalse(db.save_memory_if_new(USER_ID, "yangi xotira", "fact", 4))

    def test_save_memory_rejects_sensitive(self):
        with self.assertRaisesRegex(ValueError, "Maxfiy"):
            db.save_memory(USER_ID, "Mening API key: gsk_12345678901234567890", "fact")
        self.assertEqual(self.reqs, [])  # cloud'ga so'rov ketmadi

    def test_search_scores_cloud_rows(self):
        rows = [
            {"id": 1, "content": "React TypeScript panel", "category": "project",
             "importance": 5, "created_at": "2026-01-01", "last_used_at": None, "expires_at": None},
            {"id": 2, "content": "Django PostgreSQL", "category": "project",
             "importance": 5, "created_at": "2026-01-02", "last_used_at": None, "expires_at": None},
        ]
        self.responses.append(rows)  # GET _memory_rows javobi
        found = db.search_memories(USER_ID, "React TypeScript", limit=5)
        self.assertEqual(len(found), 1)
        self.assertIn("React", found[0]["content"])
        # _score chiqarib tashlangan
        self.assertNotIn("_score", found[0])

    def test_forget_all_returns_count(self):
        self.responses.append([{"id": 1}, {"id": 2}])
        n = db.forget_all_memories(USER_ID)
        self.assertEqual(n, 2)


class SqliteFallbackTestCase(unittest.TestCase):
    """Supabase sozlanmagan -> db eski sqlite yo'lida qolishi kerak."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._orig_data = dict(config._data)
        self._orig_sb = (config.supabase_url, config.supabase_anon_key,
                         config.supabase_service_role, config.ae_owner_uid)
        config._data["db_path"] = str(Path(self._tmp.name) / "memory.db")
        config.supabase_url = ""
        config.supabase_service_role = ""
        config.supabase_anon_key = ""
        config.ae_owner_uid = ""
        db.init_db()

    def tearDown(self):
        config._data = self._orig_data
        (config.supabase_url, config.supabase_anon_key,
         config.supabase_service_role, config.ae_owner_uid) = self._orig_sb
        self._tmp.cleanup()

    def test_not_configured_uses_sqlite(self):
        self.assertFalse(config.supabase_configured)
        db.save_memory(USER_ID, "Lokal xotira", "fact", 3)
        self.assertEqual(len(db.list_memories(USER_ID)), 1)
        db.remember_fact(USER_ID, "kalit", "qiymat")
        self.assertEqual(db.get_facts(USER_ID), [{"key": "kalit", "value": "qiymat"}])


if __name__ == "__main__":
    unittest.main()
