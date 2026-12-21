"""Barcha requirements*.txt fayllari sintaksis jihatidan to'g'ri ekanini tekshiradi."""
from __future__ import annotations

from pathlib import Path

from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parent.parent


def _requirements_files() -> list[Path]:
    files = sorted(ROOT.glob("requirements*.txt"))
    extra = ROOT / "companion_desktop" / "requirements.txt"
    if extra.exists():
        files.append(extra)
    return files


def _iter_lines(path: Path):
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("-"):
            continue
        if " #" in line:
            line = line.split(" #", 1)[0].strip()
        if line:
            yield line


def test_requirements_files_found():
    assert _requirements_files()


def test_requirements_lines_parse():
    broken: list[str] = []
    for path in _requirements_files():
        for line in _iter_lines(path):
            try:
                Requirement(line)
            except Exception as exc:  # noqa: BLE001 - xato ro'yxatga olinadi
                broken.append(f"{path.relative_to(ROOT)}: {line!r} -> {exc}")
    assert not broken, "Buzilgan requirements qatorlari:\n" + "\n".join(broken)
