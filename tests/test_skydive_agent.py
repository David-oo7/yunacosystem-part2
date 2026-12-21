"""yuna_skydive agent (asosiy sikl) testlari - hamma narsa mock."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from yuna_skydive import screen as screen_mod
from yuna_skydive.actions import ActionError
from yuna_skydive.agent import SkydiveAgent
from yuna_skydive.brain import Action, BrainError, validate_action
from yuna_skydive.config import SkydiveConfig
from yuna_skydive.safety import SafetyController
from yuna_skydive.screen import ScaleInfo


class FakeBrain:
    def __init__(self, actions, on_call=None):
        self.actions = list(actions)
        self.calls = []
        self.on_call = on_call

    def next_action(self, task, screenshot, history, **kwargs):
        self.calls.append({"task": task, "history": list(history), **kwargs})
        if self.on_call:
            self.on_call(len(self.calls), task)
        nxt = self.actions.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        if isinstance(nxt, dict):
            return validate_action(nxt)
        return nxt


class FakeActions:
    def __init__(self, error=None):
        self.executed = []
        self.error = error

    def execute(self, action, scale_info=None):
        self.executed.append(action)
        if self.error:
            raise self.error
        return f"{action.action} ok"


class FakeOverlay:
    def __init__(self, running=True, confirm_result=False):
        self._running = running
        self.confirm_result = confirm_result
        self.on_stop = None
        self.on_resume = None
        self.started = 0
        self.stopped = 0
        self.statuses = []
        self.annotations = []
        self.clicks = []
        self.confirm_prompts = []
        self.paused = []
        self.hidden = []

    def is_running(self):
        return self._running

    def start(self):
        self.started += 1
        self._running = True
        return True

    def stop(self):
        self.stopped += 1
        self._running = False

    def set_status(self, *args):
        self.statuses.append(args)

    def show_annotation(self, *args):
        self.annotations.append(args)

    def show_click_point(self, x, y):
        self.clicks.append((x, y))

    def hide_for_capture(self):
        self.hidden.append(True)

    def show_after_capture(self):
        self.hidden.append(False)

    def set_paused(self, paused):
        self.paused.append(paused)

    def reopen(self):
        pass

    def ask_confirm(self, prompt, timeout):
        self.confirm_prompts.append(prompt)
        return self.confirm_result


@pytest.fixture
def config(tmp_path):
    return SkydiveConfig(
        gemini_api_key="test",
        step_delay=0.0,
        max_steps=5,
        log_dir=tmp_path,
        require_confirm=True,
    )


@pytest.fixture(autouse=True)
def fake_screen(monkeypatch):
    info = ScaleInfo(100, 100, 100, 100)
    monkeypatch.setattr(screen_mod, "capture", lambda cfg: (b"\xff\xd8jpeg", info))
    return info


def make_agent(config, brain, actions=None, safety=None, overlay=None, sleeps=None, **kwargs):
    sleeps_list = sleeps if sleeps is not None else []

    def fake_sleep(sec):
        sleeps_list.append(sec)

    safety = safety or SafetyController(
        config, input_fn=lambda prompt: "yo'q", confirm_handler=lambda p, t: False
    )
    return (
        SkydiveAgent(
            config,
            brain=brain,
            actions=actions or FakeActions(),
            safety=safety,
            overlay=overlay,
            sleep_fn=fake_sleep,
            listen_global=False,
            **kwargs,
        ),
        sleeps_list,
    )


def test_done_finishes_successfully(config):
    brain = FakeBrain(
        [
            {"action": "click", "x": 10, "y": 10, "thought": "bosaman"},
            {"action": "done", "reason": "tayyor"},
        ]
    )
    actions = FakeActions()
    agent, _ = make_agent(config, brain, actions)
    result = agent.run("Notepad och")
    assert result.status == "done"
    assert result.steps == 2
    assert "Bajarildi" in result.message and "2 qadamda" in result.message
    assert len(actions.executed) == 1
    assert len(brain.calls) == 2
    # oldingi harakat tarixi keyingi qadamga uzatiladi
    assert brain.calls[1]["history"]


def test_fail_action_returns_reason(config):
    brain = FakeBrain([{"action": "fail", "reason": "oyna topilmadi"}])
    agent, _ = make_agent(config, brain)
    result = agent.run("vazifa")
    assert result.status == "fail"
    assert result.steps == 1
    assert "oyna topilmadi" in result.message


def test_max_steps_stops(config):
    actions = [{"action": "move", "x": i, "y": i} for i in range(1, 11)]
    brain = FakeBrain(actions)
    agent, _ = make_agent(config, brain)
    result = agent.run("vazifa")
    assert result.status == "fail"
    assert result.steps == config.max_steps
    assert "chegarasiga yetdi" in result.message
    assert len(brain.calls) == config.max_steps


def test_stop_requested_during_task(config):
    holder = {}

    def on_call(n, task):
        if n == 1:
            holder["agent"].stop()

    brain = FakeBrain(
        [{"action": "click", "x": 1, "y": 1}, {"action": "done"}], on_call=on_call
    )
    actions = FakeActions()
    agent, _ = make_agent(config, brain, actions)
    holder["agent"] = agent
    result = agent.run("vazifa")
    assert result.status == "stopped"
    assert "To'xtatildi" in result.message
    assert actions.executed == []


def test_repetition_detected_and_stopped(config):
    same = {"action": "wait", "seconds": 0.1}
    brain = FakeBrain([same] * 6)
    actions = FakeActions()
    agent, _ = make_agent(config, brain, actions)
    result = agent.run("vazifa")
    assert result.status == "stopped"
    assert "qotib qoldim" in result.message
    # 4-chi bir xil harakatdan oldin to'xtaydi
    assert len(actions.executed) == 3


def test_confirm_declined_action_not_executed(config):
    brain = FakeBrain(
        [
            {"action": "type", "text": "xabarni yubor", "thought": "yuborish"},
            {"action": "done", "reason": "boshqa yo'l"},
        ]
    )
    actions = FakeActions()
    safety = SafetyController(config, confirm_handler=lambda prompt, timeout: False)
    agent, _ = make_agent(config, brain, actions, safety)
    result = agent.run("vazifa")
    assert result.status == "done"
    assert actions.executed == []
    assert "rad etdi" in brain.calls[1]["history"][0]


def test_confirm_approved_action_executed(config):
    brain = FakeBrain(
        [
            {"action": "type", "text": "xabarni yubor"},
            {"action": "done"},
        ]
    )
    actions = FakeActions()
    safety = SafetyController(config, confirm_handler=lambda prompt, timeout: True)
    agent, _ = make_agent(config, brain, actions, safety)
    result = agent.run("vazifa")
    assert result.status == "done"
    assert len(actions.executed) == 1


def test_forbidden_action_blocked_without_confirm(config):
    brain = FakeBrain([{"action": "type", "text": "format c:"}])
    actions = FakeActions()
    asked = []
    safety = SafetyController(
        config, confirm_handler=lambda prompt, timeout: asked.append(1) or True
    )
    agent, _ = make_agent(config, brain, actions, safety)
    result = agent.run("vazifa")
    assert result.status == "fail"
    assert "Taqiqlangan" in result.message
    assert actions.executed == []
    assert asked == []


def test_brain_error_returns_error_and_cleans_up(config):
    brain = FakeBrain([BrainError("API ishlamaydi")])
    overlay = FakeOverlay()
    agent, _ = make_agent(config, brain, overlay=overlay)
    result = agent.run("vazifa")
    assert result.status == "error"
    assert "API ishlamaydi" in result.message
    assert overlay.started == 1 and overlay.stopped == 1
    assert agent.safety._listeners_started is False
    assert agent.safety._hotkeys is None


def test_unexpected_error_in_brain_finally_runs(config):
    brain = FakeBrain([RuntimeError("kutilmagan")])
    overlay = FakeOverlay()
    agent, _ = make_agent(config, brain, overlay=overlay)
    result = agent.run("vazifa")
    assert result.status == "error"
    assert "kutilmagan" in result.message
    assert overlay.stopped == 1


def test_update_task_changes_next_task_text(config):
    holder = {}

    def on_call(n, task):
        if n == 1:
            holder["agent"].update_task("yangi vazifa")

    brain = FakeBrain(
        [{"action": "click", "x": 1, "y": 1}, {"action": "done"}], on_call=on_call
    )
    agent, _ = make_agent(config, brain)
    holder["agent"] = agent
    result = agent.run("eski vazifa")
    assert result.status == "done"
    assert brain.calls[0]["task"] == "eski vazifa"
    assert brain.calls[1]["task"] == "yangi vazifa"


def test_action_error_is_recorded_and_loop_continues(config):
    brain = FakeBrain(
        [
            {"action": "click", "x": 1, "y": 1},
            {"action": "done"},
        ]
    )
    actions = FakeActions(error=ActionError("bosib bo'lmadi"))
    agent, _ = make_agent(config, brain, actions)
    result = agent.run("vazifa")
    assert result.status == "done"
    assert "Xato: bosib bo'lmadi" in brain.calls[1]["history"][0]


def test_annotate_and_click_sent_to_overlay(config):
    brain = FakeBrain(
        [
            {"action": "annotate", "x": 50, "y": 60, "label": "shu yerda", "radius": 30},
            {"action": "click", "x": 20, "y": 30},
            {"action": "done"},
        ]
    )
    actions = FakeActions()
    overlay = FakeOverlay()
    agent, sleeps = make_agent(config, brain, actions, overlay=overlay)
    result = agent.run("vazifa")
    assert result.status == "done"
    assert overlay.annotations == [(50, 60, "shu yerda", 30)]
    assert overlay.clicks == [(20, 30)]
    assert overlay.hidden == [True, False, True, False, True, False]
    assert overlay.stopped == 1
    assert 0.3 in sleeps


def test_overlay_not_started_falls_back_to_console(config):
    brain = FakeBrain([{"action": "done"}])
    overlay = FakeOverlay()
    overlay.start = lambda: False
    overlay._running = False
    agent, _ = make_agent(config, brain, overlay=overlay)
    result = agent.run("vazifa")
    assert result.status == "done"
    assert overlay.stopped == 0


def test_screen_capture_error_returns_error(config, monkeypatch):
    def bad_capture(cfg):
        raise screen_mod.ScreenError("ekran yo'q")

    monkeypatch.setattr(screen_mod, "capture", bad_capture)
    brain = FakeBrain([{"action": "done"}])
    agent, _ = make_agent(config, brain)
    result = agent.run("vazifa")
    assert result.status == "error"
    assert "skrinshot" in result.message.lower()


def test_dry_run_actions_not_real(config):
    config.dry_run = True
    brain = FakeBrain([{"action": "click", "x": 1, "y": 1}, {"action": "done"}])
    actions = FakeActions()
    agent, _ = make_agent(config, brain, actions)
    result = agent.run("vazifa")
    assert result.status == "done"
    assert len(actions.executed) == 1  # dry-run Actions o'zi hech narsa qilmaydi


def test_run_task_returns_error_text_on_config_error(monkeypatch):
    import yuna_skydive as pkg

    def bad_load(**kwargs):
        raise pkg.ConfigError("⚠️ GEMINI_API_KEY topilmadi.")

    monkeypatch.setattr(pkg, "load_config", bad_load)
    assert "GEMINI_API_KEY" in pkg.run_task("vazifa")


def test_update_and_stop_task_dispatch_to_current_agent():
    import yuna_skydive as pkg

    calls = []

    class FakeAgent:
        def update_task(self, text):
            calls.append(("update", text))

        def stop(self):
            calls.append(("stop",))

    old = pkg._CURRENT_AGENT
    pkg._CURRENT_AGENT = FakeAgent()
    try:
        pkg.update_task("yangi")
        pkg.stop_task()
    finally:
        pkg._CURRENT_AGENT = old
    assert calls == [("update", "yangi"), ("stop",)]
