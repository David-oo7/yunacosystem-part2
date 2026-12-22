"""
Tests for the unified backend server:
- health/info endpoints
- API key auth and user scoping
- chat endpoint (service mocked, no LLM/network)
- WebSocket chat (local engine, no LLM)
- cloud mode local-engine answer via service.chat
- Telegram webhook secret protection
"""
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from core.config import config
from server import service
from server.app import app


class ServerTestBase(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(
            os.environ,
            {"YUNA_CLOUD_MODE": "1", "BACKEND_API_KEY": "", "TELEGRAM_BOT_TOKEN": ""},
        )
        self.env.start()
        self.allowed = patch.object(config, "allowed_user_ids", set())
        self.allowed.start()
        self.client = TestClient(app)

    def tearDown(self):
        self.allowed.stop()
        self.env.stop()


class TestHealth(ServerTestBase):
    def test_root(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["service"], "yuna-backend")
        self.assertEqual(body["mode"], "cloud")

    def test_health(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["status"], "ok")
        self.assertIn("bot", body)


class TestAuth(ServerTestBase):
    def test_missing_key_is_rejected(self):
        with patch.dict(os.environ, {"BACKEND_API_KEY": "secret-key"}):
            response = self.client.post("/api/v1/chat", json={"text": "salom", "user_id": 1})
        self.assertEqual(response.status_code, 401)

    def test_valid_key_passes(self):
        payload = {
            "text": "javob",
            "user_id": 1,
            "source": "local",
            "needs_confirmation": None,
            "files": [],
        }
        with patch.dict(os.environ, {"BACKEND_API_KEY": "secret-key"}):
            with patch("server.service.chat", return_value=payload) as chat:
                response = self.client.post(
                    "/api/v1/chat",
                    json={"text": "salom", "user_id": 1},
                    headers={"X-API-Key": "secret-key"},
                )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["text"], "javob")
        chat.assert_called_once()

    def test_disallowed_user(self):
        with patch.object(config, "allowed_user_ids", {999}):
            response = self.client.post("/api/v1/chat", json={"text": "salom", "user_id": 1})
        self.assertEqual(response.status_code, 403)


class TestChatEndpoints(ServerTestBase):
    def test_chat_local_engine_cloud_mode(self):
        result = service.chat(1, "salom", origin="api")
        self.assertEqual(result["source"], "local")
        self.assertTrue(result["text"])

    def test_chat_time_is_local(self):
        result = service.chat(1, "soat necha", origin="api")
        self.assertEqual(result["source"], "local")
        self.assertIn(":", result["text"])

    def test_confirm_cloud_unsupported(self):
        text = service.confirm(1, "abc", True)
        self.assertIn("Cloud", text)

    def test_websocket_chat(self):
        with self.client.websocket_connect("/ws/chat?user_id=1") as websocket:
            websocket.send_json({"text": "salom"})
            data = websocket.receive_json()
        self.assertEqual(data["type"], "chat")
        self.assertEqual(data["source"], "local")

    def test_websocket_ping(self):
        with self.client.websocket_connect("/ws/chat?user_id=1") as websocket:
            websocket.send_json({"type": "ping"})
            data = websocket.receive_json()
        self.assertEqual(data, {"type": "pong"})


class TestTelegramWebhook(ServerTestBase):
    def test_wrong_secret_is_404(self):
        response = self.client.post(
            "/api/v1/telegram/webhook/wrong-secret",
            json={"message": {"text": "salom"}},
        )
        self.assertEqual(response.status_code, 404)

    def test_valid_secret_handles_update_without_sending(self):
        secret = config.telegram_webhook_secret
        payload = {
            "message": {
                "text": "salom",
                "chat": {"id": 1},
                "from": {"id": 1},
            }
        }
        with patch("server.cloud_telegram._send_message") as send:
            response = self.client.post(
                f"/api/v1/telegram/webhook/{secret}", json=payload
            )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(send.called)


