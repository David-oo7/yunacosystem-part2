"""
OpenRouter multi-model router.

Bitta OpenRouter API kaliti orqali beshta bepul model ishlatiladi. Har bir
so'rov uchun vazifa turi aniqlanadi va shu vazifaga mos model tanlanadi:

    oddiy suhbat      -> Gemma 4 31B
    murakkab tahlil   -> Nemotron 3 Ultra
    kod yozish/tahlil -> North Mini Code
    tool calling      -> Xing4.0 29B
    yengil vazifalar  -> LFM3 1.7B

Muhim qoidalar:
  - Kalit faqat `.env` dagi OPENROUTER_API_KEY dan olinadi (kodda yo'q).
  - Model faqat transport/server xatosida almashtiriladi (429, 5xx, timeout,
    tarmoq uzilishi, model mavjud emas). Noto'g'ri (lekin muvaffaqiyatli)
    javob API xatosi hisoblanmaydi.
  - 401/403 (kalit muammosi) butun zanjirni sinab ko'rishdan oldin to'xtaydi -
    chunki bitta kalit hamma model uchun bir xil.
  - Tool'lar faqat ularni qo'llab-quvvatlaydigan modelga yuboriladi.
  - Har bir chaqiruv monitoringga yoziladi: model, kechikish, tokenlar, xato.

OpenRouter katalogi (2026-11 holatiga ko'ra) barcha beshta model uchun
`tools` parametrini qo'llab-quvvatlaydi, lekin bu tekshiruv kodda saqlanadi -
kelajakda model o'zgarsa tool'lar majburan yuborilmaydi.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable

from providers.base import LLMProvider, LLMResponse

logger = logging.getLogger(__name__)

MODEL_GEMMA = "google/gemma-4-31b-it:free"
MODEL_NEMOTRON = "nvidia/nemotron-3-ultra-550b-a55b:free"
MODEL_NORTH = "cohere/north-mini-code:free"
MODEL_XING = "xingchen-agi/xing4.0-29b-a4b:free"
MODEL_LFM3 = "liquid/lfm-3-1.7b:free"

TASK_CHAT = "chat"
TASK_COMPLEX = "complex"
TASK_CODE = "code"
TASK_TOOLS = "tools"
TASK_LIGHT = "light"

TASKS = (TASK_CHAT, TASK_COMPLEX, TASK_CODE, TASK_TOOLS, TASK_LIGHT)


@dataclass(frozen=True)
class ModelSpec:
    model_id: str
    task: str
    label: str
    supports_tools: bool = True
    supports_vision: bool = False
    aliases: tuple[str, ...] = ()


# Foydalanuvchi so'ragan ID'lar. `liquid/lfm3-1.7b:free` OpenRouter katalogida
# yo'q - haqiqiy ID `liquid/lfm-3-1.7b:free`; eski nom alias sifatida qabul
# qilinadi.
MODEL_SPECS: tuple[ModelSpec, ...] = (
    ModelSpec(
        MODEL_GEMMA, TASK_CHAT, "Gemma 4 31B",
        supports_vision=True,
    ),
    ModelSpec(
        MODEL_NEMOTRON, TASK_COMPLEX, "Nemotron 3 Ultra",
    ),
    ModelSpec(
        MODEL_NORTH, TASK_CODE, "North Mini Code",
    ),
    ModelSpec(
        MODEL_XING, TASK_TOOLS, "Xing4.0 29B",
    ),
    ModelSpec(
        MODEL_LFM3, TASK_LIGHT, "LFM3 1.7B",
        aliases=("liquid/lfm3-1.7b:free", "liquid/lfm3-1.7b"),
    ),
)

MODEL_BY_ID = {spec.model_id: spec for spec in MODEL_SPECS}

_ALIASES = {
    alias.lower(): spec.model_id
    for spec in MODEL_SPECS
    for alias in spec.aliases
}


def resolve_model(model_id: str) -> str:
    """Model ID yoki aliasni haqiqiy OpenRouter ID'ga aylantiradi."""
    value = str(model_id or "").strip()
    return _ALIASES.get(value.lower(), value)


def model_spec(model_id: str) -> ModelSpec | None:
    return MODEL_BY_ID.get(resolve_model(model_id))


def supports_tools(model_id: str) -> bool:
    spec = model_spec(model_id)
    return bool(spec and spec.supports_tools)


def supports_vision(model_id: str) -> bool:
    spec = model_spec(model_id)
    return bool(spec and spec.supports_vision)


