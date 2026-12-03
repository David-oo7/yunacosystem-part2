"""
Tarmoq boshqaruvi: WiFi holati/profillari/ulanish, IP sozlamalari,
ping va internet tezligi testi. Windows netsh buyruqlari orqali.
"""
from __future__ import annotations

import re
import subprocess
import time


def _run(cmd: list[str], timeout: int = 25) -> tuple[int, str]:
    """Buyruqni bajarib (exit_code, stdout+stderr) qaytaradi."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        output = (r.stdout or "") + (r.stderr or "")
        return r.returncode, output.strip()
    except subprocess.TimeoutExpired:
        return 1, f"Xato: buyruq {timeout} soniyada tugamadi."
    except Exception as e:
        return 1, f"Xato: {e}"


def get_wifi_status() -> str:
    """Hozirgi WiFi ulanishi haqida ma'lumot: SSID, signal, BSSID, tezlik."""
    code, out = _run(["netsh", "wlan", "show", "interfaces"])
    if code != 0:
        return "Xato: WiFi ma'lumotini olishda muammo.\n" + out
    lines = []
    for block in out.split("\n\n"):
        for line in block.splitlines():
            s = line.strip()
            if any(
                s.startswith(p)
                for p in (
                    "Name", "Description", "SSID", "BSSID", "State", "Signal",
                    "Radio type", "Authentication", "Receive rate", "Transmit rate",
                    "Channel", "Nomi", "Holat", "Signal",
                )
            ):
                lines.append(s)
    if not lines:
        return "WiFi interfeysi topilmadi yoki Wi-Fi o'chiq."
    return "\n".join(lines[:20])


def list_wifi_networks() -> str:
    """Atrofdagi mavjud WiFi tarmoqlar ro'yxati (SSID + signal darajasi)."""
    code, out = _run(["netsh", "wlan", "show", "networks", "mode=bssid"])
    if code != 0:
        return "Xato: WiFi tarmoqlarini ko'rishda muammo (Wi-Fi o'chiq bo'lishi mumkin).\n" + out
    networks = []
    current = {}
    for line in out.splitlines():
        s = line.strip()
        m = re.match(r"^SSID\s+\d+\s*:\s*(.*)$", s)
        if m:
            if current.get("ssid"):
                networks.append(current)
            current = {"ssid": m.group(1)}
        m = re.match(r"^Signal\s*:\s*(\d+)%", s)
        if m and current.get("ssid") is not None:
            current["signal"] = int(m.group(1))
    if current.get("ssid"):
        networks.append(current)

    if not networks:
        return "Hech qanday WiFi tarmoq topilmadi."
    # Signal bo'yicha saralash
    networks.sort(key=lambda n: n.get("signal", 0), reverse=True)
    lines = [f"Mavjud WiFi tarmoqlar ({len(networks)}):"]
    for n in networks:
        ssid = n["ssid"] if n["ssid"] != "" else "(yashirin tarmoq)"
        lines.append(f"  📶 {ssid} - signal {n.get('signal', '?')}%")
    return "\n".join(lines[:30])


def list_wifi_profiles(show_passwords: bool = False) -> str:
    """Saqlangan (avval ulanilgan) WiFi profillari. show_passwords=True bo'lsa parollarni ham ko'rsatadi."""
    code, out = _run(["netsh", "wlan", "show", "profiles"])
    if code != 0:
        return "Xato: WiFi profillarini olishda muammo.\n" + out
    profiles = re.findall(r":\s*(\S.*)$", out)
    profiles = [p.strip() for p in profiles if p.strip() and "All User Profile" in out]
    if not profiles:
        return "Saqlangan WiFi profili topilmadi."

    lines = [f"Saqlangan WiFi profillar ({len(profiles)}):"]
    for p in profiles[:15]:
        lines.append(f"  📶 {p}")
        if show_passwords:
            _code2, out2 = _run(["netsh", "wlan", "show", "profile", f"name={p}", "key=clear"])
            m = re.search(r"Key Content\s*:\s*(\S+)", out2)
            lines[-1] += f" - parol: {m.group(1) if m else '(topilmadi)'}"
    return "\n".join(lines)


def connect_wifi(profile_name: str) -> str:
    """Saqlangan profil bo'yicha WiFi'ga ulanadi. XAVFLI (joriy tarmoq uzilishi mumkin)."""
    if not profile_name or not profile_name.strip():
        return "Xato: profil nomi bering."
    name = profile_name.strip()
    code, out = _run(["netsh", "wlan", "connect", f"name={name}"])
    if code == 0:
        return f"✅ '{name}' WiFi tarmog'iga ulanish buyrug'i yuborildi."
    return (
        f"Xato: '{name}' tarmog'iga ulanib bo'lmadi.\n{out}\n"
        f"Profil mavjudligini list_wifi_profiles bilan tekshiring."
    )


def get_network_info() -> str:
    """IP sozlamalari (ipconfig /all qisqartirilgan ko'rinishi)."""
    code, out = _run(["ipconfig", "/all"])
    if code != 0:
        return "Xato: ipconfig bajarilmadi.\n" + out
    return out[:4500]


def ping_host(host: str, count: int = 4) -> str:
    """Hostga ping yuboradi (internet/boshqa kompyuter mavjudligini tekshirish)."""
    host = (host or "").strip()
    if not host:
        return "Xato: host manzili bering (masalan 'google.com' yoki IP)."
    count = max(1, min(int(count), 10))
    code, out = _run(["ping", "-n", str(count), host], timeout=10 + count * 2)
    return out[:2500] if out else f"ping {host} natijasi bo'sh (exit {code})."


def get_internet_speed() -> str:
    """Internet tezligini o'lchaydi (speedtest kutubxonasi orqali, o'rnatilmagan bo'lsa oddiy yuklab olish testi)."""
    try:
        import speedtest  # type: ignore

        st = speedtest.Speedtest()
        st.get_best_server()
        down = st.download() / 1_000_000  # Mbps
        up = st.upload() / 1_000_000
        ping = st.results.ping
        return (
            f"🌐 Internet tezligi (speedtest):\n"
            f"Yuklab olish: {down:.1f} Mbps\n"
            f"Yuklash: {up:.1f} Mbps\n"
            f"Ping: {ping:.0f} ms"
        )
    except ImportError:
        pass
    except Exception as e:
        return f"Speedtest xatosi: {e}"

    # Oddiy fallback: 5MB fayl yuklab olish vaqtini o'lchash
    import urllib.request

    url = "https://speed.cloudflare.com/__down?bytes=5000000"
    try:
        start = time.time()
        with urllib.request.urlopen(url, timeout=20) as resp:
            data = resp.read()
        elapsed = time.time() - start
        mbps = (len(data) * 8 / 1_000_000) / elapsed if elapsed > 0 else 0
        return (
            f"🌐 Taxminiy internet tezligi: {mbps:.1f} Mbps "
            f"(yuklab olish, {len(data) // 1_000_000}MB fayl {elapsed:.1f}s).\n"
            f"Aniq o'lchash uchun 'pip install speedtest-cli' tavsiya etiladi."
        )
    except Exception as e:
        return f"Xato: internet tezligini o'lchab bo'lmadi: {e}"
