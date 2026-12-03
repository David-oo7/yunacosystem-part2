"""
Ishga tushirish nuqtasi: `python main.py`
Rol (AELIRA_ROLE) ga qarab:
  - hub    : Telegram bot + LLM + hub server (boshqa laptoplarni boshqaradi).
  - agent  : Telegram/LLM kalitsiz, hub'ga ulanib buyruqlarni MAHALLIY bajaradi.
  - server : bitta backend — REST/WS API (Android + Windows) + Telegram bot.
"""
import logging

from core.logging_setup import setup_logging
from core.config import config

setup_logging()
logger = logging.getLogger(__name__)


def _active_key_and_model():
    """Faol provider uchun (api_key, model, env_name) qaytaradi."""
    provider = config.active_provider
    if provider == "gemini":
        return config.gemini_api_key, config.gemini_model, "GEMINI_API_KEY"
    if provider == "groq":
        return config.groq_api_key, config.groq_model, "GROQ_API_KEY"
    return config.openrouter_api_key, config.openrouter_model, "OPENROUTER_API_KEY"


def check_config():
    """Rolga mos konfiguratsiya tekshiruvi. FATAL muammolar ro'yxatini qaytaradi
    (bular bo'lsa ishga tushirish to'xtaydi)."""
    problems = []
    if config.role == "agent":
        # Agent uchun Telegram va LLM kalitlari SHART EMAS.
        if not config.hub_host:
            problems.append("Agent roli uchun HUB_HOST (.env) to'ldirilmagan")
        if not config.agent_token:
            problems.append("Agent roli uchun AGENT_TOKEN (.env) to'ldirilmagan")
        return problems

    if config.role == "server":
        # Backend uchun LLM kaliti shart (suhbat ishlashi uchun).
        api_key, _model, env_name = _active_key_and_model()
        if not api_key:
            problems.append(
                f"{env_name} .env faylida to'ldirilmagan (backend server uchun "
                f"LLM kaliti kerak; faol provider: {config.active_provider})"
            )
        return problems

    # Hub roli: Telegram + LLM shart.
    if not config.telegram_token:
        problems.append("TELEGRAM_BOT_TOKEN .env faylida to'ldirilmagan")
    api_key, _model, env_name = _active_key_and_model()
    if not api_key:
        problems.append(
            f"{env_name} .env faylida to'ldirilmagan (faol provider: "
            f"{config.active_provider})"
        )
    if not config.allowed_user_ids:
        problems.append(
            "ALLOWED_USER_IDS bo'sh - bot hech kimga javob bermaydi. "
            "Telegram'da @userinfobot orqali ID'ingizni bilib, .env ga yozing."
        )
    # AGENT_TOKEN hub uchun FATAL EMAS - bitta mashinada (agentsiz) ham ishlaydi.
    return problems


def get_warnings():
    """Ishga tushirishni to'xtatmaydigan, lekin ogohlantirish arziyadigan holatlar."""
    warnings = []
    if config.role == "server":
        if not config.telegram_token:
            warnings.append(
                "TELEGRAM_BOT_TOKEN bo'sh - backend ishlaydi, lekin Telegram bot "
                "ishga tushmaydi."
            )
        elif not config.bot_autostart:
            warnings.append("BOT_AUTOSTART=0 - bot server bilan birga ishga tushmaydi.")
        if not config.backend_api_key:
            warnings.append(
                "BACKEND_API_KEY bo'sh - API kalitsiz ochiq. Internetga chiqarishdan "
                "oldin .env ga kuchli kalit yozing."
            )
        if not config.allowed_user_ids and not config.cloud_mode:
            warnings.append(
                "ALLOWED_USER_IDS bo'sh - API'da user_id cheklanmaydi "
                "(BACKEND_DEFAULT_USER_ID ishlatiladi)."
            )
        return warnings

    if config.role == "hub" and not config.agent_token:
        warnings.append(
            "AGENT_TOKEN bo'sh - bu normal (faqat shu mashina uchun). Boshqa "
            "laptoplarni qo'shmoqchi bo'lsangiz, hub va agent'larda bir xil "
            "AGENT_TOKEN kiriting."
        )
    return warnings


def _active_model_label() -> str:
    _key, model, _env = _active_key_and_model()
    return f"{config.active_provider} ({model})"


def _run_agent():
    """Agent roli: Telegram'siz, faqat hub'ga ulanib buyruqlarni bajaradi."""
    logger.info("Agent roli ishga tushdi. Hub: %s:%s", config.hub_host, config.hub_port)
    print(f"Agent rejimi: hub'ga ulanmoqda ({config.hub_host}:{config.hub_port})...")
    from net.agent_client import run_forever
    run_forever()


def _run_server():
    """Server roli: REST/WS API + Telegram bot bitta jarayonda."""
    from core.singleton import acquire
    if not acquire("bot"):
        msg = (
            "Backend allaqachon ishlayapti (memory/.bot.lock band). Bu nusxa "
            "ishga tushmaydi."
        )
        logger.warning(msg)
        print(f"[OGOHLANTIRISH] {msg}")
        return

    from server.app import run
    print(
        f"Backend server: http://{config.backend_host}:{config.backend_port} "
        f"| Bot: {'yoqilgan' if config.telegram_token and config.bot_autostart else 'o‘chirilgan'}"
    )
    run()


def _run_hub():
    """Hub roli: fon hub server'ini ochib, Telegram bot'ni polling rejimida yuritadi."""
    from core.singleton import acquire
    if not acquire("bot"):
        # Ikkinchi nusxa - Telegram "Conflict" xatosini oldini olamiz.
        msg = (
            "Bot allaqachon ishlayapti (memory/.bot.lock band). Bu nusxa "
            "ishga tushmaydi. Eski nusxani topib to'xtating yoki "
            "scripts/stop_bot.bat ishlating."
        )
        logger.warning(msg)
        print(f"[OGOHLANTIRISH] {msg}")
        return

    from net.hub_server import Hub, set_hub

    hub = Hub()
    try:
        hub.start_in_thread()
    except Exception as e:
        logger.error("Hub server'ni ishga tushirib bo'lmadi: %s", e)
        print(f"[OGOHLANTIRISH] Hub server xato berdi (agent'larsiz ham ishlaydi): {e}")
    set_hub(hub)

    # Telegram import'ini ayni shu yerda qilamiz (agent roli telegram kerak emas).
    from bot.telegram_handler import build_app

    model_label = _active_model_label()
    logger.info("Hub ishga tushdi. Model: %s", model_label)
    print(f"Hub ishga tushdi. Model: {model_label} | Qurilma: {config.device_name} ({config.device_id})")
    app = build_app()
    app.run_polling()


def main():
    problems = check_config()
    if problems:
        print("Konfiguratsiyada muammolar bor:")
        for p in problems:
            print(f"  - {p}")
        print("\n.env faylini to'ldiring va qayta ishga tushiring.")
        return

    for w in get_warnings():
        logger.warning(w)
        # Emoji/console (charmap) kodlash xatosidan saqlanish uchun matn'ni toza yozamiz.
        print(f"[OGOHLANTIRISH] {w}")

    if config.role == "agent":
        _run_agent()
        return

    if config.role == "server":
        _run_server()
        return

    _run_hub()


if __name__ == "__main__":
    main()
