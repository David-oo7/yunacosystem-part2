"""Entity Engine: xabardan tool parametrlarini ajratadi (regex, lug'at)."""
from __future__ import annotations

import re
from urllib.parse import quote_plus

from intelligence.matching_engine import raw_latin

_QUOTED_RE = re.compile(r"[\"«“']([^\"»”']{2,})[\"»”']")
_WIN_PATH_RE = re.compile(r"([a-z]:[\\/][^\n,;]+)")
_FILE_RE = re.compile(
    r"([\w .\-]+\.[a-z0-9]{1,5})\b", re.IGNORECASE
)
_DRIVE_RE = re.compile(r"\b([a-z])\s*(?:diskdagi|diskdan|diskda|diski|disk|-diskdagi)\b")
_URL_RE = re.compile(r"((?:https?://|www\.)[^\s,;]+)", re.IGNORECASE)

_SITE_ALIASES = {
    "youtube": "https://www.youtube.com",
    "yutub": "https://www.youtube.com",
    "google": "https://www.google.com",
    "gugl": "https://www.google.com",
    "github": "https://github.com",
    "telegram": "https://web.telegram.org",
    "telegram web": "https://web.telegram.org",
    "gmail": "https://mail.google.com",
    "x": "https://x.com",
    "twitter": "https://x.com",
    "instagram": "https://www.instagram.com",
    "wikipedia": "https://uz.wikipedia.org",
    "vikipediya": "https://uz.wikipedia.org",
    "yandex": "https://yandex.uz",
    "render": "https://dashboard.render.com",
}

_FILENAME_STOPWORDS = (
    "faylini top", "faylni top", "faylini", "faylni", "fayli", "top",
    "qidirib ber", "qidir", "deb", "ni", "dagi", "ichidan",
)


def _clean_phrase(value: str) -> str:
    value = re.sub(r"\s+", " ", value or "").strip(" .,!?:;\"'«»“”")
    return value


def _strip_prefix(text: str, prefixes: tuple[str, ...]) -> str:
    for prefix in prefixes:
        match = re.match(rf"^\s*{prefix}\s*[:\-]?\s*(.+)$", text, re.IGNORECASE)
        if match:
            return match.group(1).strip()
    return text


def _first_quoted(text: str) -> str:
    match = _QUOTED_RE.search(text)
    return _clean_phrase(match.group(1)) if match else ""


def _extract_path(text: str) -> str:
    match = _WIN_PATH_RE.search(text)
    if match:
        return match.group(1).strip().strip('"\'')
    quoted = _first_quoted(text)
    if quoted and ("\\" in quoted or "/" in quoted or "." in quoted):
        return quoted
    match = _FILE_RE.search(text)
    if match:
        name = match.group(1).strip()
        # "D diskdan hisobot.pdf" holatida oldingi so'zlar olib tashlanadi
        name = re.sub(r"^.*\b(?:diskdan|diskdagi|diskda|papkadan|ichidan)\s+", "", name)
        name = re.sub(r"^(?:dan|ni|dagi)\s+", "", name)
        return _clean_phrase(name)
    return ""


def _extract_app(text: str) -> str:
    words = text
    for tail in (
        "ilovasini ochib ber", "dasturini ochib ber", "ni ochib ber", "ochib ber",
        "ilovasini och", "dasturini och", "ni och", "och", "ishga tushir",
        "jarayonini o'ldir", "jarayonini oldir", "majburan yop", "zur bilan yop",
        "ilovasini yop", "dasturini yop", "ni yop", "yopib ber", "yop", "tutup", "ni",
    ):
        if words.lower().endswith(tail):
            words = words[: -len(tail)]
            break
    app = _clean_phrase(words)
    app = re.sub(r"\b(?:dasturni|ilovani|oynani|majburan|zur bilan|menga|iltimos)\b", "", app, flags=re.I)
    return _clean_phrase(app)


def _extract_window_title(text: str) -> str:
    match = re.search(r"(.+?)\s+oynasini\s+", text, re.I)
    if match:
        return _clean_phrase(match.group(1))
    match = re.search(r"(.+?)\s+oynasiga\s+", text, re.I)
    if match:
        return _clean_phrase(match.group(1))
    match = re.search(r"(.+?)\s+oynani\s+", text, re.I)
    if match:
        return _clean_phrase(match.group(1))
    return ""


