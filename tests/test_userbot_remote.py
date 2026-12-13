"""Userbot holatini Supabase'da saqlash/tiklash (tarmoqsiz, soxta PostgREST)."""
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.config import config
from userbot import remote_store, store


class UserbotRemoteStoreTestCase(unittest.TestCase):
    def setUp(self):
        # Windows: sqlite WAL fayli ba'zan bir oz ushlanib qoladi — cleanup
        # xatosini o'tkazib yuboramiz (test natijasiga ta'sir qilmaydi).
        self._tmp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._original_data = dict(config._data)
        self._original_key = config.userbot_session_key
        self._original_supabase = (
            config.supabase_url,
            config.supabase_anon_key,
            config.supabase_service_role,
            config.ae_owner_uid,
        )
        config._data["db_path"] = str(Path(self._tmp_dir.name) / "memory.db")
        config.userbot_session_key = "test-session-key"
        config.supabase_url = "https://example.supabase.co"
        config.supabase_anon_key = ""
        config.supabase_service_role = "service-role-key"
        config.ae_owner_uid = "owner-uid"
        store.init_db()
        # Soxta PostgREST: xotiradagi jadval.
        self.rows: dict[int, str] = {}
        patcher = mock.patch.object(remote_store, "_request", side_effect=self._fake_request)
        self._request_patcher = patcher.start()
        self.addCleanup(patcher.stop)
        self._env_patcher = mock.patch.dict(
            os.environ, {"USERBOT_REMOTE_STORE": "1"}, clear=False
        )
        self._env_patcher.start()
        self.addCleanup(self._env_patcher.stop)

    def tearDown(self):
        config._data = self._original_data
        config.userbot_session_key = self._original_key
        (
            config.supabase_url,
            config.supabase_anon_key,
            config.supabase_service_role,
            config.ae_owner_uid,
        ) = self._original_supabase
        self._tmp_dir.cleanup()

    def _fake_request(self, method, params=None, body=None, prefer=None):
        params = params or {}
        if method == "POST":
            owner = int(body[0]["owner_id"])
            self.rows[owner] = body[0]["payload"]
            return []
        if method == "GET":
            owner = int(str(params["owner_id"]).split("eq.")[1])
            return [{"payload": self.rows[owner]}] if owner in self.rows else []
        if method == "DELETE":
            owner = int(str(params["owner_id"]).split("eq.")[1])
            self.rows.pop(owner, None)
            return []
        raise AssertionError(f"kutilmagan metod: {method}")

    def _wipe_local_db(self):
        conn = sqlite3.connect(config.db_path)
        try:
            for table in (
                "userbot_chat_state",
                "userbot_chat_rules",
                "userbot_settings",
                "userbot_accounts",
            ):
                conn.execute(f"DELETE FROM {table}")
            conn.commit()
        finally:
            conn.close()

    def test_enabled_requires_flag(self):
        self.assertTrue(remote_store.enabled())
        with mock.patch.dict(os.environ, {"USERBOT_REMOTE_STORE": "0"}, clear=False):
            self.assertFalse(remote_store.enabled())

    def test_snapshot_payload_is_encrypted(self):
        store.save_account(7, "+998901112233", "SESSION-PLAIN-TEXT", "yuna")
        self.assertTrue(remote_store.save(7))
        payload = self.rows[7]
        self.assertNotIn("SESSION-PLAIN-TEXT", payload)
        self.assertNotIn("998901112233", payload)

    def test_save_and_restore_roundtrip(self):
        account_id = store.save_account(7, "+998901112233", "SESSION-PLAIN-TEXT", "yuna")
        store.update_settings(account_id, replies_enabled=False, pause_minutes_after_my_reply=5)
        store.set_rule(account_id, 555, "deny")
        self.assertTrue(remote_store.save(7))

        self._wipe_local_db()
        self.assertIsNone(store.get_account_public(7))

        self.assertTrue(remote_store.restore(7))
        account = store.get_account(7)
        self.assertEqual(account["session"], "SESSION-PLAIN-TEXT")
        self.assertEqual(account["phone"], "+998901112233")
        settings = store.get_settings(int(account["id"]))
        self.assertFalse(settings["replies_enabled"])
        self.assertEqual(settings["pause_minutes_after_my_reply"], 5)
        self.assertEqual(store.list_rules(int(account["id"])), {555: "deny"})

    def test_restore_keeps_existing_local_account(self):
        store.save_account(7, "+998901112233", "LOCAL-SESSION", "yuna")
        self.rows[7] = remote_store.store.encrypt(
            '{"version": 1, "account": {"session_enc": "x"}}'
        )
        self.assertFalse(remote_store.restore(7))
        self.assertEqual(store.get_account(7)["session"], "LOCAL-SESSION")

    def test_logout_clears_remote_snapshot(self):
        store.save_account(7, "+998901112233", "SESSION-PLAIN-TEXT", "yuna")
        remote_store.save(7)
        self.assertIn(7, self.rows)
        store.delete_account(7)
        self.assertNotIn(7, self.rows)
        self.assertIsNone(store.get_account_public(7))


if __name__ == "__main__":
    unittest.main()
