"""Clean and normalize raw agy CLI stdout for report artifacts."""

from __future__ import annotations

import re
from pathlib import Path

ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
ANSI_OSC_RE = re.compile(r"\x1b\].*?(?:\x07|\x1b\\)")
WORK_SUMMARY_RE = re.compile(
    r"\n\s*#{0,6}\s*(?:本次)?工作摘要\b.*",
    re.DOTALL | re.IGNORECASE,
)
SPINNER_LINE_RE = re.compile(r"^[\s⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏⣾⣽⣻⢿⡿⣟⣯⣷\-\\|/]+$")


def normalize_pty_newlines(text: str) -> str:
    """Normalize CRLF and keep the final segment after spinner-style \\r overwrites."""
    text = text.replace("\r\n", "\n")
    lines: list[str] = []
    for line in text.split("\n"):
        if "\r" in line:
            line = line.rsplit("\r", 1)[-1]
        lines.append(line)
    return "\n".join(lines)


def strip_ansi(text: str) -> str:
    text = ANSI_OSC_RE.sub("", text)
    text = ANSI_ESCAPE_RE.sub("", text)
    return normalize_pty_newlines(text)


def clean_agy_output(raw: str) -> str:
    """Remove terminal noise and agent footers; keep report body."""
    text = strip_ansi(raw)
    text = WORK_SUMMARY_RE.sub("", text)

    kept: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            kept.append("")
            continue
        if SPINNER_LINE_RE.match(stripped):
            continue
        if stripped.startswith("Tip:") or stripped.startswith("Loaded "):
            continue
        kept.append(line.rstrip())

    collapsed: list[str] = []
    blank_run = 0
    for line in kept:
        if not line.strip():
            blank_run += 1
            if blank_run <= 2:
                collapsed.append("")
            continue
        blank_run = 0
        collapsed.append(line)

    return "\n".join(collapsed).strip()


def agy_output_usable(raw: str, *, min_chars: int = 120) -> bool:
    cleaned = clean_agy_output(raw)
    if len(cleaned) >= min_chars:
        return True
    # Fallback: if PTY normalization alone yields enough text, accept it.
    normalized = normalize_pty_newlines(strip_ansi(raw)).strip()
    return len(normalized) >= min_chars


def output_lengths(raw: str) -> tuple[int, int]:
    """Return (raw_char_count, cleaned_char_count)."""
    stripped = raw.strip()
    cleaned = clean_agy_output(raw)
    return len(stripped), len(cleaned)


def write_bg_agy_raw_log(log_dir: Path, job_id: str, raw: str) -> Path:
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / f"bg_agy_{job_id}.raw.log"
    log_path.write_text(raw, encoding="utf-8")
    return log_path
