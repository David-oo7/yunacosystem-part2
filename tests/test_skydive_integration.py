"""Yuna (orchestrator) va yuna_skydive ulash nuqtasi testlari."""
from __future__ import annotations

from unittest.mock import patch

from core import orchestrator


def test_maybe_skydive_ignores_normal_text():
    assert orchestrator._maybe_skydive("salom, bugun ob-havo qanday") is None
    assert orchestrator._maybe_skydive("faylni top") is None
    assert orchestrator._maybe_skydive("") is None


def test_maybe_skydive_calls_run_task():
    with patch("yuna_skydive.run_task", return_value="Bajarildi, 3 qadamda.") as run:
        result = orchestrator._maybe_skydive("ekranni boshqar: Notepad och")
    assert result is not None
    assert result.source == "skydive"
    assert result.text == "Bajarildi, 3 qadamda."
    run.assert_called_once_with("ekranni boshqar: Notepad och")


def test_maybe_skydive_kompyuterda_pattern():
    with patch("yuna_skydive.run_task", return_value="Bajarildi.") as run:
        result = orchestrator._maybe_skydive("kompyuterda notepad ochib salom yoz qil")
    assert result is not None
    assert result.source == "skydive"
    run.assert_called_once()


def test_maybe_skydive_error_returns_none():
    with patch("yuna_skydive.run_task", side_effect=RuntimeError("xato")):
        assert orchestrator._maybe_skydive("ekranni boshqar: test") is None


def test_process_message_routes_skydive_intent():
    with patch.object(orchestrator, "_maybe_skydive") as maybe:
        maybe.return_value = orchestrator.AgentResult(
            text="Bajarildi.", source="skydive"
        )
        with patch.object(orchestrator.db, "add_message") as add_message:
            with patch("core.lock_request.screen_locked", return_value=False):
                result = orchestrator.process_message(1, "ekranni boshqar: test")
    assert result.source == "skydive"
    assert result.text == "Bajarildi."
    assert add_message.call_count == 2
