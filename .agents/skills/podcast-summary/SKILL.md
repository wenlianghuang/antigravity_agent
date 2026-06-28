---
name: podcast-summary
description: 通用 Podcast 摘要 skill（feeds.json 設定 RSS / Podscripts），本機 Whisper 轉錄、agy 繁中摘要、PDF。
---

# Skill: Podcast Summary（通用）

## Description
以 `feeds.json` 管理多個 Podcast feed，流程統一：

1. RSS 取得集數與音檔
2. 本機 Whisper 或 Podscripts 逐字稿
3. agy 繁中摘要
4. 輸出標準化 Markdown / PDF（含 `feed_id` metadata，供週報融合）

## 可用 Feed

| feed_id | 節目 | 輸出目錄 |
|---------|------|----------|
| `journal` | The Journal. (WSJ) | `reports/journal/` |
| `pivot` | Pivot (Kara Swisher & Scott Galloway) | `reports/pivot/` |

## Setup

```bash
uv sync --extra podcast
```

## Command

```bash
# 列出 feed
python3 .agents/skills/podcast-summary/process_episode.py --list-feeds

# Journal 最新一集
python3 .agents/skills/podcast-summary/process_episode.py --feed journal --latest

# Pivot 最新一集
python3 .agents/skills/podcast-summary/process_episode.py --feed pivot --latest

# 強制重跑、改用 Podscripts
python3 .agents/skills/podcast-summary/process_episode.py --feed pivot --latest --force --source podscripts
```

## 新增 Feed

編輯 `.agents/skills/podcast-summary/feeds.json`：

```json
"my-show": {
  "name": "Show Title",
  "rss_url": "https://...",
  "podscripts_slug": "slug-on-podscripts",
  "output_dir": "reports/my-show"
}
```

## 摘要 Markdown 格式

每份 `*_summary.md` 含統一 metadata：

- `feed_id`、`來源`、`標題`、`日期`
- 正文章節：`本集概要`、`重點整理`、`市場與投資觀點`、`值得後續關注`

## Chat UI

- `/journal` → `--feed journal --latest`
- `/pivot` → `--feed pivot --latest`

## Validation

- `--list-feeds` 列出 journal、pivot
- exit 0 且 `reports/{feed_id}/` 含 transcript、summary.md、summary.pdf
