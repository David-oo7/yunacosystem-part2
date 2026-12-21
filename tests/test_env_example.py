"""Koddagi barcha muhit o'zgaruvchilari .env.example da borligini tekshiradi."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / ".env.example"

SKIP_DIRS = {
    ".git", ".venv", "venv", "node_modules", "build", "dist",
    "__pycache__", ".pytest_cache", ".gradle", ".idea", "logs",
    ".cloud-attachments",
}
# Platforma o'zi beradigan yoki faqat tizim uchun nomlar.
IGNORED = {"COMPUTERNAME", "PORT", "RENDER_EXTERNAL_URL", "VERCEL"}

PATTERNS = (
    re.compile(r'os\.(?:getenv|environ\.get|environ\.setdefault)\(\s*["\']([A-Z][A-Z0-9_]+)["\']'),
    re.compile(r'os\.environ\[\s*["\']([A-Z][A-Z0-9_]+)["\']\s*\]\s*='),
    re.compile(r'(?:_raw|_env|_get_bool|_get_int|_get_float|_env_bool|_getenv|env_get)\(\s*(?:env\s*,\s*)?["\']([A-Z][A-Z0-9_]+)["\']'),
)


def _example_keys() -> dict[str, str]:
    keys: dict[str, str] = {}
    for raw in EXAMPLE.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        keys[key.strip()] = value.strip()
    return keys


def _code_env_names() -> set[str]:
    names: set[str] = set()
    for path in ROOT.rglob("*.py"):
        parts = set(path.relative_to(ROOT).parts)
        if parts & SKIP_DIRS or "tests" in parts:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for pattern in PATTERNS:
            names.update(pattern.findall(text))
    return names


def test_env_example_covers_code_env_names():
    documented = set(_example_keys())
    missing = sorted(_code_env_names() - documented - IGNORED)
    assert not missing, ".env.example da yo'q env nomlari: " + ", ".join(missing)


def test_env_example_has_no_secret_values():
    leaked = [
        key
        for key, value in _example_keys().items()
        if value and key.endswith(("_KEY", "_TOKEN", "_SECRET", "_PASSCODE"))
    ]
    assert not leaked, "Maxfiy qiymat bo'sh bo'lishi kerak: " + ", ".join(leaked)
