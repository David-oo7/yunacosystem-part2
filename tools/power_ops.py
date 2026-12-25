"""Quvvat va "uyg'onish" (wake) boshqaruvi.

Bu modul ikki narsani qiladi:
1) Laptopni uyqu/hibernate/o'chish holatlariga o'tkazadi (system_ops orqali).
2) Task Scheduler'da WakeToRun vazifasini boshqaradi - ya'ni laptop uyqu yoki
   hibernate'da turganda belgilangan vaqtda O'ZI uyg'onib, botni ishga
   tushiradi (autostart_all.bat orqali, mutex tufayli ziddiyat bo'lmaydi).

Muhim cheklov (Windows fizikasi): haqiqiy O'CHIRISH (shutdown, S5) holatidan
hech qanday dastur kompyuterni yoqa olmaydi - buni faqat BIOS (RTC alarm /
Wake on AC) yoki tarmoq adapteri (Wake-on-LAN) qiladi. Shu sababli "o'chiq"
deyilganda amalda uyqu/hibernate nazarda tutiladi.
"""
from __future__ import annotations

import re
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

from tools import system_ops

ROOT = Path(__file__).resolve().parents[1]
WAKE_SCRIPT = ROOT / "tools" / "wake_task.ps1"
WAKE_BAT = ROOT / "scripts" / "autostart_all.bat"
WAKE_TASK_NAME = "AI_Bot_Agent_Wake"

_READ_ONLY = {"status", "wake_plan", "wake_capabilities"}


# --------------------------- yordamchi funksiyalar ---------------------------


def _run(cmd: list[str], timeout: int = 60) -> tuple[int, str]:
    """Buyruqni bajarib (exit_code, chiqindi) qaytaradi (lokal kodlash xatolariga chidamli)."""
    try:
        r = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout, errors="replace"
        )
        return r.returncode, ((r.stdout or "") + (r.stderr or "")).strip()
    except subprocess.TimeoutExpired:
        return 1, f"Xato: buyruq {timeout} soniyada tugamadi."
    except Exception as e:  # noqa: BLE001 - foydalanuvchiga ko'rsatamiz
        return 1, f"Xato: {e}"


def _powercfg(*args: str) -> tuple[int, str]:
    return _run(["powercfg", *args], timeout=30)


def _hex_values(text: str, take: int = 2) -> list[str]:
    """powercfg /query chiqididagi oxirgi N ta 0x... qiymati (AC, keyin DC).

    Chiqindi tili (ru/en) muhitga qarab o'zgargani uchun belgilarga emas,
    faqat sonli qiymatlarga tayanamiz - ketma-ketlik doim AC, DC.
    """
    values = re.findall(r"0x[0-9a-fA-F]{8}", text)
    return values[-take:] if len(values) >= take else values


def _wake_script(action: str, when: str = "", mode: str = "daily") -> dict[str, str]:
    """wake_task.ps1'ni chaqirib, 'OK|k=v|k=v' qatorini so'zlugga ajratadi."""
    cmd = [
        "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
        "-File", str(WAKE_SCRIPT), "-Action", action, "-TaskName", WAKE_TASK_NAME,
    ]
    if action == "apply":
        cmd += ["-Time", when, "-Mode", mode, "-BatPath", str(WAKE_BAT)]
    code, out = _run(cmd, timeout=90)
    lines = [ln for ln in out.splitlines() if ln.strip()]
    # Oxirgi OK| qatorini olamiz: apply rejimida birinchi qator 'applied=...',
    # ikkinchisi esa vazifaning yakuniy holati (state=...).
    for line in reversed(lines):
        if line.startswith("OK|"):
            parsed: dict[str, str] = {}
            for part in line.split("|")[1:]:
                key, _, value = part.partition("=")
                parsed[key.strip()] = value.strip()
            return parsed
        if line.startswith("MISSING"):
            return {"state": "MISSING"}
        if line.startswith("ERROR|"):
            return {"state": "ERROR", "error": line.split("|", 1)[1][:300]}
    return {"state": "ERROR", "error": (lines[-1] if lines else f"exit {code}")[:300]}


