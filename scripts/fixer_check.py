"""Tuzatuvchi CLI'larni tekshirish: python scripts/fixer_check.py

Qaysi CLI topilganini va qaysi buyruq bilan chaqirilishini ko'rsatadi.
Hech narsani o'zgartirmaydi va kodni yubormaydi.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from laptop_agent import fixer_cli  # noqa: E402


def main() -> int:
    print("Tuzatuvchi CLI holati:")
    for name in ("freebuff", "opencode"):
        path = fixer_cli.binary_path(name)
        status = "topildi" if path else "TOPILMADI"
        print(f"  - {name}: {status}" + (f" ({path})" if path else ""))
        print(f"    buyruq: {fixer_cli.command_for(name)}")
    fixers = fixer_cli.detect_fixers()
    print("\nIshlatiladigan tartib: " + (", ".join(fixers) if fixers else "hech biri"))
    if not fixers:
        print(
            "Maslahat: `npm i -g opencode-ai` yoki Freebuff CLI'ni o'rnating.\n"
            "Maxsus buyruq: FIXER_COMMAND_FREEBUFF='[\"freebuff\",\"-p\",\"{prompt}\"]'"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
