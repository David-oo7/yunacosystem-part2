"""
YUNA OpenRouter Multi-Model Integratsiya — Unit va Integratsiya Testlari.
Rejadan § 13 (TEST REJASI) bo'yicha barcha mezonlarni tekshiradi.
"""
from __future__ import annotations

import logging
from unittest.mock import MagicMock, PropertyMock, patch

import pytest

from providers.base import LLMResponse, ToolCall
from providers.model_registry import (
    ModelRegistry,
    ModelSpec,
    TASK_CHAT,
    TASK_FAST,
    TASK_CODING,
    TASK_REASONING,
    TASK_VISION,
    TASK_BACKUP,
    MODE_AUTO,
    MODE_SMART,
    MODE_FAST,
    MODE_CODING,
    MODE_REASONING,
    MODE_MANUAL,
)
from providers.ai_router import (
    ModelRouter,
    classify_task,
    classify_error,
    _OpenRouterClient,
)


class _FakeClock:
    def __init__(self, start: float = 100.0):
        self.t = start

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


def _ok_response(text: str = "ok", model: str = "m", tokens: int = 10) -> LLMResponse:
    return LLMResponse(
        text=text,
        model=model,
        usage={"prompt_tokens": 5, "completion_tokens": 5, "total_tokens": tokens},
    )


class _HttpError(Exception):
    def __init__(self, status_code: int, message: str = "err"):
        super().__init__(message)
        self.status_code = status_code


# ---------------------------------------------------------------------------
# 1. ModelRegistry testlari
# ---------------------------------------------------------------------------
class TestModelRegistry:
    def test_defaults_loaded(self):
        reg = ModelRegistry()
        specs = reg.all_specs()
        assert len(specs) >= 5
        assert reg.get("google/gemma-4-31b-it:free") is not None

    def test_alias_resolution(self):
        reg = ModelRegistry()
        assert reg.resolve("liquid/lfm3-1.7b:free") == "liquid/lfm-3-1.7b:free"
        assert reg.get("liquid/lfm3-1.7b") is not None

    def test_load_from_config_overrides_and_adds(self):
        reg = ModelRegistry()
        reg.load_from_config([
            {
                "model_id": "google/gemma-4-31b-it:free",
                "display_name": "Gemma Custom",
                "priority": 5,
                "enabled": True,
            },
            {
                "model_id": "mistralai/mistral-7b-instruct:free",
                "display_name": "Mistral 7B",
                "tasks": ["chat", "fast"],
                "priority": 25,
            },
        ])
        gemma = reg.get("google/gemma-4-31b-it:free")
        assert gemma.display_name == "Gemma Custom"
        assert gemma.priority == 5
        mistral = reg.get("mistralai/mistral-7b-instruct:free")
        assert mistral is not None
        assert mistral.supports_task(TASK_CHAT)

    def test_paid_model_filtered_when_disallowed(self):
        reg = ModelRegistry()
        reg.load_from_config([
            {
                "model_id": "anthropic/claude-sonnet-4.5",
                "display_name": "Claude Sonnet",
                "tasks": ["coding"],
                "priority": 1,
                "is_paid": True,
            }
        ])
        free_only = reg.for_task(TASK_CODING, allow_paid=False)
        assert all(not s.is_paid for s in free_only)
        with_paid = reg.for_task(TASK_CODING, allow_paid=True)
        assert any(s.model_id == "anthropic/claude-sonnet-4.5" for s in with_paid)

    def test_disable_model(self):
        reg = ModelRegistry()
        assert reg.set_enabled("liquid/lfm-3-1.7b:free", False)
        assert all(s.model_id != "liquid/lfm-3-1.7b:free" for s in reg.enabled_specs())


# ---------------------------------------------------------------------------
# 2. Task classification testlari
# ---------------------------------------------------------------------------
class TestTaskClassification:
    def test_coding_task(self):
        msgs = [{"role": "user", "content": "Python da funksiya yoz va debug qil"}]
        assert classify_task(msgs) == TASK_CODING

    def test_reasoning_task(self):
        msgs = [{"role": "user", "content": "Bu arxitekturani chuqur tahlil qil va qiyosla"}]
        assert classify_task(msgs) == TASK_REASONING

    def test_vision_task_by_image(self):
        msgs = [{
            "role": "user",
            "content": [
                {"type": "text", "text": "bu nima?"},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAA"}},
            ],
        }]
        assert classify_task(msgs) == TASK_VISION

    def test_fast_task(self):
        msgs = [{"role": "user", "content": "Salom"}]
        assert classify_task(msgs) == TASK_FAST

    def test_chat_task(self):
        msgs = [{"role": "user", "content": "Bugungi ob-havo va kayfiyat haqida uzoqroq gaplashaylikmi nima deysan"}]
        assert classify_task(msgs) == TASK_CHAT


