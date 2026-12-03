"""
Provider Factory — yangilangan versiya.

Rejadan:
  - Bitta OpenRouter API key orqali multi-model router (ai_router.py)
  - Gemini va Groq — ixtiyoriy qo'shimcha (audio transkripsiya uchun Groq)
  - cache_clear() — model/provider o'zgansa keshni tozalash
  - OpenRouter router rejimi AUTO standart

Alohida Groq, Gemini yoki Mistral API key ushbu rejaning scope'iga kirmaydi;
ular OpenRouter orqali chaqiriladigan model bo'lishi mumkin.
"""
from __future__ import annotations

import logging
import threading

from core.config import config

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Provider instance keshi (model almashganda tozalanadi — § 11)
# ---------------------------------------------------------------------------
_cache: dict[str, object] = {}
_cache_lock = threading.Lock()


def _make_openrouter_router():
    from providers.ai_router import build_router_from_config
    return build_router_from_config()


def _make_openrouter_simple():
    from providers.openrouter_provider import OpenRouterProvider
    return OpenRouterProvider(config.openrouter_api_key, config.openrouter_model)


def _make_gemini():
    from providers.gemini_provider import GeminiProvider
    return GeminiProvider(config.gemini_api_key, config.gemini_model)


def _make_groq():
    from providers.groq_provider import GroqProvider
    return GroqProvider(config.groq_api_key, config.groq_model)


def _make_yuna_backend():
    from providers.yuna_backend_provider import YunaBackendProvider
    return YunaBackendProvider(
        base_url=config.yuna_backend_url,
        api_key=config.backend_api_key,
        model=config.yuna_backend_model,
    )


_BUILDERS = {
    "openrouter-router": _make_openrouter_router,
    "openrouter":        _make_openrouter_simple,
    "gemini":            _make_gemini,
    "groq":              _make_groq,
    "yuna_backend":      _make_yuna_backend,
}


def _cache_key() -> str:
    """
    Faol provider uchun kesh kaliti.
    Router yoqilgan bo'lsa "openrouter-router", aks holda "openrouter".
    """
    prov = (config.active_provider or "openrouter").lower()
    if prov == "openrouter":
        # config.yaml da openrouter_router_enabled = true bo'lsa router
        if getattr(config, "openrouter_router_enabled", True):
            return "openrouter-router"
        return "openrouter"
    return prov


# ---------------------------------------------------------------------------
# Asosiy API
# ---------------------------------------------------------------------------
def get_provider(name: str | None = None):
    """
    name berilmasa, config.active_provider ishlatiladi.
    name: 'openrouter' | 'gemini' | 'groq'
    """
    if name:
        prov = name.lower()
        if prov == "openrouter":
            key = "openrouter-router" if getattr(config, "openrouter_router_enabled", True) else "openrouter"
        else:
            key = prov
    else:
        key = _cache_key()

    with _cache_lock:
        if key not in _cache:
            builder = _BUILDERS.get(key)
            if builder is None:
                logger.warning("get_provider: noma'lum provider '%s', openrouter-router ishlatiladi", key)
                builder = _BUILDERS["openrouter-router"]
                key = "openrouter-router"
            _cache[key] = builder()
            logger.info("provider yaratildi: %s", key)
        return _cache[key]


def get_active_provider():
    """Faol konfiguratsiyaga mos providerni qaytaradi."""
    return get_provider()


def get_vision_provider():
    """
    Rasm tahlili uchun provider.
    Router rejimida router o'zi vision modelni tanlaydi.
    """
    return get_active_provider()


def get_transcription_provider():
    """
    Audio transkripsiya uchun (Groq Whisper).
    Groq kalit yo'q bo'lsa faol providerni qaytaradi (ba'zilari qo'llab-quvvatlaydi).
    """
    if config.groq_api_key:
        with _cache_lock:
            if "groq" not in _cache:
                _cache["groq"] = _make_groq()
        return _cache["groq"]
    return get_active_provider()


def clear_provider_cache(name: str | None = None) -> str:
    """
    Provider keshini tozalaydi.
    name=None => hammasi tozalanadi.
    name='openrouter' => openrouter va openrouter-router tozalanadi.
    """
    with _cache_lock:
        if name is None:
            _cache.clear()
            # OpenRouter client keshini ham tozalaymiz
            try:
                from providers.ai_router import _OpenRouterClient
                _OpenRouterClient.clear_cache()
            except Exception:
                pass
            logger.info("provider kesh to'liq tozalandi")
            return "✅ Barcha provider keshlari tozalandi."
        targets = {name.lower(), f"{name.lower()}-router"}
        removed = [k for k in list(_cache.keys()) if k in targets]
        for k in removed:
            del _cache[k]
        logger.info("provider kesh tozalandi: %s", removed)
        return f"✅ Tozalandi: {removed}" if removed else "Keshda topilmadi."


def set_router_mode(mode: str, manual_model: str = "") -> str:
    """
    Router rejimini o'zgartiradi (qayta yaratmasdan, mavjud instance yangilanadi).
    mode: auto | smart | fast | coding | reasoning | manual
    """
    from providers.ai_router import ModelRouter, MODE_AUTO, ALL_MODES
    prov = _cache.get("openrouter-router")
    if not isinstance(prov, ModelRouter):
        return "⚠️ Router rejimida emas yoki hali yaratilmagan."
    if mode not in ALL_MODES:
        return f"❌ Noma'lum rejim: {mode}. Mumkin bo'lganlari: {', '.join(ALL_MODES)}"
    prov.set_mode(mode, manual_model)
    return f"✅ Rejim o'zgartirildi: {mode}" + (f" | Model: {manual_model}" if manual_model else "")


def get_router_summary() -> str:
    """Router va model holati haqida qisqa hisobot."""
    from providers.ai_router import ModelRouter
    prov = _cache.get("openrouter-router")
    if not isinstance(prov, ModelRouter):
        # Router hali yaratilmagan — yaratib olaylik
        prov = get_active_provider()
    if isinstance(prov, ModelRouter):
        return prov.get_summary()
    return f"Faol provider: {type(prov).__name__} (router emas)"
