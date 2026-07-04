#!/usr/bin/env bash
set -euo pipefail

PLIST_NAME="com.antigravity-agent.daily-stock.plist"
TARGET_PLIST="$HOME/Library/LaunchAgents/$PLIST_NAME"
WRAPPER_SCRIPT="$HOME/bin/run-antigravity-daily-stock.sh"

launchctl bootout "gui/$(id -u)/$PLIST_NAME" 2>/dev/null || true
rm -f "$TARGET_PLIST" "$WRAPPER_SCRIPT"

echo "已移除 launchd 排程與 wrapper：$PLIST_NAME"