def _extract_int(text: str, default: int = 0) -> int:
    match = re.search(r"\b(\d{1,4})\b", text)
    return int(match.group(1)) if match else default


def _extract_percent(text: str, default: int = 50) -> int:
    match = re.search(r"(\d{1,3})\s*(?:%|foiz)?", text)
    if not match:
        return default
    try:
        return max(0, min(100, int(match.group(1))))
    except ValueError:
        return default


def _extract_url(text: str) -> str:
    match = _URL_RE.search(text)
    if match:
        url = match.group(1).strip().strip(".,!?)")
        if url.lower().startswith("www."):
            url = "https://" + url
        return url
    lowered = text.lower()
    match = re.search(r"(?:saytni|saytini|sahifani|havolani)\s+och(?:ib ber)?\s+(.+)$", lowered)
    candidate = _clean_phrase(match.group(1)) if match else ""
    if not candidate:
        match = re.search(r"^(.+?)\s+(?:saytini|saytini|ni)\s+(?:och|ochib ber)\s*$", lowered)
        candidate = _clean_phrase(match.group(1)) if match else ""
    if candidate:
        if candidate in _SITE_ALIASES:
            return _SITE_ALIASES[candidate]
        if "." in candidate and " " not in candidate:
            return "https://" + candidate
        return "https://www." + quote_plus(candidate).replace("+", "") + ".com"
    match = re.search(r"^([a-z0-9' .]+?)\s+och(?:ib ber)?\s*$", lowered)
    if match:
        name = _clean_phrase(match.group(1))
        if name in _SITE_ALIASES:
            return _SITE_ALIASES[name]
    if re.search(r"youtube|yutub", lowered):
        return "https://www.youtube.com"
    return ""


def _extract_music_query(text: str) -> str:
    lowered = re.sub(r"\s+", " ", text.lower()).strip()
    patterns = [
        r"^(?:yutubdan|youtubedan)\s+(.+?)\s+(?:ni\s+)?(?:top|qidir|qo'yib ber)$",
        r"^(.+?)\s+ni\s+(?:qo'shiq qilib|musiqa qilib)\s+qo'y(?:ib ber)?$",
        r"^(?:qo'shiq|musiqa)\s+qo'y(?:ib ber)?\s+(.+)$",
        r"^(.+?)\s+ni\s+qo'yib ber$",
        r"^(.+?)\s+qo'yib ber$",
        r"^(.+?)\s+ni\s+(?:top|qidir)$",
    ]
    for pattern in patterns:
        match = re.match(pattern, lowered, re.I)
        if match:
            return _clean_phrase(match.group(1))
    return _clean_phrase(lowered)


def _extract_memory_content(text: str) -> str:
    return _clean_phrase(
        _strip_prefix(
            text,
            (r"esda\s+saqla", r"eslab\s+qol", r"xotiraga\s+yoz", r"remember"),
        )
    )