def _truth(value: str) -> bool:
    return str(value).strip().lower() in ("true", "1", "yes", "ok")


def _plan_text(info: dict[str, str]) -> str:
    """Wake vazifasi ma'lumotini foydalanuvchi uchun bir qatorga yig'adi."""
    if info.get("state") == "MISSING":
        return "Uyg'onish rejasi: YO'Q (vazifa yaratilmagan)."
    if info.get("state") == "ERROR":
        return f"Uyg'onish rejasi: xato - {info.get('error', '?')}"
    return (
        f"Uyg'onish rejasi: {info.get('kind', '?')} | keyingi: {info.get('next', '?')} | "
        f"holat: {info.get('state', '?')} | uyg'otish (WakeToRun): {info.get('wake', '?')}"
    )


def _parse_when(text: str) -> datetime | None:
    """'HH:MM', '+45m', '+2h', '+20' ko'rinishini absolyut vaqtga aylantiradi.

    'HH:MM' o'sha soat bugun allaqachon o'tib ketgan bo'lsa ertaga qo'yiladi.
    """
    raw = (text or "").strip().lower().replace(".", ":")
    if not raw:
        return None
    now = datetime.now()

    rel = re.fullmatch(r"\+?\s*(\d{1,4})\s*([mh]?)", raw)
    if rel:
        amount = int(rel.group(1))
        unit = rel.group(2) or "m"
        delta = timedelta(minutes=amount) if unit == "m" else timedelta(hours=amount)
        return now + delta if amount else None

    clock = re.fullmatch(r"(\d{1,2}):(\d{2})(?::\d{2})?", raw)
    if clock:
        hour, minute = int(clock.group(1)), int(clock.group(2))
        if not (0 <= hour < 24 and 0 <= minute < 60):
            return None
        target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if target <= now:
            target += timedelta(days=1)
        return target
    return None


def _timers_state() -> tuple[str, str]:
    """Wake timers (RTCWAKE) AC/DC qiymatlari: 'yoqilgan' / 'o''chiq'."""
    code, out = _powercfg("/query", "SCHEME_CURRENT", "SUB_SLEEP", "RTCWAKE")
    values = _hex_values(out)
    if len(values) < 2:
        return "noma'lum", "noma'lum"
    labels = {"0x00000001": "yoqilgan", "0x00000000": "o'chiq", "0x00000002": "faqat muhim"}
    return (
        labels.get(values[0].lower(), f"0x? ({values[0]})"),
        labels.get(values[1].lower(), f"0x? ({values[1]})"),
    )


# ------------------------------- amallar ------------------------------------


def _yes(flag: bool) -> str:
    return "bor" if flag else "yo'q"


def _status() -> str:
    """Quvvat holati + uyg'onish imkoniyatlari qisqacha (bitta chaqiruvda)."""
    battery = system_ops.get_battery_status()
    ac_timer, dc_timer = _timers_state()
    hw = _wake_script("hardware")
    plan = _wake_script("status")
    lines = [
        battery[:400],
        f"Wake timers (uyg'onish soatlari): tokda={ac_timer}, batareyada={dc_timer}",
        "Klaviatura/sichqoncha bilan uyg'onish: " + _yes(_truth(hw.get("kbmouse", ""))),
        "Uyqu holatlari: modern standby=" + _yes(_truth(hw.get("modernStandby", "")))
        + ", hibernate=" + _yes(_truth(hw.get("hibernate", ""))),
        _plan_text(plan),
    ]
    if hw.get("state") == "ERROR":
        lines.append(f"(apparat tekshiruvida xato: {hw.get('error', '?')})")
    return "\n".join(lines)


def _wake_plan() -> str:
    """Faqat uyg'onish rejasini qaytaradi (arzon, bitta PS chaqiruvi)."""
    return _plan_text(_wake_script("status"))


