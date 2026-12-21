"""Harakatlarni bajarish: sichqoncha, klaviatura, scroll, oyna faollashtirish.

`type` harakati clipboard (bufer) orqali ishlaydi: o'zbek/rus harflarni
pyautogui.write yozolmaydi. Eski clipboard matni tiklanadi.
DRY_RUN rejimida hech qanday haqiqiy harakat bajarilmaydi.
"""
from __future__ import annotations

import logging
import time

from .screen import ScaleInfo, to_screen_coords

logger = logging.getLogger("yuna_skydive")

try:  # pyautogui muhitda bo'lmasa ham modul yuklanishi kerak (testlar uchun)
    import pyautogui

    pyautogui.FAILSAFE = True
except Exception:  # noqa: BLE001
    pyautogui = None  # type: ignore[assignment]

try:
    import win32con
    import win32gui
except Exception:  # noqa: BLE001
    win32gui = None  # type: ignore[assignment]
    win32con = None  # type: ignore[assignment]

try:
    import win32clipboard
except Exception:  # noqa: BLE001
    win32clipboard = None  # type: ignore[assignment]


class ActionError(Exception):
    """Harakatni bajarib bo'lmadi (foydalanuvchiga tushunarli matn)."""


_KEY_ALIASES = {
    "return": "enter",
    "escape": "esc",
    "control": "ctrl",
    "ctrl_l": "ctrl",
    "ctrl_r": "ctrl",
    "alt_l": "alt",
    "alt_r": "alt",
    "shift_l": "shift",
    "shift_r": "shift",
    "winleft": "win",
    "winright": "win",
    "windows": "win",
    "cmd": "win",
    "super": "win",
    "del": "delete",
    "ins": "insert",
    "page_up": "pageup",
    "page_down": "pagedown",
    "pgup": "pageup",
    "pgdn": "pagedown",
    "spacebar": "space",
    "espace": "esc",
}

_MODIFIERS = {"ctrl", "alt", "shift", "win"}
_SPECIAL_KEYS = {
    "enter",
    "tab",
    "esc",
    "space",
    "backspace",
    "delete",
    "insert",
    "home",
    "end",
    "pageup",
    "pagedown",
    "up",
    "down",
    "left",
    "right",
    "capslock",
    "printscreen",
    "pause",
    "menu",
}
_LETTERS = set("abcdefghijklmnopqrstuvwxyz")
_DIGITS = set("0123456789")
_FKEYS = {f"f{i}" for i in range(1, 13)}


def normalize_key(key: str) -> str:
    """Tugma nomini pyautogui uchun ruxsat etilgan nomga keltiradi."""
    if key is None:
        raise ActionError("Tugma nomi bo'sh.")
    name = str(key).strip().lower()
    name = _KEY_ALIASES.get(name, name)
    if (
        name in _MODIFIERS
        or name in _SPECIAL_KEYS
        or name in _FKEYS
        or (len(name) == 1 and (name in _LETTERS or name in _DIGITS))
    ):
        return name
    raise ActionError(f"Ruxsat etilmagan tugma nomi: «{key}».")


def validate_keys(keys) -> list[str]:
    """Tugmalar ro'yxatini tekshiradi va normallashtirilgan ro'yxatni qaytaradi."""
    if not isinstance(keys, (list, tuple)) or not keys:
        raise ActionError("Bu harakat uchun kamida bitta tugma kerak: keys=[...].")
    if len(keys) > 5:
        raise ActionError("Bir vaqtda ko'pi bilan 5 tugma bo'lishi mumkin.")
    return [normalize_key(k) for k in keys]


def _get_clipboard_text() -> str | None:
    """Clipboard'dagi matn (matn bo'lmasa None)."""
    try:
        if win32clipboard is not None:
            win32clipboard.OpenClipboard()
            try:
                if win32clipboard.IsClipboardFormatAvailable(
                    win32con.CF_UNICODETEXT
                ):
                    return str(win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT))
                return None
            finally:
                win32clipboard.CloseClipboard()
    except Exception:  # noqa: BLE001
        pass
    try:
        import pyperclip

        return pyperclip.paste()
    except Exception:  # noqa: BLE001
        return None


