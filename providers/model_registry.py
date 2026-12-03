"""
MODEL REGISTRY — Yuna AI modellarini konfiguratsiyadan boshqarish.

Har bir model uchun:
  - OpenRouter model ID
  - Vazifa kategoriyalari (chat, fast, coding, reasoning, vision, backup)
  - Imkoniyatlar (supports_tools, supports_vision, context_limit)
  - Faollik holati va prioritet
  - Fallback zanjiri

Model ID va availability vaqt o'tishi bilan o'zgarishi mumkin;
shuning uchun konfiguratsiya (config.yaml / openrouter_models sektsiyasi)
orqali istalgan vaqt yangilanadi — kodda qattiq belgilanmagan.
"""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Vazifa kategoriyalari
# ---------------------------------------------------------------------------
TASK_CHAT      = "chat"       # Kundalik suhbat
TASK_FAST      = "fast"       # Tez va sodda so'rovlar
TASK_CODING    = "coding"     # Dasturlash / debugging
TASK_REASONING = "reasoning"  # Murakkab tahlil va rejalashtirish
TASK_VISION    = "vision"     # Rasm / screenshot tahlili
TASK_BACKUP    = "backup"     # Zaxira (asosiy model ishlamagan holat)

ALL_TASKS = (TASK_CHAT, TASK_FAST, TASK_CODING, TASK_REASONING, TASK_VISION, TASK_BACKUP)

# Ishlash rejimlari
MODE_AUTO      = "auto"       # Vazifaga mos modelni o'zi tanlaydi
MODE_SMART     = "smart"      # Sifatga ustuvorlik — kuchli model
MODE_FAST      = "fast"       # Tez javob — engil model
MODE_CODING    = "coding"     # Coding modellaridan foydalanadi
MODE_REASONING = "reasoning"  # Reasoning modellariga ustuvorlik
MODE_MANUAL    = "manual"     # Foydalanuvchi modelni o'zi tanlaydi

ALL_MODES = (MODE_AUTO, MODE_SMART, MODE_FAST, MODE_CODING, MODE_REASONING, MODE_MANUAL)


# ---------------------------------------------------------------------------
# ModelSpec — bitta model ta'rifi
# ---------------------------------------------------------------------------
@dataclass
class ModelSpec:
    model_id: str
    display_name: str
    tasks: tuple[str, ...]          # Bu model qaysi vazifalarda ishlatiladi
    supports_tools: bool = True
    supports_vision: bool = False
    context_limit: int = 8192       # Taxminiy token limiti
    enabled: bool = True
    priority: int = 50              # 0=eng yuqori ustunlik, 100=eng past
    is_paid: bool = False           # Pullik model: cost_policy tekshiriladi
    fallback_ids: tuple[str, ...] = field(default_factory=tuple)
    aliases: tuple[str, ...] = field(default_factory=tuple)
    notes: str = ""                 # Qo'shimcha ma'lumot

    @property
    def task_set(self) -> frozenset[str]:
        return frozenset(self.tasks)

    def supports_task(self, task: str) -> bool:
        return task in self.task_set

    def to_dict(self) -> dict[str, Any]:
        return {
            "model_id": self.model_id,
            "display_name": self.display_name,
            "tasks": list(self.tasks),
            "supports_tools": self.supports_tools,
            "supports_vision": self.supports_vision,
            "context_limit": self.context_limit,
            "enabled": self.enabled,
            "priority": self.priority,
            "is_paid": self.is_paid,
            "fallback_ids": list(self.fallback_ids),
            "notes": self.notes,
        }