def _wake_capabilities() -> str:
    """Qaysi uyg'onish yo'llari bu apparatda ishlaydi - aniq javob uchun."""
    ac_timer, dc_timer = _timers_state()
    hw = _wake_script("hardware")
    if hw.get("state") == "ERROR":
        return (
            f"Xato: apparatni tekshirib bo'lmadi - {hw.get('error', '?')}\n"
            "Uyg'onish faqat sleep/hibernate uchun; haqiqiy shutdown holatidan "
            "uyg'onish BIOS/RTC sozlamasiga bog'liq."
        )
    wol = _yes(_truth(hw.get("wol", "")))
    modern = _yes(_truth(hw.get("modernStandby", "")))
    hiber = _yes(_truth(hw.get("hibernate", "")))
    return "\n".join([
        "🔎 Bu apparatning uyg'onish imkoniyatlari:",
        f"  • Uyqu/hibernate'dan vaqt bo'yicha uyg'onish: ISHLAYDI "
        f"(wake timers: tokda {ac_timer}, batareyada {dc_timer})",
        f"  • Wake-on-LAN (tarmoq paketi bilan): {wol} - "
        f"adapter: {hw.get('nic', '?')}",
        "  • Haqiqiy shutdown (S5) holatidan yoqish: DASTUR BILAN IMKONSIZ - "
        "unga faqat BIOS'dagi 'RTC Alarm Power On'/'Wake on AC' yoki aqlli rozetka yoqadi",
        f"  • Zamonaviy uyqu (Modern Standby): {modern} - uxlayotganda tarmoq saqlanadi, "
        f"ya'ni bot onlayn turadi; hibernate: {hiber}",
        f"  • Fizik adapterlar: {hw.get('adapters', '?')[:200]}",
        "  • Xulosa: 'o'chiq tur' deganda laptopni O'CHIRMANG - sleep/hibernate'ga "
        "yuboring, reja qo'ying (wake_schedule) va u o'z vaqtida uyg'onadi.",
    ])


def _schedule_wake(time_: str, mode: str) -> str:
    when = _parse_when(time_)
    if not when:
        return (
            "Xato: vaqtni tushunmadim. '07:30', '+45m', '+2h' yoki "
            "'2026-10-07 07:30' ko'rinishida bering."
        )
    mode = (mode or "daily").strip().lower()
    if mode not in ("daily", "once"):
        return "Xato: mode 'daily' (har kuni) yoki 'once' (bir martalik) bo'lishi kerak."
    ac_timer, dc_timer = _timers_state()
    info = _wake_script("apply", when=when.strftime("%Y-%m-%d %H:%M"), mode=mode)
    if info.get("state") in ("MISSING", "ERROR"):
        return f"Xato: uyg'onish vazifasi yaratilmadi - {info.get('error', info)}"
    lines = [
        f"✅ {('Har kuni' if mode == 'daily' else 'Bir martalik')} uyg'onish: "
        f"{when.strftime('%d.%m.%Y %H:%M')} ({info.get('kind', mode)}) - laptop o'sha paytda "
        f"uyqu/hibernate'dan uyg'onib botni o'zi ishga tushiradi.",
        _plan_text(info),
    ]
    if info.get("wake") != "True":
        lines.append("⚠ Vazifada WakeToRun yo'q - uyg'onish ishlamasligi mumkin!")
    if dc_timer != "yoqilgan":
        lines.append(
            "⚠ Batareya rejimida wake timers o'chiq: batareyada turganda uyg'onmaydi. "
            "Tuzatish: action='enable_wake_timers'."
        )
    lines.append(
        "Eslatma: laptop HAQIQIY O'CHIQ (shutdown) bo'lsa bu ham uyg'onmaydi - "
        "unga faqat BIOS (RTC alarm / Wake on AC) yoqadi."
    )
    return "\n".join(lines)


