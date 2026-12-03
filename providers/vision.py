"""
Vision (rasm ko'rish) model zanjiri - bot ham, backend ham ishlatadi.

Tartib (birinchi ishlagan model javobi qaytadi):
  1. VISION_* (yoki Gemini) - eng aniq sozlama;
  2. faol provider (yuna_backend bo'lmasa);
  3. Yuna backend - rasmni backend o'zi ko'radi (`/api/v1/vision`);
  4. OpenRouter registridagi vision modellar;
  5. Groq.

`yuna_backend` ataylab ikki marta qo'shilmaydi: hub'da backend zanjirning
boshqa bosqichlaridan keyin ishlatiladi, backendning o'zida (cloud/server
rejim) esa umuman qo'shilmaydi - aks holda u o'z-o'ziga so'rov yuborardi.

Butun zanjir VISION_TIMEOUT_SECONDS (yoki berilgan `timeout`) ichida
bajariladi: model yoki tarmoq osilib qolsa, keyingi modelga o'tiladi,
vaqt tugasa darhol xato ko'tariladi (reja 3.3).
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any

from core.config import config

logger = logging.getLogger(__name__)

VISION_TIMEOUT_SECONDS = 60.0

# Vision provider instansiyalari (qayta yaratmaslik uchun)
_VISION_CACHE: dict[str, Any] = {}


def _provider_key(provider) -> str:
    model = (
        getattr(provider, "model_name", "")
        or getattr(provider, "model_id", "")
        or getattr(provider, "_default_model", "")
    )
    return f"{type(provider).__name__}:{model}"


def _vision_providers() -> list:
    chain: list = []
    seen: set[str] = set()

    def add(provider) -> None:
        if provider is None:
            return
        key = _provider_key(provider)
        if key in seen:
            return
        seen.add(key)
        chain.append(provider)

    key = config.vision_key
    if key:
        cache_key = f"vision:{config.vision_model_name}"
        explicit = _VISION_CACHE.get(cache_key)
        if explicit is None:
            try:
                from providers.gemini_provider import GeminiProvider

                explicit = GeminiProvider(
                    key,
                    config.vision_model_name,
                    base_url=config.vision_base_url or None,
                )
                _VISION_CACHE[cache_key] = explicit
            except Exception as exc:  # noqa: BLE001 - zanjirda davom etamiz
                logger.warning("Vision provider yaratilmadi: %s", str(exc)[:160])
                explicit = None
        add(explicit)

    try:
        from providers.factory import get_vision_provider

        active = get_vision_provider()
        if type(active).__name__ != "YunaBackendProvider":
            add(active)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Faol vision provider olinmadi: %s", str(exc)[:160])

    # Yuna backend: rasmni backend o'zi tahlil qiladi (server/app.py).
    # Cloud/server rejimda backend o'z-o'ziga murojaat qilmasligi uchun
    # qo'shilmaydi.
    if not config.cloud_mode and config.role != "server":
        backend = _VISION_CACHE.get("yuna_backend")
        if backend is None:
            try:
                from providers.yuna_backend_provider import YunaBackendProvider

                backend = YunaBackendProvider(
                    base_url=config.yuna_backend_url,
                    api_key=config.backend_api_key,
                    model=config.yuna_backend_model,
                )
                _VISION_CACHE["yuna_backend"] = backend
            except Exception as exc:  # noqa: BLE001
                logger.warning("Backend vision provider yaratilmadi: %s", str(exc)[:160])
                backend = None
        add(backend)

    # OpenRouter registridagi vision modellar (o'z fallback zanjiri bilan).
    if config.openrouter_api_key:
        router = _VISION_CACHE.get("openrouter-vision")
        if router is None:
            try:
                from providers.ai_router import build_router_from_config

                router = build_router_from_config()
                _VISION_CACHE["openrouter-vision"] = router
            except Exception as exc:  # noqa: BLE001
                logger.warning("OpenRouter vision router yaratilmadi: %s", str(exc)[:160])
                router = None
        add(router)

    if config.groq_api_key and not any(
        getattr(p, "name", "") == "groq" for p in chain
    ):
        groq = _VISION_CACHE.get("groq")
        if groq is None:
            try:
                from providers.groq_provider import GroqProvider

                groq = GroqProvider(config.groq_api_key, config.groq_model)
                _VISION_CACHE["groq"] = groq
            except Exception as exc:  # noqa: BLE001
                logger.warning("Groq vision provider yaratilmadi: %s", str(exc)[:160])
                groq = None
        add(groq)

    return chain


def _call_with_timeout(func, timeout: float):
    """`func` ni ko'pi bilan `timeout` soniyada bajaradi.

    Provayder thread'da ishlaydi: model yoki tarmoq javob bermay osilib
    qolsa, asosiy oqim kutib qolmaydi va TimeoutError ko'tariladi.
    """
    outcome: dict[str, Any] = {}

    def runner() -> None:
        try:
            outcome["value"] = func()
        except BaseException as exc:  # noqa: BLE001 - asosiy oqimga uzatamiz
            outcome["error"] = exc

    thread = threading.Thread(target=runner, daemon=True, name="vision-call")
    thread.start()
    thread.join(max(0.0, timeout))
    if thread.is_alive():
        raise TimeoutError(f"{timeout:.1f} soniya ichida javob kelmadi")
    if "error" in outcome:
        raise outcome["error"]
    return outcome.get("value")


def describe(image: bytes, prompt: str, timeout: float | None = None) -> str:
    """Rasm baytlarini vision modelga yuboradi; birinchi ishlagan javob qaytadi.

    Hammasi ishlamasa RuntimeError ko'tariladi - chaqiruvchi buni
    foydalanuvchiga ochiq xabar sifatida ko'rsatadi.
    """
    limit = timeout if timeout and timeout > 0 else VISION_TIMEOUT_SECONDS
    errors: list[str] = []
    deadline = time.monotonic() + limit
    for provider in _vision_providers():
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            errors.append("vaqt tugadi")
            break
        try:
            text = _call_with_timeout(
                lambda p=provider: p.describe_image(image, prompt), remaining
            )
        except Exception as exc:  # noqa: BLE001 - keyingi modelga o'tamiz
            errors.append(f"{type(provider).__name__}: {exc}")
            logger.warning(
                "Vision model ishlamadi (%s): %s",
                type(provider).__name__,
                str(exc)[:200],
            )
            continue
        text = (text or "").strip()
        if text:
            return text
        errors.append(f"{type(provider).__name__}: bo'sh javob")
    raise RuntimeError("; ".join(errors) or "vision model sozlanmagan")
