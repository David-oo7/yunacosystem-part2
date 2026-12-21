"""Xavfsizlik: STOP, foydalanuvchi aralashuvi, tasdiq, taqiqlar, takror aniqlash.

- Global STOP tugmasi (default Ctrl+Alt+Q) agentni darhol to'xtatadi.
- Foydalanuvchi sichqoncha/klaviaturasini qimirlatsa, agent pauza qiladi.
- Xavfli harakatlar oldidan tasdiq so'raladi (60 soniya javob bo'lmasa - Yo'q).
- Taqiqlangan harakatlar tasdiq bilan ham bajarilmaydi.
- Bir xil harakat ketma-ket 4 marta takrorlansa ("qotib qoldi") agent to'xtaydi.
"""
from __future__ import annotations

import builtins
import logging
import re
import threading
import time
from dataclasses import dataclass

from .brain import Action, ActionValidationError  # noqa: F401 - tashqi import uchun

logger = logging.getLogger("yuna_skydive")

DANGEROUS_WORDS = (
    "yubor",
    "send",
    "o'chir",
    "ochir",
    "delete",
    "remove",
    "to'la",
    "to'lov",
    "pay",
    "buy",
    "sotib ol",
    "parol",
    "password",
    "tasdiqla",
    "confirm",
    "format",
    "uninstall",
)

# ASCII so'zlar uchun so'z chegarasi, o'zbekcha so'zlar uchun oddiy moslik.
_DANGEROUS_ASCII = {"send", "delete", "remove", "pay", "buy", "password", "confirm", "format", "uninstall"}

FORBIDDEN_PATTERNS = [
    re.compile(r"(?i)\bformat\s+[a-z]:"),
    re.compile(r"(?i)\b(del|erase)\b[^\n]*\b(c:\\windows|system32)"),
    re.compile(r"(?i)\brmdir\b[^\n]*(c:\\windows|system32)"),
    re.compile(r"(?i)\bremove-item\b[^\n]*(system32|windows\\system32|registry)"),
    re.compile(r"(?i)\breg\s+(add|delete|import)\b"),
    re.compile(r"(?i)\bregedit\b"),
    re.compile(r"(?i)disable[^\n]*(antivirus|defender|firewall)"),
    re.compile(r"(?i)set-mppreference[^\n]*-disable"),
    re.compile(r"(?i)\b(bcdedit|diskpart|vssadmin\s+delete)\b"),
]

_SHELL_OPEN_WORDS = ("cmd", "powershell", "regedit", "pwsh")
_CLICK_ACTIONS = {"click", "double_click", "right_click"}


@dataclass
class SafetyDecision:
    allowed: bool = True
    needs_confirm: bool = False
    forbidden: bool = False
    reason: str = ""


def to_pynput_hotkey(hotkey: str) -> str:
    """'ctrl+alt+q' -> '<ctrl>+<alt>+q' (pynput GlobalHotKeys formati)."""
    parts = [p.strip().lower() for p in (hotkey or "").split("+") if p.strip()]
    out = []
    for part in parts:
        part = {"control": "ctrl", "cmd": "win"}.get(part, part)
        if len(part) == 1:
            out.append(part)
        else:
            out.append(f"<{part}>")
    return "+".join(out)


def _contains_dangerous(text: str) -> str | None:
    if not text:
        return None
    low = text.lower().replace("‘", "'").replace("’", "'").replace("`", "'")
    for word in DANGEROUS_WORDS:
        if word in _DANGEROUS_ASCII:
            if re.search(rf"\b{re.escape(word)}\b", low):
                return word
        elif word in low:
            return word
    return None


def _forbidden_reason(text: str) -> str | None:
    if not text:
        return None
    low = text.lower()
    for pattern in FORBIDDEN_PATTERNS:
        if pattern.search(low):
            return f"taqiqlangan amal matni: {pattern.pattern}"
    return None


