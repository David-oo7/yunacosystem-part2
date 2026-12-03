"""
Asosiy testlar - orkestrator, tools registry, va yangi tool modullari uchun.

Ishga tushirish:
    python -m pytest tests/ -v
"""
import json
import sys
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

# Loyiha ildizini sys.path'ga qo'shish
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


# ============================================================
#                  TOOLS REGISTRY INTEGRITY
# ============================================================

class TestToolsRegistryIntegrity:
    """Har bir TOOLS_SCHEMA yozuvi DISPATCH'da ham bo'lishi kerak."""

    def test_all_schemas_have_dispatch(self):
        """TOOLS_SCHEMA'dagi har bir tool DISPATCH'da bo'lishi kerak.

        Telefon boshqaruvi (mobile_* tool'lari) olib tashlanganidan keyin
        istisno qolmadi: sxemadagi hammasi mahalliy bajariladi.
        """
        from core.tools_registry import TOOLS_SCHEMA, DISPATCH

        missing = []
        for schema in TOOLS_SCHEMA:
            name = schema["function"]["name"]
            if name not in DISPATCH:
                missing.append(name)

        assert not missing, f"DISPATCH'da yo'q tool'lar: {missing}"

    def test_all_dispatch_have_schemas(self):
        """DISPATCH'dagi har bir tool nomi TOOLS_SCHEMA'da ham mavjud bo'lishi kerak."""
        from core.tools_registry import TOOLS_SCHEMA, DISPATCH

        schema_names = {s["function"]["name"] for s in TOOLS_SCHEMA}
        missing = [name for name in DISPATCH if name not in schema_names]

        assert not missing, f"TOOLS_SCHEMA'da yo'q dispatch yozuvlari: {missing}"

    def test_schemas_are_valid_openai_format(self):
        """Har bir schema OpenAI function calling formatiga mos bo'lishi kerak."""
        from core.tools_registry import TOOLS_SCHEMA

        for schema in TOOLS_SCHEMA:
            assert schema["type"] == "function", f"{schema}: type=function bo'lishi kerak"
            func = schema["function"]
            assert "name" in func, f"schema'da name yo'q: {schema}"
            assert "description" in func, f"{func['name']}: description yo'q"
            assert "parameters" in func, f"{func['name']}: parameters yo'q"
            params = func["parameters"]
            assert params["type"] == "object", f"{func['name']}: parameters type=object bo'lishi kerak"

    def test_dispatch_values_are_callable(self):
        """DISPATCH'dagi barcha qiymatlar chaqiriladigan funksiyalar bo'lishi kerak."""
        from core.tools_registry import DISPATCH

        for name, fn in DISPATCH.items():
            assert callable(fn), f"{name}: DISPATCH qiymati chaqiriladigan emas: {type(fn)}"

    def test_schema_count_reasonable(self):
        """Tool'lar soni 30 dan kam bo'lmasligi kerak (yangilari qo'shilgan)."""
        from core.tools_registry import TOOLS_SCHEMA

        assert len(TOOLS_SCHEMA) >= 30, f"Tool'lar soni juda kam: {len(TOOLS_SCHEMA)}"


# ============================================================
#                  MESSAGE SPLITTING (Telegram)
# ============================================================

class TestMessageSplitting:
    """Telegram xabarlarini bo'lish funksiyasi."""

    def test_short_message_not_split(self):
        from bot.telegram_handler import _split_message

        parts = _split_message("Qisqa xabar", limit=4096)
        assert len(parts) == 1
        assert parts[0] == "Qisqa xabar"

    def test_long_message_split(self):
        from bot.telegram_handler import _split_message

        long_text = "a" * 5000
        parts = _split_message(long_text, limit=4096)
        assert len(parts) >= 2
        for part in parts:
            assert len(part) <= 4096

    def test_split_preserves_content(self):
        from bot.telegram_handler import _split_message

        text = "Salom\nDunyo\n" * 500
        parts = _split_message(text, limit=4096)
        reconstructed = "".join(parts)
        assert reconstructed == text

    def test_empty_message(self):
        from bot.telegram_handler import _split_message

        parts = _split_message("", limit=4096)
        assert parts == [""]


# ============================================================
#                  CONFIG TESTLARI
# ============================================================

class TestConfig:
    """Konfiguratsiya testlari."""

    def test_config_loads(self):
        """config.yaml muvaffaqiyatli yuklanishi kerak."""
        from core.config import config

        assert config is not None

    def test_config_has_new_settings(self):
        """Yangi sozlamalar mavjud bo'lishi kerak."""
        from core.config import config

        assert hasattr(config, "max_tool_rounds")
        assert hasattr(config, "tool_timeout_seconds")
        assert hasattr(config, "llm_max_retries")
        assert hasattr(config, "incoming_files_dir")

    def test_max_tool_rounds_reasonable(self):
        from core.config import config

        assert 1 <= config.max_tool_rounds <= 20


# ============================================================
#                  SAFETY TESTLARI
# ============================================================

