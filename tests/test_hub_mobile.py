"""Mobil (telefon) - Hub integratsiya testi (localhost TCP).

Haqiqiy Hub server'ini ochamiz va sun'iy mobil mijoz bilan protokol oqimlarini
tekshiramiz:
  - HELLO(role=mobile) -> HELLO_ACK
  - CHAT_REQ -> (orchestrator mock) -> CHAT_RESP
  - FILE_UPLOAD -> FILE_ACK (fayl incoming papkaga tushadi)
  - CONFIRM -> (confirm_action mock) -> CHAT_RESP
  - telefon boshqaruvi (mobile_* tool'lari) OLIB TASHLANGANINI tekshirish
  - ruxsat etilmagan foydalanuvchi rad etiladi
LLM chaqiruvlari mock orqali almashtiriladi (tarmoq talab qilmaydi).
"""
import base64
import json
import os
import socket
import struct
import tempfile
import threading
import time
import unittest
from dataclasses import dataclass, field
from pathlib import Path

from core.config import config
from net import protocol
from net.hub_server import Hub

TEST_TOKEN = "unit-test-mobile-xyz"
USER_ID = 111


def _send_msg(sock: socket.socket, obj: dict) -> None:
    payload = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    sock.sendall(struct.pack(">I", len(payload)) + payload)


def _recv_msg(sock: socket.socket) -> dict | None:
    header = _recv_exact(sock, 4)
    if header is None:
        return None
    (length,) = struct.unpack(">I", header)
    if length > protocol.MAX_FRAME_BYTES:
        raise ValueError("freym juda katta")
    body = _recv_exact(sock, length)
    if body is None:
        return None
    return json.loads(body.decode("utf-8"))


def _recv_exact(sock: socket.socket, n: int) -> bytes | None:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            return None
        buf.extend(chunk)
    return bytes(buf)


@dataclass
class FakeResult:
    text: str
    needs_confirmation: dict | None = None
    files: list = field(default_factory=list)


