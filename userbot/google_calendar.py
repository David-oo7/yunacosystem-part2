"""Google Calendar'dan userbot uchun bo'sh/band vaqtni o'qish.

OAuth token bir marta lokal setup skripti orqali olinadi. Render'da esa token
`GOOGLE_CALENDAR_TOKEN_JSON` environment variable sifatida berilishi mumkin.
Faqat o'qish scope'i ishlatiladi.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
from pathlib import Path
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)
BASE_DIR = Path(__file__).resolve().parent.parent
SCOPES = ["https://www.googleapis.com/auth/calendar.readonly"]
DEFAULT_TIMEZONE = "Asia/Tashkent"


def _timezone() -> ZoneInfo:
    try:
        return ZoneInfo(os.getenv("GOOGLE_CALENDAR_TIMEZONE", DEFAULT_TIMEZONE))
    except Exception:
        return ZoneInfo(DEFAULT_TIMEZONE)


def _token_path() -> Path:
    configured = os.getenv("GOOGLE_CALENDAR_TOKEN_PATH", "").strip()
    if configured:
        return Path(configured)
    # Render Secret Files are mounted under /etc/secrets. This fallback keeps
    # the token out of environment-variable text while working in the cloud.
    render_path = Path("/etc/secrets/google_calendar_token.json")
    if render_path.exists():
        return render_path
    return BASE_DIR / "data" / "google_calendar_token.json"


def _credentials_path() -> Path:
    return Path(os.getenv("GOOGLE_CALENDAR_CREDENTIALS_PATH", str(BASE_DIR / "data" / "google_calendar_credentials.json")))


def _service():
    """OAuth token orqali Calendar API service qaytaradi; sozlanmagan bo'lsa None."""
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
    except ImportError:
        logger.warning("Google Calendar kutubxonalari o'rnatilmagan")
        return None

    token_json = os.getenv("GOOGLE_CALENDAR_TOKEN_JSON", "").strip()
    creds = None
    try:
        if token_json:
            creds = Credentials.from_authorized_user_info(json.loads(token_json), SCOPES)
        elif _token_path().exists():
            creds = Credentials.from_authorized_user_file(str(_token_path()), SCOPES)
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        if not creds or not creds.valid:
            return None
        return build("calendar", "v3", credentials=creds, cache_discovery=False)
    except Exception:
        logger.exception("Google Calendar tokenini o'qib bo'lmadi")
        return None


def tomorrow_events() -> list[dict]:
    """Ertangi asosiy kalendardagi tadbirlarni qaytaradi."""
    service = _service()
    if service is None:
        return []
    tz = _timezone()
    day = dt.datetime.now(tz).date() + dt.timedelta(days=1)
    start = dt.datetime.combine(day, dt.time.min, tzinfo=tz).isoformat()
    end = dt.datetime.combine(day + dt.timedelta(days=1), dt.time.min, tzinfo=tz).isoformat()
    result = service.events().list(
        calendarId=os.getenv("GOOGLE_CALENDAR_ID", "primary"),
        timeMin=start,
        timeMax=end,
        singleEvents=True,
        orderBy="startTime",
        maxResults=50,
    ).execute()
    return [e for e in result.get("items", []) if e.get("status") != "cancelled"]


def _event_time(event: dict, key: str) -> str:
    value = event.get(key, {})
    if value.get("dateTime"):
        parsed = dt.datetime.fromisoformat(value["dateTime"].replace("Z", "+00:00"))
        return parsed.astimezone(_timezone()).strftime("%H:%M")
    return "kun bo'yi"


def availability_reply() -> str | None:
    """Ertangi bandlik haqida userbot uchun tayyor javob."""
    if _service() is None:
        return None
    events = tomorrow_events()
    if not events:
        return "Ertaga kalendarimda reja yo‘q, vaqtim bo‘sh."
    parts = []
    for event in events[:5]:
        title = str(event.get("summary") or "Reja")
        start = _event_time(event, "start")
        end = _event_time(event, "end")
        parts.append(f"{start}–{end} {title}")
    return "Ertaga kalendarimda quyidagi reja bor: " + "; ".join(parts) + "."


def asks_about_tomorrow_availability(text: str) -> bool:
    value = (text or "").lower().replace("‘", "'")
    tomorrow = "ertaga" in value or "завтра" in value
    availability = any(word in value for word in (
        "vaqting bormi", "vaqtingiz bormi", "bo'shmisan", "bo'shmisiz",
        "bo'sh vaqt", "bo‘shmisan", "bo‘shmisiz", "svoboden", "свободен",
    ))
    return tomorrow and availability
