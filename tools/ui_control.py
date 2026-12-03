"""
LLM uchun "qo'ellar": sichqonchani boshqarish (harakat, bosish, drag,
scroll), klaviatura (istalgan dasturga matn terish, hotkey'lar, maxsus
tugmalar) va ekran yozib olish (screen recording -> MP4).

Bu tool'lar analyze_screenshot bilan birga ishlaganda agent ekranni
"ko'rib", koordinatalarni hisoblab, haqiqiy sichqoncha bilan bosishi
mumkin - bu laptop ustidan deyarli to'liq nazorat beradi.

Koordinatalar: butun ekranning mutlaq piksellari (0,0 - chap yuqori burchak).
analyze_screenshot natijasidan ekran o'lchamiga nisbatan foiz olsa,
get_screen_size bilan pikselga aylantiradi.
"""
from __future__ import annotations

import time
from pathlib import Path

try:
    import pyautogui

    pyautogui.FAILSAFE = False
except Exception:  # pragma: no cover
    pyautogui = None

try:
    import mss
except Exception:  # pragma: no cover
    mss = None

RECORDINGS_DIR = Path(__file__).resolve().parent.parent / "memory" / "recordings"
MAX_SAVED_RECORDINGS = 20


def _require_pyautogui() -> str | None:
    if pyautogui is None:
        return "Xato: pyautogui o'rnatilmagan. 'pip install pyautogui' bajaring."
    return None


def get_screen_size() -> str:
    """Asosiy ekran o'lchamini piksellarda qaytaradi (koordinata hisoblari uchun)."""
    if pyautogui is None:
        return "Xato: pyautogui o'rnatilmagan."
    w, h = pyautogui.size()
    return f"Ekran o'lchami: {w}x{h} piksel. Koordinatalar: x=0..{w - 1}, y=0..{h - 1}."


def _clamp_to_screen(x: int, y: int) -> tuple[int, int]:
    w, h = pyautogui.size()
    return max(0, min(int(x), w - 1)), max(0, min(int(y), h - 1))


def move_mouse_to(x: int, y: int, duration: float = 0.3) -> str:
    """Sichqonchani berilgan piksel koordinatasiga siljitadi."""
    err = _require_pyautogui()
    if err:
        return err
    try:
        x, y = _clamp_to_screen(x, y)
        pyautogui.moveTo(x, y, duration=max(0.0, min(duration, 3.0)))
        return f"✅ Sichqoncha ({x}, {y}) ga ko'chirildi."
    except Exception as e:
        return f"Xato: {e}"


def type_text(text: str, interval: float = 0.03) -> str:
    """Hozir fokusda turgan ISTALGAN dasturga matn teradi (Notepad, brauzer, Word...)."""
    err = _require_pyautogui()
    if err:
        return err
    if not text:
        return "Xato: matn bo'sh."
    try:
        pyautogui.write(text, interval=max(0.0, min(interval, 0.3)))
        return f"✅ {len(text)} belgi terildi (joriy oynaga)."
    except Exception as e:
        return f"Xato: {e}"


# pyautugi qo'llab-quvvatlaydigan tugmalar (eng ko'p ishlatiladiganlari)
SUPPORTED_KEYS = {
    "enter", "return", "backspace", "delete", "space", "tab", "esc", "escape",
    "up", "down", "left", "right", "home", "end", "pageup", "pagedown",
    "win", "windows", "capslock", "numlock", "printscreen", "insert",
    "f1", "f2", "f3", "f4", "f5", "f6", "f7", "f8", "f9", "f10", "f11", "f12",
    "volumeup", "volumedown", "volumemute", "playpause", "nexttrack",
    "prevtrack", "stop",
}


