# 啟動 Chat UI

```bash
uv sync --extra ui --extra stock --extra podcast --extra tech
uv run --extra ui --extra stock --extra podcast --extra tech python main.py chat
```

---

# Slash 指令範例

/ stock
幫我更新台股籌碼報表

/ stock 2409
單檔模式：最新交易日籌碼 + Yahoo 新聞；agy 產出籌碼＋新聞＋次日情境推演

/ stock 2409 2026-06-26
單檔 + 指定日期（若非交易日會自動改用最近交易日）

/ stock
多檔 watchlist 比較模式（2330、2454 等；不含單檔新聞抓取）

/ stock 2409 2026-06-26 skip-major
略過 Yahoo 主力（只抓 FinMind 欄位）

/ url https://example.com
檢查網址 https://google.com 是否正常

/ guardian
掃描高 CPU 程序

/ server 9000
啟動 FastAPI 伺服器

/ journal
The Journal. 繁中摘要（背景：Whisper → agy → PDF）

/ journal force
強制重新處理 Journal 最新一集

/ pivot
Pivot 繁中摘要（背景執行）

/ pivot force
強制重新處理 Pivot 最新一集

/ pivot podscripts
Pivot 改用 Podscripts 逐字稿，跳過 Whisper

/ tech
美股科技市場日報（背景：RSS → agy → PDF）

/ tech force
強制重新產生今日市場日報

---

# CLI（不加 Chat UI）

```bash
# 列出 feed
uv run --extra podcast python main.py podcast --list-feeds

# Journal 最新一集
uv run --extra podcast python main.py podcast --feed journal --latest

# Pivot 最新一集
uv run --extra podcast python main.py podcast --feed pivot --latest

# 美股科技市場日報
uv run --extra tech python main.py tech-news

# 強制重跑
uv run --extra tech python main.py tech-news -- --force
```

輸出目錄：
- `reports/stock/{交易日}/tw_stock_{代碼}.csv`（籌碼資料）
- `reports/stock/{交易日}/tw_stock_{代碼}.md`、`.pdf`（agy 分析，chat UI 背景產生）
- `reports/journal/`、`reports/pivot/`、`reports/us-tech/`（其他 skill）