def extract(intent: str, text: str, context: dict | None = None) -> dict:
    """Intent uchun tool argumentlarini qaytaradi."""
    from intelligence.matching_engine import raw_latin as _raw

    raw = _raw(text)
    lowered = raw.lower()
    context = context or {}

    if intent == "open_app":
        return {"app_name_or_path": _extract_app(raw)}

    if intent in ("close_app", "kill_process"):
        return {"process_name": _extract_app(raw), "force": True} if intent == "kill_process" else {"process_name": _extract_app(raw)}

    if intent in ("window_minimize", "window_maximize", "window_close", "focus_window"):
        action = {
            "window_minimize": "minimize",
            "window_maximize": "maximize",
            "window_close": "close",
            "focus_window": "focus",
        }[intent]
        return {"title_part": _extract_window_title(raw), "action": action, "_intent": intent}

    if intent == "find_file":
        drive = ""
        match = _DRIVE_RE.search(lowered)
        if match:
            drive = match.group(1).upper()
        path = _extract_path(raw)
        if path and re.match(r"^[a-z]:[\\/]", path, re.I) and not drive:
            drive = path[0].upper()
        extension = ""
        category = ""
        lower_name = path.lower()
        if any(k in lower_name for k in ("rasm", "surat", "foto")):
            category = "rasm"
        elif "video" in lower_name:
            category = "video"
        elif any(k in lower_name for k in ("qo'shiq", "qoshiq", "musiqa")):
            category = "qoshiq"
        elif any(k in lower_name for k in ("ovozli", "ovoz")):
            category = "ovozli"
        elif re.search(r"\.[a-z0-9]{1,5}$", lower_name):
            extension = "." + lower_name.rsplit(".", 1)[1]
        name = path
        if category or extension:
            name = ""
        return {
            "name_or_pattern": name,
            "drive": drive or None,
            "extension": category or extension or None,
        }

    if intent in ("read_file", "send_file", "delete_file"):
        path = _extract_path(raw)
        if not path or re.search(r"^(?:shu|o'sha|oxirgi)\s+fayl", lowered):
            path = context.get("last_file") or context.get("path") or ""
        return {"path": path}

    if intent == "delete_folder":
        path = _extract_path(raw)
        if not path:
            match = re.search(r"(.+?)\s+papkani\s+o'chir", raw, re.I)
            path = _clean_phrase(match.group(1)) if match else ""
        return {"path": path}

    if intent == "list_dir":
        match = re.match(r"^\s*(?:papka|royxat|ro'yxat)\s*[:\-]\s*(.+)$", raw, re.I)
        path = match.group(1).strip() if match else _extract_path(raw)
        return {"path": path or "."}

    if intent == "record_screen":
        return {"duration": _extract_int(raw, 10), "fps": 10}

    if intent == "volume_set":
        return {"level": _extract_percent(raw, 50)}
    if intent == "brightness_set":
        return {"level": _extract_percent(raw, 50)}

    if intent in ("top_processes",):
        return {"sort_by": "cpu", "limit": 10}

    if intent == "music_search":
        return {"query": _extract_music_query(raw)}
    if intent == "music_library_play":
        match = re.search(r"kutubxonadagi\s+(.+?)\s+ni\s+qo'y", lowered)
        if not match:
            match = re.search(r"kutubxonadan\s+(.+?)\s+qo'y", lowered)
        return {"query": _clean_phrase(match.group(1)) if match else ""}
    if intent == "music_play_number":
        return {"target": str(_extract_int(raw, 0))}
    if intent == "music_save":
        path = _extract_path(raw) or context.get("last_file") or context.get("path") or ""
        return {"target": path}
    if intent == "music_library_add":
        return {"target": _extract_path(raw) or context.get("last_file") or ""}

    if intent == "save_memory":
        return {"content": _extract_memory_content(raw), "category": "other", "importance": 3}
    if intent == "search_memories":
        query = re.sub(r"^(?:xotiradan\s+)", "", lowered)
        query = re.sub(r"\s*(?:ni\s+)?eslaysanmi\??$", "", query)
        query = re.sub(r"\s*qidir(?:ib ber)?\??$", "", query)
        return {"query": _clean_phrase(query)}
    if intent == "delete_memory":
        return {"memory_id": _extract_int(raw, 0)}

    if intent == "clipboard_write":
        return {"text": _strip_prefix(raw, (r"buni\s+nusxalab\s+qo'y", r"clipboard(?:ga)?\s+nusxala", r"buferga\s+nusxala"))}

    if intent == "notification":
        return {"title": "Yuna", "message": _strip_prefix(raw, (r"bildirishnoma", r"notification", r"xabar\s+ko'rsat"))}

    if intent == "open_url":
        return {"url": _extract_url(raw), "browser": ""}

    if intent == "read_url":
        return {"url": _extract_url(raw), "max_chars": 6000}

    if intent == "web_search":
        query = re.sub(r"^(?:internetdan|onlayndan|googledan)\s+", "", lowered)
        query = re.sub(r"\s*(?:ni\s+)?(?:internetdan\s+|onlayndan\s+)?qidir(?:ib ber)?\??$", "", query)
        query = re.sub(r"\s*(?:internetdan|onlayndan)\s+qidir(?:ib ber)?\??$", "", query)
        return {"query": _clean_phrase(query), "engine": "auto", "max_results": 6}

    if intent == "terminal":
        match = re.match(r"^\s*(?:terminal|buyruq|cmd|powershell)\s*[:\-]\s*(.+)$", raw, re.I | re.S)
        return {"command": match.group(1).strip() if match else ""}

    if intent == "more_results":
        return {}

    return {}
