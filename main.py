#!/usr/bin/env python3
"""Project command entry point for antigravity-agent."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

COMMANDS: dict[str, tuple[Path, str | None]] = {
    "chat": (ROOT / "ui" / "chat_app.py", "ui"),
    "stock-report": (
        ROOT / ".agents" / "skills" / "tw-stock-report" / "fetch_chip_report.py",
        "stock",
    ),
    "check-url": (ROOT / ".agents" / "skills" / "url-checker" / "check_url.py", None),
    "dev-server": (
        ROOT / ".agents" / "skills" / "auto-developer" / "start_server.py",
        "server",
    ),
    "process-guardian": (
        ROOT / ".agents" / "skills" / "process-guardian" / "kill_high_cpu.py",
        None,
    ),
    "journal": (
        ROOT / ".agents" / "skills" / "journal-podcast" / "process_episode.py",
        "podcast",
    ),
    "podcast": (
        ROOT / ".agents" / "skills" / "podcast-summary" / "process_episode.py",
        "podcast",
    ),
    "tech-news": (
        ROOT / ".agents" / "skills" / "us-tech-news" / "process_report.py",
        "tech",
    ),
    "report-gate": (
        ROOT / ".agents" / "skills" / "report-gate" / "report_gate.py",
        "ui,stock",
    ),
    "daily-stock": (
        ROOT / ".agents" / "skills" / "daily-stock-pipeline" / "daily_stock_pipeline.py",
        "ui,stock",
    ),
}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="antigravity-agent",
        description="Run antigravity-agent skills and tools.",
    )
    subparsers = parser.add_subparsers(dest="command")

    for name, (script, _extra) in COMMANDS.items():
        subparsers.add_parser(name, help=f"Run {script.relative_to(ROOT)}")

    parser.add_argument(
        "--list",
        action="store_true",
        help="List available commands and exit.",
    )
    return parser


def _run_command(command: str, extra_args: list[str]) -> int:
    script, _extra = COMMANDS[command]
    if not script.exists():
        print(f"ERROR: missing script: {script}", file=sys.stderr)
        return 1

    result = subprocess.run([sys.executable, str(script), *extra_args], cwd=ROOT)
    return int(result.returncode)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)

    if not argv:
        print("antigravity-agent")
        print("Available commands:")
        for name, (script, extra) in COMMANDS.items():
            extra_hint = f" (extra: {extra})" if extra else ""
            print(f"  {name:<16} {script.relative_to(ROOT)}{extra_hint}")
        print("\nExample: uv run --extra ui python main.py chat")
        return 0

    if argv[0] in ("-h", "--help"):
        return _build_parser().parse_args(argv)

    if argv[0] == "--list":
        return main([])

    command = argv[0]
    if command not in COMMANDS:
        print(f"ERROR: unknown command: {command}", file=sys.stderr)
        print("Run `python main.py` to list commands.", file=sys.stderr)
        return 1

    return _run_command(command, argv[1:])


if __name__ == "__main__":
    raise SystemExit(main())
