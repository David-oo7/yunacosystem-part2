"""Asosiy agent sikli: skrinshot -> model -> xavfsizlik -> harakat -> takror.

Yakuniy natija qisqa o'zbekcha `TaskResult.message` bilan qaytadi.
"""
from __future__ import annotations

import logging
import sys
import threading
import time
from dataclasses import dataclass

from . import screen
from .actions import ActionError, Actions
from .brain import Action, ActionValidationError, Brain, BrainError
from .logger import mask_secrets, setup_logger
from .safety import SafetyController


@dataclass
class TaskResult:
    """Vazifa natijasi: holat, qadamlar soni, o'zbekcha xabar."""

    status: str  # done | fail | stopped | error
    steps: int
    message: str


class SkydiveAgent:
    """Ekranni ko'rib boshqaradigan agent."""

    def __init__(
        self,
        config,
        brain=None,
        actions=None,
        safety=None,
        overlay=None,
        sleep_fn=None,
        listen_global: bool = True,
    ):
        self.config = config
        self.brain = brain or Brain(config)
        self.actions = actions or Actions(config)
        self.overlay = overlay
        self.safety = safety or SafetyController(config)
        self._sleep = sleep_fn or time.sleep
        self._listen_global = listen_global
        self._task = ""
        self._task_lock = threading.Lock()
        self._step = 0
        self._log = setup_logger(log_dir=getattr(config, "log_dir", None))

    # ---- Tashqi boshqaruv ----

    def update_task(self, task: str) -> None:
        """Joriy vazifa matnini yangilaydi (keyingi qadamdan kuchga kiradi)."""
        text = (task or "").strip()
        if not text:
            return
        with self._task_lock:
            self._task = text
        self._log.info("Vazifa o'zgartirildi: %s", mask_secrets(text))

    def stop(self) -> None:
        """Agentni to'xtatadi."""
        self.safety.request_stop("foydalanuvchi to'xtatdi")
        if self.overlay is not None:
            try:
                if self.overlay.is_running():
                    self.overlay.set_paused(False)
            except Exception:  # noqa: BLE001
                pass

    def _current_task(self) -> str:
        with self._task_lock:
            return self._task

    # ---- Overlay / pause yordamchilari ----

    def _overlay_running(self) -> bool:
        overlay = self.overlay
        if overlay is None:
            return False
        try:
            return bool(overlay.is_running())
        except Exception:  # noqa: BLE001
            return False

    def _overlay_status(self, task: str, step: int, status: str, thought: str) -> None:
        if not self._overlay_running():
            return
        try:
            self.overlay.set_status(
                task, step, getattr(self.config, "max_steps", 0), status, thought
            )
        except Exception:  # noqa: BLE001
            self._log.exception("Overlay holatini yangilab bo'lmadi")

    def _on_pause_detect(self) -> None:
        if self._overlay_running():
            self.overlay.set_paused(True)

    def _on_overlay_resume(self) -> None:
        self.safety.resume()
        if self._overlay_running():
            self.overlay.set_paused(False)

    def _reopen_overlay(self) -> None:
        overlay = self.overlay
        if overlay is None:
            return
        try:
            if overlay.is_running():
                overlay.reopen()
            else:
                overlay.start()
        except Exception:  # noqa: BLE001
            self._log.exception("Overlay oynasini qayta ochib bo'lmadi")

    def _confirm_request(self, prompt: str, timeout: float) -> bool:
        if self._overlay_running():
            try:
                return bool(self.overlay.ask_confirm(prompt, timeout))
            except Exception:  # noqa: BLE001
                self._log.exception("Overlay tasdiq oynasida xato")
        return self.safety.console_confirm(prompt, timeout)

    def _on_pause_wait(self) -> None:
        """Pauza paytida foydalanuvchiga davom ettirish usulini beradi."""
        if self._overlay_running():
            self._overlay_status(
                self._current_task(),
                self._step,
                "pauza",
                "Foydalanuvchi aralashuvi - davom ettirishni kuting",
            )
            try:
                self.overlay.set_paused(True)
            except Exception:  # noqa: BLE001
                pass
            return
        stdin = getattr(sys, "stdin", None)
        if stdin is not None and getattr(stdin, "isatty", lambda: False)():
            try:
                input("⏸ Agent pauza qildi. Davom ettirish uchun Enter bosing...")
            except Exception:  # noqa: BLE001
                pass
            self.safety.resume()
        else:
            # Konsol yo'q (masalan bot ichidan) - qisqa kutib o'zi davom etadi.
            self._sleep(0.5)
            self.safety.resume()

    def _capture(self):
        overlay = self.overlay
        if self._overlay_running():
            try:
                overlay.hide_for_capture()
            except Exception:  # noqa: BLE001
                self._log.exception("Overlay ni yashirib bo'lmadi")
        try:
            return screen.capture(self.config)
        finally:
            if self._overlay_running():
                try:
                    overlay.show_after_capture()
                except Exception:  # noqa: BLE001
                    self._log.exception("Overlay ni qaytarib bo'lmadi")

    def _perform(self, action: Action, info) -> str:
        overlay = self.overlay
        if action.action == "annotate":
            if self._overlay_running():
                try:
                    sx, sy = screen.to_screen_coords(action.x, action.y, info)
                    overlay.show_annotation(
                        sx, sy, action.label or "", action.radius or 60
                    )
                except Exception:  # noqa: BLE001
                    self._log.exception("Izohni chizib bo'lmadi")
            return f"Izoh ko'rsatildi: {action.label or ''}".strip()
        if self._overlay_running() and action.action in (
            "click",
            "double_click",
            "right_click",
        ):
            try:
                sx, sy = screen.to_screen_coords(action.x, action.y, info)
                overlay.show_click_point(sx, sy)
                self._sleep(0.3)
            except Exception:  # noqa: BLE001
                pass
        self.safety.set_agent_busy(True)
        try:
            return self.actions.execute(action, info)
        except ActionError as exc:
            self._log.warning("Harakat bajarilmadi: %s", exc)
            return f"Xato: {exc}"
        finally:
            self.safety.set_agent_busy(False)

    def _stopped_result(self, steps_done: int) -> TaskResult:
        reason = ""
        try:
            reason = self.safety.stop_reason()
        except Exception:  # noqa: BLE001
            reason = ""
        if reason and reason != "foydalanuvchi to'xtatdi":
            return TaskResult("stopped", steps_done, f"To'xtatildi: {reason}.")
        return TaskResult("stopped", steps_done, "To'xtatildi.")

    # ---- Asosiy sikl ----

    def run(self, task: str) -> TaskResult:
        """Vazifani butunlay bajaradi va TaskResult qaytaradi."""
        task = (task or "").strip()
        if not task:
            return TaskResult("fail", 0, "Vazifa matni bo'sh.")
        with self._task_lock:
            self._task = task
        self._step = 0
        log = self._log
        log.info("Vazifa boshlandi: %s", mask_secrets(task))

        overlay = self.overlay
        overlay_started = False
        if overlay is not None:
            try:
                overlay.on_stop = lambda: self.safety.request_stop("STOP tugmasi bosildi")
                overlay.on_resume = self._on_overlay_resume
                overlay_started = bool(overlay.start())
            except Exception:  # noqa: BLE001
                log.exception("Overlay ishga tushmadi - konsol rejimida davom etamiz")
                overlay_started = False
        if overlay_started and self.safety.confirm_handler is None:
            self.safety.confirm_handler = self._confirm_request
        if self.safety.pause_callback is None:
            self.safety.pause_callback = self._on_pause_detect

        history: list[str] = []
        steps_done = 0
        reopen_cb = self._reopen_overlay if overlay is not None else None
        started = False
        try:
            self.safety.start(
                listen=self._listen_global, reopen_callback=reopen_cb
            )
            started = True
            for step in range(1, int(self.config.max_steps) + 1):
                self._step = step
                if self.safety.is_stopped():
                    return self._stopped_result(steps_done)
                if not self.safety.wait_if_paused(self._on_pause_wait):
                    return self._stopped_result(steps_done)

                current_task = self._current_task()
                self._overlay_status(current_task, step, "o'ylayapti", "")

                try:
                    screenshot, info = self._capture()
                except Exception as exc:  # noqa: BLE001
                    log.error("Skrinshot olib bo'lmadi: %s", exc)
                    return TaskResult(
                        "error", steps_done, f"Xato: skrinshot olib bo'lmadi: {exc}"
                    )

                try:
                    action = self.brain.next_action(
                        current_task,
                        screenshot,
                        history,
                        step=step,
                        max_steps=self.config.max_steps,
                        user_note=getattr(self.config, "user_note", ""),
                    )
                except BrainError as exc:
                    log.error("Model bilan aloqa xatosi: %s", exc)
                    return TaskResult("error", steps_done, f"Xato: {exc}")
                except Exception as exc:  # noqa: BLE001
                    log.exception("Modelda kutilmagan xato")
                    return TaskResult("error", steps_done, f"Xato: {exc}")

                if self.safety.is_stopped():
                    return self._stopped_result(steps_done)
                if not isinstance(action, Action):
                    action = Action(action="fail", reason="Model noto'g'ri javob qaytardi.")
                log.info(
                    "Qadam %s: action=%s thought=%s",
                    step,
                    action.action,
                    mask_secrets(action.thought),
                )
                self._overlay_status(current_task, step, action.action, action.thought)

                if action.action == "done":
                    message = f"Bajarildi, {step} qadamda."
                    if action.reason:
                        message += f" {action.reason}"
                    log.info(message)
                    return TaskResult("done", step, message)

                if action.action == "fail":
                    reason = action.reason or "sabab ko'rsatilmadi"
                    log.warning("Vazifa bajarilmadi: %s", mask_secrets(reason))
                    return TaskResult("fail", step, f"Bajarilmadi: {reason}")

                decision = self.safety.check(action)
                if decision.forbidden or not decision.allowed:
                    log.warning(
                        "Taqiqlangan harakat rad etildi: %s (%s)",
                        action.summary(),
                        decision.reason,
                    )
                    return TaskResult(
                        "fail",
                        steps_done,
                        f"Taqiqlangan harakat rad etildi: {decision.reason}",
                    )

                repeated = self.safety.register(action)
                if repeated:
                    log.warning("Takror aniqlendi: %s", repeated)
                    return TaskResult("stopped", steps_done, f"To'xtatildi: {repeated}.")

                if decision.needs_confirm:
                    self._overlay_status(
                        current_task, step, "tasdiq kutilmoqda", decision.reason
                    )
                    try:
                        approved = self.safety.ask_confirm(action, decision.reason)
                    except Exception:  # noqa: BLE001
                        log.exception("Tasdiq so'rashda xato")
                        approved = False
                    if self.safety.is_stopped():
                        return self._stopped_result(steps_done)
                    if not approved:
                        history.append(
                            f"{step}. {action.action}: foydalanuvchi rad etdi "
                            f"({decision.reason}) - {action.summary()}"
                        )
                        history[:] = history[-8:]
                        log.info("Harakat foydalanuvchi tomonidan rad etildi: %s", action.action)
                        delay = float(getattr(self.config, "step_delay", 0.0) or 0.0)
                        if delay > 0:
                            self._sleep(delay)
                        continue

                self._overlay_status(current_task, step, "bajaryapti", action.thought)
                result_text = self._perform(action, info)
                steps_done = step
                history.append(
                    f"{step}. {action.action}: {result_text} (thought: {action.thought})"
                )
                history[:] = history[-8:]
                log.info("Qadam %s natija: %s", step, mask_secrets(result_text))

                delay = float(getattr(self.config, "step_delay", 0.0) or 0.0)
                if delay > 0:
                    self._sleep(delay)

            return TaskResult(
                "fail",
                steps_done,
                f"Qadamlar chegarasiga yetdi ({self.config.max_steps}).",
            )
        except Exception as exc:  # noqa: BLE001 - agent hech qachon yiqilmasin
            log.exception("Agentda kutilmagan xato")
            return TaskResult("error", steps_done, f"Xato: {exc}")
        finally:
            try:
                self.safety.set_agent_busy(False)
            except Exception:  # noqa: BLE001
                pass
            if started:
                try:
                    self.safety.close()
                except Exception:  # noqa: BLE001
                    pass
            if overlay is not None and overlay_started:
                try:
                    overlay.stop()
                except Exception:  # noqa: BLE001
                    log.exception("Overlay ni yopib bo'lmadi")
            self._step = 0