# ---------------------------------------------------------------------------
# 3. Routing, Modes va Fallback testlari
# ---------------------------------------------------------------------------
class TestRouterAndFallback:
    def _make_router(self, mode=MODE_AUTO, manual_model="", allow_paid=False):
        clock = _FakeClock()
        router = ModelRouter(
            api_key="sk-or-test-secret-12345",
            mode=mode,
            manual_model=manual_model,
            cooldown_seconds=60.0,
            allow_paid=allow_paid,
            clock=clock,
        )
        return router, clock

    def test_auto_routing_selects_task_model(self):
        router, _ = self._make_router(MODE_AUTO)
        called = []

        def fake_client_for(model_id):
            c = MagicMock()
            def chat(messages, tools=None):
                called.append(model_id)
                return _ok_response("javob", model=model_id)
            c.chat = chat
            return c

        router._client_for = fake_client_for
        resp = router.chat([{"role": "user", "content": "Python kod yoz"}])
        assert resp.text == "javob"
        assert "coder" in called[0].lower() or "qwen" in called[0].lower()

    def test_manual_mode_uses_selected_model(self):
        router, _ = self._make_router(MODE_MANUAL, manual_model="meta-llama/llama-3.3-70b-instruct:free")
        called = []

        def fake_client_for(model_id):
            c = MagicMock()
            c.chat = lambda m, tools=None: (called.append(model_id), _ok_response(model=model_id))[1]
            return c

        router._client_for = fake_client_for
        router.chat([{"role": "user", "content": "Salom"}])
        assert called[0] == "meta-llama/llama-3.3-70b-instruct:free"

    def test_fallback_on_timeout_and_rate_limit(self):
        router, _ = self._make_router(MODE_AUTO)
        attempts = []

        def fake_client_for(model_id):
            c = MagicMock()
            def chat(messages, tools=None):
                attempts.append(model_id)
                if len(attempts) == 1:
                    raise TimeoutError("request timed out")
                if len(attempts) == 2:
                    raise _HttpError(429, "rate limit exceeded")
                return _ok_response("zaxira ishladi", model=model_id)
            c.chat = chat
            return c

        router._client_for = fake_client_for
        resp = router.chat([{"role": "user", "content": "Salom"}])
        assert resp.text == "zaxira ishladi"
        assert len(attempts) == 3

    def test_auth_error_stops_immediately_without_fallback(self):
        router, _ = self._make_router(MODE_AUTO)
        attempts = []

        def fake_client_for(model_id):
            c = MagicMock()
            def chat(messages, tools=None):
                attempts.append(model_id)
                raise _HttpError(401, "Invalid API key")
            c.chat = chat
            return c

        router._client_for = fake_client_for
        with pytest.raises(_HttpError):
            router.chat([{"role": "user", "content": "Salom"}])
        assert len(attempts) == 1

    def test_all_models_fail_raises_runtime_error(self):
        router, _ = self._make_router(MODE_AUTO)

        def fake_client_for(model_id):
            c = MagicMock()
            c.chat = MagicMock(side_effect=_HttpError(503, "server overloaded"))
            return c

        router._client_for = fake_client_for
        with pytest.raises(RuntimeError, match="Barcha OpenRouter modellari ishlamadi"):
            router.chat([{"role": "user", "content": "Salom"}])

    def test_vision_never_routes_to_non_vision_model(self):
        router, _ = self._make_router(MODE_AUTO)
        called = []

        def fake_client_for(model_id):
            c = MagicMock()
            c.chat = lambda m, tools=None: (called.append(model_id), _ok_response(model=model_id))[1]
            return c

        router._client_for = fake_client_for
        msgs = [{
            "role": "user",
            "content": [
                {"type": "text", "text": "rasmda nima bor?"},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAA"}},
            ],
        }]
        router.chat(msgs)
        assert len(called) == 1
        spec = router._registry.get(called[0])
        assert spec is not None and spec.supports_vision is True

    def test_paid_model_blocked_unless_allowed(self):
        router, _ = self._make_router(MODE_CODING, allow_paid=False)
        router._registry.load_from_config([{
            "model_id": "paid/super-coder",
            "display_name": "Paid Coder",
            "tasks": ["coding"],
            "priority": 1,
            "is_paid": True,
        }])
        called = []

        def fake_client_for(model_id):
            c = MagicMock()
            c.chat = lambda m, tools=None: (called.append(model_id), _ok_response(model=model_id))[1]
            return c

        router._client_for = fake_client_for
        router.chat([{"role": "user", "content": "Python code"}])
        assert "paid/super-coder" not in called

    def test_circuit_breaker_cooldown_skips_failed_model(self):
        # Model nomiga bog'lanmagan test: qaysi model birinchi urinilsa,
        # o'sha 429 olib cooldown ga tushadi.
        router, clock = self._make_router(MODE_AUTO)
        attempts = []
        failed_once = {"done": False}

        def fake_client_for(model_id):
            c = MagicMock()
            def chat(messages, tools=None):
                attempts.append(model_id)
                if not failed_once["done"]:
                    failed_once["done"] = True
                    raise _HttpError(429, "rate limit")
                return _ok_response("ok", model=model_id)
            c.chat = chat
            return c

        router._client_for = fake_client_for
        # 1-chi so'rov: eng yuqori prioritetli model 429 beradi va cooldown ga tushadi
        router.chat([{"role": "user", "content": "Salom"}])
        first_failed = attempts[0]
        assert first_failed
        attempts.clear()

        # 2-chi so'rov (5s keyin): cooldown sababli o'sha model o'tkazib yuboriladi
        clock.advance(5)
        router.chat([{"role": "user", "content": "Salom"}])
        assert first_failed not in attempts

    def test_shared_context_preserved_across_model_switch(self):
        router, _ = self._make_router(MODE_AUTO)
        received_histories = []

        def fake_client_for(model_id):
            c = MagicMock()
            def chat(messages, tools=None):
                received_histories.append((model_id, list(messages)))
                return _ok_response("javob", model=model_id)
            c.chat = chat
            return c

        router._client_for = fake_client_for
        history = [
            {"role": "system", "content": "Sen Yunasan"},
            {"role": "user", "content": "Salom"},
            {"role": "assistant", "content": "Salom, Doston!"},
            {"role": "user", "content": "Python kod yozib ber"},
        ]
        router.chat(history)
        assert len(received_histories) == 1
        _mid, sent = received_histories[0]
        assert len(sent) == 4
        assert sent[1]["content"] == "Salom"
        assert sent[2]["content"] == "Salom, Doston!"

    def test_api_key_never_logged(self, caplog):
        secret = "sk-or-v1-SUPERSECRETKEY99999"
        router = ModelRouter(api_key=secret, mode=MODE_AUTO)

        def fake_client_for(model_id):
            c = MagicMock()
            c.chat = MagicMock(side_effect=_HttpError(500, "internal error"))
            return c

        router._client_for = fake_client_for
        with caplog.at_level(logging.DEBUG):
            with pytest.raises(RuntimeError):
                router.chat([{"role": "user", "content": "Salom"}])
        assert secret not in caplog.text
        assert secret not in router.get_summary()

    def test_monitoring_records_stats(self):
        router, _ = self._make_router(MODE_AUTO)

        def fake_client_for(model_id):
            c = MagicMock()
            c.chat = lambda m, tools=None: _ok_response("ok", model=model_id, tokens=42)
            return c

        router._client_for = fake_client_for
        router.chat([{"role": "user", "content": "Salom"}])
        stats = router.get_stats()
        assert len(stats) == 1
        assert stats[0]["success"] == 1
        assert stats[0]["total_tokens"] == 42


# ---------------------------------------------------------------------------
# 4. Factory va Config integratsiyasi
# ---------------------------------------------------------------------------
class TestFactoryIntegration:
    def test_clear_provider_cache_and_mode_switch(self):
        from providers import factory
        from core.config import config

        factory.clear_provider_cache()
        # Router faqat OpenRouter providerida ishlaydi; config esa boshqa
        # providerga sozlangan bo'lishi mumkin - test uchun majburan tanlaymiz.
        with patch.object(type(config), "active_provider",
                          new_callable=PropertyMock, return_value="openrouter"):
            prov = factory.get_active_provider()
            assert isinstance(prov, ModelRouter)
            res = factory.set_router_mode("coding")
            assert "coding" in res
            summary = factory.get_router_summary()
            assert "Rejim: coding" in summary
        factory.clear_provider_cache()