# ---------------------------------------------------------------------------
# Standart model ro'yxati (config.yaml orqali ustidan yoziladi)
# ---------------------------------------------------------------------------
_DEFAULT_SPECS: list[ModelSpec] = [
    ModelSpec(
        model_id="google/gemma-4-31b-it:free",
        display_name="Gemma 4 31B",
        tasks=(TASK_CHAT, TASK_FAST, TASK_VISION),
        supports_tools=True,
        supports_vision=True,
        context_limit=32768,
        priority=10,
        fallback_ids=(
            "meta-llama/llama-3.3-70b-instruct:free",
            "qwen/qwen-2.5-72b-instruct:free",
        ),
        notes="Asosiy suhbat va rasm tahlili uchun",
    ),
    ModelSpec(
        model_id="meta-llama/llama-3.3-70b-instruct:free",
        display_name="Llama 3.3 70B",
        tasks=(TASK_CHAT, TASK_REASONING, TASK_BACKUP),
        supports_tools=True,
        supports_vision=False,
        context_limit=131072,
        priority=20,
        fallback_ids=(
            "qwen/qwen-2.5-72b-instruct:free",
            "google/gemma-4-31b-it:free",
        ),
        notes="Murakkab tahlil va zaxira uchun",
    ),
    ModelSpec(
        model_id="qwen/qwen-2.5-coder-32b-instruct:free",
        display_name="Qwen 2.5 Coder 32B",
        tasks=(TASK_CODING,),
        supports_tools=True,
        supports_vision=False,
        context_limit=32768,
        priority=10,
        fallback_ids=(
            "meta-llama/llama-3.3-70b-instruct:free",
            "deepseek/deepseek-r1:free",
        ),
        notes="Asosiy kod yozish va debugging uchun",
    ),
    ModelSpec(
        model_id="qwen/qwen-2.5-72b-instruct:free",
        display_name="Qwen 2.5 72B",
        tasks=(TASK_CHAT, TASK_CODING, TASK_REASONING, TASK_BACKUP),
        supports_tools=True,
        supports_vision=False,
        context_limit=32768,
        priority=30,
        fallback_ids=(
            "meta-llama/llama-3.3-70b-instruct:free",
        ),
        notes="Tool calling va universal model",
    ),
    ModelSpec(
        model_id="deepseek/deepseek-r1:free",
        display_name="DeepSeek R1",
        tasks=(TASK_REASONING,),
        supports_tools=False,
        supports_vision=False,
        context_limit=65536,
        priority=15,
        fallback_ids=(
            "meta-llama/llama-3.3-70b-instruct:free",
        ),
        notes="Murakkab reasoning uchun (tool calling yo'q)",
    ),
    ModelSpec(
        model_id="liquid/lfm-3-1.7b:free",
        display_name="LFM3 1.7B",
        tasks=(TASK_FAST, TASK_BACKUP),
        supports_tools=True,
        supports_vision=False,
        context_limit=8192,
        priority=80,
        fallback_ids=(
            "google/gemma-4-31b-it:free",
        ),
        aliases=("liquid/lfm3-1.7b:free", "liquid/lfm3-1.7b"),
        notes="Yengil va tez vazifalar uchun",
    ),
]


