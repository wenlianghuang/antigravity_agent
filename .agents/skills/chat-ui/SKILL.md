---
name: chat-ui
description: 啟動 PyQt6 聊天介面，透過 agy CLI 自動核准權限執行 agent 任務，或快速執行台股籌碼報表。
---

# Skill: Antigravity Chat UI

## Description
提供圖形化聊天視窗，會依關鍵字或 slash 指令路由到各 skill；未匹配時呼叫 `agy` CLI（**PTY 終端模式**）。

| 觸發方式 | Skill |
|----------|-------|
| `/stock [代碼] [日期]` 或台股關鍵字 | tw-stock-report（單檔：籌碼+新聞+情境推演；多檔：各別 agy 報告） |
| `/gate <代碼>` 或報告品質關鍵字 | report-gate（agy 產報 + 驗證閉環，需先有 CSV） |
| `/url <網址>` 或網址檢查關鍵字 | url-checker |
| `/guardian` 或 CPU/程序關鍵字 | process-guardian |
| `/server [port]` 或 FastAPI 關鍵字 | auto-developer |
| `/journal [選項]` 或 The Journal 關鍵字 | podcast-summary（feed: journal） |
| `/pivot [選項]` 或 Pivot 關鍵字 | podcast-summary（feed: pivot） |
| `/tech [選項]` 或美股科技／那斯達克關鍵字 | us-tech-news（RSS → agy 市場日報） |
| 其他 | agy 通用 agent |

## Setup

```bash
uv sync --extra ui --extra podcast --extra tech
```

## Command

```bash
uv run --extra ui --extra podcast --extra tech python main.py chat
```

## Output（台股籌碼）
- 執行 `tw-stock-report/fetch_chip_report.py` → `reports/stock/{日期}/tw_stock_{代碼}.csv`（快照）+ `_history.csv`（近 N 日）
- 聊天區僅顯示**簡短狀態**（股名、日期、檔案路徑），不列出籌碼數字
- 背景 agy 完成後顯示 `.md` / `.pdf` 路徑

## Output（Podcast）
- 背景執行 `podcast-summary/process_episode.py`
- Journal → `reports/journal/`；Pivot → `reports/pivot/`
- 完成後聊天區顯示**簡短預覽**（標題 + 概要）與檔案路徑；「開啟 Podcast PDF」按鈕
- 支援 `/journal force`、`/pivot index 1`、`/pivot podscripts` 等

## Output（美股科技）
- 背景執行 `us-tech-news/process_report.py`
- 輸出 → `reports/us-tech/`
- 完成後顯示簡短預覽與檔案路徑；「開啟 Podcast PDF」按鈕（共用）
- 支援 `/tech force`、`/tech hours 72`

## Output（通用 agy）
- 短回覆（≤500 字）完整顯示於聊天區
- 長回覆自動截斷，並提示查閱 Markdown / PDF 檔案（若輸出中有路徑）

## Validation
- 視窗可開啟；`/journal`、`/pivot` 可背景執行並顯示簡短預覽與檔案路徑
