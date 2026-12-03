"""
Konfiguratsiya yuklovchi: .env va config.yaml fayllarini o'qiydi.
Providerlar: Google Gemini (asosiy) va Groq (tez/ovoz uchun). OpenRouter olib tashlangan.
"""
import os
import socket
import yaml
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

# Yuna uchun tanlangan VoiceLab ovozi (o'zbek ayol ovozi). .env yoki
# config.yaml dagi voicelab_voice_id ustidan yozadi.
DEFAULT_VOICELAB_VOICE_ID = "voice_7b350d91-4e56-4bc3-869c-8cd6ba646c3c"


class Config:
    def __init__(self):
        self._path = BASE_DIR / "config.yaml"
        self._data = self._load()

        self.telegram_token = os.getenv("TELEGRAM_BOT_TOKEN", "")
        # OpenRouter - asosiy provider (bitta kalit: chat + vision + tool calling)
        self.openrouter_api_key = os.getenv("OPENROUTER_API_KEY", "")
        self.gemini_api_key = os.getenv("GEMINI_API_KEY", "")
        # Groq API key - ixtiyoriy: ovozli xabarlarni Whisper bilan matnga aylantirish
        self.groq_api_key = os.getenv("GROQ_API_KEY", "")

        allowed = os.getenv("ALLOWED_USER_IDS", "")
        self.allowed_user_ids = {
            int(x.strip()) for x in allowed.split(",") if x.strip().isdigit()
        }

        # ---- Ko'p mashinali (hub + agent) konfiguratsiyasi ----
        # role: 'hub' (admin laptop - Telegram + LLM + boshqaruv),
        #       'agent' (boshqa laptoplar - faqat hub buyruqlarini bajaradi),
        #       'server' (bitta backend: REST/WS API + Telegram bot).
        _role = os.getenv("AELIRA_ROLE", "hub").strip().lower()
        self.role = _role if _role in ("hub", "agent", "server") else "hub"
        # Usbuni (hostname) fallback sifatida hisob qilamiz.
        _hostname = socket.gethostname()
        self.device_id = os.getenv("DEVICE_ID", "").strip() or _hostname
        self.device_name = os.getenv("DEVICE_NAME", "").strip() or _hostname
        # Agent hub'ga ulanadigan manzil (admin laptop Tailscale 100.x IP si).
        self.hub_host = os.getenv("HUB_HOST", "").strip()
        self.hub_port = int(os.getenv("HUB_PORT", "8790") or 8790)
        # Hub va agent o'rtasidagi umumiy maxfiy kalit (majburiy).
        self.agent_token = os.getenv("AGENT_TOKEN", "").strip()
        # Hub qaysi interfeysda tinglaydi (standart: barcha interfeyslar).
        self.hub_bind = os.getenv("HUB_BIND", "0.0.0.0").strip() or "0.0.0.0"

        # ---- Supabase (bitta bulut DB: Android + laptop + bot) ----
        # To'liq sozlangan bo'lsa memory/db.py cloud backend'ga o'tadi;
        # aks holda lokal sqlite ishlatiladi (test/offline-dev fallback).
        self.supabase_url = os.getenv("SUPABASE_URL", "").strip()
        self.supabase_anon_key = os.getenv("SUPABASE_ANON_KEY", "").strip()
        # service_role FAQAT server/laptop'da (RLS'ni aylanib o'tadi).
        self.supabase_service_role = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
        # Bitta owner uuid - telefon auth.uid() bilan bir xil bo'lishi shart.
        self.ae_owner_uid = os.getenv("AE_OWNER_UID", "").strip()

        # ---- Fayl brauzeri (Telegram: /pwd /ls /cd /get /find) ----
        # Egasining Telegram ID'si. Bo'sh bo'lsa ALLOWED_USER_IDS ishlatiladi.
        _owner = os.getenv("FILE_OWNER_ID", "").strip()
        self.file_owner_id = int(_owner) if _owner.isdigit() else 0
        # Oq ro'yxat: faqat shu papkalar ichida yurish mumkin (os.pathsep).
        # Bo'sh bo'lsa file_browser standart papkalarni oladi (Desktop,
        # Documents, Downloads - OneDrive nusxalari bilan).
        _roots = os.getenv("FILE_ROOTS", "").strip()
        if _roots:
            parts = [
                p.strip()
                for p in _roots.replace(",", os.pathsep).split(os.pathsep)
            ]
            self.file_roots = [p for p in parts if p]
        else:
            self.file_roots = []

        # ---- Rasm tushuntirish (vision, reja 8.4) ----
        # VISION_API_KEY bo'sh bo'lsa GEMINI_API_KEY ishlatiladi;
        # VISION_MODEL bo'sh bo'lsa config.yaml dagi gemini_model olinadi.
        self.vision_api_key = os.getenv("VISION_API_KEY", "").strip()
        self.vision_model = os.getenv("VISION_MODEL", "").strip()
        # Gemini OpenAI-mos endpointidan boshqa manzil kerak bo'lsa.
        self.vision_base_url = os.getenv("VISION_BASE_URL", "").strip()

        # ---- Userbot (shaxsiy akkauntni sozlamalardan ulash) ----
        # TG_API_ID/TG_API_HASH - my.telegram.org dan (bir marta).
        self.tg_api_id = int(os.getenv("TG_API_ID", "0") or 0)
        self.tg_api_hash = os.getenv("TG_API_HASH", "").strip()
        # Sessiyani shifrlash kaliti (bo'masa userbot/store.py avtomatik yaratadi).
        self.userbot_session_key = os.getenv("SESSION_ENCRYPTION_KEY", "").strip()
        # Serverless (Vercel) muhitda userbot ishlamaydi; lokalda yoqilgan.
        self.userbot_enabled = os.getenv("USERBOT_ENABLED", "1").strip().lower() not in (
            "0", "false", "no", "off"
        )
        self.userbot_pause_minutes = int(os.getenv("USERBOT_PAUSE_MINUTES", "15") or 15)
        # Supabase'da userbot sessiyasini saqlash (Render kabi efemer muhitlar uchun).
        self.userbot_sync_seconds = int(os.getenv("USERBOT_SYNC_SECONDS", "60") or 60)
        _owner = os.getenv("OWNER_ID", "").strip()
        self._owner_id = int(_owner) if _owner.isdigit() else 0

    @property
    def owner_id(self) -> int:
        """Userbot menyusi va xabarlari uchun ega: OWNER_ID -> FILE_OWNER_ID ->
        ALLOWED_USER_IDS dagi eng kichigi."""
        if self._owner_id:
            return self._owner_id
        if self.file_owner_id:
            return self.file_owner_id
        return min(self.allowed_user_ids) if self.allowed_user_ids else 0

    @property
    def supabase_configured(self) -> bool:
        """Cloud backend uchun yetarli sozlama bormi? (URL + owner + kalit)."""
        return bool(
            self.supabase_url
            and self.ae_owner_uid
            and (self.supabase_service_role or self.supabase_anon_key)
        )

    @property
    def userbot_remote_store(self) -> bool:
        """Sessiya Supabase'da saqlansinmi.

        Faqat `USERBOT_REMOTE_STORE=1` bo'lsa yoqiladi: laptopdagi bot bilan
        bir vaqtda yozib, sessiyani chalkashtirmasligi uchun sukut bo'yicha o'chiq.
        """
        value = os.getenv("USERBOT_REMOTE_STORE", "").strip().lower()
        return value in ("1", "true", "yes", "on")

    @property
    def userbot_available(self) -> bool:
        """Bu jarayonda userbot ishlashi mumkinmi (lokal, kalitlar bor)."""
        return (
            self.userbot_enabled
            and not self.cloud_mode
            and self.role != "server"
            and bool(self.tg_api_id and self.tg_api_hash)
        )

    def _load(self):
        with open(self._path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f)

    def save(self):
        with open(self._path, "w", encoding="utf-8") as f:
            yaml.safe_dump(self._data, f, allow_unicode=True, sort_keys=False)

    @property
    def active_provider(self) -> str:
        """Asosiy LLM provider: 'openrouter' (standart), 'gemini', 'groq' yoki 'yuna_backend'.

        Muhit o'zgaruvchisi ustuvor: `YUNA_ACTIVE_PROVIDER=yuna_backend` qo'yilsa,
        shu mashina bulutdagi backend'ga ulanadi. Bu env Vercel'ga yuborilmaydi,
        shuning uchun bulut backend o'z-o'ziga murojaat qilib qolmaydi.
        """
        override = os.getenv("YUNA_ACTIVE_PROVIDER", "").strip().lower()
        if override:
            return override
        return str(self._data.get("active_provider", "openrouter")).lower()

    @active_provider.setter
    def active_provider(self, value: str):
        self._data["active_provider"] = value
        self.save()

    @property
    def companion_character(self) -> str:
        """Kampanion xarakteri: 'assistant', 'mehribon' yoki 'shox'."""
        val = str(self._data.get("companion_character", "mehribon")).lower()
        return val if val in ("assistant", "mehribon", "shox") else "mehribon"

    @companion_character.setter
    def companion_character(self, value: str):
        value = str(value).lower()
        self._data["companion_character"] = (
            value if value in ("assistant", "mehribon", "shox") else "mehribon"
        )
        self.save()

    @property
    def openrouter_model(self) -> str:
        return self._data.get("openrouter_model", "openai/gpt-4o-mini")

    @openrouter_model.setter
    def openrouter_model(self, value: str):
        self._data["openrouter_model"] = value
        self.save()

    @property
    def openrouter_mode(self) -> str:
        """Router rejimi: auto | smart | fast | coding | reasoning | manual."""
        return str(self._data.get("openrouter_mode", "auto")).lower()

    @openrouter_mode.setter
    def openrouter_mode(self, value: str):
        self._data["openrouter_mode"] = str(value or "auto").lower()
        self.save()

    @property
    def openrouter_manual_model(self) -> str:
        """Manual rejimda ishlatiladigan model ID."""
        return str(self._data.get("openrouter_manual_model", "") or "").strip()

    @openrouter_manual_model.setter
    def openrouter_manual_model(self, value: str):
        self._data["openrouter_manual_model"] = str(value or "").strip()
        self.save()

    @property
    def openrouter_allow_paid(self) -> bool:
        """Pullik modellarga ruxsat bormi?"""
        return bool(self._data.get("openrouter_allow_paid", False))

    @openrouter_allow_paid.setter
    def openrouter_allow_paid(self, value: bool):
        self._data["openrouter_allow_paid"] = bool(value)
        self.save()

    @property
    def openrouter_registry(self) -> list:
        """Model registry konfiguratsiyasi (config.yaml dagi openrouter_registry)."""
        return list(self._data.get("openrouter_registry", []) or [])

    @property
    def tool_result_limit(self) -> int:
        """Tool natija maksimal belgisi (LLM kontekstiga yuboriladi)."""
        return int(self._data.get("tool_result_limit", 6000))

    @property
    def openrouter_router_enabled(self) -> bool:
        """OpenRouter faol bo'lganda multi-model router ishlatilsinmi?"""
        value = self._data.get("openrouter_router_enabled", True)
        if isinstance(value, str):
            return value.strip().lower() not in ("0", "false", "no", "off", "")
        return bool(value)

    @openrouter_router_enabled.setter
    def openrouter_router_enabled(self, value: bool):
        self._data["openrouter_router_enabled"] = bool(value)
        self.save()

    @property
    def openrouter_router_models(self) -> dict:
        """Vazifa -> model ustidan yozish (masalan {'code': '...'}).

        Bo'sh yoki noto'g'ri bo'lsa standart taqsimot ishlatiladi.
        """
        raw = self._data.get("openrouter_router_models") or {}
        if not isinstance(raw, dict):
            return {}
        return {str(k).strip().lower(): str(v).strip() for k, v in raw.items() if v}

    @property
    def openrouter_router_cooldown(self) -> float:
        """429/5xx dan keyin modelni necha soniya chetlab o'tish."""
        try:
            val = self._data.get(
                "openrouter_router_cooldown",
                self._data.get("openrouter_router_cooldown_seconds", 60),
            )
            return max(0.0, float(val))
        except (TypeError, ValueError):
            return 60.0

    @property
    def vision_key(self) -> str:
        """Vision model kaliti: VISION_API_KEY, bo'lmasa GEMINI_API_KEY."""
        return self.vision_api_key or self.gemini_api_key

    @property
    def vision_model_name(self) -> str:
        """Vision model nomi: VISION_MODEL, bo'lmasa gemini_model."""
        return self.vision_model or self.gemini_model

    @property
    def image_max_side(self) -> int:
        """Rasmning uzun tomoni (px) - modelga shu o'lchamgacha yuboriladi."""
        try:
            value = int(os.getenv("IMAGE_MAX_SIDE", "") or 1600)
        except ValueError:
            value = 1600
        return max(320, min(value, 4096))

    @property
    def image_memory_minutes(self) -> int:
        """Oxirgi rasm necha daqiqa eslab qolinadi (0 = eslab qolinmaydi)."""
        try:
            value = int(os.getenv("IMAGE_MEMORY_MINUTES", "") or 30)
        except ValueError:
            value = 30
        return max(0, min(value, 1440))

    @property
    def gemini_model(self) -> str:
        return self._data.get("gemini_model", "gemini-3.8-flash")

    @gemini_model.setter
    def gemini_model(self, value: str):
        self._data["gemini_model"] = value
        self.save()

    @property
    def groq_model(self) -> str:
        return self._data.get("groq_model", "openai/gpt-oss-20b")

    @groq_model.setter
    def groq_model(self, value: str):
        self._data["groq_model"] = value
        self.save()

    @property
    def dangerous_tools(self) -> set:
        return set(self._data.get("dangerous_tools", []))

    @property
    def tts_voice(self) -> str:
        # Default: Yuna uchun mos realistik QIZ bolasi ovozi (Microsoft neural).
        # uz-UZ-MadinaNeural = ayol, uz-UZ-SardorNeural = erkak.
        return self._data.get("tts_voice", "uz-UZ-MadinaNeural")

    @tts_voice.setter
    def tts_voice(self, value: str):
        self._data["tts_voice"] = str(value or "uz-UZ-MadinaNeural")
        self.save()

    @property
    def voice_reply_default(self) -> bool:
        """Ovozli javob standart holatda yoqilganmi (config.yaml).
        Ilgari qattiq `False` qaytarar edi - sozlamani o'zgartirish
        imkoni bo'lmagani uchun ovozli javob o'chiq turib qolardi."""
        return bool(self._data.get("voice_reply_default", True))

    @voice_reply_default.setter
    def voice_reply_default(self, value: bool):
        self._data["voice_reply_default"] = bool(value)
        self.save()

    # ---- Ovoz (TTS) sozlamalari ----
    # VoiceLab — o'zbek ovozi (tools/voicelab_tts.py). Kalit bo'lsa asosiy yo'l;
    # bo'lmasa yoki xato bo'lsa edge-tts -> Windows SAPI zaxirasiga qaytadi.

    @property
    def tts_provider(self) -> str:
        """'auto' (kalit bo'lsa VoiceLab), 'voicelab' yoki 'edge' (majburan)."""
        val = str(self._data.get("tts_provider", "auto")).lower()
        return val if val in ("auto", "voicelab", "edge") else "auto"

    @tts_provider.setter
    def tts_provider(self, value: str):
        value = str(value or "auto").lower()
        self._data["tts_provider"] = (
            value if value in ("auto", "voicelab", "edge") else "auto"
        )
        self.save()

    @property
    def tts_speed(self) -> float:
        """Ovoz tezligi 0.5-2.0 (VoiceLab `speed`; edge-tts foizga aylantiradi)."""
        load_dotenv(BASE_DIR / ".env", override=True)
        raw = os.getenv("VOICELAB_SPEED", "").strip() or self._data.get("tts_speed", 1.0)
        try:
            value = float(raw)
        except (TypeError, ValueError):
            value = 1.0
        return max(0.5, min(2.0, value))

    @tts_speed.setter
    def tts_speed(self, value: float):
        try:
            value = float(value)
        except (TypeError, ValueError):
            value = 1.0
        self._data["tts_speed"] = round(max(0.5, min(2.0, value)), 2)
        self.save()

    @property
    def tts_volume(self) -> int:
        """Ijro balandligi 0-100 (Windows MCI orqali; VoiceLab API'da volume yo'q)."""
        load_dotenv(BASE_DIR / ".env", override=True)
        raw = os.getenv("TTS_VOLUME", "").strip() or self._data.get("tts_volume", 100)
        try:
            value = int(float(raw))
        except (TypeError, ValueError):
            value = 100
        return max(0, min(100, value))

    @tts_volume.setter
    def tts_volume(self, value: int):
        try:
            value = int(float(value))
        except (TypeError, ValueError):
            value = 100
        self._data["tts_volume"] = max(0, min(100, value))
        self.save()

    @property
    def voicelab_api_key(self) -> str:
        load_dotenv(BASE_DIR / ".env", override=True)
        return os.getenv("VOICELAB_API_KEY", "").strip()

    @property
    def voicelab_voice_id(self) -> str:
        load_dotenv(BASE_DIR / ".env", override=True)
        return (
            os.getenv("VOICELAB_VOICE_ID", "").strip()
            or str(self._data.get("voicelab_voice_id", "")).strip()
            or DEFAULT_VOICELAB_VOICE_ID
        )

    @voicelab_voice_id.setter
    def voicelab_voice_id(self, value: str):
        self._data["voicelab_voice_id"] = str(value or DEFAULT_VOICELAB_VOICE_ID)
        self.save()

    @property
    def voicelab_language(self) -> str:
        load_dotenv(BASE_DIR / ".env", override=True)
        return (
            os.getenv("VOICELAB_LANGUAGE", "").strip()
            or str(self._data.get("voicelab_language", "")).strip()
            or "uz"
        )

    @voicelab_language.setter
    def voicelab_language(self, value: str):
        self._data["voicelab_language"] = str(value or "uz")
        self.save()

    @property
    def voicelab_model_id(self) -> str:
        """Bo'sh = VoiceLab standart modeli ('lison')."""
        load_dotenv(BASE_DIR / ".env", override=True)
        return (
            os.getenv("VOICELAB_MODEL_ID", "").strip()
            or str(self._data.get("voicelab_model_id", "")).strip()
        )

    @voicelab_model_id.setter
    def voicelab_model_id(self, value: str):
        self._data["voicelab_model_id"] = str(value or "")
        self.save()

    @property
    def memory_context_messages(self) -> int:
        return int(self._data.get("memory_context_messages", 10))

    @property
    def memory_context_limit(self) -> int:
        """Har bir LLM so'roviga qo'shiladigan tegishli uzoq xotiralar soni."""
        return max(1, min(int(self._data.get("memory_context_limit", 5)), 5))

    @property
    def max_tool_rounds(self) -> int:
        """Bir xabar ichida ketma-ket tool-chaqiruvlar (agentic loop) soni."""
        return int(self._data.get("max_tool_rounds", 6))

    @property
    def tool_timeout_seconds(self) -> int:
        """Bitta tool bajarilishining maksimal vaqti (soniyalarda)."""
        return int(self._data.get("tool_timeout_seconds", 90))

    @property
    def llm_max_retries(self) -> int:
        """LLM chaqiruvlari uchun qayta urinishlar soni."""
        return int(self._data.get("llm_max_retries", 3))

    @property
    def incoming_files_dir(self) -> str:
        """Telegram'ga kelgan fayl/rasmlar saqlanadigan papka."""
        return os.path.expanduser(self._data.get("incoming_files_dir", "~/Desktop/AI-incoming"))

    @property
    def camera_stream_interval(self) -> float:
        """Real Time Cam rejimida kadrlar orasidagi interval (soniyalarda)."""
        return float(self._data.get("camera_stream_interval", 2))

    @property
    def db_path(self) -> str:
        return str(BASE_DIR / self._data.get("db_path", "memory/agent.db"))

    # ---- Lokal javoblar tizimi ----

    @property
    def local_engine_enabled(self) -> bool:
        """LLM'dan oldin lokal intent/action qatlami ishlatilsinmi?"""
        value = self._data.get("local_engine_enabled", True)
        if isinstance(value, str):
            return value.strip().lower() not in ("0", "false", "no", "off", "")
        return bool(value)

    @property
    def local_cache_enabled(self) -> bool:
        """Cloud LLM javoblarini lokal semantik keshda saqlash ishlatilsinmi?"""
        value = self._data.get("local_cache_enabled", True)
        if isinstance(value, str):
            return value.strip().lower() not in ("0", "false", "no", "off", "")
        return bool(value)

    @property
    def local_cache_threshold(self) -> float:
        """Keshdan javob olish uchun minimal o'xshashlik (0..1)."""
        try:
            value = float(self._data.get("local_cache_threshold", 0.88))
        except (TypeError, ValueError):
            return 0.88
        return max(0.0, min(value, 1.0))

    # ---- Backend server (Android + Windows uchun yagona API) ----

    @property
    def backend_host(self) -> str:
        return os.getenv("BACKEND_HOST", "0.0.0.0").strip() or "0.0.0.0"

    @property
    def backend_port(self) -> int:
        try:
            return int(os.getenv("BACKEND_PORT", "8788") or 8788)
        except ValueError:
            return 8788

    @property
    def backend_api_key(self) -> str:
        """API kaliti. Bo'sh bo'lsa API ochiq (faqat lokal ishlatish uchun)."""
        return (os.getenv("BACKEND_API_KEY", "") or self.agent_token).strip()

    @property
    def backend_default_user_id(self) -> int:
        """So'rovda user_id berilmasa ishlatiladigan ID."""
        raw = os.getenv("BACKEND_DEFAULT_USER_ID", "").strip()
        if raw.lstrip("-").isdigit():
            return int(raw)
        if self.allowed_user_ids:
            return min(self.allowed_user_ids)
        return 0

    @property
    def yuna_backend_url(self) -> str:
        """Bulutdagi Yuna backend manzili (Windows mijoz uchun)."""
        value = os.getenv("YUNA_BACKEND_URL", "").strip()
        return (value or "https://yuna-backend.vercel.app").rstrip("/")

    @property
    def yuna_backend_model(self) -> str:
        """Bulut backend'da ko'rsatiladigan model nomi."""
        return os.getenv("YUNA_BACKEND_MODEL", "").strip() or "yuna"

    @property
    def bot_autostart(self) -> bool:
        """Backend ishga tushganda Telegram bot ham avtomatik ishga tushsinmi?"""
        value = os.getenv("BOT_AUTOSTART", "1").strip().lower()
        return value not in ("0", "false", "no", "off", "")

    @property
    def telegram_webhook_url(self) -> str:
        """Bot polling o'rniga webhook ishlatishi uchun tashqi URL (ixtiyoriy)."""
        return os.getenv("TELEGRAM_WEBHOOK_URL", "").strip().rstrip("/")

    @property
    def telegram_webhook_secret(self) -> str:
        """Telegram webhook'ini himoyalash uchun maxfiy yo'l segmenti."""
        secret = os.getenv("TELEGRAM_WEBHOOK_SECRET", "").strip()
        if secret:
            return secret
        # Kalit bo'lmasa barqaror, taxmin qilib bo'lmaydigan qiymat.
        import hashlib

        seed = f"{self.telegram_token}:{self.backend_api_key}".encode("utf-8")
        return hashlib.sha256(seed).hexdigest()[:32]

    @property
    def cloud_mode(self) -> bool:
        """Vercel kabi serverless muhitda ishlash (Windows tool'larsiz)."""
        value = os.getenv("YUNA_CLOUD_MODE", "").strip().lower()
        if value in ("1", "true", "yes", "on"):
            return True
        if value in ("0", "false", "no", "off"):
            return False
        return bool(os.getenv("VERCEL"))

    # ---- Obsidian integratsiyasi ----

    @property
    def obsidian_vault_path(self) -> str:
        """Obsidian Vault'ning absolute yo'li. .env dagi OBSIDIAN_VAULT_PATH dan
        olinadi. Har safar .env qayta o'qiladi (path'ni qayta ishga tushirmasdan
        o'zgartirish mumkin bo'lishi uchun)."""
        load_dotenv(BASE_DIR / ".env", override=True)
        return os.getenv("OBSIDIAN_VAULT_PATH", "").strip()

    @property
    def obsidian_daily_notes_folder(self) -> str:
        load_dotenv(BASE_DIR / ".env", override=True)
        return os.getenv("OBSIDIAN_DAILY_NOTES_FOLDER", "Daily Notes").strip()

    # ---- Musiqa kutubxonasi (tools/music_ops.py) ----

    @property
    def music_dir(self) -> str:
        """Lokal qo'shiqlar papkasi - musiqa kutubxonasi shu yerdan oziqlanadi.
        .env dagi MUSIC_DIR yoki config.yaml'dagi music_dir;
        nisbiy yozilsa loyiha ildiziga qo'shiladi (standart: <loyiha>/music)."""
        load_dotenv(BASE_DIR / ".env", override=True)
        raw = os.getenv("MUSIC_DIR", "").strip() or str(
            self._data.get("music_dir", "music") or "music"
        ).strip()
        path = Path(os.path.expanduser(raw or "music"))
        if not path.is_absolute():
            path = BASE_DIR / path
        return str(path)

    @property
    def music_cookie_browser(self) -> str:
        """YouTube 'bot emassiz?' tekshiruvini yengish uchun brauzer nomi
        ('chrome', 'edge', 'firefox'). Bo'sh bo'lsa ishlatilmaydi."""
        load_dotenv(BASE_DIR / ".env", override=True)
        return os.getenv("MUSIC_COOKIE_BROWSER", "").strip().lower()

    @property
    def music_cookies_file(self) -> str:
        """Netscape formatidagi cookies.txt yo'li (MUSIC_COOKIES_FILE).
        Brauzer cookie'si o'qib bo'lmagan holatda alternativa."""
        load_dotenv(BASE_DIR / ".env", override=True)
        raw = os.getenv("MUSIC_COOKIES_FILE", "").strip()
        if not raw:
            return ""
        path = Path(os.path.expanduser(raw))
        if not path.is_absolute():
            path = BASE_DIR / path
        return str(path)


config = Config()
