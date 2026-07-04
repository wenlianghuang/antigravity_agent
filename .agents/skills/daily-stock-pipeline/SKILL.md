---
name: daily-stock-pipeline
description: 每日逐檔台股 pipeline（stock-report → report-gate），失敗即停止整批；支援 launchd 22:00 排程。
---

# Skill: Daily Stock Pipeline

## Description

依 `watchlist.txt` **逐檔獨立**執行：

1. `stock-report --stocks <代碼>`（只拉該檔 CSV）
2. `report-gate <代碼>`（agy 品質閉環）

任一步驟非 exit 0 → **立即停止**，不處理後續股號。

## Watchlist

預設：`.agents/skills/daily-stock-pipeline/watchlist.txt`

## Setup

```bash
uv sync --extra ui --extra stock
```

需 `FINMIND_TOKEN`、`agy`（或 `AGY_BIN`）。

## Command

```bash
# 預覽將處理的股號
python3 .agents/skills/daily-stock-pipeline/daily_stock_pipeline.py --dry-run

# 執行一次（launchd 用）
python3 .agents/skills/daily-stock-pipeline/daily_stock_pipeline.py --once

# 自訂 watchlist
python3 .agents/skills/daily-stock-pipeline/daily_stock_pipeline.py --once --watchlist path/to/list.txt
```

專案入口：

```bash
uv run --extra ui --extra stock python main.py daily-stock --once
```

## Launchd（每天 22:00 / 晚上 10:00）

```bash
bash launchd/install.sh
bash launchd/uninstall.sh   # 移除
```

日誌：`~/Library/Logs/antigravity-agent/daily-stock.log`  
Pipeline 紀錄：`reports/stock/.pipeline_logs/YYYY-MM-DD.log`

## Exit Codes

| Code | 意義 |
|------|------|
| 0 | 全部完成 |
| 1 | 某一檔 stock-report 或 report-gate 失敗（整批已停） |
| 2 | watchlist 問題 |
