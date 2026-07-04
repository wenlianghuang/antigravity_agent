"""Parse us-tech-news script output for chat UI display."""

from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class TechReportArtifacts:
    raw_txt: Path | None
    summary_md: Path | None
    summary_pdf: Path | None
    summary_html: Path | None


RAW_PATH_RE = re.compile(r"原始資料：\s*(.+)")
SUMMARY_MD_PATH_RE = re.compile(r"摘要 Markdown：\s*(.+)")
SUMMARY_PDF_PATH_RE = re.compile(r"(?:Slide PDF|摘要 PDF)：\s*(.+)")
SUMMARY_HTML_PATH_RE = re.compile(r"Slide HTML：\s*(.+)")


def extract_tech_artifacts(output: str) -> TechReportArtifacts:
    return TechReportArtifacts(
        raw_txt=_last_match_path(output, RAW_PATH_RE),
        summary_md=_last_match_path(output, SUMMARY_MD_PATH_RE),
        summary_pdf=_last_match_path(output, SUMMARY_PDF_PATH_RE),
        summary_html=_last_match_path(output, SUMMARY_HTML_PATH_RE),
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


def read_summary_header(md_path: Path) -> str:
    text = md_path.read_text(encoding="utf-8")
    if "---" not in text:
        return ""
    return text.split("---", 1)[0].strip()


def _metadata_field(header: str, field: str) -> str:
    match = re.search(rf"\*\*{re.escape(field)}：\*\*\s*(.+)", header)
    return match.group(1).strip() if match else ""


def _first_summary_paragraph(body: str) -> str:
    section_match = re.search(
        r"##\s*市場概況\s*\n+(.*?)(?:\n##|\Z)",
        body,
        re.DOTALL,
    )
    if section_match:
        block = section_match.group(1).strip()
        for line in block.splitlines():
            cleaned = line.strip()
            if cleaned and not cleaned.startswith("#"):
                return cleaned
    for line in body.splitlines():
        cleaned = line.strip()
        if not cleaned or cleaned.startswith("#") or cleaned.startswith("**"):
            continue
        if cleaned.startswith("-") or cleaned.startswith("*"):
            continue
        return cleaned
    return ""


def extract_summary_teaser(md_path: Path, *, max_chars: int = 400) -> str:
    header = read_summary_header(md_path)
    date_str = _metadata_field(header, "報告日期")
    body = read_summary_body(md_path)
    paragraph = _first_summary_paragraph(body)

    parts: list[str] = []
    if date_str:
        parts.append(f"美股科技市場日報（{date_str}）")
    if paragraph:
        if len(paragraph) > max_chars:
            paragraph = paragraph[: max_chars - 1].rstrip() + "…"
        parts.append(paragraph)
    if parts:
        return "\n\n".join(parts)
    snippet = body[:max_chars].rstrip()
    if len(body) > max_chars:
        snippet += "…"
    return snippet or md_path.name


def tech_progress_status(chunk: str, *, current: str) -> str:
    if "PROGRESS:" in chunk:
        for line in chunk.splitlines():
            if "PROGRESS:" in line:
                return line.split("PROGRESS:", 1)[1].strip()
    checks = [
        ("抓取指數快照", "抓取指數快照…"),
        ("抓取 RSS", chunk.strip().splitlines()[-1] if chunk.strip() else current),
        ("agy 產生", "agy 產生市場日報中…"),
        ("US Tech Gate Round", "agy 驗證閉環中…"),
        ("產生 slide PDF", "產生 slide PDF…"),
        ("產生 slide HTML", "產生 slide HTML…"),
        ("去重後共", chunk.strip().splitlines()[-1] if chunk.strip() else current),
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
