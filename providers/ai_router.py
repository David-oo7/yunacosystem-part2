"""
AI ROUTER — Vazifaga qarab model tanlash + Fallback Engine.

Rejadan:
  5-bosqich: AI Router va Smart Model Tanlash
  7-bosqich: Fallback va Xatolarni Boshqarish

Ishlash rejimlari:
  auto      — Vazifaga mos modelni o'zi tanlaydi
  smart     — Sifatga ustuvorlik: kuchli model
  fast      — Tez javob: engil model
  coding    — Faqat coding modellar
  reasoning — Faqat reasoning modellar
  manual    — Foydalanuvchi model_id'ni o'zi beradi

Fallback qoidalari (rejadan § 7):
  - Timeout, 5xx, 429, tarmoq xatosi => keyingi modelga o'tadi
  - 401/403 (kalit muammosi) => to'xtaydi (barcha model uchun bir kalit)
  - Vision talab qilsa => vision bo'lmagan modelga o'tmaydi
  - Pullik modelga ruxsatsiz o'tish bloklanadi
  - Circuit-breaker: 60s cooldown (o'zgartiriladigan)
"""
from __future__ import annotations

import logging
import re
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable

from providers.base import LLMProvider, LLMResponse
from providers.model_registry import (
    ModelSpec, ModelRegistry, get_registry,
    TASK_CHAT, TASK_FAST, TASK_CODING, TASK_REASONING, TASK_VISION, TASK_BACKUP,
    MODE_AUTO, MODE_SMART, MODE_FAST, MODE_CODING, MODE_REASONING, MODE_MANUAL,
    ALL_MODES,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Vazifa tasniflash (deterministik, LLM'siz) — o'zbek + ingliz
# ---------------------------------------------------------------------------
_CODE_RE = re.compile(
    r"(?<![a-z'])(?:kod|code|script|funksiya|function|debug|xato|bug(?![a-z])|error|"
    r"class|def |import|syntax|compile|dastur|program|python|javascript|"
    r"html|css|sql|bash|powershell|terminal buyruq|refactor|test yoz|"
    r"implement|algo|algorithm)(?![a-z])",
    re.I,
)
_REASONING_RE = re.compile(
    r"(?<![a-z'])(?:tahlil|analiz|nima uchun|sabab|tushuntir|muhokama|"
    r"qiyosla|farq|muammo|yechim|reja|strategy|pros and cons|afzallik|"
    r"kamchilik|hisob|matematik|formula|fizik|kimyo|iqtisod|falsafa|"
    r"mantiq|logic|compare|evaluate|assess|complex|chuqur|batafsil)",
    re.I,
)
_VISION_RE = re.compile(
    r"(?:rasm|surat|foto|screenshot|skrinshot|kamera|camera|ko'r|ko[''`]r|"
    r"tasvir|image|picture|photo|video kadr|frame|nima ko'rinyapti|"
    r"ekranda nima|analyze.*image|describe.*image)",
    re.I,
)
_FAST_RE = re.compile(
    r"(?:^.{0,40}$|salom|ok|rahmat|ha|yo[''`]q|davom|yaxshi|tushundim|"
    r"bilaman|eslatma|reminder|vaqt|soat|kun|sanа|weather|ob-havo|"
    r"qanday|nima|kim|qayer|qachon)",
    re.I,
)
_ACTION_RE = re.compile(
    r"(?:och|yop|o[''`]?chir|ishga tush|qidir|top|ko[''`]?rsat|yubor|"
    r"jo[''`]?nat|skrinshot|screenshot|kamera|musiqa|music|ovoz|volume|"
    r"yorqinlik|brightness|wifi|ping|terminal|buyruq|process|batareya|"
    r"quvvat|cpu|ram|disk|eslatma|reminder|bluetooth|ilova|oyna|"
    r"klaviatura|sichqon|clipboard)",
    re.I,
)


def classify_task(
    messages: list[dict],
    tools: list[dict] | None = None,
    has_image: bool = False,
) -> str:
    """
    So'rovni tahlil qilib vazifa turini qaytaradi.
    Prioritet: vision > reasoning > coding > action/tools > fast > chat
    """
    if has_image or _has_image_in_messages(messages):
        return TASK_VISION

    last_user = _last_user_text(messages)
    full_text = " ".join(
        m.get("content", "") or "" for m in messages
        if isinstance(m.get("content"), str)
    )

    if _REASONING_RE.search(last_user):
        return TASK_REASONING
    if _CODE_RE.search(last_user):
        return TASK_CODING
    if tools and _ACTION_RE.search(last_user):
        return TASK_CHAT   # tool'li suhbat — chat modelda yaxshi ishlaydi
    if _FAST_RE.match(last_user.strip()):
        return TASK_FAST
    return TASK_CHAT


def _last_user_text(messages: list[dict]) -> str:
    for m in reversed(messages):
        if m.get("role") == "user":
            content = m.get("content", "")
            if isinstance(content, str):
                return content
            if isinstance(content, list):
                return " ".join(
                    p.get("text", "") for p in content
                    if isinstance(p, dict) and p.get("type") == "text"
                )
    return ""


def _has_image_in_messages(messages: list[dict]) -> bool:
    for m in messages:
        content = m.get("content")
        if isinstance(content, list):
            for part in content:
                if isinstance(part, dict) and part.get("type") == "image_url":
                    return True
    return False


def _is_tool_round(messages: list[dict]) -> bool:
    """Oxirgi xabar tool natijasi bo'lsa True (multi-round tool sikli)."""
    return bool(messages) and messages[-1].get("role") == "tool"


# ---------------------------------------------------------------------------
# Xato klassifikatsiyasi va Fallback qarorlari
# ---------------------------------------------------------------------------
FALLBACK_ERRORS = frozenset({
    "timeout", "rate_limit", "server_error", "unavailable", "overloaded",
    "network", "not_found",
})
HARD_STOP_ERRORS = frozenset({"auth", "payment"})


def classify_error(exc: Exception) -> str:
    text = str(exc).lower()
    code = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if code in (401, 403) or "unauthorized" in text or "forbidden" in text or "api key" in text:
        return "auth"
    if code == 402 or "payment" in text or "billing" in text:
        return "payment"
    if code == 429 or "rate limit" in text or "too many" in text:
        return "rate_limit"
    if code in (500, 502, 503, 504) or "server error" in text or "overload" in text:
        return "server_error"
    if "timeout" in text or "timed out" in text:
        return "timeout"
    if "not found" in text or "does not exist" in text or "no such model" in text:
        return "not_found"
    if "unavailable" in text or "temporarily" in text or "maintenance" in text:
        return "unavailable"
    if "network" in text or "connection" in text or "connect" in text:
        return "network"
    return "unknown"


# ---------------------------------------------------------------------------
# Monitoring — model holati va statistika
# ---------------------------------------------------------------------------
@dataclass
class ModelStats:
    model_id: str
    success_count: int = 0
    failure_count: int = 0
    fallback_count: int = 0
    skip_count: int = 0
    total_latency_ms: float = 0.0
    total_tokens: int = 0
    last_error: str = ""
    last_error_kind: str = ""
    _cooldown_until: float = 0.0
    _recent_errors: deque = field(default_factory=lambda: deque(maxlen=10))

    def in_cooldown(self, now: float | None = None) -> bool:
        return (now if now is not None else time.monotonic()) < self._cooldown_until

    def set_cooldown(self, seconds: float, now: float | None = None) -> None:
        base = now if now is not None else time.monotonic()
        self._cooldown_until = base + seconds
        logger.info("router: %s cooldown %ds", self.model_id, int(seconds))

    @property
    def avg_latency_ms(self) -> float:
        total = self.success_count + self.failure_count
        return self.total_latency_ms / total if total else 0.0

    def to_dict(self) -> dict:
        return {
            "model_id": self.model_id,
            "success": self.success_count,
            "failure": self.failure_count,
            "fallback": self.fallback_count,
            "skip": self.skip_count,
            "avg_latency_ms": round(self.avg_latency_ms, 1),
            "total_tokens": self.total_tokens,
            "last_error": self.last_error,
            "last_error_kind": self.last_error_kind,
            "in_cooldown": self.in_cooldown(),
        }


class RouterMonitor:
    """Thread-safe monitoring va statistika."""

    def __init__(self, cooldown_seconds: float = 60.0, clock: Callable[[], float] | None = None):
        self._lock = threading.Lock()
        self._stats: dict[str, ModelStats] = {}
        self.cooldown_seconds = cooldown_seconds
        self._clock = clock or time.monotonic

    def _get(self, model_id: str) -> ModelStats:
        if model_id not in self._stats:
            self._stats[model_id] = ModelStats(model_id=model_id)
        return self._stats[model_id]

    def record_success(self, model_id: str, latency_ms: float, usage: dict) -> None:
        with self._lock:
            s = self._get(model_id)
            s.success_count += 1
            s.total_latency_ms += latency_ms
            s.total_tokens += usage.get("total_tokens", 0)

    def record_failure(
        self, model_id: str, latency_ms: float, exc: Exception,
        error_kind: str = "", fallback: bool = False,
    ) -> None:
        with self._lock:
            s = self._get(model_id)
            s.failure_count += 1
            s.total_latency_ms += latency_ms
            s.last_error = str(exc)[:200]
            s.last_error_kind = error_kind
            s._recent_errors.append((self._clock(), error_kind))
            if fallback:
                s.fallback_count += 1
            if error_kind in ("rate_limit", "server_error", "overloaded", "unavailable"):
                s.set_cooldown(self.cooldown_seconds, now=self._clock())

    def record_skip(self, model_id: str) -> None:
        with self._lock:
            self._get(model_id).skip_count += 1

    def in_cooldown(self, model_id: str) -> bool:
        with self._lock:
            if model_id not in self._stats:
                return False
            return self._stats[model_id].in_cooldown(now=self._clock())

    def all_stats(self) -> list[dict]:
        with self._lock:
            return [s.to_dict() for s in self._stats.values()]

    def summary(self) -> str:
        lines = ["Router monitoring:"]
        for s in self.all_stats():
            cd = " [COOLDOWN]" if s["in_cooldown"] else ""
            lines.append(
                f"  {s['model_id']}: ✅{s['success']} ❌{s['failure']}"
                f" ↩️{s['fallback']} avg={s['avg_latency_ms']:.0f}ms"
                f" tokens={s['total_tokens']}{cd}"
            )
        return "\n".join(lines) if len(lines) > 1 else "Hali hech qanday so'rov yo'q."


# ---------------------------------------------------------------------------
# OpenRouter Provider (yengil wrapper — har bir model_id uchun bitta client)
# ---------------------------------------------------------------------------
class _OpenRouterClient:
    """
    Bitta OpenRouter API kaliti, belgilangan model_id uchun.
    Yaratish arzoni — shuning uchun har so'rov uchun yangi yaratilmaydi,
    router_model_id bo'yicha keshlanadi.
    """
    _instances: dict[str, "_OpenRouterClient"] = {}
    _lock = threading.Lock()

    def __init__(self, api_key: str, model_id: str):
        from openai import OpenAI
        self._client = OpenAI(
            api_key=api_key,
            base_url="https://openrouter.ai/api/v1",
            timeout=90.0,
            max_retries=0,   # retry'ni router boshqaradi
            default_headers={
                "HTTP-Referer": "https://github.com/David-oo7",
                "X-Title": "Yuna Personal AI Agent",
            },
        )
        self.model_id = model_id

    @classmethod
    def get(cls, api_key: str, model_id: str) -> "_OpenRouterClient":
        key = f"{api_key[:8]}:{model_id}"
        if key not in cls._instances:
            with cls._lock:
                if key not in cls._instances:
                    cls._instances[key] = cls(api_key, model_id)
        return cls._instances[key]

    @classmethod
    def clear_cache(cls) -> None:
        with cls._lock:
            cls._instances.clear()

    def chat(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        from providers.base import ToolCall
        import json

        kwargs: dict = {"model": self.model_id, "messages": messages}
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        if max_tokens is not None:
            kwargs["max_tokens"] = max_tokens

        completion = self._client.chat.completions.create(**kwargs)
        choice = completion.choices[0].message

        result = LLMResponse(
            text=choice.content or "",
            model=getattr(completion, "model", "") or self.model_id,
        )
        usage = getattr(completion, "usage", None)
        if usage:
            result.usage = {
                "prompt_tokens": getattr(usage, "prompt_tokens", 0) or 0,
                "completion_tokens": getattr(usage, "completion_tokens", 0) or 0,
                "total_tokens": getattr(usage, "total_tokens", 0) or 0,
            }
        if choice.tool_calls:
            for tc in choice.tool_calls:
                try:
                    args = json.loads(tc.function.arguments)
                except (json.JSONDecodeError, TypeError):
                    args = {}
                result.tool_calls.append(
                    ToolCall(name=tc.function.name, arguments=args, call_id=tc.id)
                )
        return result

    def describe_image(self, image_path: str | bytes, prompt: str) -> str:
        from providers.base import image_data_url

        url = image_data_url(image_path)
        completion = self._client.chat.completions.create(
            model=self.model_id,
            messages=[{
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": url}},
                ],
            }],
        )
        return completion.choices[0].message.content or ""


# ---------------------------------------------------------------------------
# ModelRouter — asosiy sinf (LLMProvider'dan meros oladi)
# ---------------------------------------------------------------------------
class ModelRouter(LLMProvider):
    """
    Rejadan § 5, § 6, § 7:
    - Vazifaga mos model tanlash (auto/smart/fast/coding/reasoning/manual)
    - Fallback zanjiri bilan xatolarni boshqarish
    - Circuit-breaker (cooldown)
    - Monitoring
    """
    name = "openrouter_router"

    def __init__(
        self,
        api_key: str,
        default_model: str = "google/gemma-4-31b-it:free",
        mode: str = MODE_AUTO,
        manual_model: str = "",
        cooldown_seconds: float = 60.0,
        allow_paid: bool = False,
        clock: Callable[[], float] | None = None,
    ):
        self._api_key = api_key
        self._default_model = default_model
        self._mode = mode if mode in (
            MODE_AUTO, MODE_SMART, MODE_FAST,
            MODE_CODING, MODE_REASONING, MODE_MANUAL
        ) else MODE_AUTO
        self._manual_model = manual_model
        self._allow_paid = allow_paid
        self._clock = clock or time.monotonic
        self._monitor = RouterMonitor(cooldown_seconds, clock=self._clock)
        self._registry = get_registry()
        self._local = threading.local()   # last_model (thread-local)

    # -- rejim boshqaruvi ---------------------------------------------------

    def set_mode(self, mode: str, manual_model: str = "") -> None:
        self._mode = mode if mode in (
            MODE_AUTO, MODE_SMART, MODE_FAST, MODE_CODING, MODE_REASONING, MODE_MANUAL
        ) else MODE_AUTO
        if mode == MODE_MANUAL and manual_model:
            self._manual_model = self._registry.resolve(manual_model)

    def set_allow_paid(self, allow: bool) -> None:
        self._allow_paid = allow

    # -- model tanlash ------  -----------------------------------------------

    def _task_for_mode(self, classified_task: str) -> str:
        """Rejim bo'yicha vazifani aniqlaydi."""
        mapping = {
            MODE_FAST: TASK_FAST,
            MODE_CODING: TASK_CODING,
            MODE_REASONING: TASK_REASONING,
            MODE_SMART: classified_task,   # kuchli model, lekin vazifa bir xil
        }
        return mapping.get(self._mode, classified_task)

    def _build_chain(
        self,
        task: str,
        require_tools: bool,
        require_vision: bool,
    ) -> list[str]:
        """
        Rejimga va vazifaga mos model zanjirini qaytaradi.
        """
        if self._mode == MODE_MANUAL and self._manual_model:
            # Manual: foydalanuvchi modeli birinchi, keyin fallback
            chain = self._registry.fallback_chain(
                self._manual_model, task, require_tools, require_vision, self._allow_paid
            )
            return chain if chain else [self._manual_model]

        effective_task = self._task_for_mode(task)
        candidates = self._registry.for_task(
            effective_task, require_tools, require_vision, self._allow_paid
        )

        if self._mode == MODE_SMART:
            # Smart: priority ga teskari (kuchli model birinchi)
            candidates = sorted(candidates, key=lambda s: s.priority)
        elif self._mode == MODE_FAST:
            # Fast: eng engil (yuqori priority raqam = kam resurs)
            candidates = sorted(candidates, key=lambda s: -s.priority)

        if not candidates:
            # Hech narsa topilmasa — default model
            return self._registry.fallback_chain(
                self._default_model, task, require_tools, require_vision, self._allow_paid
            ) or [self._default_model]

        # Birinchi modeldan boshlab fallback zanjirini quramiz
        chain = self._registry.fallback_chain(
            candidates[0].model_id, task, require_tools, require_vision, self._allow_paid
        )
        return chain

    def _last_model(self) -> str | None:
        return getattr(self._local, "last_model", None)

    def _client_for(self, model_id: str) -> _OpenRouterClient:
        return _OpenRouterClient.get(self._api_key, model_id)

    # -- asosiy chat --------------------------------------------------------

    def chat(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        require_tools = bool(tools)
        require_vision = _has_image_in_messages(messages)
        task = classify_task(messages, tools, has_image=require_vision)
        chain = self._build_chain(task, require_tools, require_vision)

        # Multi-round tool sikli: oldingi model izchilligi uchun birinchi saqlaymiz
        last = self._last_model()
        if _is_tool_round(messages) and last and last in chain:
            chain = [last] + [m for m in chain if m != last]

        # Cooldown filtri
        available = [m for m in chain if not self._monitor.in_cooldown(m)]
        for m in chain:
            if m not in available:
                self._monitor.record_skip(m)
        if not available:
            available = chain   # hammasi cooldown'da — baribir urinib ko'ramiz

        logger.info("router: mode=%s task=%s chain=%s", self._mode, task, available)

        last_error: Exception | None = None
        for index, model_id in enumerate(available):
            # Vision talab qilsa va model qo'llamasa — o'tkazib yuboramiz
            spec = self._registry.get(model_id)
            if require_vision and spec and not spec.supports_vision:
                logger.debug("router: %s vision qo'llamaydi, o'tkazildi", model_id)
                continue

            # Pullik modelga ruxsatsiz o'tish bloklanadi (§ 7)
            if spec and spec.is_paid and not self._allow_paid:
                logger.debug("router: %s pullik, ruxsat yo'q — o'tkazildi", model_id)
                continue

            # Tools'ni faqat qo'llaydigan modelga yuboramiz
            prepared_tools = tools if (not spec or spec.supports_tools) else None

            client = self._client_for(model_id)
            started = self._clock()
            try:
                if max_tokens is not None:
                    try:
                        response = client.chat(
                            messages, tools=prepared_tools, max_tokens=max_tokens
                        )
                    except TypeError:
                        response = client.chat(messages, tools=prepared_tools)
                else:
                    response = client.chat(messages, tools=prepared_tools)
            except Exception as exc:
                latency_ms = max(0.0, (self._clock() - started) * 1000)
                kind = classify_error(exc)
                has_next = index < len(available) - 1
                do_fallback = has_next and kind in FALLBACK_ERRORS

                self._monitor.record_failure(
                    model_id, latency_ms, exc,
                    error_kind=kind, fallback=do_fallback,
                )
                logger.warning(
                    "router: %s xato (%s, %.0fms): %s%s",
                    model_id, kind, latency_ms, exc,
                    " — keyingi modelga o'tiladi" if do_fallback else " — to'xtaydi",
                )
                if kind in HARD_STOP_ERRORS or kind not in FALLBACK_ERRORS:
                    raise   # 401/403/402 yoki kutilmagan xato — fallback yo'q
                last_error = exc
                continue

            latency_ms = max(0.0, (self._clock() - started) * 1000)
            usage = response.usage or {}
            self._monitor.record_success(model_id, latency_ms, usage)
            self._local.last_model = model_id
            if not response.model:
                response.model = model_id
            logger.info(
                "router: %s javob berdi (mode=%s task=%s %.0fms %s token)",
                model_id, self._mode, task, latency_ms, usage.get("total_tokens", 0),
            )
            return response

        raise RuntimeError(
            f"Barcha OpenRouter modellari ishlamadi (mode={self._mode} task={task}): {last_error}"
        )

    def describe_image(self, image_path: str | bytes, prompt: str) -> str:
        """Vision modellarga yo'naltiradi (yo'l yoki xotiradagi baytlar)."""
        vision_specs = self._registry.for_task(
            TASK_VISION, require_vision=True, allow_paid=self._allow_paid
        )
        chain = [s.model_id for s in vision_specs] or [self._default_model]
        last_error: Exception | None = None
        for model_id in chain:
            if self._monitor.in_cooldown(model_id):
                continue
            client = self._client_for(model_id)
            started = self._clock()
            try:
                result = client.describe_image(image_path, prompt)
                self._monitor.record_success(model_id, (self._clock() - started) * 1000, {})
                return result
            except Exception as exc:
                kind = classify_error(exc)
                self._monitor.record_failure(
                    model_id, (self._clock() - started) * 1000, exc,
                    error_kind=kind, fallback=kind in FALLBACK_ERRORS,
                )
                if kind in HARD_STOP_ERRORS:
                    raise
                last_error = exc
        raise RuntimeError(f"Rasm tahlili uchun hech qanday vision model ishlamadi: {last_error}")

    def transcribe_audio(self, audio_path: str) -> str:
        raise NotImplementedError(
            "OpenRouter orqali audio transkripsiya qo'llab-quvvatlanmaydi. "
            "Ovozli xabarlar uchun GROQ_API_KEY ishlating."
        )

    # -- monitoring ---------------------------------------------------------

    def get_stats(self) -> list[dict]:
        return self._monitor.all_stats()

    def get_summary(self) -> str:
        reg = self._registry.summary()
        mon = self._monitor.summary()
        mode_info = f"Rejim: {self._mode}"
        if self._mode == MODE_MANUAL:
            mode_info += f" | Model: {self._manual_model}"
        return f"{mode_info}\n\n{reg}\n\n{mon}"


# ---------------------------------------------------------------------------
# Factory funksiyalari
# ---------------------------------------------------------------------------
def build_router_from_config() -> ModelRouter:
    """config.yaml / .env asosida ModelRouter yaratadi."""
    from core.config import config

    # config.yaml da openrouter_registry bo'lsa registryga yuklaymiz
    raw_registry = getattr(config, "openrouter_registry", None) or []
    if raw_registry:
        get_registry().load_from_config(raw_registry)

    return ModelRouter(
        api_key=config.openrouter_api_key,
        default_model=config.openrouter_model,
        mode=getattr(config, "openrouter_mode", MODE_AUTO),
        manual_model=getattr(config, "openrouter_manual_model", ""),
        cooldown_seconds=getattr(config, "openrouter_router_cooldown", 60),
        allow_paid=getattr(config, "openrouter_allow_paid", False),
    )
