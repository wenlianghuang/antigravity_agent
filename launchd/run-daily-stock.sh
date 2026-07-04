#!/usr/bin/env bash
# 由 install.sh 安裝到 ~/bin/run-antigravity-daily-stock.sh
set -euo pipefail

PROJECT_DIR="__PROJECT_DIR__"
PIPELINE=".agents/skills/daily-stock-pipeline/daily_stock_pipeline.py"

if [[ ! -d "$PROJECT_DIR" ]]; then
	echo "專案目錄不存在：$PROJECT_DIR" >&2
	exit 78
fi

cd "$PROJECT_DIR"

if ! command -v uv >/dev/null 2>&1; then
	echo "找不到 uv 指令" >&2
	exit 78
fi

exec uv run --extra ui --extra stock python "$PIPELINE" --once
