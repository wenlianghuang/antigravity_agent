"""Build Markdown chip-data tables from a single-stock CSV row."""

from __future__ import annotations

import csv
from io import StringIO
from pathlib import Path


def load_csv_row(csv_path: Path) -> dict[str, str] | None:
    text = csv_path.read_text(encoding="utf-8-sig")
    rows = list(csv.DictReader(StringIO(text)))
    if len(rows) != 1:
        return None
    return rows[0]


def _cell(raw: str) -> str:
    return str(raw).strip() if raw is not None else ""


def _fmt_num(raw: str, *, signed: bool = False) -> str:
    text = _cell(raw)
    if not text:
        return "—"
    try:
        value = float(text)
        if value == int(value):
            formatted = f"{int(value):,}"
        else:
            formatted = f"{value:,.2f}".rstrip("0").rstrip(".")
        if signed and value > 0:
            return f"+{formatted}"
        return formatted
    except ValueError:
        return text


def _fmt_pct(raw: str) -> str:
    text = _cell(raw)
    if not text:
        return "—"
    try:
        return f"{float(text):.2f}%"
    except ValueError:
        return text


def _md_table(headers: list[str], rows: list[list[str]]) -> str:
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def build_chip_tables_markdown(row: dict[str, str]) -> str:
    stock_id = _cell(row.get("代碼", ""))
    stock_name = _cell(row.get("名稱", ""))
    trade_date = _cell(row.get("日期", ""))
    major_ok = _cell(row.get("主力_擷取狀態", "")).lower() == "ok"

    chip_rows: list[list[str]] = [
        ["外資買賣超（張）", _fmt_num(row.get("外資買賣超_張", ""), signed=True)],
        ["投信買賣超（張）", _fmt_num(row.get("投信買賣超_張", ""), signed=True)],
        ["自營商買賣超（張）", _fmt_num(row.get("自營商買賣超_張", ""), signed=True)],
        ["融資餘額（張）", _fmt_num(row.get("融資今日餘額_張", ""))],
        ["融資增減（張）", _fmt_num(row.get("融資增減_張", ""), signed=True)],
        ["融券餘額（張）", _fmt_num(row.get("融券今日餘額_張", ""))],
        ["融券增減（張）", _fmt_num(row.get("融券增減_張", ""), signed=True)],
        ["借券賣出（張）", _fmt_num(row.get("借券賣出_張", ""))],
        ["券賣還券（張）", _fmt_num(row.get("券賣還券_張", ""))],
        ["當沖成交量（張）", _fmt_num(row.get("當沖成交量_張", ""))],
        ["當沖佔成交量", _fmt_pct(row.get("當沖佔成交量_%", ""))],
    ]
    if major_ok:
        chip_rows.extend(
            [
                [
                    "主力買賣超（張）",
                    _fmt_num(row.get("主力買賣超_張", ""), signed=True),
                ],
                ["主力佔成交量", _fmt_pct(row.get("主力佔成交量_%", ""))],
            ]
        )
    else:
        chip_rows.append(["主力", "未取得（主力_擷取狀態 ≠ ok）"])

    sections: list[str] = [
        f"## 籌碼數據（{stock_name} {stock_id}）",
        f"**資料日期：** {trade_date}  ",
        f"**資料來源：** `{stock_id}` CSV（系統自動產生，數字以 CSV 為準）",
        "",
        "### 價量",
        _md_table(
            ["項目", "數值"],
            [
                ["開盤價", _fmt_num(row.get("開盤價", ""))],
                ["最高價", _fmt_num(row.get("最高價", ""))],
                ["最低價", _fmt_num(row.get("最低價", ""))],
                ["收盤價", _fmt_num(row.get("收盤價", ""))],
                ["漲跌幅", _fmt_num(row.get("漲跌幅", ""), signed=True)],
                ["成交量（張）", _fmt_num(row.get("成交量_張", ""))],
            ],
        ),
        "",
        "### 籌碼面",
        _md_table(["項目", "數值"], chip_rows),
    ]

    return "\n".join(sections).strip() + "\n"


def merge_report_body(csv_path: Path, agy_body: str) -> str:
    row = load_csv_row(csv_path)
    if row is None:
        return agy_body.strip()
    chip_md = build_chip_tables_markdown(row)
    analysis = agy_body.strip()
    if not analysis:
        return chip_md
    return f"{chip_md}\n\n---\n\n{analysis}\n"
