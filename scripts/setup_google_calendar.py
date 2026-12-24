"""Google Calendar read-only OAuth tokenini bir marta yaratadi.

Ishlatish:
  python scripts/setup_google_calendar.py

Google Cloud'dan OAuth Desktop credentials JSON faylini
data/google_calendar_credentials.json nomi bilan qo'ying.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from userbot.google_calendar import SCOPES, _credentials_path, _token_path  # noqa: E402


def main() -> int:
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError:
        print("Avval: pip install google-api-python-client google-auth-httplib2 google-auth-oauthlib")
        return 1
    credentials = _credentials_path()
    if not credentials.exists():
        print(f"Fayl topilmadi: {credentials}")
        return 1
    flow = InstalledAppFlow.from_client_secrets_file(str(credentials), SCOPES)
    token = flow.run_local_server(port=0, access_type="offline", prompt="consent")
    target = _token_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(token.to_json(), encoding="utf-8")
    print(f"Tayyor: {target}")
    print("Render uchun token JSON qiymatini GOOGLE_CALENDAR_TOKEN_JSON ga qo'ying.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
