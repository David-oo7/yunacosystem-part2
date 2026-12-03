"""
Quvvat/uyg'onish (power_ops + wake_task.ps1) testlari.

Ishga tushirish (pytest shart emas, standard kutubxona bilan ham yuradi):
    python -m unittest discover -s tests -v
    python -m pytest tests/test_power_wake.py -v   # pytest bo'lsa

Apparatga bog'liq qismlar (powercfg, Task Scheduler) Windows'da faqat O'QISH
amallari orqali tekshiriladi - vazifa yaratish/ochirish kabi yozuv amallari
testda bajarilmaydi (ular faqat foydalanuvchi tasdiqlagandan keyin ishlaydi).
"""
import sys
from datetime import datetime, timedelta
from pathlib import Path
from unittest import TestCase, main, skipUnless
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

IS_WINDOWS = sys.platform == "win32"


def _fake_run(returncode=0, stdout="", stderr=""):
    """subprocess.run o'rniga qo'yiladigan oddiy natija obyekti."""
    return type("R", (), {"returncode": returncode, "stdout": stdout, "stderr": stderr})()


class TestPowerOpsRegistration(TestCase):
    """power_ops uchta bo'g'inni ham bosib o'tgan bo'lishi kerak."""
    def test_schema_and_dispatch_match(self):
        from core.tools_registry import DISPATCH, TOOLS_SCHEMA

        names = {s["function"]["name"] for s in TOOLS_SCHEMA}
        self.assertIn("power_ops", names)
        self.assertIn("power_ops", DISPATCH)
        self.assertEqual(names - set(DISPATCH), set())
        self.assertEqual(set(DISPATCH) - names, set())

    def test_dispatch_call_reaches_module(self):
        from core.tools_registry import DISPATCH
        from tools import power_ops

        with patch.object(power_ops, "power_ops", return_value="OK") as fake:
            result = DISPATCH["power_ops"]({"action": "wake_plan"})

        self.assertEqual(result, "OK")
        fake.assert_called_once_with("wake_plan", time="", mode="daily", delay=0)

    def test_readonly_actions_agree_with_safety(self):
        from core.safety import _READONLY_ACTIONS
        from tools.power_ops import _READ_ONLY

        self.assertEqual(_READONLY_ACTIONS["power_ops"], _READ_ONLY)

    def test_dangerous_gating_is_action_aware(self):
        from core.safety import is_dangerous

        for safe in ("status", "wake_plan", "wake_capabilities"):
            self.assertFalse(is_dangerous("power_ops", {"action": safe}), safe)
        for risky in ("wake_schedule", "wake_cancel", "enable_wake_timers", "sleep",
                      "shutdown", "restart"):
            self.assertTrue(is_dangerous("power_ops", {"action": risky}), risky)

    def test_config_lists_power_ops_as_dangerous(self):
        from core.config import config

        self.assertIn("power_ops", config.dangerous_tools)

    def test_wake_keyword_routes_power_ops(self):
        """'uyg'onish/uxloq' haqidagi xabar power_ops sxemasini yuborishi kerak."""
        from core.orchestrator import _select_tools

        for text in (
            "laptop uxloq turganda ertaga 7:30 da uyg'onib botni yoq",
            "uyg'onish rejasini bekor qil",
            "wake plan nima bo'ldi",
        ):
            names = {t["function"]["name"] for t in _select_tools(text)}
            self.assertIn("power_ops", names, text)


class TestTimeParsing(TestCase):
    def test_clock_time(self):
        from tools.power_ops import _parse_when

        result = _parse_when("07:30")
        self.assertIsNotNone(result)
        self.assertEqual((result.hour, result.minute), (7, 30))
        self.assertGreater(result, datetime.now())  # o'tgan vaqt ertaga suriladi

    def test_clock_time_with_seconds(self):
        from tools.power_ops import _parse_when

        self.assertEqual(_parse_when("23:45:00").minute, 45)

    def test_relative_minutes_and_hours(self):
        from tools.power_ops import _parse_when

        now = datetime.now()
        self.assertLess(_parse_when("+45m") - now, timedelta(minutes=46))
        self.assertLess(_parse_when("+2h") - now, timedelta(hours=2, minutes=1))
        # vaqt birligi ko'rsatilmasa - daqiqa deb o'qiladi
        self.assertLess(( _parse_when("20") - now).total_seconds(), 1250)

    def test_invalid_inputs(self):
        from tools.power_ops import _parse_when

        for bad in ("", "   ", "kechqurun", "25:00", "07:65", "+0m"):
            self.assertIsNone(_parse_when(bad), bad)

    def test_dot_is_accepted_as_separator(self):
        from tools.power_ops import _parse_when

        self.assertEqual(_parse_when("07.30").hour, 7)