def _cancel_wake() -> str:
    info = _wake_script("remove")
    if info.get("state") == "ERROR":
        return f"Xato: vazifa o'chirilmadi - {info.get('error', info)}"
    return "✅ Uyg'onish rejasi o'chirildi (endisi laptop o'z vaqtida uyg'onmaydi)."


def _enable_wake_timers() -> str:
    for switch in ("/setacvalueindex", "/setdcvalueindex"):
        code, out = _powercfg(switch, "SCHEME_CURRENT", "SUB_SLEEP", "RTCWAKE", "1")
        if code != 0:
            return f"Xato: wake timers yoqib bo'lmadi ({switch}): {out[:200]}"
    _powercfg("/setactive", "SCHEME_CURRENT")
    ac_timer, dc_timer = _timers_state()
    return (
        f"✅ Uyg'onish soatlari yoqildi: tokda={ac_timer}, batareyada={dc_timer}. "
        f"Endi uyqu/hibernate'dan reja bo'yicha uyg'onadi."
    )


def _shutdown_like(kind: str, delay_min: int) -> str:
    """shutdown / restart: daqiqa kutish bilan (bekor qilish uchun cancel_shutdown)."""
    flag = "/s" if kind == "shutdown" else "/r"
    try:
        delay_min = max(0, min(int(delay_min or 0), 720))
    except (TypeError, ValueError):
        delay_min = 0
    seconds = delay_min * 60 or 20  # kamida 20s - xabar yetib borishi uchun
    r = subprocess.run(
        ["shutdown", flag, "/t", str(seconds)], capture_output=True, text=True, timeout=20
    )
    if r.returncode != 0:
        return f"Xato: {(r.stderr or r.stdout).strip()[:250]}"
    verb = "o'chadi" if kind == "shutdown" else "qayta yuklanadi"
    return (
        f"✅ Laptop {delay_min or '<1'} daqiqadan keyin {verb}. "
        f"Bekor qilish: action='cancel_shutdown' (yoki Telegram'dagi tugma).\n"
        f"Diqqat: {verb}dan KEYIN botni hech qanday komanda qaytara olmaydi - "
        f"uyg'onish kerak bo'lsa 'sleep' yoki 'hibernate' ishlating."
    )


# ------------------------------- kirish nuqtasi ------------------------------


def power_ops(
    action: str,
    time: str = "",
    mode: str = "daily",
    delay: int = 0,
) -> str:
    """Quvvat/uyg'onish amali. action bilan tanlanadi (bitta sxema - kam token)."""
    act = (action or "").strip().lower().replace("-", "_")

    if act == "status":
        return _status()
    if act == "wake_plan":
        return _wake_plan()
    if act == "wake_capabilities":
        return _wake_capabilities()
    if act == "wake_schedule":
        return _schedule_wake(time, mode)
    if act == "wake_cancel":
        return _cancel_wake()
    if act == "enable_wake_timers":
        return _enable_wake_timers()
    if act == "sleep":
        return system_ops.sleep_system()
    if act == "hibernate":
        return system_ops.hibernate_system()
    if act == "lock":
        # «Kompyuterni qulfla» - LOYIHA qulfi (kompanion qulf ekrani).
        # Windows qulfi (Win+L) faqat botdagi «Win qulfi» tugmasida.
        from core import lock_request

        return lock_request.lock_project()
    if act == "win_lock":
        # Windows qulfi (Win+L) - tizim paroli bilan ochiladi.
        return system_ops.lock_workstation()
    if act == "logoff":
        return system_ops.logoff_system()
    if act == "cancel_shutdown":
        return system_ops.cancel_shutdown()
    if act in ("shutdown", "restart"):
        return _shutdown_like(act, delay)

    return (
        "Xato: noma'lum action. Boralari: status, wake_plan, wake_capabilities, "
        "wake_schedule, wake_cancel, enable_wake_timers, sleep, hibernate, lock, "
        "win_lock, logoff, shutdown, restart, cancel_shutdown"
    )
