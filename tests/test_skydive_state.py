"""Skydive ON/OFF holati va Yuna ulanishi testlari."""
from __future__ import annotations

from unittest.mock import patch

from core import orchestrator
from yuna_skydive import state


def test_enabled_by_default(tmp_path, monkeypatch):
    monkeypatch.setenv("SKYDIVE_STATE_PATH", str(tmp_path / "skydive_state.json"))
    assert state.is_enabled() is True


def test_set_enabled_persists(tmp_path, monkeypatch):
    path = tmp_path / "skydive_state.json"
    monkeypatch.setenv("SKYDIVE_STATE_PATH", str(path))
    assert state.set_enabled(False) is False
    assert state.is_enabled() is False
    assert path.exists()
    assert state.set_enabled(True) is True
    assert state.is_enabled() is True


def test_orchestrator_skips_skydive_when_disabled(tmp_path, monkeypatch):
    monkeypatch.setenv("SKYDIVE_STATE_PATH", str(tmp_path / "skydive_state.json"))
    state.set_enabled(False)
    with patch("yuna_skydive.run_task", return_value="Bajarildi.") as run:
        assert orchestrator._maybe_skydive("ekranni boshqar: Notepad och") is None
    run.assert_not_called()

    state.set_enabled(True)
    with patch("yuna_skydive.run_task", return_value="Bajarildi.") as run:
        result = orchestrator._maybe_skydive("ekranni boshqar: Notepad och")
    assert result is not None
    assert result.source == "skydive"
    run.assert_called_once()
