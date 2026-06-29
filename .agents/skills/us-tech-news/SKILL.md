---
name: us-tech-news
description: 免費 RSS 彙整美股科技、那斯達克與費城半導體新聞，agy 繁中市場日報、Markdown / PDF。
---

# Skill: US Tech News（美股科技市場日報）

## Description

以免費 RSS（無 API Key）彙整近 48 小時科技與市場新聞，並抓取那斯達克（`^IXIC`）、費城半導體（`^SOX`）指數快照，再交給 agy 產出繁體中文市場日報。

流程：

1. 多來源 RSS 抓取與去重
2. Yahoo Finance 公開端點取得指數快照（無 API Key）
3. agy 分析並自我檢查修正
4. 輸出 Markdown / PDF

## Setup

```bash
uv sync --extra tech
```

## Command

```bash
# 產生今日市場日報
python3 .agents/skills/us-tech-news/process_report.py

# 強制重新產生
python3 .agents/skills/us-tech-news/process_report.py --force

# 只抓 RSS 與指數，不跑 agy
python3 .agents/skills/us-tech-news/process_report.py --skip-summary

# 指定回溯 72 小時
python3 .agents/skills/us-tech-news/process_report.py --hours 72
```

## RSS 來源

編輯 `.agents/skills/us-tech-news/feeds.json` 可增刪 feed 或調整 `lookback_hours`。

預設含：Google News（Nasdaq / SOX / 半導體 / 大型科技）、CNBC Technology、TechCrunch、The Verge、Ars Technica、Yahoo Finance、MarketWatch。

## 輸出

目錄：`reports/us-tech/`

| 檔案 | 說明 |
|------|------|
| `YYYY-MM-DD_raw.json` | 結構化原始資料 |
| `YYYY-MM-DD_raw.txt` | agy 讀取用純文字 |
| `YYYY-MM-DD_summary.md` | 繁中市場日報 |
| `YYYY-MM-DD_summary.pdf` | PDF 版 |

## Chat UI

- `/tech` → 背景執行今日市場日報
- `/tech force` → 強制重跑

也可用自然語言，例如：「美股科技新聞日報」「那斯達克半導體新聞摘要」。

## Validation

- exit 0 且 `reports/us-tech/` 含 `*_summary.md`
- agy 未安裝時應明確報錯
