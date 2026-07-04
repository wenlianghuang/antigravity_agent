#!/usr/bin/env python3
"""Daily stock pipeline: per-stock stock-report → report-gate (fail-fast)."""

from __future__ import annotations

import argparse
import subprocess
import sys
from datetime import datetime
from pathlib import Path

DEFAULT_WATCHLIST = Path(__file__).with_name("watchlist.txt")
EXIT_OK = 0
EXIT_STEP_FAILED = 1
EXIT_WATCHLIST_EMPTY = 2


def project_root() -> Path:
    return Path(__file__).resolve().parents[3]


def load_stock_ids(watchlist_path: Path) -> list[str]:
    if not watchlist_path.exists():
        raise FileNotFoundError(f"找不到 watchlist: {watchlist_path}")

    stock_ids: list[str] = []
    for line in watchlist_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        stock_ids.append(line.split()[0])

    if not stock_ids:
        raise ValueError(f"watchlist 為空: {watchlist_path}")
    return stock_ids


def pipeline_log_dir() -> Path:
    path = project_root() / "reports" / "stock" / ".pipeline_logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def log_line(message: str, *, log_path: Path | None = None) -> None:
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    text = f"[{stamp}] {message}"
    print(text, flush=True)
    if log_path is not None:
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write(text + "\n")


def run_script(script: Path, args: list[str]) -> int:
    result = subprocess.run(
        [sys.executable, str(script), *args],
        cwd=project_root(),
    )
    return int(result.returncode)


def run_pipeline(
    stock_ids: list[str],
    *,
    log_path: Path,
    skip_pdf: bool = False,
) -> int:
    root = project_root()
    stock_script = root / ".agents" / "skills" / "tw-stock-report" / "fetch_chip_report.py"
    gate_script = root / ".agents" / "skills" / "report-gate" / "report_gate.py"

    log_line(f"開始每日 pipeline，共 {len(stock_ids)} 檔：{', '.join(stock_ids)}", log_path=log_path)

    for index, stock_id in enumerate(stock_ids, start=1):
        log_line(f"[{index}/{len(stock_ids)}] === {stock_id}：拉取籌碼 CSV ===", log_path=log_path)
        code = run_script(stock_script, ["--stocks", stock_id])
        if code != 0:
            log_line(
                f"[{index}/{len(stock_ids)}] {stock_id} stock-report 失敗（exit {code}），整批停止",
                log_path=log_path,
            )
            return EXIT_STEP_FAILED

        gate_args = [stock_id]
        if skip_pdf:
            gate_args.append("--skip-pdf")

        log_line(f"[{index}/{len(stock_ids)}] === {stock_id}：Report Gate ===", log_path=log_path)
        code = run_script(gate_script, gate_args)
        if code != 0:
            log_line(
                f"[{index}/{len(stock_ids)}] {stock_id} report-gate 失敗（exit {code}），整批停止",
                log_path=log_path,
            )
            return EXIT_STEP_FAILED

        log_line(f"[{index}/{len(stock_ids)}] {stock_id} 完成", log_path=log_path)

    log_line("全部股票處理完成", log_path=log_path)
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="每日台股 pipeline：逐檔 stock-report → report-gate（失敗即停止整批）",
    )
    parser.add_argument(
        "--watchlist",
        type=Path,
        default=DEFAULT_WATCHLIST,
        help=f"股號清單路徑（預設 {DEFAULT_WATCHLIST.name}）",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="執行一次後結束（給 launchd 使用）",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只列出將處理的股號，不執行",
    )
    parser.add_argument(
        "--skip-pdf",
        action="store_true",
        help="report-gate 略過 PDF 產生",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    watchlist_path = args.watchlist.expanduser().resolve()

    try:
        stock_ids = load_stock_ids(watchlist_path)
    except (FileNotFoundError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return EXIT_WATCHLIST_EMPTY

    if args.dry_run:
        print(f"watchlist: {watchlist_path}")
        print(f"將處理 {len(stock_ids)} 檔（逐檔獨立，失敗即停）：")
        for stock_id in stock_ids:
            print(f"  - {stock_id}")
        return EXIT_OK

    if not args.once:
        print("提示：常駐排程請用 launchd；本腳本請加 --once", file=sys.stderr)

    log_path = pipeline_log_dir() / f"{datetime.now():%Y-%m-%d}.log"
    return run_pipeline(stock_ids, log_path=log_path, skip_pdf=args.skip_pdf)


if __name__ == "__main__":
    raise SystemExit(main())