# ---------------------------------------------------------------------------
# ModelRegistry — markaziy boshqaruv
# ---------------------------------------------------------------------------
class ModelRegistry:
    """
    Barcha modellarni yuklaydi, ID/alias bo'yicha qidiradi,
    vazifaga mos modellar ro'yxatini qaytaradi.
    Thread-safe (read-heavy workload uchun).
    """

    def __init__(self):
        self._lock = threading.RLock()
        self._specs: dict[str, ModelSpec] = {}   # model_id -> ModelSpec
        self._aliases: dict[str, str] = {}       # alias -> model_id
        self._load_defaults()

    # -- yuklab olish -------------------------------------------------------

    def _load_defaults(self) -> None:
        with self._lock:
            for spec in _DEFAULT_SPECS:
                self._register(spec)

    def _register(self, spec: ModelSpec) -> None:
        """ModelSpec'ni ro'yxatga qo'shadi (lock ichida chaqiriladi)."""
        self._specs[spec.model_id] = spec
        for alias in spec.aliases:
            self._aliases[alias.lower()] = spec.model_id

    def load_from_config(self, raw: list[dict]) -> None:
        """
        config.yaml dagi `openrouter_registry` ro'yxatidan model ma'lumotlarini
        yuklaydi. Mavjud model ustidan yozadi; yangi model qo'shadi.
        """
        with self._lock:
            for item in raw or []:
                mid = str(item.get("model_id") or "").strip()
                if not mid:
                    logger.warning("registry: model_id bo'sh, o'tkazib yuborildi: %s", item)
                    continue
                existing = self._specs.get(mid)
                if existing:
                    # Faqat konfiguratsiyada berilgan maydonlarni yangilaymiz
                    updated = ModelSpec(
                        model_id=mid,
                        display_name=item.get("display_name", existing.display_name),
                        tasks=tuple(item.get("tasks", list(existing.tasks))),
                        supports_tools=item.get("supports_tools", existing.supports_tools),
                        supports_vision=item.get("supports_vision", existing.supports_vision),
                        context_limit=int(item.get("context_limit", existing.context_limit)),
                        enabled=item.get("enabled", existing.enabled),
                        priority=int(item.get("priority", existing.priority)),
                        is_paid=item.get("is_paid", existing.is_paid),
                        fallback_ids=tuple(item.get("fallback_ids", list(existing.fallback_ids))),
                        aliases=tuple(item.get("aliases", list(existing.aliases))),
                        notes=item.get("notes", existing.notes),
                    )
                else:
                    updated = ModelSpec(
                        model_id=mid,
                        display_name=item.get("display_name", mid),
                        tasks=tuple(item.get("tasks", [TASK_BACKUP])),
                        supports_tools=item.get("supports_tools", True),
                        supports_vision=item.get("supports_vision", False),
                        context_limit=int(item.get("context_limit", 8192)),
                        enabled=item.get("enabled", True),
                        priority=int(item.get("priority", 50)),
                        is_paid=item.get("is_paid", False),
                        fallback_ids=tuple(item.get("fallback_ids", [])),
                        aliases=tuple(item.get("aliases", [])),
                        notes=item.get("notes", ""),
                    )
                self._register(updated)
        logger.info("registry: %d model yuklandi", len(self._specs))

    # -- qidirish -----------------------------------------------------------

    def resolve(self, model_id: str) -> str:
        """Alias yoki model_id'ni haqiqiy model_id'ga aylantiradi."""
        key = (model_id or "").strip().lower()
        return self._aliases.get(key, model_id.strip())

    def get(self, model_id: str) -> ModelSpec | None:
        real_id = self.resolve(model_id)
        with self._lock:
            return self._specs.get(real_id)

    def all_specs(self) -> list[ModelSpec]:
        with self._lock:
            return list(self._specs.values())

    def enabled_specs(self) -> list[ModelSpec]:
        with self._lock:
            return [s for s in self._specs.values() if s.enabled]

    # -- vazifaga mos modellar ----------------------------------------------

    def for_task(
        self,
        task: str,
        require_tools: bool = False,
        require_vision: bool = False,
        allow_paid: bool = False,
    ) -> list[ModelSpec]:
        """
        Vazifaga mos, yoqilgan, shartlarga javob beradigan modellarni
        priority bo'yicha saralab qaytaradi.
        """
        with self._lock:
            result = [
                s for s in self._specs.values()
                if s.enabled
                and s.supports_task(task)
                and (not require_tools or s.supports_tools)
                and (not require_vision or s.supports_vision)
                and (allow_paid or not s.is_paid)
            ]
        result.sort(key=lambda s: s.priority)
        return result

    def fallback_chain(
        self,
        model_id: str,
        task: str,
        require_tools: bool = False,
        require_vision: bool = False,
        allow_paid: bool = False,
    ) -> list[str]:
        """
        model_id dan boshlab fallback zanjirini qaytaradi.
        1) ModelSpec.fallback_ids ro'yxati
        2) Keyin vazifaga mos boshqa modellar (prioritet bo'yicha)
        """
        real_id = self.resolve(model_id)
        seen: set[str] = {real_id}
        chain: list[str] = [real_id]

        spec = self.get(real_id)
        if spec:
            for fid in spec.fallback_ids:
                if fid not in seen:
                    seen.add(fid)
                    chain.append(fid)

        for s in self.for_task(task, require_tools, require_vision, allow_paid):
            if s.model_id not in seen:
                seen.add(s.model_id)
                chain.append(s.model_id)

        return chain

    # -- boshqaruv ----------------------------------------------------------

    def set_enabled(self, model_id: str, enabled: bool) -> bool:
        real_id = self.resolve(model_id)
        with self._lock:
            if real_id not in self._specs:
                return False
            spec = self._specs[real_id]
            self._specs[real_id] = ModelSpec(
                **{**spec.__dict__, "enabled": enabled,
                   "tasks": spec.tasks, "fallback_ids": spec.fallback_ids,
                   "aliases": spec.aliases}
            )
        return True

    def set_priority(self, model_id: str, priority: int) -> bool:
        real_id = self.resolve(model_id)
        with self._lock:
            if real_id not in self._specs:
                return False
            spec = self._specs[real_id]
            self._specs[real_id] = ModelSpec(
                **{**spec.__dict__, "priority": int(priority),
                   "tasks": spec.tasks, "fallback_ids": spec.fallback_ids,
                   "aliases": spec.aliases}
            )
        return True

    def summary(self) -> str:
        """Monitoring uchun qisqa hisobot."""
        specs = self.all_specs()
        lines = [f"ModelRegistry: {len(specs)} model"]
        for s in sorted(specs, key=lambda x: x.priority):
            status = "✅" if s.enabled else "⏸️"
            paid = " [PULLIK]" if s.is_paid else ""
            lines.append(
                f"  {status} [{s.priority:3d}] {s.display_name} ({s.model_id})"
                f" | vazifalar: {', '.join(s.tasks)}"
                f" | tools={s.supports_tools} vision={s.supports_vision}{paid}"
            )
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Global singleton
# ---------------------------------------------------------------------------
_registry: ModelRegistry | None = None
_registry_lock = threading.Lock()


def get_registry() -> ModelRegistry:
    global _registry
    if _registry is None:
        with _registry_lock:
            if _registry is None:
                _registry = ModelRegistry()
                _load_from_config(_registry)
    return _registry


def _load_from_config(registry: ModelRegistry) -> None:
    """config.yaml dagi openrouter_registry ro'yxatini yuklaydi."""
    try:
        from core.config import config
        raw = getattr(config, "openrouter_registry", None) or []
        if raw:
            registry.load_from_config(raw)
    except Exception as exc:
        logger.warning("registry: config'dan yuklashda xato: %s", exc)
