---
name: chat-ui
description: 啟動 PyQt6 聊天介面，透過 agy CLI 自動核准權限執行 agent 任務，或快速執行台股籌碼報表。
---

# Skill: Antigravity Chat UI

## Description
提供圖形化聊天視窗，會依關鍵字或 slash 指令路由到各 skill；未匹配時呼叫 `agy` CLI（**PTY 終端模式**）。

| 觸發方式 | Skill |
|----------|-------|
| `/stock` 或台股關鍵字 | tw-stock-report（兩階段報告） |
| `/url <網址>` 或網址檢查關鍵字 | url-checker |
| `/guardian` 或 CPU/程序關鍵字 | process-guardian |
| `/server [port]` 或 FastAPI 關鍵字 | auto-developer |
| `/journal [選項]` 或 The Journal 關鍵字 | podcast-summary（feed: journal） |
| `/pivot [選項]` 或 Pivot 關鍵字 | podcast-summary（feed: pivot） |
| 其他 | agy 通用 agent |

## Setup

```bash
uv sync --extra ui --extra podcast
```

## Command

```bash
uv run --extra ui --extra podcast python main.py chat
```

## Output（Podcast）
- 背景執行 `podcast-summary/process_episode.py`
- Journal → `reports/journal/`；Pivot → `reports/pivot/`
- 完成後聊天區顯示摘要正文；「開啟 Podcast PDF」按鈕
- 支援 `/journal force`、`/pivot index 1`、`/pivot podscripts` 等

## Validation
- 視窗可開啟；`/journal`、`/pivot` 可背景執行並顯示摘要
