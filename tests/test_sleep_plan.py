"""Rejalashtirilgan uyqu (bot/sleep_plan.py) testlari.

Ishga tushirish (pytest shart emas):
    python tests/test_sleep_plan.py
    python -m pytest tests/test_sleep_plan.py -v

Testlar laptopni HAQIQIY uxlatmaydi: power_ops chaqiuvchi joyi mock bilan
almashtiriladi, vaqt fayli esa vaqtincha papkaga yo'naltiriladi.
"""
from __future__ import annotations

import asyncio
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bot import sleep_plan  # noqa: E402


class SleepTestCase(unittest.TestCase):
    """Baza: hem pytest, hem 'python tests/test_sleep_plan.py' bilan yuradi."""


class FakeBot:
    """send_message'ni yozib boradigan soxta Telegram bot'i."""

    def __init__(self):
        self.sent: list[tuple[int, str]] = []

    async def send_message(self, chat_id: int, text: str, reply_markup=None):
        self.sent.append((chat_id, text))


class FakeMsg:
    """Message.reply_text'ni yozib boradigan stub."""

    def __init__(self, chat_id: int = 7, text: str | None = None):
        self.chat_id = chat_id
        self.text = text
        self.replies: list[str] = []

    async def reply_text(self, text, reply_markup=None, parse_mode=None):
        self.replies.append(text)
        return self


class FakeUpdate:
    """handle_text / handle_callback uchun minimal Update stub'i."""

    def __init__(self, message=None, callback_query=None, user_id=1, chat_id=7):
        self.message = message
        self.callback_query = callback_query
        self.effective_user = SimpleNamespace(id=user_id)
        self.effective_chat = SimpleNamespace(id=chat_id)
        self.effective_message = message


class FakeQuery(FakeMsg):
    def __init__(self, data: str, user_id: int = 1, chat_id: int = 7):
        super().__init__(chat_id)
        self.data = data
        self.from_user = SimpleNamespace(id=user_id)
        self.message = FakeMsg(chat_id)

    async def answer(self, *args, **kwargs):
        pass


