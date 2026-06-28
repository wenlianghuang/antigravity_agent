"""Parse podcast-summary script output for chat UI display."""

from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class PodcastArtifacts:
    transcript: Path | None
    summary_md: Path | None
    summary_pdf: Path | None


TRANSCRIPT_PATH_RE = re.compile(r"逐字稿：\s*(.+)")
SUMMARY_MD_PATH_RE = re.compile(r"摘要 Markdown：\s*(.+)")
SUMMARY_PDF_PATH_RE = re.compile(r"摘要 PDF：\s*(.+)")


def extract_podcast_artifacts(output: str) -> PodcastArtifacts:
    return PodcastArtifacts(
        transcript=_last_match_path(output, TRANSCRIPT_PATH_RE),
        summary_md=_last_match_path(output, SUMMARY_MD_PATH_RE),
        summary_pdf=_last_match_path(output, SUMMARY_PDF_PATH_RE),
    )


def _last_match_path(text: str, pattern: re.Pattern[str]) -> Path | None:
    match = None
    for match in pattern.finditer(text):
        pass
    if match is None:
        return None
    path = Path(match.group(1).strip())
    return path if path.exists() else None


def read_summary_body(md_path: Path) -> str:
    text = md_path.read_text(encoding="utf-8")
    if "---" in text:
        body = text.split("---", 1)[1].strip()
        if body:
            return body
    return text.strip()


def podcast_progress_status(chunk: str, *, current: str) -> str:
    if "PROGRESS:" in chunk:
        for line in chunk.splitlines():
            if "PROGRESS:" in line:
                return line.split("PROGRESS:", 1)[1].strip()
    checks = [
        ("下載音檔", "下載音檔中…"),
        ("Whisper 轉錄", "Whisper 轉錄中…"),
        ("轉錄進度", chunk.strip().splitlines()[-1] if chunk.strip() else current),
        ("Podscripts", "取得 Podscripts 逐字稿…"),
        ("agy 產生", "agy 產生摘要中…"),
        ("產生繁體中文摘要", "產生繁中摘要中…"),
        ("集數：", chunk.strip().splitlines()[-1] if chunk.strip() else current),
    ]
    for needle, label in checks:
        if needle in chunk:
            return label
    return current


def open_local_file(path: Path) -> bool:
    if not path.exists():
        return False
    try:
        if sys.platform == "darwin":
            subprocess.run(["open", str(path)], check=False)
            return True
        if sys.platform.startswith("linux"):
            subprocess.run(["xdg-open", str(path)], check=False)
            return True
        if sys.platform == "win32":
            subprocess.run(["cmd", "/c", "start", "", str(path)], check=False)
            return True
    except OSError:
        return False
    return False