class TestSafety:
    """Xavfsizlik tizimi testlari."""

    def test_confirmation_create_and_pop(self):
        from core.safety import create_pending_confirmation, pop_pending, is_dangerous

        # Xavfli tool tekshirish
        assert is_dangerous("run_terminal_command") is True
        assert is_dangerous("get_system_stats") is False

        # Tasdiqlash yaratish
        confirm_id = create_pending_confirmation(
            user_id=123,
            tool_name="run_terminal_command",
            arguments={"command": "test"},
        )
        assert confirm_id

        # Olib tashlash
        entry = pop_pending(confirm_id)
        assert entry is not None
        assert entry["user_id"] == 123
        assert entry["tool_name"] == "run_terminal_command"

        # Ikkinchi marta olish - bo'sh
        entry2 = pop_pending(confirm_id)
        assert entry2 is None

    def test_confirmation_peek(self):
        from core.safety import create_pending_confirmation, peek_pending, pop_pending

        cid = create_pending_confirmation(999, "delete_file", {"path": "/tmp/x"})
        entry = peek_pending(cid)
        assert entry is not None

        # peek o'chirmasligi kerak
        entry2 = peek_pending(cid)
        assert entry2 is not None

        # Tozalash
        pop_pending(cid)


# ============================================================
#                  DATABASE TESTLARI
# ============================================================

class TestDatabase:
    """Ma'lumotlar bazasi testlari."""

    def test_db_init(self, tmp_path):
        """init_db muvaffaqiyatli ishlashi kerak (sqlite fallback yo'li).

        Eski test `memory.db._DB_PATH`ni patch qilardi, lekin dual-backend
        `db.py` endi `config.db_path`ni ishlatadi (log_action/get_recent_actions
        ataylab sqlite'da qoladi). Shuning uchun yo'lni config orqali buramiz.
        """
        from core.config import config

        test_db = tmp_path / "test.db"
        orig_data = dict(config._data)
        orig_sb = (config.supabase_url, config.supabase_service_role, config.ae_owner_uid)
        try:
            config._data["db_path"] = str(test_db)
            # Supabase sozlanmagan bo'lishi shart -> sqlite fallback ishlashi uchun.
            config.supabase_url = ""
            config.supabase_service_role = ""
            config.ae_owner_uid = ""
            from memory.db import init_db, log_action, get_recent_actions

            init_db()
            log_action(1, "test_action", {"arg": "val"}, "ok")
            actions = get_recent_actions(1, 5)
            assert len(actions) >= 1
            assert actions[0]["tool"] == "test_action"
        finally:
            config._data = orig_data
            (config.supabase_url, config.supabase_service_role,
             config.ae_owner_uid) = orig_sb


# ============================================================
#                  BROWSER OPS TESTLARI
# ============================================================

class TestBrowserOps:
    """Brauzer amallari testlari (unit, mock'lar bilan)."""

    def test_normalize_url_adds_https(self):
        from tools.browser_ops import _normalize_url

        result = _normalize_url("google.com")
        assert result == "https://google.com"

    def test_normalize_url_preserves_scheme(self):
        from tools.browser_ops import _normalize_url

        assert _normalize_url("http://example.com") == "http://example.com"
        assert _normalize_url("https://github.com") == "https://github.com"

    def test_normalize_url_rejects_ftp(self):
        from tools.browser_ops import _normalize_url

        result = _normalize_url("ftp://files.example.com")
        assert result is None or "error" in str(result).lower() or result == ""


# ============================================================
#                  PROCESS OPS TESTLARI
# ============================================================

class TestProcessOps:
    """Jarayonlar boshqaruvi testlari."""

    def test_get_top_processes(self):
        """get_top_processes natija qaytarishi kerak."""
        from tools.process_ops import get_top_processes

        result = get_top_processes(limit=5)
        assert isinstance(result, str)
        assert len(result) > 10
        # "PID" ustun sarlavhasi bo'lishi kerak
        assert "PID" in result


# ============================================================
#                  SYSTEM OPS TESTLARI
# ============================================================

class TestSystemOps:
    """Tizim amallari testlari."""

    def test_get_system_stats(self):
        from tools.system_ops import get_system_stats

        result = get_system_stats()
        assert isinstance(result, str)
        assert "CPU" in result
        assert "RAM" in result

    def test_get_battery_status(self):
        from tools.system_ops import get_battery_status

        result = get_battery_status()
        assert isinstance(result, str)
        # Batareya yoki "topilmadi" bo'lishi kerak
        assert len(result) > 5

    def test_read_clipboard(self):
        from tools.system_ops import read_clipboard

        result = read_clipboard()
        assert isinstance(result, str)


# ============================================================
#                  WINDOW OPS TESTLARI
# ============================================================

class TestWindowOps:
    """Oyna boshqaruvi testlari."""

    def test_list_windows(self):
        from tools.window_ops import list_windows

        result = list_windows()
        assert isinstance(result, str)
        # Kamida bitta oyna bo'lishi kerak
        assert len(result) > 5


# ============================================================
#                  NETWORK OPS TESTLARI
# ============================================================

class TestNetworkOps:
    """Tarmoq amallari testlari."""

    def test_get_network_info(self):
        from tools.network_ops import get_network_info

        result = get_network_info()
        assert isinstance(result, str)
        assert len(result) > 10

    def test_ping_host(self):
        from tools.network_ops import ping_host

        result = ping_host("127.0.0.1", count=1)
        assert isinstance(result, str)


# ============================================================
#                  FILE OPS TESTLARI
# ============================================================

class TestFileOps:
    """Fayl amallari testlari."""

    def test_read_file(self, tmp_path):
        from tools.file_ops import read_file

        test_file = tmp_path / "test.txt"
        test_file.write_text("Salom dunyo", encoding="utf-8")

        result = read_file(str(test_file))
        assert "Salom dunyo" in result

    def test_write_file(self, tmp_path):
        from tools.file_ops import write_file

        test_file = tmp_path / "output.txt"
        result = write_file(str(test_file), "Test kontent")
        assert "ok" in result.lower() or "yozildi" in result.lower()
        assert test_file.read_text(encoding="utf-8") == "Test kontent"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
