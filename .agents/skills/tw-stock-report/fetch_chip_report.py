#!/usr/bin/env python3
"""Fetch Taiwan stock chip / flow data from FinMind and export a summary table."""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import requests

FINMIND_DATA_URL = "https://api.finmindtrade.com/api/v4/data"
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


def default_output_path(trade_date: str) -> Path:
    reports_dir = Path.cwd() / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    return reports_dir / f"tw_chip_{trade_date}.csv"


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
        "--output",
        help="輸出 CSV 路徑；未指定則寫入 ./reports/tw_chip_{date}.csv",
    )
    parser.add_argument(
        "--watchlist",
        type=Path,
        default=DEFAULT_WATCHLIST,
        help="自訂 watchlist 路徑",
    )
    parser.add_argument(
        "--enrich-major",
        action="store_true",
        help="CSV 產出後從 Yahoo 股市補齊主力進出欄位（PoC）",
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

        rows = [
            build_stock_row(
                client,
                stock_id,
                stock_names.get(stock_id, ""),
                trade_date,
                lookback_start,
            )
            for stock_id in stock_ids
        ]

        df = pd.DataFrame(rows)
        output_path = Path(args.output) if args.output else default_output_path(trade_date)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(output_path, index=False, encoding="utf-8-sig")

        print(f"交易日期: {trade_date}")
        if date_note:
            print(date_note)
        print(f"輸出檔案: {output_path.resolve()}")
        print(f"股票檔數: {len(rows)}")

        if args.enrich_major:
            skill_dir = Path(__file__).resolve().parent
            if str(skill_dir) not in sys.path:
                sys.path.insert(0, str(skill_dir))
            from enrich_major_flow import enrich_csv

            enrich_csv(output_path, stock_ids)
            df = pd.read_csv(output_path, encoding="utf-8-sig")
            print("已補齊 Yahoo 主力進出欄位")

        print(df.to_string(index=False))
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