class TestParseTimeInput(SleepTestCase):
    """Vaqt matnini to'g'ri tahlil qilish."""

    def test_clock_today_or_tomorrow(self):
        when = sleep_plan.parse_time_input("22:30")
        assert when is not None
        assert (when.hour, when.minute) == (22, 30)
        assert when > datetime.now()

    def test_clock_with_dot_and_word(self):
        for raw in ("22.30", "soat 22:30", "soat 22.30 da"):
            when = sleep_plan.parse_time_input(raw)
            assert when is not None, raw
            assert (when.hour, when.minute) == (22, 30), raw

    def test_tomorrow_keyword(self):
        when = sleep_plan.parse_time_input("ertaga 06:45")
        assert when is not None
        assert (when.hour, when.minute) == (6, 45)
        assert when > datetime.now()

    def test_relative_minutes(self):
        for raw in ("+45", "45", "+45m", "45 daqiqa", "45 daqiqadan so'ng"):
            when = sleep_plan.parse_time_input(raw)
            assert when is not None, raw
            left = (when - datetime.now()).total_seconds()
            assert 43 * 60 < left < 47 * 60, raw

    def test_relative_hours_not_minutes(self):
        """'2 soat' 2 daqiqa bo'lib qolmasligi kerak (imlo biriktirmasi)."""
        for raw in ("2 soat", "+2h", "2 soatdan keyin", "2 soatda"):
            when = sleep_plan.parse_time_input(raw)
            assert when is not None, raw
            left = (when - datetime.now()).total_seconds()
            assert 1.9 * 3600 < left < 2.1 * 3600, raw

    def test_full_date(self):
        future = (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%d 21:15")
        when = sleep_plan.parse_time_input(future)
        assert when is not None
        assert (when.hour, when.minute) == (21, 15)

    def test_invalid_inputs(self):
        for raw in ("", "   ", "hozir uxlat", "0", "25:99", "abc", "22:30:xx"):
            assert sleep_plan.parse_time_input(raw) is None, raw


class TestStoreAndPlanText(SleepTestCase):
    """Faylga saqlash / o'qish va holat matni."""

    def setUp(self):
        self.tmp = ROOT / "memory" / "_test_sleep_plan.json"
        self._orig_path = sleep_plan._store_path
        sleep_plan._store_path = lambda: self.tmp
        sleep_plan._plan = None
        sleep_plan._task = None
        sleep_plan._warned = False

    def tearDown(self):
        sleep_plan._store_path = self._orig_path
        sleep_plan._stop_task()
        sleep_plan._plan = None
        self.tmp.unlink(missing_ok=True)

    def test_no_plan_text_and_cancel(self):
        assert sleep_plan.current_plan() is None
        assert "tugmani bosing" in sleep_plan.plan_text()
        assert "mavjud emas" in sleep_plan.cancel_plan()

    def test_save_load_roundtrip(self):
        plan = {
            "kind": "sleep",
            "when_iso": (datetime.now() + timedelta(minutes=30)).isoformat(),
            "chat_id": 42,
            "created_iso": datetime.now().isoformat(),
        }
        sleep_plan._save(plan)
        loaded = sleep_plan._load_file()
        assert loaded == plan
        sleep_plan._save(None)
        assert sleep_plan._load_file() is None

    def test_broken_file_is_ignored(self):
        now_iso = datetime.now().isoformat()
        future = (datetime.now() + timedelta(minutes=30)).isoformat()
        bad_payloads = [
            "{ bu json emas",
            '{"kind": "sleep"}',                                  # vaqtsiz
            '{"kind": "sleep", "when_iso": "%s"}' % future,         # created_iso yo'q
            '{"kind": "shutdown", "when_iso": "%s", "chat_id": 1, '
            '"created_iso": "%s"}' % (future, now_iso),             # noma'lum tur
            '{"kind": "sleep", "when_iso": "%s", "created_iso": "%s"}'
            % (future, now_iso),                                    # chat_id yo'q
        ]
        for raw in bad_payloads:
            self.tmp.write_text(raw, encoding="utf-8")
            assert sleep_plan._load_file() is None, raw


class TestSetAndCancel(SleepTestCase):
    """Reja qo'yish, matn ko'rinishi va bekor qilish."""

    def setUp(self):
        self.tmp = ROOT / "memory" / "_test_sleep_plan.json"
        self._orig_path = sleep_plan._store_path
        sleep_plan._store_path = lambda: self.tmp
        sleep_plan._stop_task()
        sleep_plan._plan = None
        sleep_plan._warned = False

    def tearDown(self):
        sleep_plan._store_path = self._orig_path
        sleep_plan._stop_task()
        sleep_plan._plan = None
        self.tmp.unlink(missing_ok=True)

    def test_set_then_cancel(self):
        async def scenario():
            bot = FakeBot()
            when = datetime.now() + timedelta(minutes=30)
            msg = await sleep_plan.set_plan(bot, "sleep", when, 42)
            assert "Reja qo'yildi" in msg
            assert sleep_plan.current_plan()["chat_id"] == 42
            assert self.tmp.exists()
            assert "Faol reja" in sleep_plan.plan_text()

            done = sleep_plan.cancel_plan()
            assert "bekor qildim" in done
            assert sleep_plan.current_plan() is None
            assert not self.tmp.exists()

        asyncio.run(scenario())

    def test_rejects_past_time(self):
        async def scenario():
            bot = FakeBot()
            msg = await sleep_plan.set_plan(
                bot, "sleep", datetime.now() - timedelta(minutes=5), 42
            )
            assert "Xato" in msg
            assert sleep_plan.current_plan() is None

        asyncio.run(scenario())

    def test_rejects_unknown_kind(self):
        async def scenario():
            bot = FakeBot()
            msg = await sleep_plan.set_plan(
                bot, "shutdown", datetime.now() + timedelta(minutes=5), 42
            )
            assert "Xato" in msg

        asyncio.run(scenario())

    def test_new_plan_replaces_old_task(self):
        """Ikkinchi reja eski task'ni bekor qiladi, yangi task'ni buzmaydi."""
        async def scenario():
            bot = FakeBot()
            await sleep_plan.set_plan(bot, "sleep", datetime.now() + timedelta(hours=1), 1)
            first_task = sleep_plan._task
            await sleep_plan.set_plan(
                bot, "hibernate", datetime.now() + timedelta(hours=2), 2
            )
            await asyncio.sleep(0.05)  # bekor bo'lgan task o'z finally'sini yuritadi
            assert first_task.cancelled()
            assert sleep_plan._task is not None
            assert sleep_plan._task is not first_task
            assert sleep_plan.current_plan()["kind"] == "hibernate"

        asyncio.run(scenario())


class TestFiring(SleepTestCase):
    """Vaqt yetganda bajarilish (power_ops mock bilan)."""

    def setUp(self):
        self.tmp = ROOT / "memory" / "_test_sleep_plan.json"
        self._orig_path = sleep_plan._store_path
        sleep_plan._store_path = lambda: self.tmp
        sleep_plan._stop_task()
        sleep_plan._plan = None
        sleep_plan._warned = False

    def tearDown(self):
        sleep_plan._store_path = self._orig_path
        sleep_plan._stop_task()
        sleep_plan._plan = None
        self.tmp.unlink(missing_ok=True)

    def test_runner_fires_and_clears(self):
        async def scenario():
            bot = FakeBot()
            sleep_plan._plan = {
                "kind": "sleep",
                "when_iso": datetime.now().isoformat(),
                "chat_id": 7,
                "created_iso": datetime.now().isoformat(),
            }
            sleep_plan._save(sleep_plan._plan)
            with patch(
                "core.tools_registry.execute_tool", return_value="OK uxlatildi"
            ) as fake:
                await asyncio.wait_for(sleep_plan._runner(bot), timeout=5)

            fake.assert_called_once_with("power_ops", {"action": "sleep"}, None)
            assert sleep_plan.current_plan() is None
            assert not self.tmp.exists()
            assert any("yuboraman" in t for _, t in bot.sent)
            assert any("OK uxlatildi" in t for _, t in bot.sent)

        asyncio.run(scenario())

    def test_cancelled_plan_never_fires(self):
        """Kutish davomida bekor qilinsa - power_ops chaqirilmasligi kerak."""
        async def scenario():
            bot = FakeBot()
            sleep_plan._plan = {
                "kind": "sleep",
                "when_iso": (datetime.now() + timedelta(seconds=20)).isoformat(),
                "chat_id": 7,
                "created_iso": datetime.now().isoformat(),
            }
            sleep_plan._save(sleep_plan._plan)
            task = asyncio.create_task(sleep_plan._runner(bot))
            sleep_plan._task = task
            await asyncio.sleep(0.1)
            sleep_plan.cancel_plan()
            await asyncio.gather(task, return_exceptions=True)
            assert task.cancelled()

            with patch("core.tools_registry.execute_tool") as fake:
                await asyncio.sleep(0)
            fake.assert_not_called()
            assert sleep_plan.current_plan() is None

        asyncio.run(scenario())


class TestRestore(SleepTestCase):
    """Bot qayta ishga tushganda rejani tiklash."""

    def setUp(self):
        self.tmp = ROOT / "memory" / "_test_sleep_plan.json"
        self._orig_path = sleep_plan._store_path
        sleep_plan._store_path = lambda: self.tmp
        sleep_plan._stop_task()
        sleep_plan._plan = None
        sleep_plan._warned = False

    def tearDown(self):
        sleep_plan._store_path = self._orig_path
        sleep_plan._stop_task()
        sleep_plan._plan = None
        self.tmp.unlink(missing_ok=True)

    def test_no_file_returns_empty(self):
        async def scenario():
            assert await sleep_plan.restore(FakeBot()) == ""

        asyncio.run(scenario())

    def test_expired_plan_dropped_not_fired(self):
        """Vaqti o'tgan reja tiklanmaydi - bot ochilishi bilan uxlamasin."""
        async def scenario():
            bot = FakeBot()
            sleep_plan._save(
                {
                    "kind": "sleep",
                    "when_iso": (datetime.now() - timedelta(minutes=10)).isoformat(),
                    "chat_id": 9,
                    "created_iso": datetime.now().isoformat(),
                }
            )
            with patch("core.tools_registry.execute_tool") as fake:
                note = await asyncio.wait_for(sleep_plan.restore(bot), timeout=5)
                await asyncio.sleep(0)

            assert "o'tib bo'lgani" in note
            assert sleep_plan.current_plan() is None
            assert not self.tmp.exists()
            fake.assert_not_called()
            assert any("bajarilmadi" in t for _, t in bot.sent)

        asyncio.run(scenario())

    def test_future_plan_restored(self):
        async def scenario():
            bot = FakeBot()
            sleep_plan._save(
                {
                    "kind": "hibernate",
                    "when_iso": (datetime.now() + timedelta(hours=3)).isoformat(),
                    "chat_id": 9,
                    "created_iso": datetime.now().isoformat(),
                }
            )
            note = await sleep_plan.restore(bot)
            assert "tiklandi" in note
            assert sleep_plan.current_plan()["kind"] == "hibernate"
            assert sleep_plan._task is not None
            assert any("tiklandi" in t for _, t in bot.sent)
            sleep_plan._stop_task()

        asyncio.run(scenario())


class TestButtonFlow(SleepTestCase):
    """Tugma -> vaqt kiritish -> reja -> bekor qilish (handler'lar stub bilan).

    Bu test LLM'ga bormaydi: _run_orchestrator chaqirilsa xato qaytadi.
    """

    def setUp(self):
        from bot import telegram_handler as th

        self.th = th
        self.tmp = ROOT / "memory" / "_test_sleep_plan.json"
        self._orig_path = sleep_plan._store_path
        sleep_plan._store_path = lambda: self.tmp
        sleep_plan._stop_task()
        sleep_plan._plan = None
        sleep_plan._warned = False

    def tearDown(self):
        sleep_plan._store_path = self._orig_path
        sleep_plan._stop_task()
        sleep_plan._plan = None
        self.tmp.unlink(missing_ok=True)

    def _press(self, data):
        """Tugmani bosish - context.user_data'ni qaytaradi."""

        async def scenario():
            th = self.th
            ctx = SimpleNamespace(user_data={}, bot=FakeBot())
            query = FakeQuery(data)
            update = FakeUpdate(callback_query=query)
            with patch.object(th, "_allowed", lambda uid: True), patch.object(
                th, "_run_orchestrator", side_effect=AssertionError("LLMga kirdi")
            ):
                await th.handle_callback(update, ctx)
            return ctx, query

        return asyncio.run(scenario())

    def _send_text_message(self, ctx, text):
        th = self.th
        msg = FakeMsg(chat_id=7, text=text)
        update = FakeUpdate(message=msg, user_id=1, chat_id=7)
        with patch.object(th, "_allowed", lambda uid: True), patch.object(
            th, "_run_orchestrator", side_effect=AssertionError("LLMga kirdi")
        ):
            asyncio.run(th.handle_text(update, ctx))
        return msg

    def test_button_asks_time_and_keeps_pending(self):
        ctx, query = self._press("pw_sleep_plan")
        assert ctx.user_data[self.th._PENDING_SLEEP_KEY] == "sleep"
        assert "Uyqu vaqtini yozing" in query.message.replies[-1]
        assert sleep_plan.current_plan() is None

    def test_hibernate_button_sets_hibernate_kind(self):
        ctx, _q = self._press("pw_hibernate_plan")
        assert ctx.user_data[self.th._PENDING_SLEEP_KEY] == "hibernate"

    def test_bad_time_keeps_pending(self):
        ctx, _q = self._press("pw_sleep_plan")
        msg = self._send_text_message(ctx, "hozir uxlat")
        assert "tushunmadim" in msg.replies[-1]
        assert ctx.user_data.get(self.th._PENDING_SLEEP_KEY) == "sleep"
        assert sleep_plan.current_plan() is None

    def test_full_flow_button_time_plan(self):
        ctx, _q = self._press("pw_sleep_plan")
        msg = self._send_text_message(ctx, "22:30")
        assert "Reja qo'yildi" in msg.replies[-1], msg.replies
        assert not ctx.user_data.get(self.th._PENDING_SLEEP_KEY)
        plan = sleep_plan.current_plan()
        assert plan and plan["kind"] == "sleep" and plan["chat_id"] == 7
        assert self.tmp.exists()

    def test_cancel_button_clears_plan(self):
        ctx, _q = self._press("pw_sleep_plan")
        self._send_text_message(ctx, "22:30")
        assert sleep_plan.current_plan() is not None
        ctx2, query = self._press("pw_sleep_cancel")
        assert "bekor qildim" in query.message.replies[-1]
        assert sleep_plan.current_plan() is None
        assert not self.tmp.exists()

    def test_yoq_word_cancels_input(self):
        ctx, _q = self._press("pw_sleep_plan")
        msg = self._send_text_message(ctx, "yo'q")
        assert "Bekor qilindi" in msg.replies[-1]
        assert not ctx.user_data.get(self.th._PENDING_SLEEP_KEY)


if __name__ == "__main__":
    unittest.main(verbosity=2)
