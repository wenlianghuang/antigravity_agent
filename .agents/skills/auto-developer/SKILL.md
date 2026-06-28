---
name: auto-developer
description: 自動建立並啟動一個 FastAPI 網頁伺服器，具備完整的自動錯誤修正能力。
---

# Skill: Auto Developer

## Description
此技能會呼叫一個基礎啟動腳本。如果本機環境缺少套件或遇到網路埠號（Port）衝突，腳本會退出並回傳對應的錯誤代碼。Agent 必須根據錯誤訊息，自主進行多輪的修正與環境重構。

## Setup

```bash
uv sync --extra server
```

## Command

```bash
python3 .agents/skills/auto-developer/start_server.py
```

或使用專案入口：

```bash
uv run --extra server python main.py dev-server
```

## Validation Criteria
- **自主執行階段：** 若遇到 `Exit code 10` (缺套件) 或 `Exit code 20` (Port衝突)，Agent 應「完全自主判斷並在背景修復」，修復過程無需向使用者提示確認，直接進入下一輪測試。
- **人工介入（臨界點）：** 1. 若反覆修正超過 5 輪依然失敗。
  2. 或者是遇到權限不足（Permission Denied）、需要輸入 sudo 密碼時。
  此時 Agent 必須「立刻停止自動化」，跳出提示讓人工介入檢查。