class TestVision(ServerTestBase):
    PAYLOAD = {"image": "data:image/jpeg;base64," + "A" * 64, "prompt": "nima bu?"}

    def test_vision_returns_text(self):
        with patch.object(service, "describe_image", return_value="Rasmda olma bor."):
            response = self.client.post("/api/v1/vision", json=self.PAYLOAD)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["text"], "Rasmda olma bor.")

    def test_vision_failure_is_502(self):
        with patch.object(service, "describe_image", side_effect=RuntimeError("buzildi")):
            response = self.client.post("/api/v1/vision", json=self.PAYLOAD)
        self.assertEqual(response.status_code, 502)


class OpenAIErrorFallbackTestCase(unittest.TestCase):
    """AI ishlamasa /v1/chat/completions 503 qaytaradi (tayyor matn emas)."""

    def setUp(self):
        self.env = patch.dict(
            os.environ, {"YUNA_CLOUD_MODE": "1", "BACKEND_API_KEY": ""}
        )
        self.env.start()
        self.client = TestClient(app)

    def tearDown(self):
        self.env.stop()

    def _post(self, text="salom", tools=None, headers=None):
        payload = {"messages": [{"role": "user", "content": text}]}
        if tools:
            payload["tools"] = tools
        return self.client.post("/v1/chat/completions", json=payload, headers=headers or {})

    def test_plain_chat_provider_error_is_503(self):
        class Broken:
            def chat(self, *args, **kwargs):
                raise RuntimeError("Provider returned error")

        with patch("providers.factory.get_provider", return_value=Broken()):
            response = self._post("Kimsan")
        self.assertEqual(response.status_code, 503)

    def test_tool_chat_provider_error_is_503(self):
        class Broken:
            def chat(self, *args, **kwargs):
                raise RuntimeError("Provider returned error")

        tools = [{"type": "function", "function": {"name": "x", "parameters": {}}}]
        with patch("providers.factory.get_provider", return_value=Broken()):
            response = self._post("faylni top", tools=tools)
        self.assertEqual(response.status_code, 503)

    def test_provider_creation_error_is_503(self):
        with patch(
            "providers.factory.get_provider", side_effect=RuntimeError("kalit yo'q")
        ):
            response = self._post("Kimsan")
        self.assertEqual(response.status_code, 503)

    def test_userbot_origin_skips_backend_local_responses(self):
        from providers.base import LLMResponse

        called = []

        class Good:
            def chat(self, *args, **kwargs):
                called.append(True)
                return LLMResponse(text="AI javob")

        with patch("providers.factory.get_provider", return_value=Good()):
            response = self._post(
                "salom", headers={"X-Yuna-Origin": "userbot"}
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["choices"][0]["message"]["content"], "AI javob"
        )
        self.assertTrue(called)

    def test_userbot_origin_provider_error_is_503(self):
        class Broken:
            def chat(self, *args, **kwargs):
                raise RuntimeError("503")

        with patch("providers.factory.get_provider", return_value=Broken()):
            response = self._post(
                "salom", headers={"X-Yuna-Origin": "userbot"}
            )
        self.assertEqual(response.status_code, 503)


if __name__ == "__main__":
    unittest.main()


class CloudErrorFallbackTestCase(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"YUNA_CLOUD_MODE": "1"})
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_provider_error_does_not_leak_technical_text(self):
        class Broken:
            def chat(self, *args, **kwargs):
                raise RuntimeError(
                    "Provider returned error: Error code: 400 DEGRADED"
                )

        with patch("providers.factory.get_provider", return_value=Broken()):
            result = service.chat(1, "Kimsan", origin="telegram")
        text = result["text"]
        self.assertTrue(text)
        self.assertNotIn("⚠️", text)
        self.assertNotIn("Error code", text)
        self.assertNotIn("DEGRADED", text)

    def test_provider_error_uses_local_reply_for_greeting(self):
        class Broken:
            def chat(self, *args, **kwargs):
                raise RuntimeError("Provider returned error")

        with patch("providers.factory.get_provider", return_value=Broken()):
            result = service.chat(1, "salom", origin="telegram")
        self.assertTrue(result["text"])
        self.assertNotIn("⚠️", result["text"])