# Boshlang'ich taqsimot (config.yaml dagi `openrouter_router_models` bilan
# almashtirish mumkin).
DEFAULT_ROUTES = {
    TASK_CHAT: MODEL_GEMMA,
    TASK_COMPLEX: MODEL_NEMOTRON,
    TASK_CODE: MODEL_NORTH,
    TASK_TOOLS: MODEL_XING,
    TASK_LIGHT: MODEL_LFM3,
}

# Zaxira tartibi: birinchi model transport xatosi bersa, keyingisi sinaladi.
FALLBACK_CHAINS = {
    TASK_CHAT: (MODEL_GEMMA, MODEL_LFM3, MODEL_XING, MODEL_NORTH, MODEL_NEMOTRON),
    TASK_LIGHT: (MODEL_LFM3, MODEL_GEMMA, MODEL_XING, MODEL_NORTH, MODEL_NEMOTRON),
    TASK_TOOLS: (MODEL_XING, MODEL_GEMMA, MODEL_NEMOTRON, MODEL_NORTH, MODEL_LFM3),
    TASK_CODE: (MODEL_NORTH, MODEL_GEMMA, MODEL_NEMOTRON, MODEL_XING, MODEL_LFM3),
    TASK_COMPLEX: (MODEL_NEMOTRON, MODEL_GEMMA, MODEL_NORTH, MODEL_XING, MODEL_LFM3),
}

# ---- Vazifa tasniflash (deterministik, LLM'siz) --------------------------

# Harakat/tool talab qiladigan so'zlar (o'zbekcha o'zaklar).
_ACTION_RE = re.compile(
    r"(?<![a-z'])(?:och|ochib|yop|o['\u02bb\u2018]?chir|ishga tush|qayta ishga|"
    r"qidir|topib|ko['\u02bb\u2018]?rsat|yubor|jo['\u02bb\u2018]?nat|"
    r"skrinshot|screenshot|kamera|camera|video|musiqa|music|qo['\u02bb\u2018]?shiq|"
    r"ovoz|volume|balandlik|yorqinlik|brightness|parda|wifi|ping|terminal|"
    r"buyruq|komanda|process|jarayon|batareya|quvvat|cpu|ram|disk|eslatma|"
    r"reminder|kalendar|bluetooth|ilova|oyna|klaviatura|sichqon|clipboard|"
    r"bufer|uyqu|shutdown|restart|power|wake|uyg['\u02bb\u2018]?ot|bloklash|"
    r"tarmoq|ipconfig|speedtest|bildirishnoma|notify)\w*"
)

# Kod yozish/tahlil bilan bog'liq so'zlar.
_CODE_RE = re.compile(
    r"(```|`[^`]+`|(?<![a-z])(?:python|javascript|typescript|kotlin|golang|"
    r"rust|java|c\+\+|c#|html|css|sql|json|yaml|regex|api|debug|traceback|"
    r"refactor|script|function|class|commit|git|bug|npm|pip)(?![a-z])|"
    r"(?<![a-z])(?:kod|dastur|algoritm|funksiya|skript|xato|kompilyat|sinteks)\w*)",
    re.IGNORECASE,
)

# Chuqur tahlil / murakkab mulohaza.
_COMPLEX_RE = re.compile(
    r"(?<![a-z])(?:tahlil|analiz|solishtir|taqqosla|strategiya|rejalashtir|"
    r"sabab|xulosa|hisobot|matematik|hisobla|mantiq|izohla|tushuntir|"
    r"optimallashtir|bashorat|arxitektura|nega|farqi|ta['\u02bb\u2018]?sir|"
    r"risk|yechim|murakkab|batafsil)",
    re.IGNORECASE,
)

# Faqat qisqa tasdiq/salomlashuv - eng yengil model.
_LIGHT_RE = re.compile(
    r"^(?:salom|assalomu alaykum|assalom|qalaysan|qandaysan|rahmat|raxmat|"
    r"mayli|xo['\u02bb\u2018]?p|xop|ok|okay|ha|yo['\u02bb\u2018]?q|yaxshi|"
    r"zo['\u02bb\u2018]?r|super|hello|hi)[\s!.?]*$",
    re.IGNORECASE,
)


