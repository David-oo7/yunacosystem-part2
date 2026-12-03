"""
Tizimni to'liq boshqarish: holat/monitoring, quvvat amallari (uyqu, hibernate,
lock, logoff), ovoz balandligi, ekran yorqinligi, media tugmalari, bufer
(clipboard) va Windows bildirishnomalari.

Barcha funksiyalar ixtiyoriy kutubxonalarsiz ham ishlashga harakat qiladi:
pycaw / screen_brightness_control / pyperclip / winotify o'rnatilmagan bo'lsa,
PowerShell yoki pyautogui orqali zaxira usul qo'llaniladi.
"""
from __future__ import annotations

import ctypes
import datetime
import subprocess
import time

import psutil

# ---- Ixtiyoriy kutubxonalar (bor bo'lsa ishlatiladi, yo'q bo'lsa fallback) ----

try:
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

    _PYCAW_OK = True
except Exception:  # pragma: no cover - faqat kutubxona yo'q bo'lsa
    _PYCAW_OK = False

try:
    import screen_brightness_control as sbc

    _SBC_OK = True
except Exception:  # pragma: no cover
    sbc = None
    _SBC_OK = False

try:
    import pyperclip

    _CLIP_OK = True
except Exception:  # pragma: no cover
    pyperclip = None
    _CLIP_OK = False

try:
    from winotify import Notification as _WinNotification

    _WINOTIFY_OK = True
except Exception:  # pragma: no cover
    _WinNotification = None
    _WINOTIFY_OK = False

try:
    import pyautogui

    pyautogui.FAILSAFE = False
except Exception:  # pragma: no cover
    pyautogui = None


def _ps(cmd: str, timeout: int = 20) -> str:
    """PowerShell buyrug'ini bajarib natijasini qaytaradi (zaxira usullar uchun)."""
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-Command", cmd],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return (r.stdout or "").strip()
    except Exception as e:
        return f"Xato: {e}"


# ============================== MONITORING ====================================


