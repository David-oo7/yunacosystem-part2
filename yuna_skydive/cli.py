"""Qo'lda test uchun buyruq qatori kirish nuqtasi.

Ishlatish:
    python -m yuna_skydive.cli "Notepad ochib 'salom' deb yoz"
    python -m yuna_skydive.cli --dry-run "Notepad och"
    python -m yuna_skydive.cli --interactive
"""
from __future__ import annotations

import argparse
import sys

from .agent import SkydiveAgent, TaskResult
from .config import ConfigError, load_config
from .logger import current_log_path, setup_logger
from .overlay import SkydiveOverlay


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m yuna_skydive.cli",
        description="Yuna Skydive - ekranni ko'rib boshqaradigan agent.",
    )
    parser.add_argument("task", nargs="?", help="Vazifa matni (masalan: Notepad och)")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Harakatsiz sinov: hech narsa bosilmaydi, faqat log yoziladi",
    )
    parser.add_argument(
        "--no-overlay",
        action="store_true",
        help="Overlay oynasiz, konsol rejimida ishlash",
    )
    parser.add_argument(
        "--max-steps", type=int, default=None, help="Qadamlarning eng ko'p soni"
    )
    parser.add_argument(
        "--interactive",
        action="store_true",
        help="Vazifani so'rab turadi; bo'sh Enter - chiqish",
    )
    return parser


def _print_result(result: TaskResult) -> None:
    print(f"Holat: {result.status}")
    print(f"Qadamlar: {result.steps}")
    print(f"Natija: {result.message}")
    print(f"Log fayli: {current_log_path()}")


def _run_one(task: str, config, use_overlay: bool) -> TaskResult:
    overlay = None
    if use_overlay:
        candidate = SkydiveOverlay()
        if candidate.available():
            overlay = candidate
    agent = SkydiveAgent(config, overlay=overlay)
    result = agent.run(task)
    _print_result(result)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.max_steps is not None and args.max_steps < 1:
        print("⚠️ --max-steps manfiy yoki nol bo'lmasin.")
        return 2

    overrides = {}
    if args.max_steps is not None:
        overrides["max_steps"] = args.max_steps
    if args.dry_run:
        overrides["dry_run"] = True
    try:
        config = load_config(require_api_key=not args.dry_run, **overrides)
    except ConfigError as exc:
        print(str(exc))
        return 1

    setup_logger(log_dir=config.log_dir)

    if args.task and not args.interactive:
        result = _run_one(args.task, config, not args.no_overlay)
        return 0 if result.status == "done" else 1

    if not args.interactive:
        parser.print_help()
        return 2

    last_status = 0
    while True:
        try:
            task = input("Vazifa (bo'sh Enter = chiqish): ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not task:
            break
        result = _run_one(task, config, not args.no_overlay)
        last_status = 0 if result.status == "done" else 1
    return last_status


if __name__ == "__main__":
    sys.exit(main())