class HubMobileTestCase(unittest.TestCase):
    def setUp(self):
        self._orig_token = config.agent_token
        self._orig_allowed = set(config.allowed_user_ids)
        self._orig_data = dict(config._data)
        self._tmp_dir = tempfile.TemporaryDirectory()
        config._data["db_path"] = str(Path(self._tmp_dir.name) / "memory.db")
        config.agent_token = TEST_TOKEN
        config.allowed_user_ids = {USER_ID}
        from memory import db
        db.init_db()
        self._cleanup_msgs = []

    def tearDown(self):
        config.agent_token = self._orig_token
        config.allowed_user_ids = self._orig_allowed
        config._data.clear()
        config._data.update(self._orig_data)
        self._tmp_dir.cleanup()
        for path in self._cleanup_msgs:
            try:
                os.remove(path)
            except OSError:
                pass

    def _connect_mobile(self, port, *, user_id=USER_ID, device_id="android-test"):
        sock = socket.create_connection(("127.0.0.1", port), timeout=15)
        sock.settimeout(15)
        _send_msg(sock, {
            "kind": protocol.KIND_HELLO, "token": TEST_TOKEN,
            "device_id": device_id, "name": "TestPhone",
            "role": "mobile", "user_id": user_id,
        })
        ack = _recv_msg(sock)
        self.assertIsNotNone(ack)
        self.assertEqual(ack.get("kind"), protocol.KIND_HELLO_ACK)
        self.assertTrue(ack.get("ok"), f"HELLO_ACK ok emas: {ack}")
        return sock

    # ---- 1. CHAT_REQ -> CHAT_RESP ----
    def test_mobile_chat_roundtrip(self):
        from core import orchestrator
        orig = orchestrator.process_message
        orchestrator.process_message = lambda uid, text, origin="telegram": FakeResult(
            text=f"[{origin}] javob: {text}"
        )
        hub = Hub(host="127.0.0.1", port=0)
        hub.start_in_thread()
        try:
            sock = self._connect_mobile(hub.bound_port)
            try:
                _send_msg(sock, {
                    "kind": protocol.KIND_CHAT_REQ, "req_id": "c1",
                    "text": "salom", "user_id": USER_ID,
                })
                resp = _recv_msg(sock)
                self.assertEqual(resp.get("kind"), protocol.KIND_CHAT_RESP)
                self.assertEqual(resp.get("req_id"), "c1")
                self.assertEqual(resp.get("result"), "[mobile] javob: salom")
            finally:
                sock.close()
        finally:
            orchestrator.process_message = orig
            hub.stop()

    # ---- 2. FILE_UPLOAD -> FILE_ACK ----
    def test_mobile_file_upload(self):
        hub = Hub(host="127.0.0.1", port=0)
        hub.start_in_thread()
        try:
            sock = self._connect_mobile(hub.bound_port)
            try:
                data = "mobil fayl mazmuni".encode("utf-8")
                _send_msg(sock, {
                    "kind": protocol.KIND_FILE_UPLOAD, "req_id": "f1",
                    "name": "test_upload.txt",
                    "b64": base64.b64encode(data).decode("ascii"),
                })
                ack = _recv_msg(sock)
                self.assertEqual(ack.get("kind"), protocol.KIND_FILE_ACK)
                self.assertTrue(ack.get("ok"), f"FILE_ACK ok emas: {ack}")
                path = ack.get("path") or ""
                self.assertTrue(os.path.exists(path), f"fayl yo'q: {path}")
                with open(path, "rb") as f:
                    self.assertEqual(f.read(), data)
                self._cleanup_msgs.append(path)
            finally:
                sock.close()
        finally:
            hub.stop()

    # ---- 3. CONFIRM -> confirm_action ----
    def test_mobile_confirm(self):
        from core import orchestrator
        orig = orchestrator.confirm_action
        orchestrator.confirm_action = lambda uid, cid, approved: f"confirm {cid} -> {approved}"
        hub = Hub(host="127.0.0.1", port=0)
        hub.start_in_thread()
        try:
            sock = self._connect_mobile(hub.bound_port)
            try:
                _send_msg(sock, {
                    "kind": protocol.KIND_CONFIRM, "req_id": "k1",
                    "confirmation_id": "abc", "approved": True, "user_id": USER_ID,
                })
                resp = _recv_msg(sock)
                self.assertEqual(resp.get("kind"), protocol.KIND_CHAT_RESP)
                self.assertIn("confirm abc -> True", resp.get("result", ""))
            finally:
                sock.close()
        finally:
            orchestrator.confirm_action = orig
            hub.stop()

    # ---- 4. Ruxsat etilmagan foydalanuvchi rad etiladi ----
    def test_mobile_reject_unauthorized_user(self):
        hub = Hub(host="127.0.0.1", port=0)
        hub.start_in_thread()
        try:
            sock = self._connect_mobile(hub.bound_port, user_id=USER_ID)
            try:
                # user_id=999 ruxsat ro'yxatida yo'q
                _send_msg(sock, {
                    "kind": protocol.KIND_CHAT_REQ, "req_id": "u1",
                    "text": "hi", "user_id": 999,
                })
                resp = _recv_msg(sock)
                self.assertEqual(resp.get("kind"), protocol.KIND_CHAT_RESP)
                self.assertIn("Ruxsat etilmagan", resp.get("result", ""))
            finally:
                sock.close()
        finally:
            hub.stop()

    # ---- 5. Telefon boshqaruvi olib tashlandi: mobile_* hech qayerda yo'q ----
    def test_mobile_control_tools_removed(self):
        from core import tools_registry, orchestrator
        names = {t["function"]["name"] for t in tools_registry.TOOLS_SCHEMA}
        self.assertFalse(any(n.startswith("mobile_") for n in names))
        self.assertFalse(any(n.startswith("mobile_") for n in tools_registry.DISPATCH))
        self.assertFalse(any(n.startswith("mobile_") for n in orchestrator._TOOL_BY_NAME))
        self.assertFalse(hasattr(tools_registry, "MOBILE_TOOLS"))
        self.assertFalse(hasattr(protocol, "KIND_MOBILE_TOOL_REQ"))
        self.assertFalse(hasattr(protocol, "KIND_MOBILE_TOOL_RESP"))
        self.assertFalse(hasattr(Hub, "dispatch_mobile"))
        self.assertFalse(hasattr(orchestrator, "_MOBILE_CONTROL_PROMPT"))


    # ---- 7. LAPTOP_CMD: oddiy laptop buyrug'i to'g'ridan-to'g'ri bajariladi ----
    def test_mobile_laptop_cmd_executes(self):
        hub = Hub(host="127.0.0.1", port=0)
        hub.start_in_thread()
        try:
            sock = self._connect_mobile(hub.bound_port)
            try:
                _send_msg(sock, {
                    "kind": protocol.KIND_LAPTOP_CMD, "req_id": "L1",
                    "name": "get_system_stats", "arguments": {}, "user_id": USER_ID,
                })
                resp = _recv_msg(sock)
                self.assertEqual(resp.get("kind"), protocol.KIND_LAPTOP_CMD_RESP)
                self.assertEqual(resp.get("req_id"), "L1")
                self.assertTrue(str(resp.get("result", "")).strip(), "natija bo'sh")
            finally:
                sock.close()
        finally:
            hub.stop()

    # ---- 8. LAPTOP_CMD: oq ro'yxatdan tashqaridagi nom rad etiladi ----
    def test_mobile_laptop_cmd_rejects_not_allowed(self):
        hub = Hub(host="127.0.0.1", port=0)
        hub.start_in_thread()
        try:
            sock = self._connect_mobile(hub.bound_port)
            try:
                _send_msg(sock, {
                    "kind": protocol.KIND_LAPTOP_CMD, "req_id": "L2",
                    "name": "delete_file", "arguments": {"path": "x"}, "user_id": USER_ID,
                })
                resp = _recv_msg(sock)
                self.assertEqual(resp.get("kind"), protocol.KIND_LAPTOP_CMD_RESP)
                self.assertIn("Rad etildi", resp.get("result", ""))
            finally:
                sock.close()
        finally:
            hub.stop()


    # ---- 9. MEM_PUSH -> MEM_PULL: uzoq muddatli xotira sinxroni ----
    def test_mem_push_then_pull(self):
        hub = Hub(host="127.0.0.1", port=0)
        hub.start_in_thread()
        try:
            sock = self._connect_mobile(hub.bound_port)
            try:
                _send_msg(sock, {
                    "kind": protocol.KIND_MEM_PUSH, "req_id": "p1", "user_id": USER_ID,
                    "memories": [
                        {"content": "sevini rangi ko'k", "category": "preference", "importance": 4},
                        {"content": " API key: sk-abcdefghij123456 yashirin", "category": "other", "importance": 5},
                    ],
                    "facts": [{"key": "ism", "value": "David"}],
                })
                ack = _recv_msg(sock)
                self.assertEqual(ack.get("kind"), protocol.KIND_SYNC_ACK)
                self.assertTrue(ack.get("ok"), f"MEM_PUSH ok emas: {ack}")
                # Faqat xavfsiz bitta saqlanadi (ikkinchisi sezgir -> skip) => saved==1.
                self.assertEqual(ack.get("saved"), 1)
                # Endi tortib olamiz.
                _send_msg(sock, {"kind": protocol.KIND_MEM_PULL, "req_id": "g1", "user_id": USER_ID})
                pull = _recv_msg(sock)
                self.assertEqual(pull.get("kind"), protocol.KIND_SYNC_ACK)
                self.assertTrue(pull.get("ok"), f"MEM_PULL ok emas: {pull}")
                contents = {m["content"] for m in pull.get("memories", [])}
                self.assertIn("sevini rangi ko'k", contents)
                facts = {f["key"]: f["value"] for f in pull.get("facts", [])}
                self.assertEqual(facts.get("ism"), "David")
            finally:
                sock.close()
        finally:
            hub.stop()

    # ---- 10. MEM_PUSH: xuddi shu matn takrorlanmasin (dedupe) ----
    def test_mem_push_dedup(self):
        hub = Hub(host="127.0.0.1", port=0)
        hub.start_in_thread()
        try:
            sock = self._connect_mobile(hub.bound_port)
            try:
                payload = {
                    "kind": protocol.KIND_MEM_PUSH, "req_id": "d1", "user_id": USER_ID,
                    "memories": [{"content": "bir xil yozuv", "category": "other", "importance": 3}],
                }
                _send_msg(sock, payload)
                self.assertTrue(_recv_msg(sock).get("ok"))
                # Ikchi marta - saved 0 bo'lishi kerak (duplikat).
                _send_msg(sock, dict(payload, req_id="d2"))
                ack2 = _recv_msg(sock)
                self.assertTrue(ack2.get("ok"))
                self.assertEqual(ack2.get("saved"), 0)
            finally:
                sock.close()
        finally:
            hub.stop()

    # ---- 11. MEM_PUSH: ruxsat etilmagan foydalanuvchi rad etiladi ----
    def test_mem_push_rejects_unauthorized(self):
        hub = Hub(host="127.0.0.1", port=0)
        hub.start_in_thread()
        try:
            sock = self._connect_mobile(hub.bound_port)
            try:
                _send_msg(sock, {
                    "kind": protocol.KIND_MEM_PUSH, "req_id": "x1", "user_id": 999,
                    "memories": [{"content": "noto'g'ri", "category": "other", "importance": 3}],
                })
                ack = _recv_msg(sock)
                self.assertEqual(ack.get("kind"), protocol.KIND_SYNC_ACK)
                self.assertFalse(ack.get("ok", True))
            finally:
                sock.close()
        finally:
            hub.stop()

    # ---- 12. CONV_PUSH: suhbat xabarlari server tarixiga qo'shiladi ----
    def test_conv_push_appends_history(self):
        hub = Hub(host="127.0.0.1", port=0)
        hub.start_in_thread()
        try:
            sock = self._connect_mobile(hub.bound_port)
            try:
                _send_msg(sock, {
                    "kind": protocol.KIND_CONV_PUSH, "req_id": "h1", "user_id": USER_ID,
                    "messages": [
                        {"role": "user", "content": "salom Yuna"},
                        {"role": "assistant", "content": "Assalomu alaykum"},
                    ],
                })
                ack = _recv_msg(sock)
                self.assertEqual(ack.get("kind"), protocol.KIND_SYNC_ACK)
                self.assertTrue(ack.get("ok"), f"CONV_PUSH ok emas: {ack}")
                self.assertEqual(ack.get("added"), 2)
                from memory import db
                hist = db.get_history(USER_ID, 10)
                self.assertEqual([h["content"] for h in hist], ["salom Yuna", "Assalomu alaykum"])
            finally:
                sock.close()
        finally:
            hub.stop()

    # ---- 13. SETTINGS_PUSH -> SETTINGS_PULL: pref sinxroni (facts namespace) ----
    def test_settings_push_pull(self):
        hub = Hub(host="127.0.0.1", port=0)
        hub.start_in_thread()
        try:
            sock = self._connect_mobile(hub.bound_port)
            try:
                _send_msg(sock, {
                    "kind": protocol.KIND_SETTINGS_PUSH, "req_id": "s1", "user_id": USER_ID,
                    "settings": {"character": "mehribon", "appLanguage": "uz"},
                })
                ack = _recv_msg(sock)
                self.assertEqual(ack.get("kind"), protocol.KIND_SYNC_ACK)
                self.assertTrue(ack.get("ok"), f"SETTINGS_PUSH ok emas: {ack}")
                _send_msg(sock, {"kind": protocol.KIND_SETTINGS_PULL, "req_id": "s2", "user_id": USER_ID})
                pull = _recv_msg(sock)
                self.assertTrue(pull.get("ok"), f"SETTINGS_PULL ok emas: {pull}")
                self.assertEqual(pull.get("settings", {}).get("character"), "mehribon")
            finally:
                sock.close()
        finally:
            hub.stop()

    # ---- 12. Xavfsizlik (P7): qurilma revoke -> keyingi HELLO rad etiladi ----
    def _raw_hello(self, port, device_id):
        sock = socket.create_connection(("127.0.0.1", port), timeout=15)
        sock.settimeout(15)
        _send_msg(sock, {
            "kind": protocol.KIND_HELLO, "token": TEST_TOKEN,
            "device_id": device_id, "name": "TestPhone",
            "role": "mobile", "user_id": USER_ID,
        })
        ack = _recv_msg(sock)
        return sock, ack

    def test_security_revoke_blocks_connect(self):
        from net import security
        hub = Hub(host="127.0.0.1", port=0)
        hub.start_in_thread()
        try:
            # Birinchi ulanish muvaffaqiyatli - qurilma paired bo'ladi.
            sock, ack = self._raw_hello(hub.bound_port, "android-rev")
            self.assertTrue(ack.get("ok"), f"dastlabki HELLO rad etildi: {ack}")
            sock.close()
            # Paired ro'yxatida ko'rinadi.
            paired_ids = [d["device_id"] for d in hub.list_paired_devices()]
            self.assertIn("android-rev", paired_ids)
            # Revoke qilamiz.
            msg = hub.revoke_device("android-rev")
            self.assertIn("Bekor qilindi", msg)
            self.assertTrue(security.is_revoked("android-rev"))
            # Qayta ulanish rad etilishi kerak.
            sock2, ack2 = self._raw_hello(hub.bound_port, "android-rev")
            self.assertFalse(ack2.get("ok"), f"revoke'dan keyin ruxsat berildi: {ack2}")
            sock2.close()
            # SECURITY_LOG'da voqealar bo'lishi kerak.
            logs = "\n".join(hub.security_log(200))
            self.assertIn("DEVICE_REVOKED", logs)
            self.assertIn("CONNECT", logs)
            # Qayta ruxsat - ulanish yana ishlaydi.
            hub.approve_device("android-rev")
            sock3, ack3 = self._raw_hello(hub.bound_port, "android-rev")
            self.assertTrue(ack3.get("ok"), f"approve'dan keyin rad etildi: {ack3}")
            sock3.close()
        finally:
            hub.stop()

    # ---- 13. net.security registry unit (fayl asosida) ----
    def test_security_registry_unit(self):
        from net import security
        self.assertFalse(security.is_revoked("unit-dev"))
        security.register_device("unit-dev", "UnitPhone", "mobile")
        ids = [d["device_id"] for d in security.list_paired()]
        self.assertIn("unit-dev", ids)
        self.assertTrue(security.revoke_device("unit-dev"))
        self.assertTrue(security.is_revoked("unit-dev"))
        self.assertFalse(security.revoke_device("unit-dev"))  # allaqachon bekor
        self.assertTrue(security.approve_device("unit-dev"))
        self.assertFalse(security.is_revoked("unit-dev"))
        security.log_event("UNIT_EVENT", "detail-x")
        self.assertIn("UNIT_EVENT", "\n".join(security.recent_logs(50)))


if __name__ == "__main__":
    unittest.main()
