#!/usr/bin/env python3
"""Fetch Taiwan stock chip / flow data from FinMind + Yahoo 主力進出, export CSV."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pandas as pd
import requests

FINMIND_DATA_URL = "https://api.finmindtrade.com/api/v4/data"
YAHOO_BROKER_URL = "https://tw.stock.yahoo.com/quote/{symbol}.TW/broker-trading"
YAHOO_BROKER_API = (
    "https://tw.stock.yahoo.com/_td-stock/api/resource/"
    "StockServices.brokerTrades;crumb=;symbol={symbol}.TW;date={iso_date}"
)
YAHOO_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
DEFAULT_WATCHLIST = Path(__file__).with_name("watchlist.txt")
SHARES_PER_LOT = 1000


class FinMindClient:
    def __init__(self, token: str = "") -> None:
        self.token = token.strip()
        self.session = requests.Session()
        if self.token:
            self.session.headers["Authorization"] = f"Bearer {self.token}"

    def fetch_dataset(
        self,
        dataset: str,
        *,
        stock_id: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> list[dict[str, Any]]:
        params: dict[str, str] = {"dataset": dataset}
        if stock_id:
            params["data_id"] = stock_id
        if start_date:
            params["start_date"] = start_date
        if end_date:
            params["end_date"] = end_date

        response = self.session.get(FINMIND_DATA_URL, params=params, timeout=60)
        response.raise_for_status()
        payload = response.json()
        if payload.get("status") != 200:
            raise RuntimeError(
                f"{dataset} 查詢失敗: {payload.get('msg', payload)}"
            )
        return payload.get("data") or []


def shares_to_lots(value: int | float | None) -> int | str:
    """Convert share count to lots (1 lot = 1000 shares), rounded to integer."""
    if value is None:
        return ""
    return int(round(float(value) / SHARES_PER_LOT))


def load_stock_ids(
    stocks_arg: str | None, watchlist_path: Path | None
) -> list[str]:
    if stocks_arg:
        return [s.strip() for s in stocks_arg.split(",") if s.strip()]

    path = watchlist_path or DEFAULT_WATCHLIST
    if not path.exists():
        raise FileNotFoundError(f"找不到 watchlist: {path}")

    stock_ids: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        stock_ids.append(line.split()[0])
    if not stock_ids:
        raise ValueError(f"watchlist 為空: {path}")
    return stock_ids


def fetch_trading_dates(
    client: FinMindClient,
    end_date: datetime.date,
    lookback_days: int = 90,
) -> list[str]:
    start_date = end_date - timedelta(days=lookback_days)
    rows = client.fetch_dataset(
        "TaiwanStockTradingDate",
        start_date=start_date.isoformat(),
        end_date=end_date.isoformat(),
    )
    return sorted(row["date"] for row in rows)


def resolve_trade_date(
    client: FinMindClient, requested_date: str | None
) -> tuple[str, str | None]:
    """Resolve to the latest Taiwan trading day on or before the reference date."""
    today = datetime.now().date()
    reference = (
        datetime.strptime(requested_date, "%Y-%m-%d").date()
        if requested_date
        else today
    )

    trading_dates = fetch_trading_dates(client, reference)
    if not trading_dates:
        trading_dates = fetch_trading_dates(client, today, lookback_days=180)

    if not trading_dates:
        fallback = (reference - timedelta(days=1)).isoformat()
        return fallback, f"無法取得台股交易日曆，暫用 {fallback}"

    eligible = [d for d in trading_dates if d <= reference.isoformat()]
    resolved = eligible[-1] if eligible else trading_dates[-1]

    if resolved == reference.isoformat():
        return resolved, None

    weekday_names = ["一", "二", "三", "四", "五", "六", "日"]
    ref_label = (
        f"指定日期 {requested_date}"
        if requested_date
        else (
            f"今日（{reference.isoformat()} 星期"
            f"{weekday_names[reference.weekday()]}）"
        )
    )
    note = f"{ref_label} 非台股交易日，已改用最近交易日 {resolved}"
    return resolved, note


def load_stock_names(client: FinMindClient) -> dict[str, str]:
    rows = client.fetch_dataset("TaiwanStockInfo")
    return {row["stock_id"]: row["stock_name"] for row in rows}


def pick_latest_row(rows: list[dict[str, Any]], trade_date: str) -> dict[str, Any]:
    if not rows:
        return {}
    exact = [row for row in rows if row.get("date") == trade_date]
    if exact:
        return exact[-1]
    return sorted(rows, key=lambda row: row.get("date", ""))[-1]


def calc_net(buy: int | float, sell: int | float) -> int:
    return int(buy or 0) - int(sell or 0)


def calc_dealer_net(row: dict[str, Any]) -> int:
    buy = (
        int(row.get("Dealer_buy") or 0)
        + int(row.get("Dealer_self_buy") or 0)
        + int(row.get("Dealer_Hedging_buy") or 0)
    )
    sell = (
        int(row.get("Dealer_sell") or 0)
        + int(row.get("Dealer_self_sell") or 0)
        + int(row.get("Dealer_Hedging_sell") or 0)
    )
    return buy - sell


def calc_foreign_net(row: dict[str, Any]) -> int:
    buy = int(row.get("Foreign_Investor_buy") or 0) + int(
        row.get("Foreign_Dealer_Self_buy") or 0
    )
    sell = int(row.get("Foreign_Investor_sell") or 0) + int(
        row.get("Foreign_Dealer_Self_sell") or 0
    )
    return buy - sell


class YahooMajorFlowClient:
    def __init__(self) -> None:
        self.session = requests.Session()
        self.session.headers["User-Agent"] = YAHOO_USER_AGENT

    def fetch_broker_html(self, stock_id: str) -> str:
        response = self.session.get(
            YAHOO_BROKER_URL.format(symbol=stock_id),
            timeout=60,
        )
        response.raise_for_status()
        return response.text

    def fetch_major_flow_for_date(
        self, stock_id: str, trade_date: str
    ) -> tuple[str, int, float]:
        iso_date = quote(f"{trade_date}T00:00:00+08:00", safe="")
        response = self.session.get(
            YAHOO_BROKER_API.format(symbol=stock_id, iso_date=iso_date),
            timeout=60,
        )
        response.raise_for_status()
        payload = response.json()
        rows = payload.get("list") or []
        if not rows:
            raise ValueError(f"Yahoo API 無 {trade_date} 主力資料")

        item = rows[0]
        resolved_date = str(item["date"]).split("T", 1)[0]
        if resolved_date != trade_date:
            raise ValueError(
                f"Yahoo API 日期不符（要求 {trade_date} / 回傳 {resolved_date}）"
            )

        net_lots = int(item["totalDifferenceVolK"])
        volume_rate_pct = round(float(item["tradeVolumeRate"]) * 100, 2)
        return resolved_date, net_lots, volume_rate_pct


def _extract_json_object(html: str, marker: str) -> dict[str, Any]:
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


def parse_yahoo_major_flow(html: str) -> tuple[str, int, float]:
    payload = _extract_json_object(html, '"brokerTrades":{"data":')
    trade_date = str(payload["date"]).split("T", 1)[0]
    net_lots = int(payload["totalDifferenceVolK"])
    volume_rate_pct = round(float(payload["tradeVolumeRate"]) * 100, 2)
    return trade_date, net_lots, volume_rate_pct


def attach_major_flow(
    row: dict[str, Any],
    yahoo: YahooMajorFlowClient,
) -> dict[str, Any]:
    stock_id = str(row["代碼"])
    csv_date = str(row.get("日期", "")).strip()
    row["主力買賣超_張"] = ""
    row["主力佔成交量_%"] = ""
    row["主力_擷取狀態"] = ""

    if not csv_date:
        row["主力_擷取狀態"] = "missing_trade_date"
        return row

    try:
        yahoo_date, net_lots, volume_rate_pct = yahoo.fetch_major_flow_for_date(
            stock_id, csv_date
        )
    except Exception as api_exc:
        try:
            yahoo_date, net_lots, volume_rate_pct = parse_yahoo_major_flow(
                yahoo.fetch_broker_html(stock_id)
            )
            if yahoo_date != csv_date:
                row["主力_擷取狀態"] = (
                    f"date_mismatch(csv={csv_date},yahoo={yahoo_date},api={api_exc})"
                )
                print(
                    f"{stock_id}: 主力日期不符（CSV {csv_date} / Yahoo {yahoo_date}），欄位留空",
                    file=sys.stderr,
                )
                return row
        except Exception as html_exc:
            row["主力_擷取狀態"] = f"fetch_failed:api={api_exc};html={html_exc}"
            print(f"ERROR: {stock_id} 主力進出擷取失敗：{api_exc}", file=sys.stderr)
            return row

    row["主力買賣超_張"] = net_lots
    row["主力佔成交量_%"] = volume_rate_pct
    row["主力_擷取狀態"] = "ok"
    print(
        f"{stock_id}: 主力買賣超 {net_lots} 張，佔成交量 {volume_rate_pct}%",
        file=sys.stderr,
    )
    return row


def build_stock_row(
    client: FinMindClient,
    stock_id: str,
    stock_name: str,
    trade_date: str,
    lookback_start: str,
) -> dict[str, Any]:
    price_row = pick_latest_row(
        client.fetch_dataset(
            "TaiwanStockPrice",
            stock_id=stock_id,
            start_date=lookback_start,
            end_date=trade_date,
        ),
        trade_date,
    )
    inst_row = pick_latest_row(
        client.fetch_dataset(
            "TaiwanStockInstitutionalInvestorsBuySellWide",
            stock_id=stock_id,
            start_date=lookback_start,
            end_date=trade_date,
        ),
        trade_date,
    )
    margin_row = pick_latest_row(
        client.fetch_dataset(
            "TaiwanStockMarginPurchaseShortSale",
            stock_id=stock_id,
            start_date=lookback_start,
            end_date=trade_date,
        ),
        trade_date,
    )
    sbl_row = pick_latest_row(
        client.fetch_dataset(
            "TaiwanDailyShortSaleBalances",
            stock_id=stock_id,
            start_date=lookback_start,
            end_date=trade_date,
        ),
        trade_date,
    )
    daytrade_row = pick_latest_row(
        client.fetch_dataset(
            "TaiwanStockDayTrading",
            stock_id=stock_id,
            start_date=lookback_start,
            end_date=trade_date,
        ),
        trade_date,
    )

    trading_volume = int(price_row.get("Trading_Volume") or 0)
    daytrade_volume = int(daytrade_row.get("Volume") or 0)
    margin_today = int(margin_row.get("MarginPurchaseTodayBalance") or 0)
    margin_yesterday = int(margin_row.get("MarginPurchaseYesterdayBalance") or 0)
    short_today = int(margin_row.get("ShortSaleTodayBalance") or 0)
    short_yesterday = int(margin_row.get("ShortSaleYesterdayBalance") or 0)

    actual_date = (
        price_row.get("date")
        or inst_row.get("date")
        or margin_row.get("date")
        or trade_date
    )

    daytrade_ratio = (
        round(daytrade_volume / trading_volume * 100, 2)
        if trading_volume > 0 and daytrade_volume > 0
        else ""
    )

    return {
        "代碼": stock_id,
        "名稱": stock_name or stock_id,
        "日期": actual_date,
        "開盤價": price_row.get("open", ""),
        "最高價": price_row.get("max", ""),
        "最低價": price_row.get("min", ""),
        "收盤價": price_row.get("close", ""),
        "成交量_張": shares_to_lots(trading_volume) if price_row else "",
        "漲跌幅": price_row.get("spread", ""),
        "外資買賣超_張": (
            shares_to_lots(calc_foreign_net(inst_row)) if inst_row else ""
        ),
        "投信買賣超_張": (
            shares_to_lots(
                calc_net(
                    inst_row.get("Investment_Trust_buy", 0),
                    inst_row.get("Investment_Trust_sell", 0),
                )
            )
            if inst_row
            else ""
        ),
        "自營商買賣超_張": (
            shares_to_lots(calc_dealer_net(inst_row)) if inst_row else ""
        ),
        "融資今日餘額_張": margin_today if margin_row else "",
        "融資增減_張": (margin_today - margin_yesterday) if margin_row else "",
        "融券今日餘額_張": short_today if margin_row else "",
        "融券增減_張": (short_today - short_yesterday) if margin_row else "",
        "借券賣出_張": (
            shares_to_lots(int(sbl_row.get("SBLShortSalesShortSales") or 0))
            if sbl_row
            else ""
        ),
        "券賣還券_張": (
            shares_to_lots(int(sbl_row.get("SBLShortSalesReturns") or 0))
            if sbl_row
            else ""
        ),
        "當沖成交量_張": shares_to_lots(daytrade_volume) if daytrade_row else "",
        "當沖買金額": int(daytrade_row.get("BuyAmount") or 0) if daytrade_row else "",
        "當沖賣金額": int(daytrade_row.get("SellAmount") or 0) if daytrade_row else "",
        "當沖佔成交量_%": daytrade_ratio,
    }


def stock_report_dir(trade_date: str) -> Path:
    path = Path.cwd() / "reports" / "stock" / trade_date
    path.mkdir(parents=True, exist_ok=True)
    return path


def stock_csv_path(trade_date: str, stock_id: str) -> Path:
    return stock_report_dir(trade_date) / f"tw_stock_{stock_id}.csv"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="抓取台股個股籌碼資料並輸出 CSV 表格"
    )
    parser.add_argument(
        "--stocks",
        help="股票代碼，逗號分隔（例如 2330,2454）。未指定則讀取 watchlist.txt",
    )
    parser.add_argument(
        "--date",
        help="交易日期 YYYY-MM-DD；未指定則使用最近交易日",
    )
    parser.add_argument(
        "--watchlist",
        type=Path,
        default=DEFAULT_WATCHLIST,
        help="自訂 watchlist 路徑",
    )
    parser.add_argument(
        "--skip-major",
        action="store_true",
        help="略過 Yahoo 主力進出（僅 FinMind 欄位）",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    token = os.environ.get("FINMIND_TOKEN", "").strip()

    try:
        stock_ids = load_stock_ids(args.stocks, args.watchlist)
        client = FinMindClient(token=token)
        trade_date, date_note = resolve_trade_date(client, args.date)
        lookback_start = (
            datetime.strptime(trade_date, "%Y-%m-%d").date() - timedelta(days=10)
        ).isoformat()
        stock_names = load_stock_names(client)
        yahoo = None if args.skip_major else YahooMajorFlowClient()

        rows: list[dict[str, Any]] = []
        for stock_id in stock_ids:
            row = build_stock_row(
                client,
                stock_id,
                stock_names.get(stock_id, ""),
                trade_date,
                lookback_start,
            )
            if yahoo is not None:
                row = attach_major_flow(row, yahoo)
            rows.append(row)

        output_dir = stock_report_dir(trade_date)
        output_paths: list[Path] = []
        for row in rows:
            stock_id = str(row["代碼"])
            csv_path = stock_csv_path(trade_date, stock_id)
            pd.DataFrame([row]).to_csv(csv_path, index=False, encoding="utf-8-sig")
            output_paths.append(csv_path)

        print(f"交易日期: {trade_date}")
        if date_note:
            print(date_note)
        print(f"輸出目錄: {output_dir.resolve()}")
        for csv_path in output_paths:
            print(f"輸出檔案: {csv_path.resolve()}")
        print(f"股票檔數: {len(rows)}")
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
