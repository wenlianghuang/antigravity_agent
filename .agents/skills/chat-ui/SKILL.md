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
| 其他 | agy 通用 agent |

台股籌碼採**策略 B（兩階段報告）**：

1. **前景**：執行 `tw-stock-report` 產生 CSV，聊天區顯示本機摘要，並**立即**寫入 baseline `*_summary.md` / `*_summary.pdf`（版本 `baseline`）。
2. **背景**：`agy` 讀取 CSV 深度分析，**完整報告必須輸出到 stdout**；完成後覆寫為深度版（`版本: deep`）。失敗時保留 baseline，並寫入 `reports/bg_agy_{job_id}.raw.log`。

agy 輸出會自動清理 ANSI 控制碼與「工作摘要」尾段。

## Setup

```bash
uv sync --extra ui
```

或：

```bash
pip install -r ui/requirements.txt
```

需已安裝並登入 [Antigravity CLI](https://antigravity.google/)（`agy` 指令可用）。

## Command

```bash
python3 ui/chat_app.py
```

或使用專案入口：

```bash
uv run --extra ui python main.py chat
```

## Environment

| 變數 | 說明 |
|------|------|
| `AGY_BIN` | 自訂 agy 執行檔路徑（選填） |
| `AGY_UI_TIMEOUT_MS` | 前景 agy 步驟 UI 逾時（預設 120000 ms；背景任務不受此限制） |
| `FINMIND_TOKEN` | tw-stock-report 選填 token |

## Output（台股籌碼）
- CSV：`reports/tw_chip_{日期}.csv`
- 即時 baseline：`reports/tw_chip_{日期}_summary.md`、`.pdf`（`版本: baseline`）
- 背景完成後覆寫為深度版（`版本: deep`，含耗時與 job_id）

## Validation
- 視窗可開啟並輸入訊息
- 「幫我更新台股籌碼」應產生 CSV + baseline 報告，且可馬上送出新問題
- 背景 agy 完成後應覆寫深度版並通知耗時
- agy 失敗時 baseline 報告仍保留
- 一般問題應呼叫 `agy -p` 並在聊天區顯示輸出