def _last_user_text(messages: list[dict]) -> str:
    for message in reversed(messages or []):
        if message.get("role") != "user":
            continue
        content = message.get("content")
        if isinstance(content, list):
            parts = []
            for block in content:
                if isinstance(block, dict) and block.get("type") == "text":
                    parts.append(str(block.get("text") or ""))
            return " ".join(parts)
        return str(content or "")
    return ""


def _is_tool_round(messages: list[dict]) -> bool:
    """Tool natijalari qaytarilgan raundmi? (multi-round davomiylik)."""
    for message in messages or []:
        if message.get("role") == "tool":
            return True
        if message.get("role") == "assistant" and message.get("tool_calls"):
            return True
    return False


def _has_image(messages: list[dict]) -> bool:
    for message in messages or []:
        content = message.get("content")
        if isinstance(content, list):
            for block in content:
                if isinstance(block, dict) and block.get("type") == "image_url":
                    return True
    return False


def classify_task(messages: list[dict], tools: list[dict] | None = None) -> str:
    """Xabar matnidan vazifa turini aniqlaydi.

    Tartib muhim: tool natijasi qaytayotgan raund har doim tool modelida
    davom etadi, keyin aniq harakat so'zlari, keyin kod, keyin tahlil.
    """
    if _is_tool_round(messages):
        return TASK_TOOLS
    text = _last_user_text(messages).strip().lower()
    if not text:
        return TASK_CHAT
    if _ACTION_RE.search(text):
        return TASK_TOOLS
    if _CODE_RE.search(text):
        return TASK_CODE
    if len(text) >= 600 or _COMPLEX_RE.search(text):
        return TASK_COMPLEX
    if _LIGHT_RE.match(text):
        return TASK_LIGHT
    return TASK_CHAT


# ---- Xato tasnifi --------------------------------------------------------

ERROR_AUTH = "auth"
ERROR_REQUEST = "request"
ERROR_RATE_LIMIT = "rate_limit"
ERROR_QUOTA = "quota"
ERROR_TIMEOUT = "timeout"
ERROR_SERVER = "server"
ERROR_UNAVAILABLE = "unavailable"
ERROR_NETWORK = "network"
ERROR_UNKNOWN = "unknown"

# Faqat shu turlarda keyingi modelga o'tiladi.
FALLBACK_ERRORS = {
    ERROR_RATE_LIMIT,
    ERROR_QUOTA,
    ERROR_TIMEOUT,
    ERROR_SERVER,
    ERROR_UNAVAILABLE,
    ERROR_NETWORK,
    ERROR_UNKNOWN,
}


def _status_code(exc: Exception) -> int | None:
    for attr in ("status_code", "http_status"):
        value = getattr(exc, attr, None)
        if isinstance(value, int):
            return value
    response = getattr(exc, "response", None)
    value = getattr(response, "status_code", None)
    if isinstance(value, int):
        return value
    match = re.search(r"\b(4\d{2}|5\d{2})\b", str(exc))
    return int(match.group(1)) if match else None


def classify_error(exc: Exception) -> str:
    """Xatoni turga ajratadi (fallback qarori uchun)."""
    name = type(exc).__name__.lower()
    status = _status_code(exc)
    text = str(exc).lower()

    if status in (401, 403) or "authenticationerror" in name or "permissiondenied" in name:
        return ERROR_AUTH
    if status == 429 or "ratelimit" in name:
        return ERROR_RATE_LIMIT
    if status == 402 or "insufficient_quota" in text or "insufficient credits" in text:
        return ERROR_QUOTA
    if status == 408 or "timeout" in name or isinstance(exc, TimeoutError):
        return ERROR_TIMEOUT
    if status == 404 or "notfound" in name or "model_not_found" in text:
        return ERROR_UNAVAILABLE
    if status is not None and 500 <= status <= 599:
        return ERROR_SERVER
    if "internal" in name:
        return ERROR_SERVER
    if status in (400, 422):
        # Modelning o'zi bilan bog'liq bo'lsa - boshqa modelga o'tish mantiqan.
        if any(k in text for k in ("model", "no endpoints", "not supported")):
            return ERROR_UNAVAILABLE
        return ERROR_REQUEST
    if "connection" in name or isinstance(exc, ConnectionError):
        return ERROR_NETWORK
    if "badrequest" in name:
        return ERROR_REQUEST
    if isinstance(exc, OSError):
        return ERROR_NETWORK
    return ERROR_UNKNOWN


def should_fallback(exc: Exception) -> bool:
    return classify_error(exc) in FALLBACK_ERRORS


