"""
Ishga tushirish nuqtasi: `python main.py`
Rol (AELIRA_ROLE) ga qarab:
  - hub    : Telegram bot + LLM + mahalliy tool'lar (bitta kompyuter).
  - server : bitta backend — REST/WS API (Windows va boshqa mijozlar) + Telegram bot.
"""
import logging
import sys

from core.logging_setup import setup_logging
from core.config import config

setup_logging()
logger = logging.getLogger(__name__)


def _active_key_and_model():
    """Faol provider uchun (api_key, model, env_name) qaytaradi."""
    provider = config.active_provider
    if provider == "groq":
        return config.groq_api_key, config.groq_model, "GROQ_API_KEY"
    return config.openrouter_api_key, config.openrouter_model, "OPENROUTER_API_KEY"


def check_config():
    """Rolga mos konfiguratsiya tekshiruvi. FATAL muammolar ro'yxatini qaytaradi
    (bular bo'lsa ishga tushirish to'xtaydi)."""
    problems = []
    if config.role == "server" or config.cloud_mode:
        # Backend uchun LLM kaliti shart (suhbat ishlashi uchun).
        api_key, _model, env_name = _active_key_and_model()
        if not api_key:
            problems.append(
                f"{env_name} .env faylida to'ldirilmagan (backend server uchun "
                f"LLM kaliti kerak; faol provider: {config.active_provider})"
            )
        # Cloud'da API kalitsiz ochiq qolmasin.
        if config.cloud_mode and not config.backend_api_key:
            problems.append(
                "BACKEND_API_KEY bo'sh - cloud server API kalitsiz ishga tushmaydi"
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


def _active_model_label() -> str:
    _key, model, _env = _active_key_and_model()
    return f"{config.active_provider} ({model})"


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
    """Hub roli: Telegram bot'ni polling rejimida yuritadi."""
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

    from bot.telegram_handler import build_app
    from core import render_lease

    model_label = _active_model_label()
    logger.info("Hub ishga tushdi. Model: %s", model_label)
    print(f"Hub ishga tushdi. Model: {model_label} | Qurilma: {config.device_name} ({config.device_id})")

    # Bitta token - bitta poller: Render'dagi bot lokal bot ishlaguncha kutadi.
    # Yangi tuzilmada bot faqat cloud'da ishlaydi -> BOT_LEASE_ENABLED=0.
    lease_on = config.bot_lease_enabled
    if lease_on:
        render_lease.start()
    try:
        app = build_app()
        app.run_polling()
    finally:
        if lease_on:
            render_lease.stop()


def main():
    problems = check_config()
    if problems:
        # Sabab HAR DOIM bot.log'da ko'rinishi kerak: bot darhol to'xtaydi.
        logger.error(
            "BOT ISHGA TUSHMADI: konfiguratsiya to'liq emas (%d muammo):", len(problems)
        )
        for p in problems:
            logger.error("  SABAB: %s", p)
        print("Konfiguratsiyada muammolar bor:")
        for p in problems:
            print(f"  - {p}")
        print("\n.env faylini to'ldiring va qayta ishga tushiring.")
        print("Batafsil: memory/bot.log")
        raise SystemExit(2)

    for w in get_warnings():
        logger.warning(w)
        # Emoji/console (charmap) kodlash xatosidan saqlanish uchun matn'ni toza yozamiz.
        print(f"[OGOHLANTIRISH] {w}")

    if config.role == "server":
        _run_server()
        return

    _run_hub()


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except BaseException:
        # Kutilmagan xato: to'liq traceback bot.log'ga yoziladi.
        logger.exception("BOT YIQILDI: kutilmagan xato. to'liq traceback quyida:")
        print(
            "BOT YIQILDI: sababi memory/bot.log faylida (oxirgi 'BOT YIQILDI' yozuvi).",
            file=sys.stderr,
        )
        raise SystemExit(1)
