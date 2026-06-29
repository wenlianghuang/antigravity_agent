#!/usr/bin/env python3
"""Enrich tw_chip CSV with Yahoo Finance 主力進出 (broker-trades SSR data)."""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import requests

YAHOO_BROKER_URL = "https://tw.stock.yahoo.com/quote/{symbol}.TW/broker-trading"
YAHOO_INST_URL = "https://tw.stock.yahoo.com/quote/{symbol}.TW/institutional-trading"
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

MAJOR_COLUMNS = [
    "主力買賣超_張",
    "主力買超_張",
    "主力賣超_張",
    "主力佔成交量_%",
    "主力_資料日期",
    "主力_擷取狀態",
    "主力_外資驗證",
]

FOREIGN_TOLERANCE_LOTS = 5
FOREIGN_TOLERANCE_RATIO = 0.02


@dataclass
class MajorFlowSnapshot:
    stock_id: str
    trade_date: str
    net_lots: int
    buy_lots: int
    sell_lots: int
    volume_rate_pct: float
    foreign_diff_lots: int | None
    foreign_check: str
    status: str


class YahooChipFetcher:
    def __init__(self) -> None:
        self.session = requests.Session()
        self.session.headers["User-Agent"] = USER_AGENT

    def fetch_html(self, url: str) -> str:
        response = self.session.get(url, timeout=60)
        response.raise_for_status()
        return response.text


def _extract_json_object(html: str, marker: str) -> dict:
    idx = html.find(marker)
    if idx < 0:
        raise ValueError(f"找不到 {marker!r}")

    start = idx + len(marker)
    if start >= len(html) or html[start] != "{":
        raise ValueError(f"{marker!r} 後方不是 JSON 物件")

    depth = 0
    in_string = False
    escape = False
    end = start
    for pos in range(start, len(html)):
        ch = html[pos]
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue

        if ch == '"':
            in_string = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                end = pos + 1
                break

    if depth != 0:
        raise ValueError(f"無法解析 {marker!r} 的 JSON 物件")

    return json.loads(html[start:end])


def parse_broker_trades(html: str) -> dict:
    payload = _extract_json_object(html, '"brokerTrades":{"data":')
    required = (
        "date",
        "totalDifferenceVolK",
        "totalOverbuyVolK",
        "totalOversellVolK",
        "tradeVolumeRate",
    )
    missing = [key for key in required if key not in payload]
    if missing:
        raise ValueError(f"brokerTrades 缺少欄位：{', '.join(missing)}")
    return payload


def parse_foreign_diff_for_date(html: str, trade_date: str) -> int | None:
    pattern = (
        r'\{"changePercent":[^}]*,"date":"'
        + re.escape(trade_date)
        + r'T[^"]*"[^}]*"foreignDiffVolK":(-?\d+)'
    )
    match = re.search(pattern, html)
    if not match:
        return None
    return int(match.group(1))


def normalize_trade_date(raw: str) -> str:
    return raw.split("T", 1)[0]


def foreign_values_close(csv_foreign: int, yahoo_foreign: int) -> bool:
    diff = abs(csv_foreign - yahoo_foreign)
    if diff <= FOREIGN_TOLERANCE_LOTS:
        return True
    baseline = max(abs(yahoo_foreign), abs(csv_foreign), 1)
    return diff / baseline <= FOREIGN_TOLERANCE_RATIO


def fetch_major_flow(
    fetcher: YahooChipFetcher,
    stock_id: str,
    csv_trade_date: str,
    csv_foreign_lots: int | None,
) -> MajorFlowSnapshot:
    broker_html = fetcher.fetch_html(YAHOO_BROKER_URL.format(symbol=stock_id))
    broker = parse_broker_trades(broker_html)

    trade_date = normalize_trade_date(str(broker["date"]))
    net_lots = int(broker["totalDifferenceVolK"])
    buy_lots = int(broker["totalOverbuyVolK"])
    sell_lots = -abs(int(broker["totalOversellVolK"]))
    volume_rate_pct = round(float(broker["tradeVolumeRate"]) * 100, 2)

    foreign_check = "skipped"
    foreign_diff: int | None = None

    if csv_foreign_lots is not None and trade_date == csv_trade_date:
        inst_html = fetcher.fetch_html(YAHOO_INST_URL.format(symbol=stock_id))
        foreign_diff = parse_foreign_diff_for_date(inst_html, trade_date)
        if foreign_diff is None:
            foreign_check = "yahoo_missing"
        elif foreign_values_close(csv_foreign_lots, foreign_diff):
            foreign_check = "ok"
        else:
            foreign_check = (
                f"mismatch(csv={csv_foreign_lots},yahoo={foreign_diff})"
            )

    if trade_date != csv_trade_date:
        status = f"date_mismatch(csv={csv_trade_date},yahoo={trade_date})"
    elif foreign_check.startswith("mismatch"):
        status = "validation_failed"
    elif foreign_check == "yahoo_missing":
        status = "ok_no_foreign_check"
    else:
        status = "ok"

    return MajorFlowSnapshot(
        stock_id=stock_id,
        trade_date=trade_date,
        net_lots=net_lots,
        buy_lots=buy_lots,
        sell_lots=sell_lots,
        volume_rate_pct=volume_rate_pct,
        foreign_diff_lots=foreign_diff,
        foreign_check=foreign_check,
        status=status,
    )