# ---- Monitoring ----------------------------------------------------------

@dataclass
class ModelStats:
    model_id: str
    label: str
    task: str
    requests: int = 0
    successes: int = 0
    failures: int = 0
    fallbacks: int = 0
    skipped: int = 0
    total_latency_ms: float = 0.0
    last_latency_ms: float = 0.0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    last_error_kind: str = ""
    last_error: str = ""
    last_used_at: float | None = None

    def as_dict(self) -> dict:
        avg = self.total_latency_ms / self.successes if self.successes else 0.0
        return {
            "model": self.model_id,
            "label": self.label,
            "task": self.task,
            "requests": self.requests,
            "successes": self.successes,
            "failures": self.failures,
            "fallbacks": self.fallbacks,
            "skipped": self.skipped,
            "avg_latency_ms": round(avg, 1),
            "last_latency_ms": round(self.last_latency_ms, 1),
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "last_error_kind": self.last_error_kind,
            "last_error": self.last_error,
            "last_used_at": self.last_used_at,
        }


class RouterMonitor:
    """Model statistikasi: model, kechikish, tokenlar, xatolar, cooldown."""

    def __init__(self, clock: Callable[[], float] = time.monotonic,
                 cooldown_seconds: float = 60.0, max_error_len: int = 300):
        self._clock = clock
        self.cooldown_seconds = max(0.0, float(cooldown_seconds))
        self._max_error_len = max_error_len
        self._lock = threading.Lock()
        self._stats: dict[str, ModelStats] = {
            spec.model_id: ModelStats(spec.model_id, spec.label, spec.task)
            for spec in MODEL_SPECS
        }
        self._cooldown_until: dict[str, float] = {}
        self._events: deque[dict] = deque(maxlen=50)

    def _stat(self, model_id: str) -> ModelStats | None:
        resolved = resolve_model(model_id)
        if resolved not in self._stats:
            self._stats[resolved] = ModelStats(resolved, resolved, "")
        return self._stats.get(resolved)

    def record_success(self, model_id: str, latency_ms: float, usage: dict | None = None) -> None:
        usage = usage or {}
        prompt = int(usage.get("prompt_tokens") or 0)
        completion = int(usage.get("completion_tokens") or 0)
        total = int(usage.get("total_tokens") or 0) or (prompt + completion)
        with self._lock:
            stat = self._stat(model_id)
            if stat is None:
                return
            stat.requests += 1
            stat.successes += 1
            stat.total_latency_ms += latency_ms
            stat.last_latency_ms = latency_ms
            stat.prompt_tokens += prompt
            stat.completion_tokens += completion
            stat.total_tokens += total
            stat.last_error_kind = ""
            stat.last_error = ""
            stat.last_used_at = self._clock()
            self._cooldown_until.pop(stat.model_id, None)
            self._events.append({
                "model": stat.model_id,
                "ok": True,
                "latency_ms": round(latency_ms, 1),
                "tokens": total,
            })

    def record_failure(self, model_id: str, latency_ms: float, exc: Exception,
                       error_kind: str | None = None, fallback: bool = False) -> str:
        kind = error_kind or classify_error(exc)
        with self._lock:
            stat = self._stat(model_id)
            if stat is None:
                return kind
            stat.requests += 1
            stat.failures += 1
            stat.last_latency_ms = latency_ms
            stat.last_error_kind = kind
            stat.last_error = str(exc)[: self._max_error_len]
            stat.last_used_at = self._clock()
            if fallback:
                stat.fallbacks += 1
            if kind in (ERROR_RATE_LIMIT, ERROR_QUOTA, ERROR_SERVER, ERROR_NETWORK):
                self._cooldown_until[stat.model_id] = self._clock() + self.cooldown_seconds
            self._events.append({
                "model": stat.model_id,
                "ok": False,
                "latency_ms": round(latency_ms, 1),
                "error_kind": kind,
                "error": str(exc)[: self._max_error_len],
            })
        return kind

    def record_skip(self, model_id: str) -> None:
        with self._lock:
            stat = self._stat(model_id)
            if stat is not None:
                stat.skipped += 1

    def in_cooldown(self, model_id: str) -> bool:
        with self._lock:
            resolved = resolve_model(model_id)
            return self._cooldown_until.get(resolved, 0.0) > self._clock()

    def snapshot(self) -> dict:
        with self._lock:
            now = self._clock()
            return {
                "cooldown_seconds": self.cooldown_seconds,
                "models": {
                    model_id: {
                        **stat.as_dict(),
                        "cooldown_remaining": round(
                            max(0.0, self._cooldown_until.get(model_id, 0.0) - now), 1
                        ),
                    }
                    for model_id, stat in self._stats.items()
                },
                "events": list(self._events),
            }

    def status_line(self) -> str:
        """Bir qatorli holat (loglar/CLI uchun)."""
        snap = self.snapshot()
        parts = []
        for model_id, stat in snap["models"].items():
            if not stat["requests"]:
                continue
            error = f" xato={stat['last_error_kind']}" if stat["last_error_kind"] else ""
            parts.append(
                f"{stat['label']}: {stat['successes']}/{stat['requests']} "
                f"({stat['avg_latency_ms']:.0f}ms, {stat['total_tokens']} tok{error})"
            )
        return " | ".join(parts) if parts else "router: hali so'rov yo'q"

    def reset(self) -> None:
        with self._lock:
            for spec in MODEL_SPECS:
                self._stats[spec.model_id] = ModelStats(spec.model_id, spec.label, spec.task)
            self._cooldown_until.clear()
            self._events.clear()


