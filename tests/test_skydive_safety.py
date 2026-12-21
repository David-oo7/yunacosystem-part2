"""yuna_skydive safety testlari."""
from __future__ import annotations

import threading
import time

import pytest

from yuna_skydive import safety as safety_mod
from yuna_skydive.brain import Action, validate_action
from yuna_skydive.config import SkydiveConfig
from yuna_skydive.safety import SafetyController, to_pynput_hotkey


def _cfg(**kwargs):
    base = dict(gemini_api_key="k", require_confirm=True, confirm_timeout=60.0)
    base.update(kwargs)
    return SkydiveConfig(**base)


def _ctrl(**kwargs):
    return SafetyController(_cfg(**kwargs))


def test_to_pynput_hotkey():
    assert to_pynput_hotkey("ctrl+alt+q") == "<ctrl>+<alt>+q"
    assert to_pynput_hotkey("ctrl+shift+f5") == "<ctrl>+<shift>+<f5>"


def test_stop_flag_stops_loop():
    s = _ctrl()
    s.start(listen=False)
    assert s.is_stopped() is False
    s.request_stop("STOP tugmasi bosildi")
    assert s.is_stopped() is True
    assert s.wait_if_paused() is False
    assert s.stop_reason() == "STOP tugmasi bosildi"


def test_user_interference_pauses_only_when_agent_idle(monkeypatch):
    now = {"t": 100.0}
    monkeypatch.setattr(safety_mod.time, "monotonic", lambda: now["t"])
    paused_calls = []
    s = SafetyController(_cfg(), pause_callback=lambda: paused_calls.append(1))
    s.set_agent_busy(True)
    s._on_user_input()
    assert s.is_paused() is False
    s.set_agent_busy(False)  # ignore_until = 100.4
    now["t"] = 100.1
    s._on_user_input()
    assert s.is_paused() is False
    now["t"] = 101.0
    s._on_user_input()
    assert s.is_paused() is True
    assert paused_calls == [1]
    s.resume()
    assert s.is_paused() is False


def test_wait_if_paused_resumes(monkeypatch):
    s = _ctrl()
    monkeypatch.setattr(safety_mod.time, "sleep", lambda sec: None)
    s.pause()
    waited = []

    def on_wait():
        waited.append(1)
        s.resume()

    assert s.wait_if_paused(on_wait) is True
    assert waited == [1]
    assert s.is_paused() is False


def test_check_allows_safe_action():
    s = _ctrl()
    decision = s.check(validate_action({"action": "click", "x": 1, "y": 2}))
    assert decision.allowed and not decision.needs_confirm
    decision = s.check(validate_action({"action": "type", "text": "salom dunyo"}))
    assert decision.allowed and not decision.needs_confirm


@pytest.mark.parametrize(
    "action",
    [
        {"action": "type", "text": "xabarni yubor"},
        {"action": "type", "text": "faylni o'chir"},
        {"action": "type", "text": "parolni kirit"},
        {"action": "type", "text": "cmd och"},
        {"action": "type", "text": "powershell ishga tushir"},
        {"action": "type", "text": "notepad", "needs_confirm": True},
        {"action": "key", "keys": ["delete"]},
        {"action": "hotkey", "keys": ["alt", "f4"]},
        {"action": "hotkey", "keys": ["win", "r"]},
        {"action": "focus_window", "window_title": "Delete confirm"},
    ],
)
def test_check_requires_confirm_for_dangerous(action):
    s = _ctrl()
    decision = s.check(validate_action(action))
    assert decision.allowed is True
    assert decision.needs_confirm is True
    assert decision.reason


def test_require_confirm_false_skips_confirm_but_not_forbidden():
    s = _ctrl(require_confirm=False)
    decision = s.check(validate_action({"action": "type", "text": "xabarni yubor"}))
    assert decision.allowed and not decision.needs_confirm
    forbidden = s.check(validate_action({"action": "type", "text": "format c:"}))
    assert forbidden.forbidden is True and forbidden.allowed is False


@pytest.mark.parametrize(
    "text",
    [
        "format c:",
        "del /s /q C:\\Windows\\System32",
        "reg add HKCU\\Software\\Test /v x /d y",
        "Set-MpPreference -DisableRealtimeMonitoring $true",
        "disable antivirus now",
    ],
)
def test_forbidden_actions_blocked_even_with_confirm(text):
    s = _ctrl()
    decision = s.check(validate_action({"action": "type", "text": text, "needs_confirm": True}))
    assert decision.forbidden is True
    assert decision.allowed is False


def test_ask_confirm_yes_and_no():
    s = _ctrl()
    action = validate_action({"action": "type", "text": "yubor"})
    s.confirm_handler = lambda prompt, timeout: True
    assert s.ask_confirm(action, "sabab") is True
    s.confirm_handler = lambda prompt, timeout: False
    assert s.ask_confirm(action, "sabab") is False


def test_ask_confirm_handler_error_is_no():
    s = _ctrl()
    action = validate_action({"action": "type", "text": "yubor"})

    def bad_handler(prompt, timeout):
        raise RuntimeError("overlay xato")

    s.confirm_handler = bad_handler
    assert s.ask_confirm(action, "sabab") is False


def test_console_confirm_ha_and_yoq():
    s = SafetyController(_cfg(), input_fn=lambda prompt: "ha")
    assert s.console_confirm("Ruxsat?", 1.0) is True
    s2 = SafetyController(_cfg(), input_fn=lambda prompt: "yo'q")
    assert s2.console_confirm("Ruxsat?", 1.0) is False


def test_console_confirm_timeout_is_no():
    def slow_input(prompt):
        time.sleep(0.3)
        return "ha"

    s = SafetyController(_cfg(confirm_timeout=0.05), input_fn=slow_input)
    start = time.monotonic()
    assert s.console_confirm("Ruxsat?", 0.05) is False
    assert time.monotonic() - start < 1.0


def test_repetition_stops_after_four_identical():
    s = _ctrl()
    a = validate_action({"action": "click", "x": 10, "y": 20})
    assert s.register(a) is None
    assert s.register(a) is None
    assert s.register(a) is None
    reason = s.register(a)
    assert reason is not None and "qotib qoldim" in reason
    # Boshqa harakat hisobni qayta boshlaydi
    b = validate_action({"action": "click", "x": 30, "y": 40})
    assert s.register(b) is None
    assert s.register(b) is None


def test_start_without_listeners_and_close():
    s = _ctrl()
    s.start(listen=False)
    assert s._listeners_started is False
    s.close()
    assert s.is_stopped() is False


def test_stop_event_threading():
    s = _ctrl()
    s.start(listen=False)
    s.pause()

    def stopper():
        time.sleep(0.05)
        s.request_stop("test")

    threading.Thread(target=stopper, daemon=True).start()
    assert s.wait_if_paused() is False
