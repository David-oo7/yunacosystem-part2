"""yuna_skydive overlay testlari (QT_QPA_PLATFORM=offscreen)."""
from __future__ import annotations

import os
import threading

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import pytest

from yuna_skydive import overlay as ov


@pytest.fixture(scope="module")
def qapp():
    if not ov.PYSIDE_AVAILABLE:
        pytest.skip("PySide6 mavjud emas")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication(["yuna_skydive_test"])
    return app


def test_panel_update_buttons_and_confirm(qapp):
    events = {"stop": 0, "resume": 0, "confirm": []}
    panel = ov._PanelWindow(
        on_stop=lambda: events.__setitem__("stop", events["stop"] + 1),
        on_resume=lambda: events.__setitem__("resume", events["resume"] + 1),
        on_confirm=lambda ok: events["confirm"].append(ok),
    )
    panel.update_status("Notepad och", 2, 10, "bajar yapti", "fikrim")
    assert "Notepad och" in panel.task_label.text()
    assert "2/10" in panel.step_label.text()
    assert "bajar yapti" in panel.status_label.text()
    assert panel.thought_label.text() == "fikrim"

    assert panel.resume_btn.isHidden() is True
    panel.set_paused(True)
    assert panel.resume_btn.isHidden() is False
    panel.resume_btn.click()
    assert events["resume"] == 1
    assert panel.resume_btn.isHidden() is True

    panel.stop_btn.click()
    assert events["stop"] == 1

    assert panel.confirm_frame.isHidden() is True
    panel.show_confirm("Agent shuni qilmoqchi: type. Ruxsat berasizmi?")
    assert panel.confirm_frame.isHidden() is False
    panel.yes_btn.click()
    assert events["confirm"] == [True]
    assert panel.confirm_frame.isHidden() is True
    panel.show_confirm("yana?")
    panel.no_btn.click()
    assert events["confirm"] == [True, False]
    panel.hide_confirm()
    assert panel.confirm_frame.isHidden() is True
    panel.close()


def test_draw_overlay_annotation_and_click(qapp):
    draw = ov._DrawOverlay()
    draw.add_annotation(120, 140, "bu yerda", 40)
    draw.show_click(200, 220)
    draw.repaint()
    qapp.processEvents()
    assert len(draw._annotations) == 1
    assert draw._click == (200, 220)
    pixmap = draw.grab()
    assert not pixmap.isNull()
    draw.clear()
    assert draw._annotations == []
    assert draw._click is None
    draw.close()


def test_bridge_signals_update_widgets(qapp):
    bridge = ov._Bridge()
    panel = ov._PanelWindow(on_stop=None, on_resume=None, on_confirm=None)
    bridge.status_changed.connect(panel.update_status)
    bridge.paused_changed.connect(panel.set_paused)
    bridge.confirm_requested.connect(lambda prompt, timeout: panel.show_confirm(prompt))
    bridge.confirm_dismissed.connect(panel.hide_confirm)

    bridge.status_changed.emit("vazifa", 3, 40, "o'ylayapti", "fikr")
    qapp.processEvents()
    assert "vazifa" in panel.task_label.text()
    assert "3/40" in panel.step_label.text()
    assert panel.status_label.text().endswith("o'ylayapti")

    bridge.paused_changed.emit(True)
    qapp.processEvents()
    assert panel.resume_btn.isHidden() is False

    bridge.confirm_requested.emit("Ruxsat?", 5.0)
    qapp.processEvents()
    assert panel.confirm_frame.isHidden() is False
    bridge.confirm_dismissed.emit()
    qapp.processEvents()
    assert panel.confirm_frame.isHidden() is True
    panel.close()


def test_controller_wires_signals_and_callbacks(qapp):
    class FakeRef:
        def __init__(self):
            self._bridge = ov._Bridge()
            self.on_stop = None
            self.on_resume = None
            self._visibility_event = threading.Event()
            self.confirm_results = []
            self.stopped = 0

        def _set_confirm_result(self, ok):
            self.confirm_results.append(ok)

    ref = FakeRef()
    controller = ov._OverlayController(ref)
    controller.panel.show()
    controller.draw.show()
    qapp.processEvents()

    ref._bridge.status_changed.emit("t", 1, 2, "holat", "")
    qapp.processEvents()
    assert controller.panel.task_label.text() == "Vazifa: t"

    ref._bridge.hidden_changed.emit(True)
    qapp.processEvents()
    assert controller.panel.isVisible() is False
    assert ref._visibility_event.is_set() is True

    ref._bridge.hidden_changed.emit(False)
    qapp.processEvents()
    assert controller.panel.isVisible() is True

    ref._bridge.click_requested.emit(10, 20)
    ref._bridge.annotation_requested.emit(10, 20, "izoh", 30)
    qapp.processEvents()
    assert controller.draw._annotations

    stopped = []
    resumed = []
    ref.on_stop = lambda: stopped.append(1)
    ref.on_resume = lambda: resumed.append(1)
    controller.panel.stop_btn.click()
    controller.panel.set_paused(True)
    controller.panel.resume_btn.click()
    qapp.processEvents()
    assert stopped == [1]
    assert resumed == [1]

    ref._bridge.confirm_requested.emit("Ruxsat?", 1.0)
    qapp.processEvents()
    assert controller.panel.confirm_frame.isHidden() is False
    controller.panel.yes_btn.click()
    qapp.processEvents()
    assert ref.confirm_results == [True]
    controller.panel.close()
    controller.draw.close()


def test_overlay_methods_noop_when_not_started():
    overlay = ov.SkydiveOverlay()
    assert overlay.available() == ov.PYSIDE_AVAILABLE
    assert overlay.is_running() is False
    overlay.set_status("vazifa", 1, 5, "holat", "fikr")
    overlay.show_annotation(10, 10, "izoh", 20)
    overlay.show_click_point(1, 2)
    overlay.set_paused(True)
    overlay.hide_for_capture()
    overlay.show_after_capture()
    overlay.reopen()
    assert overlay.ask_confirm("Ruxsat?", 0.01) is False
    overlay.stop()
    assert overlay.is_running() is False
