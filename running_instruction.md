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

/ gate 2409
單檔 Report Gate：agy 產深度股報 → 規則驗證 → 不合格自動修正（最多 3 輪）

/ gate 2409 2026-07-02
指定交易日 CSV 跑 Report Gate

/ gate 2409 validate-only
只驗證既有 .md，不呼叫 agy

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

# 每日自動 pipeline（22:00 / 晚上 10:00 launchd）

股號清單：`.agents/skills/daily-stock-pipeline/watchlist.txt`  
流程：逐檔 `stock-report` → `report-gate`（失敗即停止整批）

```bash
# 預覽股號
uv run --extra ui --extra stock python main.py daily-stock --dry-run

# 手動跑一次
uv run --extra ui --extra stock python main.py daily-stock --once

# 安裝每天 22:00 排程
bash launchd/install.sh
```

---

# CLI（不加 Chat UI）

```bash
# 個股籌碼 CSV（輸出 reports/stock/{交易日}/tw_stock_{代碼}.csv + _history.csv）
uv run --extra stock python main.py stock-report --stocks 2409
uv run --extra stock python main.py stock-report --stocks 2409 --date 2026-07-02
uv run --extra stock python main.py stock-report --stocks 2409 --lookback-days 10
uv run --extra stock python main.py stock-report --stocks 2330,2454
uv run --extra stock python main.py stock-report --stocks 2409 --skip-major
uv run --extra stock python main.py stock-report
# 最後一行：未指定 --stocks 時讀 .agents/skills/tw-stock-report/watchlist.txt

# Daily stock pipeline（逐檔 stock → gate）
uv run --extra ui --extra stock python main.py daily-stock --dry-run
uv run --extra ui --extra stock python main.py daily-stock --once

# Report Gate（需先有 CSV）
uv run --extra ui --extra stock python main.py report-gate -- 2409
uv run --extra ui --extra stock python main.py report-gate -- 2409 --date 2026-07-02
uv run --extra ui --extra stock python main.py report-gate -- 2409 --validate-only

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
- `reports/stock/{交易日}/tw_stock_{代碼}.csv`（當日快照 + 區間摘要）
- `reports/stock/{交易日}/tw_stock_{代碼}_history.csv`（近 N 日逐日明細，預設 5 日）
- `reports/stock/{交易日}/tw_stock_{代碼}.md`、`.pdf`（前段：當日/區間/歷史籌碼表格；後段：agy 文字分析 + 新聞表格）
- `reports/stock/{交易日}/tw_stock_{代碼}.gate.log`（Report Gate 每輪驗證紀錄）
- `reports/stock/{交易日}/tw_stock_{代碼}.gate.rounds/`（各輪 prompt / 正文 / 驗證，含 `index.md` 比較索引）
- `reports/stock/.pipeline_logs/YYYY-MM-DD.log`（daily-stock pipeline 紀錄）
- `reports/journal/`、`reports/pivot/`、`reports/us-tech/`（其他 skill）
