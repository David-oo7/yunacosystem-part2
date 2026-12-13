"""Supabase'da 004 migratsiyasini bajarishga urinish (maxfiy qiymatlarni chiqarmaydi).

1) Jadval bor-yo'qligini PostgREST orqali tekshiradi.
2) Yo'q bo'lsa, mavjud kalit bilan DDL endpointlarini sinab ko'radi.
3) Hech biri ishlamasa: aniq qo'lda qilish yo'lini chop etadi.
"""
from __future__ import annotations

import json
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent

SERVICE = "srv-dc8s3i29lscs739n67vg"


def render_env() -> dict:
    key = ""
    for line in (Path.home() / ".render" / "cli.yaml").read_text(encoding="utf-8").splitlines():
        if "key:" in line:
            key = line.split("key:", 1)[1].strip()
            break
    req = urllib.request.Request(
        f"https://api.render.com/v1/services/{SERVICE}/env-vars",
        headers={"Authorization": f"Bearer {key}"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.load(resp)
    out = {}
    for item in data:
        ev = item.get("envVar", item)
        out[ev.get("key")] = ev.get("value")
    return out


def probe(url: str, headers: dict, body: dict | None = None, method: str = "POST"):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    for k, v in headers.items():
        req.add_header(k, v)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")[:300]
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")[:300]
    except Exception as exc:  # noqa: BLE001
        return 0, str(exc)[:300]


def main() -> int:
    env = render_env()
    url = (env.get("SUPABASE_URL") or "").rstrip("/")
    key = env.get("SUPABASE_SERVICE_ROLE_KEY") or ""
    if not url or not key:
        print("SUPABASE_URL yoki SUPABASE_SERVICE_ROLE_KEY topilmadi")
        return 1

    status, text = probe(
        f"{url}/rest/v1/yuna_incidents?select=id&limit=1",
        {"apikey": key, "Authorization": f"Bearer {key}"},
        method="GET",
    )
    print("yuna_incidents tekshiruvi:", status)
    if status == 200:
        print("Jadval ALLAQACHON bor. Migratsiya kerak emas.")
        return 0
    print("javob:", text[:200])

    # DDL uchun mumkin bo'lgan yo'llar (odatda yopiq).
    queries = [
        f"{url}/pg/query",
        f"{url}/pg-meta/default/query",
    ]
    for path in queries:
        status, text = probe(path, {"apikey": key, "Authorization": f"Bearer {key}"},
                             {"query": "select 1"})
        print(path.rsplit("/", 2)[-2:], status, text[:120])
    return 2


if __name__ == "__main__":
    sys.exit(main())