class SafetyController:
    """Agent xavfsizligi: stop, pauza, tasdiq, taqiq, takror."""

    def __init__(
        self,
        config,
        confirm_handler=None,
        pause_callback=None,
        input_fn=None,
    ):
        self.config = config
        self.confirm_handler = confirm_handler
        self.pause_callback = pause_callback
        self._input_fn = input_fn or builtins.input

        self._stop = threading.Event()
        self._paused = threading.Event()
        self._stop_reason = ""
        self._agent_busy = False
        self._busy_lock = threading.Lock()
        self._ignore_until = 0.0
        self._last_sig = None
        self._repeat_count = 0
        self._hotkeys = None
        self._mouse_listener = None
        self._key_listener = None
        self._listeners_started = False

    # ---- Global tinglovchilar ----

    def start(self, listen: bool = True, reopen_callback=None) -> None:
        """Stop bayrog'ini tozalaydi va global hotkey/listenerlarni yoqadi."""
        self._stop.clear()
        self._paused.clear()
        self._stop_reason = ""
        if not listen:
            return
        try:
            from pynput import keyboard, mouse
        except Exception as exc:  # noqa: BLE001
            logger.warning("pynput topilmadi - global tugmalar ishlamaydi: %s", exc)
            return
        try:
            hotkeys: dict[str, object] = {
                to_pynput_hotkey(getattr(self.config, "stop_hotkey", "ctrl+alt+q")): self._on_stop_hotkey
            }
            reopen = getattr(self.config, "reopen_hotkey", "")
            if reopen and reopen_callback is not None:
                hotkeys[to_pynput_hotkey(reopen)] = self._wrap_callback(reopen_callback)
            self._hotkeys = keyboard.GlobalHotKeys(hotkeys)
            self._hotkeys.daemon = True
            self._hotkeys.start()
            self._mouse_listener = mouse.Listener(on_move=self._on_user_input)
            self._mouse_listener.daemon = True
            self._mouse_listener.start()
            self._key_listener = keyboard.Listener(on_press=self._on_user_input)
            self._key_listener.daemon = True
            self._key_listener.start()
            self._listeners_started = True
        except Exception as exc:  # noqa: BLE001
            logger.warning("Global tinglovchilarni yoqib bo'lmadi: %s", exc)

    @staticmethod
    def _wrap_callback(callback):
        def _call():
            try:
                callback()
            except Exception:  # noqa: BLE001
                logger.exception("Hotkey callback xatosi")
        return _call

    def close(self) -> None:
        """Global tinglovchilarni to'xtatadi."""
        for listener in (self._hotkeys, self._mouse_listener, self._key_listener):
            if listener is None:
                continue
            try:
                listener.stop()
            except Exception:  # noqa: BLE001
                pass
        self._hotkeys = None
        self._mouse_listener = None
        self._key_listener = None
        self._listeners_started = False

    def _on_stop_hotkey(self) -> None:
        logger.info("STOP tugmasi bosildi")
        self.request_stop("STOP tugmasi bosildi")

    # ---- STOP ----

    def request_stop(self, reason: str = "foydalanuvchi to'xtatdi") -> None:
        self._stop_reason = reason
        self._stop.set()
        self._paused.clear()

    stop = request_stop

    def is_stopped(self) -> bool:
        return self._stop.is_set()

    def stop_reason(self) -> str:
        return self._stop_reason

    # ---- Foydalanuvchi aralashuvi (pauza) ----

    def set_agent_busy(self, busy: bool) -> None:
        """Agent o'z harakatini bajarayotganda True (uning hodisalari hisobga olinmaydi)."""
        with self._busy_lock:
            self._agent_busy = bool(busy)
        if not busy:
            self._ignore_until = time.monotonic() + 0.4

    def _on_user_input(self, *args) -> None:  # noqa: ANN002 - pynput turlicha chaqiradi
        if self._stop.is_set():
            return
        with self._busy_lock:
            if self._agent_busy:
                return
        if time.monotonic() < self._ignore_until:
            return
        if not self._paused.is_set():
            self._paused.set()
            logger.info("Foydalanuvchi aralashuvi - agent pauza qildi")
            if self.pause_callback is not None:
                try:
                    self.pause_callback()
                except Exception:  # noqa: BLE001
                    logger.exception("Pauza callback xatosi")

    def is_paused(self) -> bool:
        return self._paused.is_set()

    def pause(self) -> None:
        if not self._stop.is_set():
            self._paused.set()

    def resume(self) -> None:
        self._paused.clear()
        self._ignore_until = time.monotonic() + 0.4

    def wait_if_paused(self, on_wait=None) -> bool:
        """Pauza bo'lsa davom etishni kutadi. Stop bo'lsa False qaytaradi."""
        if not self._paused.is_set():
            return not self._stop.is_set()
        if on_wait is not None:
            try:
                on_wait()
            except Exception:  # noqa: BLE001
                logger.exception("Pauza kutish callback xatosi")
        while self._paused.is_set() and not self._stop.is_set():
            time.sleep(0.1)
        return not self._stop.is_set()

    # ---- Tasdiq va taqiqlar ----

    def check(self, action: Action) -> SafetyDecision:
        """Harakatni tekshiradi: taqiq yoki tasdiq kerakmi?"""
        # 1) Taqiqlangan amal (tasdiq bilan ham bajarilmaydi)
        if action.action == "type":
            forbidden = _forbidden_reason(action.text)
            if forbidden:
                return SafetyDecision(
                    allowed=False,
                    forbidden=True,
                    reason=f"Taqiqlangan amal: {forbidden}",
                )
        if not getattr(self.config, "require_confirm", True):
            return SafetyDecision(allowed=True)
        if action.needs_confirm:
            return SafetyDecision(
                allowed=True,
                needs_confirm=True,
                reason="Model tasdiq so'radi",
            )

        # 2) Xavfli so'zlar (type matni yoki oyna sarlavhasi)
        for field_value in (action.text, action.window_title):
            word = _contains_dangerous(field_value)
            if word:
                return SafetyDecision(
                    allowed=True,
                    needs_confirm=True,
                    reason=f"xavfli so'z topildi: «{word}»",
                )

        # 3) Klaviatura: delete, shift+delete, alt+f4, win+r, cmd/powershell/regedit
        if action.action in ("key", "hotkey"):
            keys = [str(k).strip().lower() for k in (action.keys or [])]
            key_set = set(keys)
            if "delete" in key_set or "del" in key_set:
                return SafetyDecision(
                    allowed=True, needs_confirm=True, reason="delete tugmasi"
                )
            if key_set == {"alt", "f4"}:
                return SafetyDecision(
                    allowed=True, needs_confirm=True, reason="alt+f4 (oynani yopish)"
                )
            if {"win", "r"} <= key_set:
                return SafetyDecision(
                    allowed=True, needs_confirm=True, reason="Win+R ochish"
                )

        if action.action == "type" and action.text:
            low = action.text.lower()
            for shell in _SHELL_OPEN_WORDS:
                if re.search(rf"\b{re.escape(shell)}\b", low):
                    return SafetyDecision(
                        allowed=True,
                        needs_confirm=True,
                        reason=f"«{shell}» ochish urinishi",
                    )

        return SafetyDecision(allowed=True)

    def ask_confirm(self, action: Action, reason: str = "") -> bool:
        """Foydalanuvchidan tasdiq so'raydi. Javob bo'lmasa - Yo'q."""
        prompt = (
            f"Agent shuni qilmoqchi: {action.summary()}. "
            f"Sabab: {action.thought or '-'}. Ruxsat berasizmi?"
        )
        if reason:
            prompt += f" ({reason})"
        timeout = float(getattr(self.config, "confirm_timeout", 60.0))
        if self.confirm_handler is not None:
            try:
                return bool(self.confirm_handler(prompt, timeout))
            except Exception:  # noqa: BLE001
                logger.exception("Tasdiq so'rashda xato")
                return False
        return self.console_confirm(prompt, timeout)

    def console_confirm(self, prompt: str, timeout: float = 60.0) -> bool:
        """Konsolda Ha/Yo'q so'raydi; 60 soniya javob bo'lmasa - Yo'q."""
        try:
            if not getattr(self, "_input_fn", None):
                return False
        except Exception:  # noqa: BLE001
            return False
        result = {"ok": False}
        done = threading.Event()

        def _ask():
            try:
                answer = self._input_fn(f"{prompt} [ha/yo'q]: ")
            except Exception:  # noqa: BLE001 - EOF yoki boshqa xato
                done.set()
                return
            result["ok"] = str(answer).strip().lower() in (
                "ha",
                "h",
                "yes",
                "y",
                "1",
            )
            done.set()

        thread = threading.Thread(target=_ask, daemon=True)
        thread.start()
        if not done.wait(timeout):
            logger.warning("Tasdiq javobi kelmadi (%s soniya) - Yo'q deb hisoblandi", timeout)
            return False
        return result["ok"]

    # ---- Takror (qotib qolish) ----

    def register(self, action: Action) -> str | None:
        """Harakatni hisobga oladi. 4 marta bir xil takrorlansa sabab qaytaradi."""
        sig = action.signature()
        if sig == self._last_sig:
            self._repeat_count += 1
        else:
            self._last_sig = sig
            self._repeat_count = 1
        if self._repeat_count >= 4:
            return "bir xil harakat ketma-ket 4 marta takrorlandi (qotib qoldim)"
        return None
