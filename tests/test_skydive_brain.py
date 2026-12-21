"""yuna_skydive brain (JSON validatsiya, qayta urinish) testlari."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from yuna_skydive import brain as brain_mod
from yuna_skydive.brain import (
    Action,
    ActionValidationError,
    Brain,
    BrainError,
    extract_json,
    validate_action,
)
from yuna_skydive.config import SkydiveConfig


class FakeClient:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []
        self.models = SimpleNamespace(generate_content=self._generate)

    def _generate(self, **kwargs):
        self.calls.append(kwargs)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return SimpleNamespace(text=reply)


def make_brain(replies, sleeps=None):
    client = FakeClient(replies)
    cfg = SkydiveConfig(gemini_api_key="test-kalit", model="gemini-test")
    sleeps_list = sleeps if sleeps is not None else []

    def fake_sleep(sec):
        sleeps_list.append(sec)

    brain = Brain(cfg, client=client, sleep_fn=fake_sleep)
    return brain, client, sleeps_list


def test_validate_action_click():
    action = validate_action(
        {"thought": "tugmani bosaman", "action": "click", "x": 10, "y": 20}
    )
    assert isinstance(action, Action)
    assert action.action == "click" and action.x == 10 and action.y == 20
    assert action.needs_confirm is False


def test_validate_action_all_fields():
    a = validate_action(
        {"action": "type", "text": "o'zbekiston", "needs_confirm": True, "thought": "yozaman"}
    )
    assert a.text == "o'zbekiston" and a.needs_confirm is True
    b = validate_action({"action": "hotkey", "keys": ["Ctrl", "S"]})
    assert b.keys == ["ctrl", "s"]
    c = validate_action({"action": "scroll", "x": 5, "y": 6, "amount": -3})
    assert c.amount == -3
    d = validate_action({"action": "drag", "x": 1, "y": 2, "x2": 3, "y2": 4})
    assert (d.x2, d.y2) == (3, 4)
    e = validate_action({"action": "wait", "seconds": 2.5})
    assert e.seconds == 2.5
    f = validate_action({"action": "focus_window", "window_title": "Notepad"})
    assert f.window_title == "Notepad"
    g = validate_action({"action": "annotate", "x": 1, "y": 2, "label": "bu yerda"})
    assert g.radius == 60 and g.label == "bu yerda"
    h = validate_action({"action": "done", "reason": "tayyor"})
    assert h.reason == "tayyor"
    i = validate_action({"action": "fail", "reason": "topilmadi"})
    assert i.action == "fail"


@pytest.mark.parametrize(
    "data",
    [
        {"action": "uchish", "x": 1, "y": 2},
        {"action": "click", "y": 2},
        {"action": "click", "x": "10", "y": 2},
        {"action": "type", "text": ""},
        {"action": "type", "text": "x" * 2001},
        {"action": "key", "keys": []},
        {"action": "key", "keys": ["enter", "tab"]},
        {"action": "hotkey", "keys": "ctrl+s"},
        {"action": "scroll", "x": 1, "y": 2, "amount": 0},
        {"action": "wait", "seconds": 5.5},
        {"action": "wait", "seconds": 0},
        {"action": "focus_window", "window_title": ""},
        {"action": "annotate", "x": 1, "y": 2, "label": ""},
        {"action": "click", "x": True, "y": 2},
        {"action": "click", "x": 1, "y": 2, "needs_confirm": "balki"},
    ],
)
def test_validate_action_invalid(data):
    with pytest.raises(ActionValidationError):
        validate_action(data)


def test_extract_json_variants():
    assert extract_json('{"action": "wait", "seconds": 1}') == {
        "action": "wait",
        "seconds": 1,
    }
    fenced = 'Here:\n```json\n{"action": "done"}\n```\nend'
    assert extract_json(fenced) == {"action": "done"}
    extra = 'blah {"action": "fail", "reason": "yo\'q"} blah'
    assert extract_json(extra)["action"] == "fail"
    with pytest.raises(ActionValidationError):
        extract_json("")
    with pytest.raises(ActionValidationError):
        extract_json("JSON emas")
    with pytest.raises(ActionValidationError):
        extract_json("[1, 2, 3]")


def test_brain_next_action_valid_json():
    brain, client, sleeps = make_brain(['{"action": "click", "x": 100, "y": 50, "thought": "ok"}'])
    action = brain.next_action("Notepad och", b"\xff\xd8jpeg", [], step=1, max_steps=40)
    assert action.action == "click" and action.x == 100
    assert sleeps == []
    assert len(client.calls) == 1
    call = client.calls[0]
    assert call["model"] == "gemini-test"
    assert "Notepad och" in call["contents"][0]
    assert call["contents"][1] is not None


def test_brain_handles_markdown_code_block():
    brain, client, _ = make_brain(
        ['```json\n{"action": "done", "reason": "bajarildi"}\n```']
    )
    action = brain.next_action("vazifa", b"img", [])
    assert action.action == "done" and action.reason == "bajarildi"


def test_brain_retries_broken_json_twice_then_succeeds():
    brain, client, _ = make_brain(
        [
            "buzuq javob",
            '{"action": "yoq"}',
            '{"action": "done", "reason": "tayyor"}',
        ]
    )
    action = brain.next_action("vazifa", b"img", [])
    assert action.action == "done"
    assert len(client.calls) == 3
    # Qayta so'rash matni qo'shilgan
    assert "invalid" in client.calls[1]["contents"][0].lower()


def test_brain_returns_fail_action_after_broken_json_retries():
    brain, client, _ = make_brain(["buzuq 1", "buzuq 2", "buzuq 3"])
    action = brain.next_action("vazifa", b"img", [])
    assert action.action == "fail"
    assert "JSON" in action.reason
    assert len(client.calls) == 3


def test_brain_history_limited_to_last_eight():
    history = [f"qadam-{i}" for i in range(12)]
    brain, client, _ = make_brain(['{"action": "done"}'])
    brain.next_action("vazifa", b"img", history)
    prompt = client.calls[0]["contents"][0]
    assert "qadam-11" in prompt
    assert "qadam-4" in prompt
    assert "qadam-3" not in prompt


def test_brain_api_error_retries_with_waits_then_raises():
    brain, client, sleeps = make_brain(
        [RuntimeError("tarmoq 1"), RuntimeError("tarmoq 2"), RuntimeError("tarmoq 3"), RuntimeError("tarmoq 4")]
    )
    with pytest.raises(BrainError):
        brain.next_action("vazifa", b"img", [])
    assert sleeps == [1.0, 3.0, 7.0]
    assert len(client.calls) == 4


def test_brain_api_error_then_success():
    brain, client, sleeps = make_brain(
        [RuntimeError("tarmoq 1"), RuntimeError("tarmoq 2"), '{"action": "done"}']
    )
    action = brain.next_action("vazifa", b"img", [])
    assert action.action == "done"
    assert sleeps == [1.0, 3.0]
    assert len(client.calls) == 3
