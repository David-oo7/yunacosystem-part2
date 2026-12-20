"""
Loyiha qulfi (companion_desktop `LockScreen`) bilan masofadan boshqarish.

Qulf ekrani alohida jarayonda ham, kompanion ichida ham ishlaydi. Shu tufayli
bot bilan qulf orasidagi aloqa fayl orqali boradi:
  - bot `companion_desktop/.lock_request` faylini yozadi  -> qulf yoqiladi;
  - bot `companion_desktop/.unlock_request` faylini yozadi -> qulf ochiladi.

Fayl ichida amal nomi, vaqt belgisi va HMAC bor: qadimgi yoki qo'lda yozilgan
fayl qulfni boshqarmaydi. Kalit - `.env` dagi `COMPANION_PASSCODE`.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
_DIR = BASE_DIR / "companion_desktop"
LOCK_PATH = _DIR / ".lock_request"
UNLOCK_PATH = _DIR / ".unlock_request"
ALIVE_PATH = _DIR / ".companion_alive"
# Kompanion qulf ekrani ochiqligini bildiruvchi belgi (bot buyruqlarni to'xtatadi).
LOCKED_PATH = _DIR / ".companion_locked"
# Kompanion har 5 soniyada "tirik" belgisini yozadi; 20 soniyadan eski bo'lsa
# u ishlamayapti deb hisoblanadi.
ALIVE_MAX_AGE = 20.0
LOCKED_MAX_AGE = 20.0
LOCKED_MESSAGE = (
    "🔒 Ekran qulfda. Avval kompanion qulfini parol bilan oching, "
    "keyin buyruq yuboring. Ochish: /unlock"
)

# So'rov shu soniyadan keyin eskiradi (eski fayl tasodifan ishlamasin).
TTL_SECONDS = 90
_FALLBACK_SECRET = "yuna-unlock"


def _env_file_value(key: str) -> str:
    """`.env` dagi qiymat (jarayon muhitida bo'lmasa)."""
    try:
        text = (BASE_DIR / ".env").read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""
    for line in text.splitlines():
        line = line.strip()
        if line.startswith(key + "="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def passcode() -> str:
    """Loyiha qulfining paroli (`COMPANION_PASSCODE`)."""
    return os.getenv("COMPANION_PASSCODE", "").strip() or _env_file_value("COMPANION_PASSCODE")


def check_passcode(text: str) -> bool:
    """Botdan kelgan parol to'g'rimi? Parol o'rnatilmagan bo'lsa - ha."""
    expected = passcode()
    if not expected:
        return True
    return hmac.compare_digest((text or "").strip(), expected)


def _secret() -> bytes:
    return (passcode() or _FALLBACK_SECRET).encode("utf-8")


def _token(action: str, ts: int) -> str:
    return hmac.new(
        _secret(), f"{action}:{ts}".encode("utf-8"), hashlib.sha256
    ).hexdigest()


def _write_request(path: Path, action: str) -> None:
    ts = int(time.time())
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(path.name + ".tmp")
    tmp_path.write_text(f"{action}:{ts}:{_token(action, ts)}", encoding="ascii")
    os.replace(tmp_path, path)


def _consume_request(path: Path, action: str) -> bool:
    try:
        raw = path.read_text(encoding="ascii").strip()
    except (OSError, UnicodeDecodeError):
        return False
    try:
        path.unlink()
    except OSError:
        pass
    got_action, ts_text, token = (raw.split(":", 2) + ["", ""])[:3]
    if got_action != action or not ts_text.isdigit() or not token:
        return False
    ts = int(ts_text)
    if time.time() - ts > TTL_SECONDS:
        return False
    return hmac.compare_digest(token, _token(action, ts))


def request_lock() -> None:
    """Qulfni yoqish so'rovini yozadi (bot tomoni)."""
    _write_request(LOCK_PATH, "lock")


def consume_lock_request() -> bool:
    """Qulf yoqish so'rovi bo'lsa `True` (kompanion tomoni)."""
    return _consume_request(LOCK_PATH, "lock")


def heartbeat() -> None:
    """Kompanion tirikligini bildiradi (kompanion tomoni, tez-tez chaqiriladi)."""
    try:
        if time.time() - ALIVE_PATH.stat().st_mtime < 3.0:
            return
    except OSError:
        pass
    try:
        ALIVE_PATH.parent.mkdir(parents=True, exist_ok=True)
        ALIVE_PATH.write_text(f"{os.getpid()}:{int(time.time())}", encoding="ascii")
    except OSError:
        pass


def companion_alive(max_age: float = ALIVE_MAX_AGE) -> bool:
    """Kompanion (yoki qulf ekrani) hozir ishlayaptimi?"""
    try:
        return time.time() - ALIVE_PATH.stat().st_mtime <= max_age
    except OSError:
        return False


def _pid_alive(pid: int) -> bool:
    """PID tirikmi? Windows'da os.kill(pid, 0) xavfli - OpenProcess ishlatamiz."""
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            # HANDLE 64-bit tizimda 64-bit; turlarni aniq belgilamasak,
            # ctypes standart c_int ishlatib qiymatni kesib qo'yadi.
            kernel32.OpenProcess.argtypes = [
                wintypes.DWORD,
                wintypes.BOOL,
                wintypes.DWORD,
            ]
            kernel32.OpenProcess.restype = wintypes.HANDLE
            kernel32.GetExitCodeProcess.argtypes = [
                wintypes.HANDLE,
                ctypes.POINTER(wintypes.DWORD),
            ]
            kernel32.GetExitCodeProcess.restype = wintypes.BOOL
            kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
            kernel32.CloseHandle.restype = wintypes.BOOL

            handle = kernel32.OpenProcess(0x1000, False, int(pid))  # QUERY_LIMITED
            if not handle:
                return False
            try:
                code = wintypes.DWORD()
                ok = kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
                return bool(ok) and code.value == 259  # STILL_ACTIVE
            finally:
                kernel32.CloseHandle(handle)
        except Exception:
            return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def screen_locked() -> bool:
    """Kompanion qulf ekrani hozir ochiqmi?

    Belgi ichida qulf ekrani jarayonining PID'i bor. Jarayon majburiy yopilsa
    (kill/crash), PID tirik emas - qulf darhol yo'q hisoblanadi.
    """
    try:
        raw = LOCKED_PATH.read_text(encoding="ascii").strip()
        age = time.time() - LOCKED_PATH.stat().st_mtime
    except (OSError, UnicodeDecodeError):
        return False
    pid_text = raw.split(":", 1)[0]
    if pid_text.isdigit():
        if _pid_alive(int(pid_text)):
            return True
        # Jarayon o'lgan - eski belgini tozalaymiz.
        set_screen_locked(False)
        return False
    # PID'siz eski format: faqat yangi bo'lsa qulf bor deb hisoblaymiz.
    return age <= LOCKED_MAX_AGE and companion_alive()


def set_screen_locked(locked: bool) -> None:
    """Qulf ekrani holatini belgilaydi (companion tomoni)."""
    try:
        if locked:
            LOCKED_PATH.parent.mkdir(parents=True, exist_ok=True)
            LOCKED_PATH.write_text(
                f"{os.getpid()}:{int(time.time())}", encoding="ascii"
            )
        else:
            LOCKED_PATH.unlink()
    except OSError:
        pass


def heartbeat_screen_lock() -> None:
    """Qulf ekrani ochiqligi belgisining vaqtini yangilaydi."""
    try:
        os.utime(LOCKED_PATH, None)
    except OSError:
        pass


def lock_project() -> str:
    """Loyiha qulfini yoqadi va foydalanuvchiga aytiladigan matnni qaytaradi."""
    if not companion_alive():
        return (
            "⚠️ Kompanion ishlamayapti - qulf yoqilmadi.\n"
            "Kompanionni ishga tushiring: scripts\\autostart_all.bat"
        )
    try:
        request_lock()
    except OSError as exc:
        return f"⚠️ Qulflash so'rovini yozib bo'lmadi: {exc}"
    return (
        "🔒 Loyiha qulfi yoqilmoqda (1-2 soniya).\n"
        "Ochish: loyiha paroli yoki ovoz."
    )


def set_passcode(new_passcode: str) -> str:
    """Qulf parolini `.env` ga yozadi (bot tomoni)."""
    value = (new_passcode or "").strip()
    if len(value) < 3:
        return "⚠️ Parol juda qisqa - kamida 3 belgi kerak. Parol o'zgarmadi."
    if len(value) > 64:
        return "⚠️ Parol juda uzun - ko'pi bilan 64 belgi. Parol o'zgarmadi."
    if "\n" in value or "\r" in value:
        return "⚠️ Parolda qator ko'chirish bo'lmasin. Parol o'zgarmadi."

    env_path = BASE_DIR / ".env"
    try:
        lines = env_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        lines = []
    found = False
    for idx, line in enumerate(lines):
        if line.strip().startswith("COMPANION_PASSCODE="):
            lines[idx] = f"COMPANION_PASSCODE={value}"
            found = True
            break
    if not found:
        lines.append(f"COMPANION_PASSCODE={value}")
    try:
        tmp_path = env_path.with_name(env_path.name + ".tmp")
        tmp_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        os.replace(tmp_path, env_path)
    except OSError as exc:
        return f"⚠️ Parolni yozib bo'lmadi: {exc}"

    os.environ["COMPANION_PASSCODE"] = value
    # Eski so'rovlar eski kalit bilan yozilgan - ularni tashlaymiz.
    for stale in (LOCK_PATH, UNLOCK_PATH):
        try:
            stale.unlink()
        except OSError:
            pass
    return (
        "✅ Qulf paroli o'zgartirildi.\n"
        "Yangi parol qulf ekranida ham, botda ham ishlaydi."
    )


def request_unlock() -> None:
    """Qulfni ochish so'rovini yozadi (bot tomoni, parol tekshirilgandan keyin)."""
    _write_request(UNLOCK_PATH, "unlock")


def consume_unlock_request() -> bool:
    """Qulf ochish so'rovi bo'lsa `True` (qulf ekrani tomoni)."""
    return _consume_request(UNLOCK_PATH, "unlock")
