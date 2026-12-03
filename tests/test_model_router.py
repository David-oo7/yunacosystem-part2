"""Offline tests for providers.model_router.

Tarmoq va API kalit kerak emas: provider'lar fake, clock ham fake.
Tekshiriladi: vazifa tasnifi, model tanlovi, tool cheklovi, fallback
faqat transport xatolarida ishlashi, cooldown va monitoring.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from providers.base import LLMResponse, ToolCall  # noqa: E402
from providers import model_router as mr  # noqa: E402


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class FakeHTTPError(Exception):
    def __init__(self, status, message="xato"):
        super().__init__(message)
        self.status_code = status


class FakeProvider:
    def __init__(self, model, behaviour, clock):
        self.model = model
        self.behaviour = behaviour
        self.clock = clock
        self.calls = []

    def chat(self, messages, tools=None):
        self.calls.append({"messages": messages, "tools": tools})
        self.clock.advance(0.1)
        if isinstance(self.behaviour, Exception):
            raise self.behaviour
        if callable(self.behaviour):
            return self.behaviour()
        return self.behaviour

    def describe_image(self, image_path, prompt):
        self.calls.append({"image": image_path, "prompt": prompt})
        self.clock.advance(0.1)
        if isinstance(self.behaviour, Exception):
            raise self.behaviour
        return "rasm tahlili"


def make_router(behaviours=None, routes=None, monitor=None, clock=None):
    behaviours = behaviours or {}
    clock = clock or FakeClock()
    monitor = monitor or mr.RouterMonitor(clock=clock)
    providers = {}

    def factory(model_id):
        response = behaviours.get(model_id, LLMResponse(text=f"ok:{model_id}"))
        provider = FakeProvider(model_id, response, clock)
        providers[model_id] = provider
        return provider

    router = mr.ModelRouter(
        api_key="test-key",
        routes=routes,
        monitor=monitor,
        provider_factory=factory,
        clock=clock,
    )
    return router, providers, clock


def user(text):
    return [{"role": "user", "content": text}]


TOOL_SCHEMA = [{
    "type": "function",
    "function": {"name": "open_app", "description": "Dastur ochadi",
                 "parameters": {"type": "object", "properties": {}}},
}]


class TestModelRegistry(unittest.TestCase):
    def test_five_requested_models(self):
        ids = {spec.model_id for spec in mr.MODEL_SPECS}
        self.assertEqual(ids, {
            mr.MODEL_GEMMA, mr.MODEL_NEMOTRON, mr.MODEL_NORTH,
            mr.MODEL_XING, mr.MODEL_LFM3,
        })

    def test_liquid_alias(self):
        self.assertEqual(
            mr.resolve_model("liquid/lfm3-1.7b:free"), mr.MODEL_LFM3
        )
        self.assertEqual(mr.resolve_model("liquid/lfm-3-1.7b:free"), mr.MODEL_LFM3)

    def test_all_models_declare_tool_support(self):
        for spec in mr.MODEL_SPECS:
            self.assertTrue(spec.supports_tools, spec.model_id)

    def test_default_routes(self):
        self.assertEqual(mr.DEFAULT_ROUTES[mr.TASK_CHAT], mr.MODEL_GEMMA)
        self.assertEqual(mr.DEFAULT_ROUTES[mr.TASK_COMPLEX], mr.MODEL_NEMOTRON)
        self.assertEqual(mr.DEFAULT_ROUTES[mr.TASK_CODE], mr.MODEL_NORTH)
        self.assertEqual(mr.DEFAULT_ROUTES[mr.TASK_TOOLS], mr.MODEL_XING)
        self.assertEqual(mr.DEFAULT_ROUTES[mr.TASK_LIGHT], mr.MODEL_LFM3)


class TestTaskClassification(unittest.TestCase):
    def test_simple_chat(self):
        self.assertEqual(mr.classify_task(user("Bugun qanday kun?")), mr.TASK_CHAT)

    def test_code(self):
        self.assertEqual(
            mr.classify_task(user("Python'da faylni o'qish funksiyasini yozib ber")),
            mr.TASK_CODE,
        )
        self.assertEqual(
            mr.classify_task(user("```print(1)``` nima qiladi?")), mr.TASK_CODE
        )

    def test_complex_analysis(self):
        self.assertEqual(
            mr.classify_task(user("Ikkita arxitekturani solishtirib, tahlil qilib ber")),
            mr.TASK_COMPLEX,
        )

    def test_light(self):
        self.assertEqual(mr.classify_task(user("Salom")), mr.TASK_LIGHT)
        self.assertEqual(mr.classify_task(user("rahmat!")), mr.TASK_LIGHT)

    def test_action_routes_to_tools(self):
        self.assertEqual(
            mr.classify_task(user("Google'ni och"), TOOL_SCHEMA), mr.TASK_TOOLS
        )
        self.assertEqual(
            mr.classify_task(user("skrinshot olib yubor")), mr.TASK_TOOLS
        )

    def test_tool_round_detected(self):
        messages = [
            {"role": "user", "content": "Salom"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "1"}]},
            {"role": "tool", "tool_call_id": "1", "content": "natija"},
        ]
        self.assertEqual(mr.classify_task(messages), mr.TASK_TOOLS)


class TestErrorClassification(unittest.TestCase):
    def test_status_codes(self):
        self.assertEqual(mr.classify_error(FakeHTTPError(401)), mr.ERROR_AUTH)
        self.assertEqual(mr.classify_error(FakeHTTPError(403)), mr.ERROR_AUTH)
        self.assertEqual(mr.classify_error(FakeHTTPError(429)), mr.ERROR_RATE_LIMIT)
        self.assertEqual(mr.classify_error(FakeHTTPError(402)), mr.ERROR_QUOTA)
        self.assertEqual(mr.classify_error(FakeHTTPError(404)), mr.ERROR_UNAVAILABLE)
        self.assertEqual(mr.classify_error(FakeHTTPError(500)), mr.ERROR_SERVER)
        self.assertEqual(mr.classify_error(FakeHTTPError(503)), mr.ERROR_SERVER)

    def test_model_missing_is_fallback(self):
        self.assertEqual(
            mr.classify_error(FakeHTTPError(400, "model not found")),
            mr.ERROR_UNAVAILABLE,
        )
        self.assertEqual(
            mr.classify_error(FakeHTTPError(400, "invalid tool schema")),
            mr.ERROR_REQUEST,
        )

    def test_timeout_and_network(self):
        self.assertEqual(mr.classify_error(TimeoutError("timed out")), mr.ERROR_TIMEOUT)
        self.assertEqual(
            mr.classify_error(ConnectionError("connection reset")), mr.ERROR_NETWORK
        )

    def test_fallback_policy(self):
        self.assertTrue(mr.should_fallback(FakeHTTPError(429)))
        self.assertTrue(mr.should_fallback(FakeHTTPError(500)))
        self.assertTrue(mr.should_fallback(TimeoutError()))
        self.assertFalse(mr.should_fallback(FakeHTTPError(401)))
        self.assertFalse(mr.should_fallback(FakeHTTPError(400, "invalid request")))


class TestRouting(unittest.TestCase):
    def test_chat_uses_gemma(self):
        router, providers, _ = make_router()
        router.chat(user("Bugun qanday kun?"))
        self.assertIn(mr.MODEL_GEMMA, providers)
        self.assertNotIn(mr.MODEL_NEMOTRON, providers)

    def test_code_uses_north(self):
        router, providers, _ = make_router()
        router.chat(user("Python'da funksiya yoz"))
        self.assertIn(mr.MODEL_NORTH, providers)

    def test_complex_uses_nemotron(self):
        router, providers, _ = make_router()
        router.chat(user("Buni batafsil tahlil qilib ber"))
        self.assertIn(mr.MODEL_NEMOTRON, providers)

    def test_light_uses_lfm(self):
        router, providers, _ = make_router()
        router.chat(user("salom"))
        self.assertIn(mr.MODEL_LFM3, providers)

    def test_tools_use_xing_and_receive_schema(self):
        router, providers, _ = make_router()
        router.chat(user("Google'ni och"), tools=TOOL_SCHEMA)
        self.assertIn(mr.MODEL_XING, providers)
        self.assertEqual(providers[mr.MODEL_XING].calls[0]["tools"], TOOL_SCHEMA)

    def test_unknown_model_never_receives_tools(self):
        router, providers, _ = make_router(
            routes={"chat": "unknown/model:free"}
        )
        router.chat(user("Salom, qalaysan?"), tools=TOOL_SCHEMA)
        self.assertNotIn("unknown/model:free", providers)
        # Tool'ni qo'llab-quvvatlaydigan birinchi zaxira model ishlatildi.
        called = [model for model, p in providers.items() if p.calls]
        self.assertTrue(called)
        for p in providers.values():
            if p.calls:
                self.assertIsNotNone(p.calls[0]["tools"])

    def test_image_goes_to_vision_model(self):
        router, providers, _ = make_router(routes={"chat": mr.MODEL_LFM3})
        messages = [{
            "role": "user",
            "content": [
                {"type": "text", "text": "Bu rasmda nima bor?"},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64,AA"}},
            ],
        }]
        router.chat(messages)
        self.assertIn(mr.MODEL_GEMMA, providers)
        self.assertNotIn(mr.MODEL_LFM3, providers)


class TestFallback(unittest.TestCase):
    def test_rate_limit_falls_back(self):
        router, providers, _ = make_router(
            behaviours={mr.MODEL_GEMMA: FakeHTTPError(429, "rate limited")}
        )
        response = router.chat(user("Bugun qanday kun?"))
        self.assertEqual(response.text, f"ok:{mr.MODEL_LFM3}")
        self.assertEqual(providers[mr.MODEL_GEMMA].calls[0]["tools"], None)

    def test_server_error_falls_back(self):
        router, providers, _ = make_router(
            behaviours={mr.MODEL_GEMMA: FakeHTTPError(500, "server error")}
        )
        response = router.chat(user("Bugun qanday kun?"))
        self.assertEqual(response.text, f"ok:{mr.MODEL_LFM3}")

    def test_timeout_falls_back(self):
        router, _, _ = make_router(behaviours={mr.MODEL_GEMMA: TimeoutError("slow")})
        response = router.chat(user("Bugun qanday kun?"))
        self.assertEqual(response.text, f"ok:{mr.MODEL_LFM3}")

    def test_model_missing_falls_back(self):
        router, _, _ = make_router(
            behaviours={mr.MODEL_GEMMA: FakeHTTPError(400, "model not found")}
        )
        response = router.chat(user("Bugun qanday kun?"))
        self.assertEqual(response.text, f"ok:{mr.MODEL_LFM3}")

    def test_auth_error_does_not_fall_back(self):
        router, providers, _ = make_router(
            behaviours={mr.MODEL_GEMMA: FakeHTTPError(401, "User not found")}
        )
        with self.assertRaises(FakeHTTPError):
            router.chat(user("Bugun qanday kun?"))
        self.assertEqual(len(providers[mr.MODEL_GEMMA].calls), 1)
        self.assertNotIn(mr.MODEL_LFM3, providers)

    def test_bad_request_does_not_fall_back(self):
        router, providers, _ = make_router(
            behaviours={mr.MODEL_GEMMA: FakeHTTPError(400, "invalid request body")}
        )
        with self.assertRaises(FakeHTTPError):
            router.chat(user("Bugun qanday kun?"))
        self.assertNotIn(mr.MODEL_LFM3, providers)

    def test_all_models_failing_raises_runtime_error(self):
        behaviours = {spec.model_id: FakeHTTPError(503, "down") for spec in mr.MODEL_SPECS}
        router, _, _ = make_router(behaviours=behaviours)
        with self.assertRaises(RuntimeError):
            router.chat(user("Bugun qanday kun?"))

    def test_cooldown_skips_failed_model(self):
        clock = FakeClock()
        router, providers, _ = make_router(
            behaviours={mr.MODEL_GEMMA: FakeHTTPError(429, "rate limited")},
            clock=clock,
        )
        router.chat(user("Bugun qanday kun?"))
        router.chat(user("Yana bir savol"))
        self.assertEqual(len(providers[mr.MODEL_GEMMA].calls), 1)
        snap = router._monitor.snapshot()["models"][mr.MODEL_GEMMA]
        self.assertEqual(snap["skipped"], 1)

    def test_cooldown_expires(self):
        clock = FakeClock()
        router, providers, _ = make_router(
            behaviours={mr.MODEL_GEMMA: FakeHTTPError(429, "rate limited")},
            clock=clock,
        )
        router.chat(user("Salom, qanday ishlar?"))
        clock.advance(61)
        router.chat(user("Yana bir savol"))
        self.assertEqual(len(providers[mr.MODEL_GEMMA].calls), 2)


class TestToolsAndContinuity(unittest.TestCase):
    def test_tool_calls_pass_through(self):
        expected = LLMResponse(
            text="",
            tool_calls=[ToolCall(name="open_app", arguments={"name": "chrome"}, call_id="c1")],
        )
        router, _, _ = make_router(behaviours={mr.MODEL_XING: expected})
        response = router.chat(user("Chrome'ni och"), tools=TOOL_SCHEMA)
        self.assertEqual(response.tool_calls[0].name, "open_app")
        self.assertEqual(response.tool_calls[0].arguments, {"name": "chrome"})

    def test_multi_round_keeps_previous_model(self):
        router, providers, _ = make_router()
        first = user("Python'da funksiya yoz")
        router.chat(first, tools=TOOL_SCHEMA)
        self.assertIn(mr.MODEL_NORTH, providers)

        follow_up = first + [
            {"role": "assistant", "content": "", "tool_calls": [{"id": "c1"}]},
            {"role": "tool", "tool_call_id": "c1", "content": "natija"},
        ]
        router.chat(follow_up, tools=TOOL_SCHEMA)
        # Birinchi model tool'ni qo'llab-quvvatlaydi - izchillik uchun o'sha
        # modelda davom etiladi (Xing'ga majburan almashmaydi).
        self.assertEqual(len(providers[mr.MODEL_NORTH].calls), 2)


class TestMonitoring(unittest.TestCase):
    def test_success_records_latency_and_tokens(self):
        monitor = mr.RouterMonitor(clock=FakeClock())
        clock = monitor._clock
        behaviours = {
            mr.MODEL_GEMMA: LLMResponse(
                text="ok", usage={"prompt_tokens": 20, "completion_tokens": 10}
            )
        }
        router, _, _ = make_router(
            behaviours=behaviours, monitor=monitor, clock=clock
        )
        router.chat(user("Bugun qanday kun?"))
        snap = monitor.snapshot()["models"][mr.MODEL_GEMMA]
        self.assertEqual(snap["successes"], 1)
        self.assertEqual(snap["prompt_tokens"], 20)
        self.assertEqual(snap["completion_tokens"], 10)
        self.assertEqual(snap["total_tokens"], 30)
        self.assertAlmostEqual(snap["last_latency_ms"], 100.0, places=1)
        self.assertIn("Gemma", monitor.status_line())

    def test_failure_and_fallback_recorded(self):
        monitor = mr.RouterMonitor(clock=FakeClock())
        clock = monitor._clock
        router, _, _ = make_router(
            behaviours={mr.MODEL_GEMMA: FakeHTTPError(429, "rate limited")},
            monitor=monitor,
            clock=clock,
        )
        router.chat(user("Bugun qanday kun?"))
        gemma = monitor.snapshot()["models"][mr.MODEL_GEMMA]
        self.assertEqual(gemma["failures"], 1)
        self.assertEqual(gemma["fallbacks"], 1)
        self.assertEqual(gemma["last_error_kind"], mr.ERROR_RATE_LIMIT)
        self.assertGreater(gemma["cooldown_remaining"], 0)
        events = monitor.snapshot()["events"]
        self.assertFalse(events[0]["ok"])
        self.assertTrue(events[-1]["ok"])

    def test_monitor_reset(self):
        monitor = mr.RouterMonitor(clock=FakeClock())
        monitor.record_failure(mr.MODEL_GEMMA, 10.0, FakeHTTPError(500), fallback=True)
        monitor.reset()
        snap = monitor.snapshot()["models"][mr.MODEL_GEMMA]
        self.assertEqual(snap["requests"], 0)
        self.assertEqual(snap["failures"], 0)


if __name__ == "__main__":
    unittest.main()
