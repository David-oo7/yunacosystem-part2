"""
Brauzer boshqaruvi: URL'larni xavfsiz ochish va Internet qidiruv.
Brauzerni to'liq avtomatlashtirish (Selenium) o'rniga oddiy, tezkor
ochish ishlatiladi - agent URL tuzsa, laptopda o'sha sahifa ochiladi.
"""
from __future__ import annotations

import re
import subprocess
import urllib.parse


def _normalize_url(url: str) -> str:
    """URL'ni tozalaydi va http/https qo'shadi. Faqat xavfsiz sxemalar ruxsat."""
    url = (url or "").strip().strip('<>"')
    if not url:
        return ""
    # Agar "google.com" deb yozilgan bo'lsa - https qo'shamiz
    if not re.match(r"^[a-z][a-z0-9+.-]*://", url, re.IGNORECASE):
        url = "https://" + url
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return ""
    return url


def open_url(url: str, browser: str = "") -> str:
    """
    URL'ni brauzerda ochadi.
    browser: bo'sh - standart brauzer; 'chrome', 'edge', 'firefox' - aniq brauzer.
    """
    norm = _normalize_url(url)
    if not norm:
        return "Xato: noto'g'ri yoki xavfsiz URL (faqat http/https)."
    try:
        browser = (browser or "").strip().lower()
        if browser in ("chrome", "edge", "firefox", "msedge"):
            exe = {
                "chrome": "chrome",
                "edge": "msedge",
                "msedge": "msedge",
                "firefox": "firefox",
            }[browser]
            subprocess.Popen(["cmd", "/c", "start", exe, norm])
        else:
            subprocess.Popen(["cmd", "/c", "start", "", norm])
        return f"✅ Brauzerda ochildi: {norm}"
    except Exception as e:
        return f"Xato: URL'ni ochishda muammo: {e}"