def _set_clipboard_text(text: str) -> None:
    """Clipboard'ga matn qo'yadi."""
    try:
        if win32clipboard is not None:
            win32clipboard.OpenClipboard()
            try:
                win32clipboard.EmptyClipboard()
                win32clipboard.SetClipboardData(win32con.CF_UNICODETEXT, str(text))
            finally:
                win32clipboard.CloseClipboard()
            return
    except Exception:  # noqa: BLE001
        pass
    try:
        import pyperclip

        pyperclip.copy(str(text))
    except Exception as exc:  # noqa: BLE001
        raise ActionError(f"Clipboard'ga yozib bo'lmadi: {exc}") from exc


class Actions:
    """Action obyektlarini haqiqiy Windows harakatlariga aylantiradi."""

    def __init__(self, config=None):
        self.config = config

    @property
    def _dry_run(self) -> bool:
        return bool(getattr(self.config, "dry_run", False))

    @property
    def _mouse_speed(self) -> float:
        return float(getattr(self.config, "mouse_speed", 0.4))

    @property
    def _pg(self):
        if pyautogui is None:
            raise ActionError("pyautogui kutubxonasi topilmadi.")
        return pyautogui

    def _coords(self, x, y, scale_info: ScaleInfo | None) -> tuple[int, int]:
        if scale_info is None:
            return int(round(x)), int(round(y))
        return to_screen_coords(x, y, scale_info)

    def execute(self, action, scale_info: ScaleInfo | None = None) -> str:
        """Bitta harakatni bajaradi va natija matnini qaytaradi."""
        name = action.action
        if name in ("done", "fail"):
            return ""
        if name == "annotate":
            return f"Izoh ko'rsatildi: {action.label or ''}".strip()
        if self._dry_run:
            return f"DRY_RUN: {name} bajarilgan bo'lardi ({self._describe(action, scale_info)})"

        handler = getattr(self, f"_do_{name}", None)
        if handler is None:
            raise ActionError(f"Noma'lum harakat: {name}")
        try:
            return handler(action, scale_info)
        except ActionError:
            raise
        except Exception as exc:  # noqa: BLE001 - agent yiqilmasin
            raise ActionError(f"{name} harakatida xato: {exc}") from exc

    def _describe(self, action, scale_info: ScaleInfo | None) -> str:
        if action.x is not None and action.y is not None:
            sx, sy = self._coords(action.x, action.y, scale_info)
            base = f"{action.action} ({sx},{sy})"
        else:
            base = str(action.action)
        extra = []
        if action.text:
            preview = action.text if len(action.text) <= 40 else action.text[:40] + "..."
            extra.append(f"matn={preview!r}")
        if action.keys:
            extra.append(f"tugmalar={'+'.join(action.keys)}")
        if action.window_title:
            extra.append(f"oyna={action.window_title!r}")
        if action.amount is not None:
            extra.append(f"miqdor={action.amount}")
        if action.seconds is not None:
            extra.append(f"soniya={action.seconds}")
        return ", ".join([base] + extra)

    # ---- Harakatlar ----

    def _do_click(self, action, scale_info):
        pg = self._pg
        sx, sy = self._coords(action.x, action.y, scale_info)
        pg.moveTo(sx, sy, duration=self._mouse_speed)
        pg.click()
        return f"Bosildi: ({sx}, {sy})"

    def _do_double_click(self, action, scale_info):
        pg = self._pg
        sx, sy = self._coords(action.x, action.y, scale_info)
        pg.moveTo(sx, sy, duration=self._mouse_speed)
        pg.doubleClick()
        return f"Ikki marta bosildi: ({sx}, {sy})"

    def _do_right_click(self, action, scale_info):
        pg = self._pg
        sx, sy = self._coords(action.x, action.y, scale_info)
        pg.moveTo(sx, sy, duration=self._mouse_speed)
        pg.rightClick()
        return f"O'ng tugma bosildi: ({sx}, {sy})"

    def _do_move(self, action, scale_info):
        pg = self._pg
        sx, sy = self._coords(action.x, action.y, scale_info)
        pg.moveTo(sx, sy, duration=self._mouse_speed)
        return f"Sichqoncha ko'chirildi: ({sx}, {sy})"

    def _do_scroll(self, action, scale_info):
        pg = self._pg
        sx, sy = self._coords(action.x, action.y, scale_info)
        pg.moveTo(sx, sy, duration=self._mouse_speed)
        pg.scroll(int(action.amount))
        return f"Aylantirildi: {action.amount} ({sx}, {sy})"

    def _do_drag(self, action, scale_info):
        pg = self._pg
        sx, sy = self._coords(action.x, action.y, scale_info)
        ex, ey = self._coords(action.x2, action.y2, scale_info)
        pg.moveTo(sx, sy, duration=self._mouse_speed)
        pg.dragTo(ex, ey, duration=self._mouse_speed, button="left")
        return f"Sudrab tashlandi: ({sx}, {sy}) -> ({ex}, {ey})"

    def _do_type(self, action, scale_info):
        pg = self._pg
        text = action.text or ""
        if not text:
            raise ActionError("Yoziladigan matn bo'sh.")
        old_clipboard = _get_clipboard_text()
        _set_clipboard_text(text)
        try:
            pg.hotkey("ctrl", "v")
            time.sleep(0.15)
        finally:
            if old_clipboard is not None:
                try:
                    _set_clipboard_text(old_clipboard)
                except Exception:  # noqa: BLE001
                    logger.warning("Eski clipboard matnini tiklab bo'lmadi")
        preview = text if len(text) <= 40 else text[:40] + "..."
        return f"Yozildi: {preview}"

    def _do_key(self, action, scale_info):
        pg = self._pg
        keys = validate_keys(action.keys or [])
        if len(keys) != 1:
            raise ActionError("key harakati uchun bitta tugma kerak (masalan enter).")
        pg.press(keys[0])
        return f"Tugma bosildi: {keys[0]}"

    def _do_hotkey(self, action, scale_info):
        pg = self._pg
        keys = validate_keys(action.keys or [])
        if len(keys) < 2:
            raise ActionError("hotkey uchun kamida 2 ta tugma kerak (masalan ctrl+s).")
        pg.hotkey(*keys)
        return f"Tezkor tugma: {'+'.join(keys)}"

    def _do_wait(self, action, scale_info):
        seconds = float(action.seconds or 0.0)
        if seconds <= 0 or seconds > 5:
            raise ActionError("wait soniyasi 0 dan katta va 5 dan kichik bo'lsin.")
        time.sleep(seconds)
        return f"Kutildi: {seconds:.1f} soniya"

    def _do_focus_window(self, action, scale_info):
        title_part = (action.window_title or "").strip()
        if not title_part:
            raise ActionError("focus_window uchun window_title kerak.")
        if win32gui is None:
            raise ActionError("win32gui (pywin32) kutubxonasi topilmadi.")
        matches: list[tuple[int, str]] = []

        def _enum(hwnd, _extra):
            if not win32gui.IsWindowVisible(hwnd):
                return
            title = win32gui.GetWindowText(hwnd) or ""
            if title_part.lower() in title.lower():
                matches.append((hwnd, title))

        win32gui.EnumWindows(_enum, None)
        if not matches:
            raise ActionError(f"Oyna topilmadi: «{title_part}».")
        hwnd, title = matches[0]
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        else:
            win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
        try:
            win32gui.SetForegroundWindow(hwnd)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Oynani oldinga chiqarishda ogohlantirish: %s", exc)
        return f"Oyna oldinga chiqarildi: {title}"
