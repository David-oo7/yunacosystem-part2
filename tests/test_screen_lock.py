"""Kompanion ekran qulfi bot buyruqlarini to'xtatishi testlari."""
from __future__ import annotations

import asyncio
import os
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram.ext import ApplicationHandlerStop

from core import lock_request


@pytest.fixture
def lock_paths(tmp_path, monkeypatch):
    locked = tmp_path / ".companion_locked"
    alive = tmp_path / ".companion_alive"
    monkeypatch.setattr(lock_request, "LOCKED_PATH", locked)
    monkeypatch.setattr(lock_request, "ALIVE_PATH", alive)
    return locked, alive


def test_screen_locked_false_without_marker(lock_paths):
    assert lock_request.screen_locked() is False


def test_screen_locked_true_when_marker_and_alive(lock_paths):
    locked, alive = lock_paths
    alive.write_text("1:1", encoding="ascii")
    lock_request.set_screen_locked(True)
    assert locked.exists()
    assert lock_request.screen_locked() is True

    lock_request.heartbeat_screen_lock()
    assert lock_request.screen_locked() is True

    lock_request.set_screen_locked(False)
    assert lock_request.screen_locked() is False


def test_pid_alive_current_process():
    assert lock_request._pid_alive(os.getpid()) is True
    assert lock_request._pid_alive(-1) is False
    assert lock_request._pid_alive(0) is False


def test_screen_locked_false_immediately_when_pid_dead(lock_paths):
    """Jarayon majburiy yopilsa, belgi eski bo'lsa ham qulf darhol ochiladi."""
    locked, alive = lock_paths
    alive.write_text("1:1", encoding="ascii")
    locked.write_text("999999:0", encoding="ascii")
    assert lock_request.screen_locked() is False
    assert not locked.exists(), "eski belgi tozalanishi kerak"


def test_screen_locked_true_while_pid_alive_even_if_marker_old(lock_paths):
    """Qulf ekrani ochiq jarayon tirik ekan, belgi vaqti o'tgan bo'lsa ham qulfda."""
    locked, alive = lock_paths
    alive.write_text("1:1", encoding="ascii")
    lock_request.set_screen_locked(True)
    old = time.time() - lock_request.LOCKED_MAX_AGE - 5
    os.utime(locked, (old, old))
    assert lock_request.screen_locked() is True


def test_screen_locked_legacy_marker_stale_false(lock_paths):
    locked, alive = lock_paths
    alive.write_text("1:1", encoding="ascii")
    locked.write_text("nopid", encoding="ascii")
    old = time.time() - lock_request.LOCKED_MAX_AGE - 5
    os.utime(locked, (old, old))
    assert lock_request.screen_locked() is False


def _fake_update(text: str):
    message = MagicMock()
    message.text = text
    message.reply_text = AsyncMock()
    update = MagicMock()
    update.message = message
    update.callback_query = None
    update.effective_message = message
    return update


def _context(pending: bool = False):
    ctx = MagicMock()
    ctx.user_data = {"pending_unlock_password": True} if pending else {}
    return ctx


def test_gate_blocks_commands_while_locked():
    from bot import telegram_handler as th

    update = _fake_update("salom")
    with patch.object(lock_request, "screen_locked", return_value=True):
        with pytest.raises(ApplicationHandlerStop):
            asyncio.run(th._locked_gate(update, _context()))
    update.message.reply_text.assert_awaited_once()
    assert "qulfda" in update.message.reply_text.await_args.args[0]


def test_gate_allows_unlock_command():
    from bot import telegram_handler as th

    update = _fake_update("/unlock")
    with patch.object(lock_request, "screen_locked", return_value=True):
        asyncio.run(th._locked_gate(update, _context()))
    update.message.reply_text.assert_not_awaited()


def test_gate_allows_unlock_password():
    from bot import telegram_handler as th

    update = _fake_update("meningparolim")
    with patch.object(lock_request, "screen_locked", return_value=True):
        asyncio.run(th._locked_gate(update, _context(pending=True)))
    update.message.reply_text.assert_not_awaited()


def test_gate_passes_when_not_locked():
    from bot import telegram_handler as th

    update = _fake_update("salom")
    with patch.object(lock_request, "screen_locked", return_value=False):
        asyncio.run(th._locked_gate(update, _context()))
    update.message.reply_text.assert_not_awaited()


def test_orchestrator_blocks_commands_while_locked():
    from core import orchestrator

    result = SimpleNamespace()
    with patch.object(lock_request, "screen_locked", return_value=True), patch.object(
        orchestrator.db, "add_message"
    ) as add_message:
        got = orchestrator.process_message(1, "kompyuterni och")
    assert got.text == lock_request.LOCKED_MESSAGE
    add_message.assert_not_called()