def _parse_int_cell(value: object) -> int | None:
    if value is None or value == "":
        return None
    if pd.isna(value):
        return None
    return int(value)


def enrich_csv(csv_path: Path, stock_ids: list[str] | None = None) -> Path:
    df = pd.read_csv(csv_path, encoding="utf-8-sig")
    if df.empty:
        raise ValueError(f"CSV 為空：{csv_path}")

    for column in MAJOR_COLUMNS:
        if column not in df.columns:
            df[column] = ""
        df[column] = df[column].astype("object")

    targets = stock_ids or [str(code).strip() for code in df["代碼"].tolist()]
    fetcher = YahooChipFetcher()

    for stock_id in targets:
        mask = df["代碼"].astype(str) == stock_id
        if not mask.any():
            print(f"WARN: CSV 找不到 {stock_id}，略過", file=sys.stderr)
            continue

        row = df.loc[mask].iloc[0]
        csv_trade_date = str(row.get("日期", "")).strip()
        csv_foreign = _parse_int_cell(row.get("外資買賣超_張"))

        try:
            snapshot = fetch_major_flow(
                fetcher,
                stock_id,
                csv_trade_date,
                csv_foreign,
            )
        except Exception as exc:
            print(f"ERROR: {stock_id} 主力進出擷取失敗：{exc}", file=sys.stderr)
            for column, value in {
                "主力_擷取狀態": f"fetch_failed:{exc}",
                "主力_外資驗證": "skipped",
            }.items():
                df.loc[mask, column] = value
            continue

        write_values = {
            "主力買賣超_張": snapshot.net_lots,
            "主力買超_張": snapshot.buy_lots,
            "主力賣超_張": snapshot.sell_lots,
            "主力佔成交量_%": snapshot.volume_rate_pct,
            "主力_資料日期": snapshot.trade_date,
            "主力_擷取狀態": snapshot.status,
            "主力_外資驗證": snapshot.foreign_check,
        }
        if snapshot.status not in {"ok", "ok_no_foreign_check"}:
            for key in ("主力買賣超_張", "主力買超_張", "主力賣超_張", "主力佔成交量_%"):
                write_values[key] = ""

        for column, value in write_values.items():
            df.loc[mask, column] = value

        print(
            f"{stock_id}: 主力買賣超 {snapshot.net_lots} 張，"
            f"佔成交量 {snapshot.volume_rate_pct}%，"
            f"狀態 {snapshot.status}，外資驗證 {snapshot.foreign_check}",
            file=sys.stderr,
        )
        if snapshot.status.startswith("date_mismatch"):
            print(
                f"提示：{stock_id} 主力分點通常於盤後 ~21:30 更新；"
                f"若 FinMind 已用較新交易日而 Yahoo 尚未更新，"
                f"請以 --date {snapshot.trade_date} 重跑或稍後再 enrich。",
                file=sys.stderr,
            )

    df.to_csv(csv_path, index=False, encoding="utf-8-sig")
    return csv_path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="從 Yahoo 股市 SSR 補齊 CSV 的主力進出欄位（PoC）"
    )
    parser.add_argument(
        "--csv",
        type=Path,
        required=True,
        help="tw_chip_*.csv 路徑（會原地更新）",
    )
    parser.add_argument(
        "--stocks",
        help="只處理指定代碼（逗號分隔）；未指定則處理 CSV 內全部",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    stock_ids = (
        [item.strip() for item in args.stocks.split(",") if item.strip()]
        if args.stocks
        else None
    )

    try:
        output = enrich_csv(args.csv.resolve(), stock_ids)
        print(f"已更新：{output}")
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
