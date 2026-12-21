"""yuna_skydive actions testlari (pyautogui mock bilan)."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from yuna_skydive import actions as actions_mod
from yuna_skydive.actions import ActionError, Actions, normalize_key, validate_keys
from yuna_skydive.brain import validate_action
from yuna_skydive.config import SkydiveConfig
from yuna_skydive.screen import ScaleInfo


@pytest.fixture
def fake_pg(monkeypatch):
    pg = MagicMock()
    monkeypatch.setattr(actions_mod, "pyautogui", pg)
    monkeypatch.setattr(actions_mod.time, "sleep", lambda s: None)
    return pg


@pytest.fixture
def scale():
    return ScaleInfo(1000, 500, 500, 250)  # scale = 0.5


def _cfg(**kwargs):
    base = dict(gemini_api_key="k", mouse_speed=0.4, dry_run=False)
    base.update(kwargs)
    return SkydiveConfig(**base)


def test_click_converts_coordinates(fake_pg, scale):
    a = validate_action({"action": "click", "x": 250, "y": 125})
    res = Actions(_cfg()).execute(a, scale)
    fake_pg.moveTo.assert_called_once_with(500, 250, duration=0.4)
    fake_pg.click.assert_called_once_with()
    assert "500" in res


def test_double_right_move_scroll_drag(fake_pg, scale):
    acts = Actions(_cfg())
    acts.execute(validate_action({"action": "double_click", "x": 10, "y": 20}), scale)
    fake_pg.doubleClick.assert_called_once()
    acts.execute(validate_action({"action": "right_click", "x": 10, "y": 20}), scale)
    fake_pg.rightClick.assert_called_once()
    acts.execute(validate_action({"action": "move", "x": 10, "y": 20}), scale)
    acts.execute(validate_action({"action": "scroll", "x": 10, "y": 20, "amount": -3}), scale)
    fake_pg.scroll.assert_called_once_with(-3)
    acts.execute(
        validate_action({"action": "drag", "x": 10, "y": 20, "x2": 30, "y2": 40}),
        scale,
    )
    fake_pg.dragTo.assert_called_once_with(60, 80, duration=0.4, button="left")


def test_type_uses_clipboard_and_restores(fake_pg, monkeypatch):
    stored = {"clip": "eski matn"}
    calls = []

    def fake_get():
        return stored["clip"]

    def fake_set(text):
        calls.append(text)
        stored["clip"] = text

    monkeypatch.setattr(actions_mod, "_get_clipboard_text", fake_get)
    monkeypatch.setattr(actions_mod, "_set_clipboard_text", fake_set)
    a = validate_action({"action": "type", "text": "o'zbekiston g'alaba"})
    Actions(_cfg()).execute(a, None)
    fake_pg.hotkey.assert_called_once_with("ctrl", "v")
    fake_pg.write.assert_not_called()
    assert calls[0] == "o'zbekiston g'alaba"
    assert calls[-1] == "eski matn"
    assert stored["clip"] == "eski matn"


def test_key_and_hotkey(fake_pg, scale):
    acts = Actions(_cfg())
    acts.execute(validate_action({"action": "key", "keys": ["enter"]}), scale)
    fake_pg.press.assert_called_once_with("enter")
    acts.execute(validate_action({"action": "hotkey", "keys": ["ctrl", "s"]}), scale)
    fake_pg.hotkey.assert_called_once_with("ctrl", "s")


def test_invalid_keys_raise(fake_pg, scale):
    with pytest.raises(ActionError):
        normalize_key("f13")
    with pytest.raises(ActionError):
        validate_keys([])
    a = validate_action({"action": "key", "keys": ["f13"]})
    with pytest.raises(ActionError):
        Actions(_cfg()).execute(a, scale)
    h = validate_action({"action": "hotkey", "keys": ["ctrl"]})
    with pytest.raises(ActionError):
        Actions(_cfg()).execute(h, scale)
    fake_pg.press.assert_not_called()
    fake_pg.hotkey.assert_not_called()


def test_wait_and_dry_run(fake_pg, scale, monkeypatch):
    sleeps = []
    monkeypatch.setattr(actions_mod.time, "sleep", lambda s: sleeps.append(s))
    acts = Actions(_cfg())
    acts.execute(validate_action({"action": "wait", "seconds": 1.5}), scale)
    assert sleeps == [1.5]

    dry_pg = MagicMock()
    monkeypatch.setattr(actions_mod, "pyautogui", dry_pg)
    dry = Actions(_cfg(dry_run=True))
    res = dry.execute(validate_action({"action": "click", "x": 1, "y": 2}), scale)
    assert res.startswith("DRY_RUN")
    dry_pg.moveTo.assert_not_called()
    dry_pg.click.assert_not_called()
    res2 = dry.execute(validate_action({"action": "type", "text": "salom"}), scale)
    assert res2.startswith("DRY_RUN")
    dry_pg.hotkey.assert_not_called()


def test_focus_window_found_and_missing(monkeypatch, scale):
    fake_gui = MagicMock()
    fake_gui.IsWindowVisible.return_value = True
    fake_gui.GetWindowText.return_value = "Untitled - Notepad"
    fake_gui.IsIconic.return_value = False

    def enum_windows(cb, extra):
        cb(111, extra)

    fake_gui.EnumWindows.side_effect = enum_windows
    monkeypatch.setattr(actions_mod, "win32gui", fake_gui)
    monkeypatch.setattr(actions_mod, "win32con", SimpleNamespace(SW_RESTORE=9, SW_SHOW=5))
    acts = Actions(_cfg())
    res = acts.execute(
        validate_action({"action": "focus_window", "window_title": "notepad"}), scale
    )
    assert "Notepad" in res
    fake_gui.SetForegroundWindow.assert_called_once_with(111)

    fake_gui.GetWindowText.return_value = "Calculator"
    with pytest.raises(ActionError):
        acts.execute(
            validate_action({"action": "focus_window", "window_title": "notepad"}), scale
        )


def test_annotate_does_not_call_pyautogui(fake_pg, scale):
    a = validate_action({"action": "annotate", "x": 10, "y": 10, "label": "shu yerda"})
    res = Actions(_cfg()).execute(a, scale)
    assert "shu yerda" in res
    fake_pg.moveTo.assert_not_called()
