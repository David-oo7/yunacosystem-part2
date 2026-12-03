"""
Oynalar (windows) boshqaruvi: ochiq oynalar ro'yxati, fokuslash,
minimize/maximize/restore/close, ko'chirish va o'lchamini o'zgartirish.
pygetwindow kutubxonasi orqali ishlaydi (requirements.txt'da bor).
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

try:
    import pygetwindow as gw
except Exception:  # pragma: no cover
    gw = None

try:
    import pyautogui

    pyautogui.FAILSAFE = False
except Exception:  # pragma: no cover
    pyautogui = None


def _require_gw() -> str | None:
    if gw is None:
        return "Xato: pygetwindow o'rnatilmagan. 'pip install pygetwindow' bajaring."
    return None


def _visible_windows():
    """Sarlavhasi bor, ko'rinadigan oynalarni qaytaradi."""
    windows = []
    for w in gw.getAllWindows():
        title = (w.title or "").strip()
        if not title:
            continue
        # 0x0 oynalar (ko'rinmas) va oddiy "Program Manager"/"Desktop" lar tashlanadi
        if w.width <= 0 or w.height <= 0:
            continue
        if title in ("Program Manager", "Windows Input Experience", "Search"):
            continue
        windows.append(w)
    return windows


def _find_window(title_part: str):
    """Sarlavhasida title_part bo'lgan (case-insensitive) birinchi oynani topadi."""
    needle = (title_part or "").strip().lower()
    if not needle:
        return None
    candidates = [w for w in _visible_windows() if needle in (w.title or "").lower()]
    return candidates[0] if candidates else None


def list_windows() -> str:
    """Hozir ochiq turgan barcha oynalar ro'yxati (sarlavha + holat + o'lcham)."""
    err = _require_gw()
    if err:
        return err
    try:
        windows = _visible_windows()
        if not windows:
            return "Hech qanday ochiq oyna topilmadi."
        lines = [f"Ochiq oynalar ({len(windows)}):"]
        try:
            active = gw.getActiveWindow()
            active_hwnd = active._hWnd if active and hasattr(active, "_hWnd") else None
        except Exception:
            active_hwnd = None
        for i, w in enumerate(windows, start=1):
            state = []
            if hasattr(w, "_hWnd") and w._hWnd == active_hwnd:
                state.append("FAOL")
            if w.isMinimized:
                state.append("minimized")
            elif w.isMaximized:
                state.append("maximized")
            state_str = f" [{', '.join(state)}]" if state else ""
            lines.append(
                f"{i}. {w.title[:80]}{state_str} "
                f"({w.width}x{w.height} @ {w.left},{w.top})"
            )
        return "\n".join(lines)
    except Exception as e:
        return f"Xato: oynalar ro'yxatini olishda muammo: {e}"


def focus_window(title_part: str) -> str:
    """Sarlavhasida berilgan matn bo'lgan oynani topib, oldinga chiqaradi (fokuslaydi)."""
    err = _require_gw()
    if err:
        return err
    try:
        w = _find_window(title_part)
        if not w:
            return f"Xato: sarlavhasida '{title_part}' bo'lgan oyna topilmadi."
        if w.isMinimized:
            w.restore()
        try:
            w.activate()
        except Exception:
            # Ba'zi holatlarda activate() yetarli bo'lmaydi - alt-tab usulini ham sinab ko'ramiz
            if pyautogui is not None:
                pyautogui.hotkey("alt", "esc")
        return f"✅ Oyna oldinga chiqarildi: {w.title}"
    except Exception as e:
        return f"Xato: {e}"


def window_action(title_part: str, action: str) -> str:
    """
    Oynaga amal qo'llaydi.
    action: 'minimize' | 'maximize' | 'restore' | 'close'
    """
    err = _require_gw()
    if err:
        return err
    action = (action or "").strip().lower()
    actions = {"minimize", "maximize", "restore", "close"}
    if action not in actions:
        return f"Xato: action {sorted(actions)} dan biri bo'lishi kerak."
    try:
        w = _find_window(title_part)
        if not w:
            return f"Xato: sarlavhasida '{title_part}' bo'lgan oyna topilmadi."
        getattr(w, action)()
        return f"✅ '{w.title}' oynasiga {action} bajarildi."
    except Exception as e:
        return f"Xato: {e}"


def move_resize_window(
    title_part: str, x: int | None = None, y: int | None = None,
    width: int | None = None, height: int | None = None,
) -> str:
    """Oynani ko'chiradi va/yoki o'lchamini o'zgartiradi (px)."""
    err = _require_gw()
    if err:
        return err
    try:
        w = _find_window(title_part)
        if not w:
            return f"Xato: sarlavhasida '{title_part}' bo'lgan oyna topilmadi."
        if w.isMaximized or w.isMinimized:
            w.restore()
        changes = []
        if x is not None or y is not None:
            w.moveTo(x if x is not None else w.left, y if y is not None else w.top)
            changes.append(f"pozitsiya -> ({w.left}, {w.top})")
        if width is not None or height is not None:
            w.resizeTo(width if width is not None else w.width,
                       height if height is not None else w.height)
            changes.append(f"o'lcham -> {w.width}x{w.height}")
        if not changes:
            return "Hech narsa o'zgartirilmadi (x/y yoki width/height bering)."
        return f"✅ '{w.title}': " + ", ".join(changes)
    except Exception as e:
        return f"Xato: {e}"


def minimize_all_windows() -> str:
    """Barcha oynalarni minimizatsiya qiladi (desktopni ko'rsatadi, Win+D)."""
    if pyautogui is None:
        return "Xato: pyautogui o'rnatilmagan."
    try:
        pyautogui.hotkey("win", "d")
        return "✅ Barcha oynalar minimizatsiya qilindi (desktop ko'rinmoqda)."
    except Exception as e:
        return f"Xato: {e}"
