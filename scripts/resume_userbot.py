"""Render userbotga darhol `resume` yuboradi (stop_bot.bat chaqiradi).

Lokal bot majburiy to'xtatilganda (Stop-Process -Force) uning atexit ishlamaydi.
Shu skript lease'ni bekor qiladi, userbot 15 soniya kutmasdan polling'ni
darhol boshlaydi.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from core import render_lease  # noqa: E402


def main() -> int:
    ok = render_lease.resume()
    print("Userbot resume:", "yuborildi" if ok else "yuborilmadi (sozlama yoki tarmoq)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
