"""Ekran ustidagi oyna (PySide6): holat paneli, izohlar, tasdiq oynasi.

Overlay alohida oqimda ishlaydi (Qt o'z oqimida). Agent bilan signal/slot
orqali gaplashadi. PySide6 bo'lmasa yoki xato bo'lsa agent konsol rejimida
davom etadi.
"""
from __future__ import annotations

import logging
import threading

logger = logging.getLogger("yuna_skydive")

try:
    from PySide6.QtCore import QObject, QPoint, QRect, Qt, QTimer, Signal
    from PySide6.QtGui import QColor, QFont, QPainter, QPen
    from PySide6.QtWidgets import (
        QApplication,
        QFrame,
        QHBoxLayout,
        QLabel,
        QPushButton,
        QVBoxLayout,
        QWidget,
    )

    PYSIDE_AVAILABLE = True
except Exception:  # noqa: BLE001
    PYSIDE_AVAILABLE = False


if PYSIDE_AVAILABLE:

    class _Bridge(QObject):
        """Oqimlar orasidagi signal ko'prigi (agent -> GUI)."""

        status_changed = Signal(str, int, int, str, str)
        annotation_requested = Signal(int, int, str, int)
        click_requested = Signal(int, int)
        confirm_requested = Signal(str, float)
        confirm_dismissed = Signal()
        paused_changed = Signal(bool)
        hidden_changed = Signal(bool)
        quit_requested = Signal()

    class _DrawOverlay(QWidget):
        """Shaffof, sichqonchani o'tkazib yuboradigan chizish qatlami."""

        def __init__(self):
            super().__init__()
            flags = (
                Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowStaysOnTopHint
                | Qt.WindowType.Tool
                | Qt.WindowType.WindowTransparentForInput
                | Qt.WindowType.WindowDoesNotAcceptFocus
            )
            self.setWindowFlags(flags)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
            screen = QApplication.primaryScreen()
            self._geo = screen.geometry() if screen else QRect(0, 0, 1280, 720)
            self.setGeometry(self._geo)
            self._annotations: list[dict] = []
            self._click: tuple[int, int] | None = None

        def add_annotation(self, x: int, y: int, label: str, radius: int) -> None:
            entry = {
                "x": int(x),
                "y": int(y),
                "label": str(label or ""),
                "radius": int(radius or 60),
            }
            self._annotations.append(entry)
            self.update()
            QTimer.singleShot(3000, lambda e=entry: self._remove_annotation(e))

        def _remove_annotation(self, entry: dict) -> None:
            if entry in self._annotations:
                self._annotations.remove(entry)
                self.update()

        def show_click(self, x: int, y: int) -> None:
            self._click = (int(x), int(y))
            self.update()
            QTimer.singleShot(300, self._clear_click)

        def _clear_click(self) -> None:
            self._click = None
            self.update()

        def clear(self) -> None:
            self._annotations.clear()
            self._click = None
            self.update()

        def paintEvent(self, event):  # noqa: N802 - Qt nomi
            painter = QPainter(self)
            try:
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                origin = self._geo.topLeft()
                for entry in self._annotations:
                    lx = entry["x"] - origin.x()
                    ly = entry["y"] - origin.y()
                    pen = QPen(QColor(0, 220, 255))
                    pen.setWidth(3)
                    painter.setPen(pen)
                    r = entry["radius"]
                    painter.drawEllipse(QPoint(lx, ly), r, r)
                    if entry["label"]:
                        painter.setPen(QPen(QColor(255, 255, 255)))
                        painter.setFont(QFont("Segoe UI", 11))
                        painter.drawText(lx + r + 8, ly - 4, entry["label"][:80])
                if self._click is not None:
                    lx = self._click[0] - origin.x()
                    ly = self._click[1] - origin.y()
                    pen = QPen(QColor(255, 80, 80))
                    pen.setWidth(2)
                    painter.setPen(pen)
                    painter.drawEllipse(QPoint(lx, ly), 14, 14)
            finally:
                painter.end()

    class _PanelWindow(QWidget):
        """Yuqori o'ng burchakdagi holat paneli + tasdiq oynasi."""

        def __init__(self, on_stop, on_resume, on_confirm):
            super().__init__()
            self._on_stop = on_stop
            self._on_resume = on_resume
            self._on_confirm = on_confirm
            flags = (
                Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowStaysOnTopHint
                | Qt.WindowType.Tool
            )
            self.setWindowFlags(flags)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
            self.setStyleSheet(
                "QFrame#panel { background-color: rgba(18, 20, 28, 235); border-radius: 12px; }"
                "QLabel { color: #f2f4f8; font-size: 12px; }"
                "QPushButton { color: #ffffff; background-color: #2a3040; border: none;"
                " border-radius: 6px; padding: 5px 12px; font-size: 12px; }"
                "QPushButton:hover { background-color: #3a4258; }"
                "QPushButton#stop { background-color: #c0392b; }"
                "QPushButton#yes { background-color: #1e8449; }"
            )
            outer = QVBoxLayout(self)
            outer.setContentsMargins(0, 0, 0, 0)
            panel = QFrame()
            panel.setObjectName("panel")
            outer.addWidget(panel)
            layout = QVBoxLayout(panel)
            layout.setContentsMargins(14, 12, 14, 12)
            layout.setSpacing(6)

            self.title_label = QLabel("Yuna Skydive")
            self.title_label.setStyleSheet("font-weight: bold; font-size: 13px;")
            self.task_label = QLabel("Vazifa: -")
            self.task_label.setWordWrap(True)
            self.task_label.setMaximumWidth(320)
            self.step_label = QLabel("Qadam: 0")
            self.status_label = QLabel("Holat: kutilmoqda")
            self.thought_label = QLabel("")
            self.thought_label.setWordWrap(True)
            self.thought_label.setMaximumWidth(320)
            layout.addWidget(self.title_label)
            layout.addWidget(self.task_label)
            layout.addWidget(self.step_label)
            layout.addWidget(self.status_label)
            layout.addWidget(self.thought_label)

            buttons = QHBoxLayout()
            self.stop_btn = QPushButton("STOP")
            self.stop_btn.setObjectName("stop")
            self.stop_btn.clicked.connect(self._stop_clicked)
            self.resume_btn = QPushButton("Davom ettirish")
            self.resume_btn.clicked.connect(self._resume_clicked)
            self.resume_btn.setVisible(False)
            buttons.addWidget(self.stop_btn)
            buttons.addWidget(self.resume_btn)
            layout.addLayout(buttons)

            self.confirm_frame = QFrame()
            confirm_layout = QVBoxLayout(self.confirm_frame)
            confirm_layout.setContentsMargins(0, 6, 0, 0)
            self.confirm_label = QLabel("")
            self.confirm_label.setWordWrap(True)
            self.confirm_label.setMaximumWidth(320)
            confirm_layout.addWidget(self.confirm_label)
            confirm_buttons = QHBoxLayout()
            self.yes_btn = QPushButton("Ha")
            self.yes_btn.setObjectName("yes")
            self.yes_btn.clicked.connect(lambda: self._confirm_clicked(True))
            self.no_btn = QPushButton("Yo'q")
            self.no_btn.clicked.connect(lambda: self._confirm_clicked(False))
            confirm_buttons.addWidget(self.yes_btn)
            confirm_buttons.addWidget(self.no_btn)
            confirm_layout.addLayout(confirm_buttons)
            self.confirm_frame.setVisible(False)
            layout.addWidget(self.confirm_frame)

            self.resize(340, self.sizeHint().height())

        def _stop_clicked(self):
            if self._on_stop:
                self._on_stop()

        def _resume_clicked(self):
            self.resume_btn.setVisible(False)
            if self._on_resume:
                self._on_resume()

        def _confirm_clicked(self, ok: bool):
            self.confirm_frame.setVisible(False)
            if self._on_confirm:
                self._on_confirm(bool(ok))

        def update_status(self, task: str, step: int, max_steps: int, status: str, thought: str):
            self.task_label.setText(f"Vazifa: {task}")
            total = f"/{max_steps}" if max_steps else ""
            self.step_label.setText(f"Qadam: {step}{total}")
            self.status_label.setText(f"Holat: {status}")
            self.thought_label.setText(thought or "")
            self.adjustSize()

        def set_paused(self, paused: bool):
            self.resume_btn.setVisible(bool(paused))
            if paused:
                self.status_label.setText("Holat: pauza")
            self.adjustSize()

        def show_confirm(self, prompt: str):
            self.confirm_label.setText(prompt)
            self.confirm_frame.setVisible(True)
            self.adjustSize()
            self.raise_()

        def hide_confirm(self):
            self.confirm_frame.setVisible(False)
            self.adjustSize()

    class _OverlayController(QObject):
        """GUI oqimidagi boshqaruvchi: signal va slotlar."""

        def __init__(self, overlay_ref):
            super().__init__()
            self.overlay = overlay_ref
            self.bridge: _Bridge = overlay_ref._bridge
            self.panel = _PanelWindow(
                on_stop=self._stop_clicked,
                on_resume=self._resume_clicked,
                on_confirm=self._confirm_clicked,
            )
            self.draw = _DrawOverlay()
            self.bridge.status_changed.connect(self._on_status)
            self.bridge.annotation_requested.connect(self._on_annotation)
            self.bridge.click_requested.connect(self._on_click)
            self.bridge.confirm_requested.connect(self._on_confirm_request)
            self.bridge.confirm_dismissed.connect(self.panel.hide_confirm)
            self.bridge.paused_changed.connect(self._on_paused)
            self.bridge.hidden_changed.connect(self._on_hidden)
            self.bridge.quit_requested.connect(self._on_quit)

        def _on_status(self, task, step, max_steps, status, thought):
            self.panel.update_status(task, step, max_steps, status, thought)
            self._place()

        def _on_annotation(self, x, y, label, radius):
            self.draw.add_annotation(x, y, label, radius)

        def _on_click(self, x, y):
            self.draw.show_click(x, y)

        def _on_confirm_request(self, prompt, timeout):
            self.panel.show_confirm(prompt)
            self._place()

        def _on_paused(self, paused):
            self.panel.set_paused(paused)
            self._place()

        def _on_hidden(self, hidden):
            self.panel.setVisible(not hidden)
            self.draw.setVisible(not hidden)
            if hidden:
                self.panel.hide_confirm()
            else:
                self.panel.show()
                self.draw.show()
            self.overlay._visibility_event.set()

        def _stop_clicked(self):
            cb = self.overlay.on_stop
            if cb:
                try:
                    cb()
                except Exception:  # noqa: BLE001
                    logger.exception("STOP callback xatosi")

        def _resume_clicked(self):
            self.panel.set_paused(False)
            cb = self.overlay.on_resume
            if cb:
                try:
                    cb()
                except Exception:  # noqa: BLE001
                    logger.exception("Davom ettirish callback xatosi")

        def _confirm_clicked(self, ok: bool):
            self.overlay._set_confirm_result(bool(ok))

        def _on_quit(self):
            app = QApplication.instance()
            if app is not None:
                app.quit()

        def _place(self):
            screen = QApplication.primaryScreen()
            if screen is None:
                return
            geo = screen.availableGeometry()
            self.panel.adjustSize()
            self.panel.move(
                geo.right() - self.panel.width() - 16,
                geo.top() + 16,
            )


