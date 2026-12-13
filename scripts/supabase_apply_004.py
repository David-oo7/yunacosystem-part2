"""004_incidents.sql ni Supabase Management API orqali bajaradi.

Token env'dan o'qiladi (chatga chiqmaydi):
    SUPABASE_ACCESS_TOKEN=sbp_...

Ishlatish:
    SUPABASE_ACCESS_TOKEN=... python scripts/supabase_apply_004.py
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
SQL_FILE = BASE / "migrations" / "004_incidents.sql"
PROJECT_REF = os.getenv("SUPABASE_PROJECT_REF", "ynuthroleooveuwfstds")


def api(path: str, body: dict) -> tuple[int, str]:
    token = os.getenv("SUPABASE_ACCESS_TOKEN", "").strip()
    if not token:
        return 0, "SUPABASE_ACCESS_TOKEN bo'sh"
    req = urllib.request.Request(
        "https://api.supabase.com" + path,
        data=json.dumps(body).encode("utf-8"),
        method="POST",
    )
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")[:800]
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")[:800]
    except Exception as exc:  # noqa: BLE001
        return 0, str(exc)[:400]


def main() -> int:
    sql = SQL_FILE.read_text(encoding="utf-8")
    status, text = api(
        f"/v1/projects/{PROJECT_REF}/database/query", {"query": sql}
    )
    print("HTTP:", status)
    print(text[:600])
    return 0 if status in (200, 201) else 1


if __name__ == "__main__":
    sys.exit(main())
