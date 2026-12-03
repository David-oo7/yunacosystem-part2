"""OpenRouter multi-model routerini JONLI tekshirish.

Nima qiladi (barchasi bitta mavjud OPENROUTER_API_KEY bilan):
  1) kalit borligini va ishlashini tekshiradi;
  2) ommaviy katalogdan 5 ta modelning mavjudligi, bepulligi va
     `tools` qo'llab-quvvatlashini tekshiradi;
  3) har bir modelga qisqa chat so'rovi yuborib, kechikish va tokenlarni
     o'lchaydi;
  4) har bir modelda alohida tool-call sinovi qiladi;
  5) router orqali bitta umumiy so'rov yuborib, tanlangan model va
     monitoring natijasini ko'rsatadi.

Ishga tushirish (loyiha ildizidan):
    python scripts\\router_check.py
    python scripts\\router_check.py --no-tools
    python scripts\\router_check.py --text "Salom"

Kalit hech qachon chop etilmaydi (faqat oxirgi 4 belgisi).
Hech qanday baza, Telegram yoki Android'ga tegmaydi.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.config import config  # noqa: E402
from providers import model_router as mr  # noqa: E402

CATALOG_URL = "https://openrouter.ai/api/v1/models"
CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"
KEY_URL = "https://openrouter.ai/api/v1/key"

TOOL_SCHEMA = [{
    "type": "function",
    "function": {
        "name": "get_current_time",
        "description": "Hozirgi vaqtni qaytaradi.",
        "parameters": {
            "type": "object",
            "properties": {
                "timezone": {"type": "string", "description": "Masalan Asia/Tashkent"}
            },
            "required": ["timezone"],
        },
    },
}]

TOOL_PROMPT = (
    "Call the get_current_time tool with timezone 'Asia/Tashkent'. "
    "Do not answer in text, use the tool."
)


def _mask(key: str) -> str:
    return f"...{key[-4:]}" if key else "(yo'q)"


def _request(url: str, key: str, payload: dict | None = None, timeout: float = 90.0):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Accept": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers)
    started = time.perf_counter()
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read().decode("utf-8", "replace")
    return json.loads(body), (time.perf_counter() - started) * 1000


def _error_text(exc: Exception) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        try:
            body = exc.read().decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            body = ""
        return f"HTTP {exc.code}: {body[:300]}"
    return f"{type(exc).__name__}: {exc}"


def _usage(data: dict) -> dict:
    usage = data.get("usage") or {}
    return {
        "prompt_tokens": usage.get("prompt_tokens", 0),
        "completion_tokens": usage.get("completion_tokens", 0),
        "total_tokens": usage.get("total_tokens", 0),
    }


def _chat(key: str, model: str, messages: list[dict], tools=None):
    payload = {"model": model, "messages": messages, "max_tokens": 128}
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"
    data, latency = _request(CHAT_URL, key, payload)
    message = ((data.get("choices") or [{}])[0].get("message") or {})
    return {
        "text": (message.get("content") or "").strip(),
        "tool_calls": message.get("tool_calls") or [],
        "usage": _usage(data),
        "latency_ms": latency,
        "model": data.get("model", model),
    }


def check_catalog() -> dict[str, dict]:
    print("[1/4] OpenRouter katalogi tekshirilmoqda...")
    try:
        data, _ = _request(CATALOG_URL, "")
    except Exception as exc:  # noqa: BLE001
        print(f"      Katalog olinmadi: {_error_text(exc)}")
        return {}
    models = {item.get("id"): item for item in data.get("data", [])}
    ok = True
    for spec in mr.MODEL_SPECS:
        item = models.get(spec.model_id)
        if not item:
            print(f"      [YO'Q]  {spec.model_id}")
            ok = False
            continue
        pricing = item.get("pricing") or {}
        free = pricing.get("prompt") in ("0", 0) and pricing.get("completion") in ("0", 0)
        tools = "tools" in (item.get("supported_parameters") or [])
        status = "OK" if (free and tools) else "DIQQAT"
        print(
            f"      [{status}] {spec.label}: free={free} tools={tools} "
            f"ctx={item.get('context_length')}"
        )
        if not (free and tools):
            ok = False
    print(f"      Katalog: {len(models)} model | 5 ta model holati: "
          f"{'OK' if ok else 'MUAMMO'}")
    return models


def check_key(key: str) -> bool:
    print("[2/4] API kalit tekshirilmoqda...")
    if not key:
        print("      OPENROUTER_API_KEY .env da yo'q.")
        return False
    try:
        data, _ = _request(KEY_URL, key, timeout=30.0)
    except Exception as exc:  # noqa: BLE001
        print(f"      Kalit ishlamadi ({_mask(key)}): {_error_text(exc)}")
        if "401" in _error_text(exc):
            print("      OpenRouter dashboard'ida kalitni yangilang va .env ni tahrirlang.")
        return False
    info = (data.get("data") or {}) if isinstance(data, dict) else {}
    label = info.get("label") or "?"
    usage = info.get("usage")
    limit = info.get("limit")
    print(f"      Kalit OK ({_mask(key)}), label={label}, usage={usage}, limit={limit}")
    return True


def check_models(key: str, text: str, with_tools: bool) -> bool:
    print("[3/4] Har bir model alohida sinalmoqda...")
    all_ok = True
    for spec in mr.MODEL_SPECS:
        try:
            result = _chat(key, spec.model_id, [{"role": "user", "content": text}])
        except Exception as exc:  # noqa: BLE001
            print(f"      [XATO] {spec.label}: {_error_text(exc)}")
            all_ok = False
            continue
        usage = result["usage"]
        answer = result["text"].replace("\n", " ")[:60]
        print(
            f"      [OK]   {spec.label}: {result['latency_ms']:.0f}ms, "
            f"{usage['total_tokens']} tok, javob={answer!r}"
        )

        if not with_tools:
            continue
        try:
            tool_result = _chat(
                key, spec.model_id,
                [{"role": "user", "content": TOOL_PROMPT}],
                tools=TOOL_SCHEMA,
            )
        except Exception as exc:  # noqa: BLE001
            print(f"             tool sinovi xato: {_error_text(exc)}")
            all_ok = False
            continue
        calls = tool_result["tool_calls"]
        if calls:
            function = calls[0].get("function") or {}
            print(
                f"             tool OK: {function.get('name')} "
                f"({str(function.get('arguments'))[:80]})"
            )
        else:
            print("             tool chaqirmadi (matn javob berdi) - DIQQAT")
            all_ok = False
    return all_ok


def check_router(text: str) -> bool:
    print("[4/4] Router orqali umumiy so'rov...")
    from providers.model_router import build_router_from_config

    router = build_router_from_config()
    messages = [{"role": "user", "content": text}]
    task = mr.classify_task(messages)
    try:
        response = router.chat(messages)
    except Exception as exc:  # noqa: BLE001
        print(f"      Router xatosi (task={task}): {_error_text(exc)}")
        return False
    print(
        f"      task={task} | model={response.model or '?'} | "
        f"javob={(response.text or '').replace(chr(10), ' ')[:60]!r}"
    )
    print(f"      {mr.MONITOR.status_line()}")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="OpenRouter router jonli tekshiruvi")
    parser.add_argument("--text", default="Reply with OK only.")
    parser.add_argument("--no-tools", action="store_true", help="tool sinovini o'tkazib yuborish")
    args = parser.parse_args()

    key = (config.openrouter_api_key or "").strip()
    print("OpenRouter multi-model tekshiruvi")
    print(f"  kalit: {_mask(key)}")

    models = check_catalog()
    if not check_key(key):
        print("\nNatija: kalit ishlamadi - model sinovlari o'tkazilmadi.")
        return 1
    models_ok = check_models(key, args.text, with_tools=not args.no_tools)
    router_ok = check_router(args.text)

    print("\nXulosa:")
    print(f"  katalog: {'OK' if models else 'XATO'}")
    print(f"  modellar: {'OK' if models_ok else 'QISMAN XATO'}")
    print(f"  router: {'OK' if router_ok else 'XATO'}")
    return 0 if (models and models_ok and router_ok) else 1


if __name__ == "__main__":
    raise SystemExit(main())
