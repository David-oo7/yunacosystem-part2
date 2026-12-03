"""
Notepad'da JONLI (real vaqtda) yozish - fayl sifatida saqlab keyin ochish emas,
balki xuddi odam yoki chatda yozayotgandek, belgi-belgi ekranda ko'rinib teriladi.
"""
import subprocess
import time

try:
    import pyautogui
    pyautogui.FAILSAFE = False
except ImportError:  # pragma: no cover
    pyautogui = None

try:
    import pygetwindow as gw
except ImportError:  # pragma: no cover
    gw = None


def _find_notepad_window():
    if not gw:
        return None
    try:
        for w in gw.getAllWindows():
            title = (w.title or "").lower()
            if title.endswith("notepad") or "bloknot" in title:
                return w
    except Exception:
        return None
    return None


def _activate(win) -> None:
    try:
        if win.isMinimized:
            win.restore()
        win.activate()
    except Exception:
        pass
    time.sleep(0.35)


def _ensure_notepad_open(force_new: bool = False, wait: float = 1.3):
    if not force_new:
        win = _find_notepad_window()
        if win:
            _activate(win)
            return win

    subprocess.Popen(["notepad.exe"])
    time.sleep(wait)
    win = _find_notepad_window()
    if win:
        _activate(win)
    return win


def type_live(text: str, chars_per_second: float = 16.0, new_window: bool = False) -> str:
    """
    Notepad oynasini ochadi (yoki mavjudini oldinga chiqaradi) va matnni
    real vaqtda, belgi-belgi teradi - xuddi odam klaviaturada yozayotgandek.
    chars_per_second: terish tezligi (belgi/soniya). Juda tez bo'lsa ba'zi
    belgilar tushib qolishi mumkin, shuning uchun o'rtacha tezlik tavsiya etiladi.
    """
    if pyautogui is None:
        return (
            "Xato: pyautogui o'rnatilmagan. Terminalda 'pip install pyautogui "
            "pygetwindow' bajaring va botni qayta ishga tushiring."
        )

    _ensure_notepad_open(force_new=new_window)
    # Notepad oynasi hali ham fokusda ekanligiga ishonch hosil qilish uchun
    # qisqa kutish - GUI oynalar sekin ochilishi mumkin.
    time.sleep(0.2)

    interval = 1.0 / max(chars_per_second, 1.0)
    try:
        pyautogui.write(text, interval=interval)
    except Exception as e:
        return f"Xato: Notepad'ga jonli yozishda muammo chiqdi: {e}"

    return f"Notepad'da jonli yozildi ({len(text)} belgi)."