def _fmt_bytes(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def get_system_stats() -> str:
    """CPU, RAM, disklar, batareya, tarmoq va uptime haqida to'liq hisobot."""
    lines: list[str] = []

    # CPU
    cpu_percent = psutil.cpu_percent(interval=1)
    cpu_cores = psutil.cpu_count(logical=True)
    per_core = psutil.cpu_percent(interval=0.3, percpu=True)
    lines.append(f"CPU: {cpu_percent}% ({cpu_cores} yadro)")
    if per_core:
        lines.append("  Yadro bo'yicha: " + ", ".join(f"{p}%" for p in per_core[:16]))

    # RAM
    mem = psutil.virtual_memory()
    lines.append(
        f"RAM: {mem.percent}% ({_fmt_bytes(mem.used)} / {_fmt_bytes(mem.total)})"
    )
    swap = psutil.swap_memory()
    if swap.total:
        lines.append(f"Swap: {swap.percent}% ({_fmt_bytes(swap.used)} / {_fmt_bytes(swap.total)})")

    # Disklar
    lines.append("Disklar:")
    for part in psutil.disk_partitions(all=False):
        if part.fstype:
            try:
                usage = psutil.disk_usage(part.mountpoint)
                lines.append(
                    f"  {part.device.replace(chr(92), '')} {_fmt_bytes(usage.used)} / "
                    f"{_fmt_bytes(usage.total)} ({usage.percent}%)"
                )
            except (PermissionError, OSError):
                continue

    # Batareya
    batt = psutil.sensors_battery()
    if batt is None:
        lines.append("Batareya: ma'lumot yo'q (stol kompyuteri yoki sensor yo'q)")
    else:
        plug = "quyruqda (zorlanmoqda)" if batt.power_plugged else "batareyada"
        lines.append(f"Batareya: {batt.percent}% - {plug}")

    # Tarmoq (joriy tezliklar)
    try:
        net = psutil.net_io_counters()
        lines.append(
            f"Tarmoq (qayta ishga tushirilgandan beri): "
            f"yuklab olingan {_fmt_bytes(net.bytes_recv)}, yuklangan {_fmt_bytes(net.bytes_sent)}"
        )
    except Exception:
        pass

    # Uptime
    uptime = datetime.datetime.now() - datetime.datetime.fromtimestamp(psutil.boot_time())
    hours, rem = divmod(int(uptime.total_seconds()), 3600)
    minutes = rem // 60
    lines.append(f"Uptime: {hours} soat {minutes} daqiqa")
    lines.append(f"Vaqti: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

    return "\n".join(lines)


def get_battery_status() -> str:
    """Faqat batareya holati (foiz va zarurlanmoqdaligini)."""
    batt = psutil.sensors_battery()
    if batt is None:
        return "Batareya ma'lumoti topilmadi."
    state = "quyruqda zarurlanmoqda" if batt.power_plugged else "batareyadan ishlayapti"
    extra = ""
    try:
        # Windows WMI orqali taxminiy qolgan vaqt
        out = _ps(
            "(Get-CimInstance -ClassName Win32_Battery).EstimatedChargeRemaining",
            timeout=10,
        )
        if out and out.isdigit():
            extra = f" (WMI: {out}%)"
    except Exception:
        pass
    return f"Batareya: {batt.percent}% - {state}{extra}"


# ============================ QUVVAT AMALLARI =================================


def sleep_system() -> str:
    """Laptopni uyqu rejimiga o'tkazadi (sleep)."""
    try:
        r = subprocess.run(
            ["rundll32.exe", "powrprof.dll,SetSuspendState", "0", "1", "0"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if r.returncode != 0 and r.stderr:
            return f"Xato: uyqu rejimiga o'tishda muammo: {r.stderr.strip()}"
        return "Laptop uyqu rejimiga o'tdi (sleep). Ekranni yoqingiz yoki tugmani bosing."
    except Exception as e:
        return f"Xato: {e}"


def hibernate_system() -> str:
    """Laptopni hibernate (chuqur uyqu, to'liq o'chib xotiraga saqlash) rejimiga o'tkazadi."""
    try:
        subprocess.Popen(["shutdown", "/h"])
        return "Laptop hibernate rejimiga o'tdi."
    except Exception as e:
        return f"Xato: {e}"


def lock_workstation() -> str:
    """Windows'ni lock qiladi (Win+L)."""
    try:
        ctypes.windll.user32.LockWorkStation()
        return "Ekran bloklandi."
    except Exception as e:
        return f"Xato: {e}"


def logoff_system() -> str:
    """Joriy foydalanuvchi sessiyasini yakunlaydi (logoff)."""
    try:
        subprocess.Popen(["shutdown", "/l"])
        return "Sessiya yakunlanmoqda (logoff)."
    except Exception as e:
        return f"Xato: {e}"


def cancel_shutdown() -> str:
    """Rejalashtirilgan o'chirish/qayta yuklanishni bekor qiladi."""
    try:
        r = subprocess.run(
            ["shutdown", "/a"], capture_output=True, text=True, timeout=10
        )
        if r.returncode != 0:
            return (
                "Bekor qilinishi kerak bo'lgan rejalashtirilgan o'chirish topilmadi "
                "(shutdown /a hech narsani bekor qilmadi)."
            )
        return "Rejalashtirilgan o'chirish/qayta yuklash bekor qilindi."
    except Exception as e:
        return f"Xato: {e}"


# ============================== OVOZ (VOLUME) =================================


def _volume_interface():
    """pycaw orqali master volume interfeysini qaytaradi (bo'lmasa None)."""
    if not _PYCAW_OK:
        return None
    try:
        devices = AudioUtilities.GetSpeakers()
        interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        return interface.QueryInterface(IAudioEndpointVolume)
    except Exception:
        return None


def control_volume(action: str, level: int = 0) -> str:
    """
    Ovoz balandligini boshqaradi.
    action: 'get' | 'up' | 'down' | 'set' | 'mute' | 'unmute'
    level: 'set' uchun 0-100 foiz.
    """
    action = (action or "").strip().lower()
    vol = _volume_interface()

    if vol is not None:
        try:
            if action == "get":
                pct = round(vol.GetMasterVolumeLevelScalar() * 100)
                muted = bool(vol.GetMute())
                return f"Ovoz: {pct}%{' (ovozsiz - mute)' if muted else ''}"
            if action == "set":
                level = max(0, min(100, int(level)))
                vol.SetMasterVolumeLevelScalar(level / 100.0, None)
                return f"Ovoz {level}% ga o'rnatildi."
            if action == "up":
                cur = vol.GetMasterVolumeLevelScalar() * 100
                new = min(100, cur + 10)
                vol.SetMasterVolumeLevelScalar(new / 100.0, None)
                return f"Ovoz oshirildi: {round(new)}%."
            if action == "down":
                cur = vol.GetMasterVolumeLevelScalar() * 100
                new = max(0, cur - 10)
                vol.SetMasterVolumeLevelScalar(new / 100.0, None)
                return f"Ovoz pasaytirildi: {round(new)}%."
            if action == "mute":
                vol.SetMute(1, None)
                return "Ovoz o'chirildi (mute)."
            if action == "unmute":
                vol.SetMute(0, None)
                return "Ovoz yoqildi (unmute)."
            return "Xato: action 'get', 'up', 'down', 'set', 'mute' yoki 'unmute' bo'lishi kerak."
        except Exception as e:
            return f"Xato: ovozni boshqarishda muammo: {e}"

    # Fallback: pyautogui vosita tugmalari (aniq foizni o'rnatib bo'lmaydi)
    if pyautogui is None:
        return "Xato: pycaw va pyautogui o'rnatilmagan. 'pip install pycaw comtypes' bajaring."
    key_map = {"up": "volumeup", "down": "volumedown", "mute": "volumemute", "unmute": "volumemute"}
    if action in key_map:
        pyautogui.press(key_map[action])
        return f"Ovoz tugmasi bosildi ({action}). (Aniq foiz uchun 'pip install pycaw comtypes' tavsiya etiladi.)"
    if action == "set":
        return (
            "Xato: aniq foizga o'rnatish uchun 'pip install pycaw comtypes' kerak. "
            "Hozircha 'up'/'down' (10% qadamlar) dan foydalaning."
        )
    return "Xato: ovoz holatini o'qish uchun 'pip install pycaw comtypes' kerak."


# =========================== YORQINLIK (BRIGHTNESS) ===========================


def set_brightness(level: int) -> str:
    """Ekran yorqinligini 0-100% oralig'ida o'rnatadi."""
    try:
        level = int(level)
    except (TypeError, ValueError):
        return "Xato: level butun son (0-100) bo'lishi kerak."
    level = max(0, min(100, level))

    if _SBC_OK:
        try:
            sbc.set_brightness(level)
            return f"Yorqinlik {level}% ga o'rnatildi."
        except Exception as e:
            return f"Xato: yorqinlikni o'rnatishda muammo: {e}"

    # Fallback: WMI (Windows, laptop monitorlari uchun)
    out = _ps(
        f"(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods)"
        f".WmiSetBrightness(1,{level})",
    )
    if not out.startswith("Xato"):
        return f"Yorqinlik {level}% ga o'rnatildi (WMI)."
    return (
        "Xato: yorqinlikni o'rnatib bo'lmadi. 'pip install screen-brightness-control' "
        "o'rnatib ko'ring yoki tashqi monitor bo'lsa uning tugmalaridan foydalaning."
    )


def get_brightness() -> str:
    """Joriy ekran yorqinligini foizda qaytaradi."""
    if _SBC_OK:
        try:
            values = sbc.get_brightness()
            if values:
                return f"Yorqinlik: {values[0]}%"
        except Exception:
            pass
    out = _ps(
        "(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightness).CurrentBrightness"
    )
    if out and not out.startswith("Xato") and out.replace(".", "").isdigit():
        return f"Yorqinlik: {out}%"
    return "Xato: yorqinlikni o'qib bo'lmadi."


# =========================== MEDIA TUGMALAR ===================================

_MEDIA_ACTIONS = {
    "playpause": "playpause",
    "play": "playpause",
    "pause": "playpause",
    "nexttrack": "nexttrack",
    "next": "nexttrack",
    "prevtrack": "prevtrack",
    "prev": "prevtrack",
    "previous": "prevtrack",
    "stop": "stop",
}


def media_control(action: str) -> str:
    """Media/pleyer boshqaruvi: play/pause, next, prev, stop (medialar klaviaturi kabi)."""
    if pyautogui is None:
        return "Xato: pyautogui o'rnatilmagan."
    act = _MEDIA_ACTIONS.get((action or "").strip().lower().replace(" ", ""))
    if not act:
        return "Xato: action 'playpause', 'next', 'prev' yoki 'stop' bo'lishi kerak."
    try:
        pyautogui.press(act)
        return f"Media buyrug'i yuborildi: {act}."
    except Exception as e:
        return f"Xato: media tugmasini bosishda muammo: {e}"


# ============================ BUFER (CLIPBOARD) ==============================


def read_clipboard() -> str:
    """Klaviatura buferidagi (clipboard) matnni o'qib qaytaradi."""
    if _CLIP_OK:
        try:
            text = pyperclip.paste()
            if not text:
                return "Bufer bo'sh."
            if len(text) > 8000:
                text = text[:8000] + f"\n... [{len(text) - 8000} belgi qisqartirildi]"
            return f"Buferdagi matn:\n{text}"
        except Exception as e:
            return f"Xato: buferni o'qishda muammo: {e}"
    # Fallback: PowerShell Get-Clipboard
    out = _ps("Get-Clipboard -Raw", timeout=10)
    if out.startswith("Xato"):
        return "Xato: buferni o'qib bo'lmadi. 'pip install pyperclip' tavsiya etiladi."
    if not out:
        return "Bufer bo'sh."
    if len(out) > 8000:
        out = out[:8000] + "\n... [qisqartirildi]"
    return f"Buferdagi matn:\n{out}"


def write_clipboard(text: str) -> str:
    """Klaviatura buferiga matn yozadi (keyin Ctrl+V bilan qo'yish mumkin)."""
    if not text:
        return "Xato: bo'sh matn."
    if _CLIP_OK:
        try:
            pyperclip.copy(text)
            return f"✅ Buferga yozildi ({len(text)} belgi). Endi istalgan joyda Ctrl+V qo'ysa bo'ladi."
        except Exception as e:
            return f"Xato: buferga yozishda muammo: {e}"
    # Fallback: PowerShell Set-Clipboard (matnni vaqtinchalik fayl orqali uzatamiz -
    # maxfiy belgilar bilan shell-inject bo'lmasin)
    import tempfile
    from pathlib import Path

    try:
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as tmp:
            tmp.write(text)
            tmp_path = tmp.name
        _ps(f"Get-Content -Raw '{tmp_path}' | Set-Clipboard", timeout=10)
        Path(tmp_path).unlink(missing_ok=True)
        return f"✅ Buferga yozildi ({len(text)} belgi)."
    except Exception as e:
        return f"Xato: {e}"


# ========================== WINDOWS BILDIRISHNOMA ============================


def show_notification(title: str, message: str) -> str:
    """Windows bildirishnomasi (toast) ko'rsatadi - eslatma/xabar uchun."""
    title = (title or "AI Agent").strip()[:100]
    message = (message or "").strip()[:800]
    if not message:
        return "Xato: bildirishnoma matni (message) bo'sh."

    if _WINOTIFY_OK:
        try:
            toast = _WinNotification(app_id="AI Agent", title=title, msg=message)
            toast.show()
            return "✅ Bildirishnoma ko'rsatildi."
        except Exception as e:
            return f"Xato: bildirishnomani ko'rsatishda muammo: {e}"

    # Zaxira usul: msg.exe oynasi (butun desktop'da ko'rinadi)
    try:
        subprocess.Popen(["msg", "*", f"{title}: {message}"])
        return "Bildirishnoma (msg oynasi) ko'rsatildi. Chiroyli toast uchun 'pip install winotify' tavsiya etiladi."
    except Exception as e:
        return f"Xato: bildirishnomani ko'rsatib bo'lmadi: {e}"