class TestHelpers(TestCase):
    def test_truth_parses_powershell_booleans(self):
        from tools.power_ops import _truth

        for value in ("True", "true", "1", "yes", "ok"):
            self.assertTrue(_truth(value), value)
        for value in ("False", "false", "0", "", "noma'lum"):
            self.assertFalse(_truth(value), value)

    def test_plan_text_variants(self):
        from tools.power_ops import _plan_text

        self.assertIn("YO'Q", _plan_text({"state": "MISSING"}))
        self.assertIn("xato", _plan_text({"state": "ERROR", "error": "boom"}))
        text = _plan_text({"state": "Ready", "kind": "DAILY", "next": "07.10 07:30",
                           "wake": "True"})
        for expected in ("DAILY", "07:30", "True"):
            self.assertIn(expected, text)

    def test_unknown_action_lists_actions(self):
        from tools.power_ops import power_ops

        out = power_ops("not_an_action")
        self.assertTrue(out.startswith("Xato"), out)
        for needed in ("wake_schedule", "wake_capabilities", "enable_wake_timers"):
            self.assertIn(needed, out)

    def test_schedule_without_time_is_error(self):
        from tools.power_ops import power_ops

        self.assertIn("Xato", power_ops("wake_schedule"))

    def test_schedule_with_bad_mode_is_error(self):
        from tools.power_ops import power_ops

        self.assertIn("Xato", power_ops("wake_schedule", time="+5m", mode="haftalik"))

    def test_shutdown_delay_is_clamped(self):
        """Katta/manfiy delay xavfsi chegaraga keltiriladi (haqiqiy o'chirish yo'q)."""
        from tools import power_ops as module

        with patch.object(module.subprocess, "run", return_value=_fake_run()) as fake_run:
            module._shutdown_like("shutdown", 10_000)
            args = fake_run.call_args[0][0]

        self.assertEqual(args[:3], ["shutdown", "/s", "/t"])
        self.assertEqual(int(args[3]), 720 * 60)


@skipUnless(IS_WINDOWS, "Windows'ga xos testlar")
class TestWindowsIntegration(TestCase):
    """O'qish amallari haqiqiy Windows'da bajariladi (vaziyatni o'zgartirmaydi)."""

    def test_wake_script_helper_exists(self):
        from tools.power_ops import WAKE_SCRIPT

        self.assertTrue(WAKE_SCRIPT.is_file(), str(WAKE_SCRIPT))

    def test_autostart_entry_exists_for_wake_action(self):
        """Wake vazifasi autostart_all.bat'ni ishga tushiradi - u joyida bo'lsin."""
        from tools.power_ops import WAKE_BAT

        self.assertTrue(WAKE_BAT.is_file(), str(WAKE_BAT))

    def test_hardware_probe_returns_expected_fields(self):
        from tools.power_ops import _wake_script

        info = _wake_script("hardware")
        self.assertNotEqual(info.get("state"), "ERROR", info)
        for key in ("wol", "kbmouse", "modernStandby", "hibernate", "adapters"):
            self.assertIn(key, info, str(info))

    def test_wake_status_states_are_known(self):
        from tools.power_ops import _wake_script

        info = _wake_script("status")
        self.assertIn(info.get("state"), ("MISSING", "Ready", "Disabled"), info)

    def test_status_action_works(self):
        from tools.power_ops import power_ops

        out = power_ops("status")
        self.assertIn("Wake timers", out)
        self.assertIn("Uyg'onish rejasi", out)

    def test_capabilities_action_mentions_shutdown_limit(self):
        from tools.power_ops import power_ops

        out = power_ops("wake_capabilities")
        self.assertIn("shutdown", out.lower())  # S5 cheklovi aniq aytilgan bo'lsin

    def test_timers_state_labels_are_read(self):
        from tools.power_ops import _timers_state

        ac, dc = _timers_state()
        self.assertNotEqual(ac, "noma'lum", "RTCWAKE AC qiymati o'qilmadi")
        self.assertNotEqual(dc, "noma'lum", "RTCWAKE DC qiymati o'qilmadi")


if __name__ == "__main__":
    main(verbosity=2)
