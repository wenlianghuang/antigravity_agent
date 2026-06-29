---
name: tw-stock-report
description: 抓取台股個股籌碼面資料（收盤價、三大法人、融資融券、借券、當沖等）並輸出 CSV 表格。
---

# Skill: Taiwan Stock Chip Report

## Description
從 [FinMind](https://finmindtrade.com/) 拉取台股個股籌碼資料，整理成單一 CSV 表格。

涵蓋欄位：
- 收盤價、成交量、漲跌幅
- 外資 / 投信 / 自營商買賣超（單位：張）
- 融資、融券餘額與增減（單位：張）
- 借券賣出、券賣還券（單位：張）
- 當沖成交量與佔比

成交量與買賣超等原為「股」的欄位，會以 **1 張 = 1000 股** 換算並四捨五入為整數。

## Setup

```bash
uv sync --extra stock
```

或：

```bash
pip install -r .agents/skills/tw-stock-report/requirements.txt
```

可選：設定 `FINMIND_TOKEN` 可提高 API 請求上限（非必要）。

```bash
export FINMIND_TOKEN=""   # 選填
```

## Command

預設讀取 `watchlist.txt`（台積電 2330、聯發科 2454）：

```bash
python3 .agents/skills/tw-stock-report/fetch_chip_report.py
```

指定股票與輸出路徑：

```bash
python3 .agents/skills/tw-stock-report/fetch_chip_report.py \
  --stocks 2330,2454 \
  --date 2025-06-27 \
  --output reports/my_chip.csv
```

### 三階段流程（PoC：主力進出）

1. **Stage 1**：FinMind API → `tw_chip_{date}.csv`
2. **Stage 2**：Yahoo 股市 SSR（`broker-trading` 頁內嵌 JSON）補齊主力欄位
3. **Stage 3**：agy 讀取補完後的 CSV 做深度分析（chat UI 背景執行）

PoC 範例（單檔 2409）：

```bash
python3 .agents/skills/tw-stock-report/fetch_chip_report.py \
  --stocks 2409 \
  --enrich-major

# 或對既有 CSV 單獨補主力欄位
python3 .agents/skills/tw-stock-report/enrich_major_flow.py \
  --csv reports/tw_chip_2026-06-26.csv \
  --stocks 2409
```

`--enrich-major` 會追加欄位：

| 欄位 | 說明 |
|------|------|
| 主力買賣超_張 | 買超前15 − 賣超前15 |
| 主力買超_張 / 主力賣超_張 | 分項 |
| 主力佔成交量_% | 主力買賣超佔當日成交量 |
| 主力_資料日期 | Yahoo 資料日期（須與 CSV 日期一致） |
| 主力_擷取狀態 | `ok` / `validation_failed` / `date_mismatch` 等 |
| 主力_外資驗證 | 與 Yahoo 法人頁外資買賣超交叉驗證 |

chat UI 的 `/stock` 已預設帶 `--enrich-major`。

## Output
- 預設輸出：`./reports/tw_chip_{日期}.csv`（UTF-8 BOM，Excel 可直接開啟）
- 一行一檔股票

## Watchlist
編輯 `.agents/skills/tw-stock-report/watchlist.txt`，一行一個股票代碼。

## Notes
| 項目 | 說明 |
|------|------|
| 資料源 | FinMind REST API |
| 單位 | 股數欄位換算為張（÷1000，四捨五入）；融資融券餘額本身即為張 |
| 更新時間 | 股價 ~17:30；法人/融資券 ~21:00；當沖 ~21:30；**主力進出（Yahoo 分點）~21:30** |
| 主力日期 | 盤後若 FinMind 交易日已進今日但 Yahoo 主力仍停在上個交易日，enrich 會標 `date_mismatch` 並留空主力欄位 |
| 非交易日 | 週末或國定假日會自動改用最近一個台股交易日（含未指定 `--date` 或指定到假日） |

## Validation
- 腳本 exit 0 且印出 CSV 路徑
- CSV 含所有 watchlist 股票各一行