class SkydiveOverlay:
    """Overlay oynasining agent tomonidan boshqariladigan qismi."""

    def __init__(self, on_stop=None, on_resume=None):
        self.on_stop = on_stop
        self.on_resume = on_resume
        self._bridge = None
        self._controller = None
        self._app = None
        self._thread: threading.Thread | None = None
        self._started = threading.Event()
        self._running = False
        self._hidden_for_capture = False
        self._visibility_event = threading.Event()
        self._confirm_event = threading.Event()
        self._confirm_result = False

    @staticmethod
    def available() -> bool:
        return PYSIDE_AVAILABLE

    def is_running(self) -> bool:
        return self._running

    def start(self) -> bool:
        """Overlay oqimini ishga tushiradi. Tayyor bo'lmasa False."""
        if not PYSIDE_AVAILABLE:
            logger.warning("PySide6 topilmadi - overlay o'rniga konsol rejimi")
            return False
        if self._running:
            return True
        self._started.clear()
        self._thread = threading.Thread(
            target=self._run, name="skydive-overlay", daemon=True
        )
        self._thread.start()
        self._started.wait(5.0)
        return self._running

    def _run(self) -> None:
        try:
            app = QApplication.instance() or QApplication(["yuna_skydive"])
            self._app = app
            self._bridge = _Bridge()
            controller = _OverlayController(self)
            self._controller = controller
            controller.panel.show()
            controller.draw.show()
            controller._place()
            self._running = True
            self._started.set()
            app.exec()
        except Exception:  # noqa: BLE001
            logger.exception("Overlay oynasini ishga tushirib bo'lmadi")
            self._running = False
            self._started.set()
        finally:
            self._running = False

    def stop(self) -> None:
        """Overlay oqimini to'xtatadi."""
        if not self._running:
            return
        try:
            if self._bridge is not None:
                self._bridge.quit_requested.emit()
        except Exception:  # noqa: BLE001
            pass
        thread = self._thread
        if (
            thread is not None
            and thread.is_alive()
            and thread is not threading.current_thread()
        ):
            thread.join(timeout=2.0)
        self._running = False

    def _emit(self, signal_name: str, *args) -> None:
        if not self._running or self._bridge is None:
            return
        try:
            getattr(self._bridge, signal_name).emit(*args)
        except Exception:  # noqa: BLE001
            logger.exception("Overlay signali yuborilmadi: %s", signal_name)

    # ---- Agent chaqiradigan metodlar (thread-safe) ----

    def set_status(self, task: str, step: int, max_steps: int, status: str, thought: str = "") -> None:
        self._emit("status_changed", str(task), int(step), int(max_steps), str(status), str(thought))

    def show_annotation(self, x: int, y: int, label: str, radius: int = 60) -> None:
        self._emit("annotation_requested", int(x), int(y), str(label or ""), int(radius or 60))

    def show_click_point(self, x: int, y: int) -> None:
        self._emit("click_requested", int(x), int(y))

    def set_paused(self, paused: bool) -> None:
        self._emit("paused_changed", bool(paused))

    def hide_for_capture(self) -> None:
        if not self._running:
            return
        self._hidden_for_capture = True
        self._visibility_event.clear()
        self._emit("hidden_changed", True)
        self._visibility_event.wait(0.5)

    def show_after_capture(self) -> None:
        if not self._running:
            return
        self._hidden_for_capture = False
        self._visibility_event.clear()
        self._emit("hidden_changed", False)
        self._visibility_event.wait(0.5)

    def reopen(self) -> None:
        """Overlay yopilgan bo'lsa qayta ko'rsatadi."""
        if not self._running or self._hidden_for_capture:
            return
        self._emit("hidden_changed", False)
        self._emit("paused_changed", False)

    def _set_confirm_result(self, ok: bool) -> None:
        self._confirm_result = bool(ok)
        self._confirm_event.set()

    def ask_confirm(self, prompt: str, timeout: float = 60.0) -> bool:
        """Tasdiq oynasini ko'rsatadi va javobni kutadi (timeout - Yo'q)."""
        if not self._running:
            return False
        self._confirm_event.clear()
        self._confirm_result = False
        self._emit("confirm_requested", str(prompt), float(timeout))
        got = self._confirm_event.wait(timeout)
        if not got:
            self._emit("confirm_dismissed")
            return False
        self._emit("confirm_dismissed")
        return self._confirm_result