def press_key(key: str, times: int = 1) -> str:
    """Bitta maxsus tugmani bosadi (masalan 'enter', 'esc', 'f5', 'win')."""
    err = _require_pyautogui()
    if err:
        return err
    key = (key or "").strip().lower()
    if key not in SUPPORTED_KEYS:
        return (
            f"Xato: '{key}' tugma qo'llab-quvvatlanmaydi. Mumkin bo'lganlari: "
            + ", ".join(sorted(SUPPORTED_KEYS))
        )
    times = max(1, min(int(times), 10))
    try:
        pyautogui.press(key, presses=times)
        return f"✅ '{key}' tugmasi {times} marta bosildi."
    except Exception as e:
        return f"Xato: {e}"


def press_hotkey(keys: str | list[str]) -> str:
    """
    Tugmalar kombinatsiyasini bosadi, masalan 'ctrl+c', ['ctrl', 'shift', 'esc'],
    'win+d', 'alt+f4', 'ctrl+shift+t'. Kombinatsiya '+' bilan yoki ro'yxat bilan.
    """
    err = _require_pyautogui()
    if err:
        return err
    if isinstance(keys, str):
        parts = [p.strip().lower() for p in keys.split("+") if p.strip()]
    else:
        parts = [str(p).strip().lower() for p in keys if str(p).strip()]
    if not (1 < len(parts) <= 5):
        return "Xato: kamida 2 ta tugma kerak (masalan 'ctrl+c'). Maksimal 5."
    # ctrl -> ctrlleft, shift -> shiftleft kabi aniq nomlarga o'tkazish
    remap = {"ctrl": "ctrlleft", "control": "ctrlleft", "alt": "altleft",
             "shift": "shiftleft", "win": "winleft", "windows": "winleft"}
    normalized = [remap.get(p, p) for p in parts]
    try:
        pyautogui.hotkey(*normalized)
        return f"✅ Kombinatsiya bosildi: {'+'.join(parts)}"
    except Exception as e:
        return f"Xato: {e}"


# ========================= EKRAN YOZIB OLISH (RECORD) ========================


def record_screen(duration: int = 10, fps: int = 10) -> str:
    """
    Ekranni MP4 video sifatida yozib oladi va fayl yo'lini qaytaradi
    (fayl Telegram orqali yuboriladi). Maksimal davomiyligi 60 soniya.
    """
    if mss is None:
        return "Xato: mss o'rnatilmagan."
    try:
        import cv2  # opencv-python requirements'da bor
    except Exception:
        return "Xato: opencv-python o'rnatilmagan."

    duration = max(1, min(int(duration), 60))
    fps = max(5, min(int(fps), 24))

    RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = RECORDINGS_DIR / f"rec_{int(time.time())}.mp4"

    try:
        with mss.mss() as sct:
            monitor = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
            w, h = monitor["width"], monitor["height"]
            fourcc = cv2.VideoWriter_fourcc(*"mp4v")
            writer = cv2.VideoWriter(str(out_path), fourcc, fps, (w, h))
            frames_written = 0
            end_time = time.time() + duration
            try:
                while time.time() < end_time:
                    shot = sct.grab(monitor)
                    # BGRA -> BGR (opencv formati)
                    import numpy as np

                    frame = np.frombuffer(shot.bgra, dtype=np.uint8).reshape(
                        (h, w, 4)
                    )[:, :, :3]
                    writer.write(frame)
                    frames_written += 1
                    time.sleep(1.0 / fps)
            finally:
                writer.release()

        if frames_written == 0:
            out_path.unlink(missing_ok=True)
            return "Xato: yozishda hech qanday kadr olinmadi."

        # Eski yozuvlarni tozalash
        _cleanup_recordings()
        return str(out_path.resolve())
    except Exception as e:
        out_path.unlink(missing_ok=True)
        return f"Xato: ekran yozib olishda muammo: {e}"


def _cleanup_recordings():
    """Eskirgan yozuvlarni o'chiradi (oxirgisini MAX_SAVED_RECORDINGS ta qoldiradi)."""
    files = sorted(RECORDINGS_DIR.glob("rec_*.mp4"))
    for f in files[:-MAX_SAVED_RECORDINGS]:
        try:
            f.unlink()
        except OSError:
            pass
