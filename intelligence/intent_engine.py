"""Intent Engine: qoida asosida niyat aniqlash (regex + exact phrase).

Qoidalar `knowledge/commands/commands.json` dan yuklanadi - kodga yozilmaydi.
Murakkab savollar LRN/FAQ ga qoldiriladi.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from intelligence.matching_engine import normalize

BASE_DIR = Path(__file__).resolve().parent.parent
COMMANDS_PATH = BASE_DIR / "knowledge" / "commands" / "commands.json"


@dataclass(frozen=True)
class IntentMatch:
    intent: str
    tool: str = ""
    forced_args: dict = field(default_factory=dict)
    confidence: float = 0.0
    source: str = "commands"


# Raw (normallashtirilmagan) matnga qo'llanadigan maxsus buyruqlar:
# tinish belgilari va yo'llar muhim bo'lgan holatlar.
_RAW_RULES: list[tuple[str, str, re.Pattern]] = [
    ("terminal", "run_terminal_command", re.compile(r"^\s*(?:terminal|buyruq|cmd|powershell)\s*[:\-]\s*(.+)$", re.I | re.S)),
    ("write_clipboard", "write_clipboard", re.compile(r"^\s*(?:buni\s+)?nusxalab\s+qo'y\s*[:\-]?\s*(.+)$", re.I | re.S)),
    ("notification", "show_notification", re.compile(r"^\s*(?:bildirishnoma|notification)\s*[:\-]\s*(.+)$", re.I | re.S)),
    ("save_memory", "save_memory", re.compile(r"^\s*(?:esda\s+saqla|eslab\s+qol|xotiraga\s+yoz|remember)\s*[:\-]?\s*(.+)$", re.I | re.S)),
    ("open_url", "open_url", re.compile(r"^\s*((?:https?://|www\.)\S+)\s*(?:saytini|sahifasini)?\s*(?:och|ochib ber)?\s*$", re.I)),
    ("read_url", "read_url", re.compile(r"^\s*((?:https?://|www\.)\S+)\s*(?:sahifasini|havolani)?\s*(?:o'qib ber|oqi|o'qing|o'qib)\s*$", re.I)),
]


@lru_cache(maxsize=1)
def _load_commands() -> dict:
    try:
        return json.loads(COMMANDS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"rules": []}


@lru_cache(maxsize=1)
def _compiled_rules() -> list[dict]:
    rules = []
    for item in _load_commands().get("rules", []):
        if not isinstance(item, dict):
            continue
        compiled = []
        for pattern in item.get("patterns", []):
            try:
                compiled.append(re.compile(pattern))
            except re.error:
                continue
        if not compiled:
            continue
        rules.append(
            {
                "intent": item["intent"],
                "tool": item.get("tool", ""),
                "forced_args": dict(item.get("forced_args") or {}),
                "patterns": compiled,
            }
        )
    return rules


def reload_rules() -> None:
    _load_commands.cache_clear()
    _compiled_rules.cache_clear()


def match_raw(text: str) -> IntentMatch | None:
    """Raw buyruqlar (terminal, URL, nusxalash, esda saqlash)."""
    raw = (text or "").strip()
    for intent, tool, pattern in _RAW_RULES:
        if pattern.match(raw):
            return IntentMatch(intent=intent, tool=tool, confidence=1.0, source="raw_rules")
    return None


def detect(text: str) -> IntentMatch | None:
    """Normallashtirilgan matn bo'yicha qoida intentini topadi."""
    raw_match = match_raw(text)
    if raw_match is not None:
        return raw_match
    norm = normalize(text)
    if not norm or len(norm) > 500:
        return None
    for rule in _compiled_rules():
        for pattern in rule["patterns"]:
            if pattern.fullmatch(norm):
                return IntentMatch(
                    intent=rule["intent"],
                    tool=rule["tool"],
                    forced_args=dict(rule["forced_args"]),
                    confidence=1.0,
                    source="commands",
                )
    return None
