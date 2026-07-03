"""Write stock summary artifacts (Markdown + PDF) from CSV report paths."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

LINK_PATTERN = re.compile(r"\[([^\]]+)\]\([^)]+\)")
INLINE_CODE_PATTERN = re.compile(r"`([^`]+)`")
# CJK PDF fonts (e.g. Arial Unicode MS) lack color emoji and many symbols.
_PDF_UNSUPPORTED_SYMBOLS_RE = re.compile(
    "["
    "\U0001F300-\U0001F9FF"
    "\U00002600-\U000027BF"
    "\U0001F600-\U0001F64F"
    "\U0001F680-\U0001F6FF"
    "\U0001F1E0-\U0001F1FF"
    r"]\s*",
    flags=re.UNICODE,
)


@dataclass(frozen=True)
class ReportMeta:
    source: str
    version: str  # "baseline" | "deep"
    duration_sec: float | None = None
    job_id: str | None = None
    exit_code: int | None = None


def summary_paths_for_csv(csv_path: Path) -> tuple[Path, Path]:
    return csv_path.with_suffix(".md"), csv_path.with_suffix(".pdf")


def format_report_metadata(meta: ReportMeta) -> str:
    lines = [
        f"- **版本：** {meta.version}",
        f"- **來源：** {meta.source}",
    ]
    if meta.job_id:
        lines.append(f"- **任務 ID：** `{meta.job_id}`")
    if meta.duration_sec is not None:
        lines.append(f"- **耗時：** {meta.duration_sec:.1f} 秒")
    if meta.exit_code is not None:
        lines.append(f"- **exit code：** {meta.exit_code}")
    return "\n".join(lines)


def sanitize_pdf_text(text: str) -> str:
    """Remove emoji and symbols that CJK PDF fonts cannot render."""
    return _PDF_UNSUPPORTED_SYMBOLS_RE.sub("", text)


def plain_text_line(line: str) -> str:
    """Convert a markdown line to readable plain text for PDF."""
    text = line.rstrip()
    if not text.strip():
        return ""

    text = sanitize_pdf_text(text)
    text = LINK_PATTERN.sub(r"\1", text)
    text = INLINE_CODE_PATTERN.sub(r"\1", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
    text = re.sub(r"\*([^*]+)\*", r"\1", text)
    text = text.replace("---", "—")

    heading = re.match(r"^(#{1,6})\s+(.*)$", text)
    if heading:
        level = len(heading.group(1))
        prefix = " " * (level - 1) * 2
        return f"{prefix}{heading.group(2).strip()}"

    bullet = re.match(r"^(\s*)[*\-]\s+(.*)$", text)
    if bullet:
        indent = "  " * (len(bullet.group(1)) // 2 + 1)
        return f"{indent}• {bullet.group(2).strip()}"

    return sanitize_pdf_text(text.strip())


def _find_cjk_font() -> tuple[Path, int] | None:
    candidates: list[tuple[Path, int]] = [
        (Path("/Library/Fonts/Arial Unicode.ttf"), 0),
        (Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf"), 0),
        (Path("/System/Library/Fonts/Supplemental/Songti.ttc"), 0),
        (Path("/System/Library/Fonts/PingFang.ttc"), 0),
    ]
    for path, index in candidates:
        if path.exists():
            return path, index
    return None


def _markdown_for_report(csv_path: Path, body: str, meta: ReportMeta) -> str:
    return (
        f"# 台股籌碼分析報告\n\n"
        f"**資料檔：** `{csv_path.name}`\n\n"
        f"## 報告資訊\n\n"
        f"{format_report_metadata(meta)}\n\n"
        f"---\n\n"
        f"{body.strip()}\n"
    )


def write_summary_markdown(
    md_path: Path, csv_path: Path, body: str, meta: ReportMeta
) -> None:
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(_markdown_for_report(csv_path, body, meta), encoding="utf-8")


def _pdf_write_line(pdf, text: str, *, line_height: float) -> None:
    from fpdf.enums import XPos, YPos

    pdf.multi_cell(
        pdf.epw,
        line_height,
        text if text else " ",
        new_x=XPos.LMARGIN,
        new_y=YPos.NEXT,
    )


def write_summary_pdf(
    pdf_path: Path, csv_path: Path, body: str, meta: ReportMeta
) -> bool:
    font_info = _find_cjk_font()
    if not font_info:
        return False

    try:
        from fpdf import FPDF
    except ImportError:
        return False

    font_path, collection_index = font_info
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.set_margins(15, 15, 15)
    pdf.add_page()
    pdf.add_font(
        "CJK",
        "",
        str(font_path),
        collection_font_number=collection_index,
    )
    pdf.set_font("CJK", size=12)

    version_label = "深度分析"
    _pdf_write_line(pdf, f"台股籌碼分析報告（{version_label}）", line_height=8)
    pdf.ln(2)
    pdf.set_font("CJK", size=10)
    _pdf_write_line(pdf, f"資料檔：{csv_path.name}", line_height=6)
    for line in format_report_metadata(meta).splitlines():
        _pdf_write_line(
            pdf,
            plain_text_line(line) or line.lstrip("- ").replace("**", ""),
            line_height=6,
        )
    pdf.ln(2)
    pdf.set_font("CJK", size=11)

    for line in body.strip().splitlines():
        _pdf_write_line(pdf, plain_text_line(line), line_height=6)

    pdf.output(str(pdf_path))
    return True


def write_summary_artifacts(
    csv_path: Path,
    body: str,
    meta: ReportMeta,
) -> tuple[Path, Path | None]:
    """Write Markdown and optional PDF next to the CSV. Returns (md_path, pdf_path)."""
    md_path, pdf_path = summary_paths_for_csv(csv_path)
    write_summary_markdown(md_path, csv_path, body, meta)
    pdf_ok = write_summary_pdf(pdf_path, csv_path, body, meta)
    return md_path, pdf_path if pdf_ok else None