# Global monitor - bot, companion va skriptlar bir xil statistikani ko'radi.
MONITOR = RouterMonitor()


def router_status() -> dict:
    return MONITOR.snapshot()


# ---- Router --------------------------------------------------------------

class ModelRouter(LLMProvider):
    """OpenRouter modellari ustidan vazifaga qarab tanlov va fallback."""

    name = "openrouter"

    def __init__(self, api_key: str, default_model: str | None = None,
                 routes: dict | None = None, monitor: RouterMonitor | None = None,
                 provider_factory: Callable[[str], LLMProvider] | None = None,
                 cooldown_seconds: float | None = None,
                 clock: Callable[[], float] = time.monotonic):
        self._api_key = api_key
        self._default_model = resolve_model(default_model or DEFAULT_ROUTES[TASK_CHAT])
        self._monitor = monitor or MONITOR
        self._clock = clock
        if cooldown_seconds is not None:
            self._monitor.cooldown_seconds = max(0.0, float(cooldown_seconds))
        self._provider_factory = provider_factory
        self._providers: dict[str, LLMProvider] = {}
        self._providers_lock = threading.Lock()
        self._local = threading.local()

        merged = dict(DEFAULT_ROUTES)
        for task, model in (routes or {}).items():
            task_key = str(task).strip().lower()
            if task_key in merged and model:
                merged[task_key] = resolve_model(model)
        self.routes = merged

    # -- provider cache ---------------------------------------------------
    def _provider_for(self, model_id: str) -> LLMProvider:
        with self._providers_lock:
            provider = self._providers.get(model_id)
            if provider is not None:
                return provider
            if self._provider_factory is not None:
                provider = self._provider_factory(model_id)
            else:
                # SDK'ning o'zi qayta urinmasin: model almashtirishni router
                # boshqaradi, aks holda 429'da 40+ soniya kutib qolamiz.
                from providers.openrouter_provider import OpenRouterProvider
                provider = OpenRouterProvider(
                    self._api_key, model_id, timeout=90.0, max_retries=0
                )
            self._providers[model_id] = provider
            return provider

    # -- routing ----------------------------------------------------------
    def _chain_for(self, task: str, tools: list[dict] | None) -> list[str]:
        primary = self.routes.get(task, DEFAULT_ROUTES[TASK_CHAT])
        chain = [primary] + [m for m in FALLBACK_CHAINS.get(task, ()) if m != primary]
        if tools:
            # Tool'ni qo'llab-quvvatlamaydigan model umuman sinalmaydi.
            chain = [m for m in chain if supports_tools(m)]
        if not chain:
            chain = [self._default_model]
        return chain

    def _tools_for(self, model_id: str, tools: list[dict] | None) -> list[dict] | None:
        if not tools:
            return None
        if not supports_tools(model_id):
            logger.info(
                "router: %s tool calling'ni qo'llab-quvvatlamaydi - tool'siz so'rov",
                model_id,
            )
            return None
        return tools

    def _last_model(self) -> str | None:
        return getattr(self._local, "last_model", None)

    def chat(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        task = classify_task(messages, tools)
        chain = self._chain_for(task, tools)

        # Multi-round tool sikli: oldingi model tool'ni qo'llab-quvvatlasa,
        # javob izchil bo'lishi uchun o'sha modelda davom etamiz.
        last_model = self._last_model()
        if _is_tool_round(messages) and last_model and last_model in chain:
            chain = [last_model] + [m for m in chain if m != last_model]

        # Rasm bo'lsa - vision model birinchi.
        if _has_image(messages):
            vision = [m for m in chain if supports_vision(m)]
            chain = vision + [m for m in chain if m not in vision]

        # Cooldown: yaqinda 429/5xx bergan modelni vaqtincha chetlab o'tamiz.
        available = [m for m in chain if not self._monitor.in_cooldown(m)]
        for model_id in chain:
            if model_id not in available:
                self._monitor.record_skip(model_id)
        if not available:
            # Hammasi cooldown'da bo'lsa, baribir urinib ko'ramiz.
            available = chain

        logger.info("router: task=%s chain=%s", task, available)

        last_error: Exception | None = None
        for index, model_id in enumerate(available):
            provider = self._provider_for(model_id)
            prepared_tools = self._tools_for(model_id, tools)
            started = self._clock()
            try:
                if max_tokens is not None:
                    try:
                        response = provider.chat(
                            messages, tools=prepared_tools, max_tokens=max_tokens
                        )
                    except TypeError:
                        response = provider.chat(messages, tools=prepared_tools)
                else:
                    response = provider.chat(messages, tools=prepared_tools)
            except Exception as exc:  # noqa: BLE001 - xato turi bo'yicha qaror
                latency_ms = max(0.0, (self._clock() - started) * 1000)
                kind = classify_error(exc)
                has_next = index < len(available) - 1
                fallback = has_next and kind in FALLBACK_ERRORS
                self._monitor.record_failure(
                    model_id, latency_ms, exc, error_kind=kind, fallback=fallback
                )
                logger.warning(
                    "router: %s xato (%s, %.0fms): %s%s",
                    model_id, kind, latency_ms, exc,
                    " - keyingi modelga o'tiladi" if fallback else " - fallback yo'q",
                )
                if kind not in FALLBACK_ERRORS:
                    raise
                last_error = exc
                if not has_next:
                    break
                continue

            latency_ms = max(0.0, (self._clock() - started) * 1000)
            usage = response.usage or {}
            self._monitor.record_success(model_id, latency_ms, usage)
            self._local.last_model = model_id
            logger.info(
                "router: %s javob berdi (task=%s, %.0fms, %s token)",
                model_id, task, latency_ms, usage.get("total_tokens", 0),
            )
            if not response.model:
                response.model = model_id
            return response

        raise RuntimeError(
            f"Barcha OpenRouter modellari ishlamadi: {last_error}"
        )

    # -- media ------------------------------------------------------------
    def describe_image(self, image_path: str | bytes, prompt: str) -> str:
        """Rasm tahlili: Gemma 4 (vision) -> zaxira model."""
        chain = [m for m in FALLBACK_CHAINS[TASK_CHAT] if supports_vision(m)]
        if self._default_model not in chain:
            chain.append(self._default_model)

        last_error: Exception | None = None
        for model_id in chain:
            provider = self._provider_for(model_id)
            started = self._clock()
            try:
                text = provider.describe_image(image_path, prompt)
            except Exception as exc:  # noqa: BLE001
                latency_ms = max(0.0, (self._clock() - started) * 1000)
                kind = classify_error(exc)
                self._monitor.record_failure(model_id, latency_ms, exc, error_kind=kind,
                                             fallback=kind in FALLBACK_ERRORS)
                if kind not in FALLBACK_ERRORS:
                    raise
                last_error = exc
                continue
            self._monitor.record_success(
                model_id, max(0.0, (self._clock() - started) * 1000), {}
            )
            return text
        raise RuntimeError(f"Rasm tahlili uchun model topilmadi: {last_error}")

    def transcribe_audio(self, audio_path: str) -> str:
        raise NotImplementedError(
            "OpenRouter orqali audio transkripsiya qo'llab-quvvatlanmaydi. "
            "Ovozli xabarlar uchun GROQ_API_KEY ishlating."
        )


def build_router_from_config() -> ModelRouter:
    """config.yaml/.env asosida router yaratadi (factory ishlatadi)."""
    from core.config import config

    return ModelRouter(
        api_key=config.openrouter_api_key,
        default_model=config.openrouter_model,
        routes=config.openrouter_router_models,
        cooldown_seconds=config.openrouter_router_cooldown,
    )
