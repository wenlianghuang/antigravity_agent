#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PLIST_NAME="com.antigravity-agent.daily-stock.plist"
SOURCE_PLIST="$PROJECT_DIR/launchd/$PLIST_NAME"
TARGET_DIR="$HOME/Library/LaunchAgents"
TARGET_PLIST="$TARGET_DIR/$PLIST_NAME"
WRAPPER_SCRIPT="$HOME/bin/run-antigravity-daily-stock.sh"
LOG_DIR="$HOME/Library/Logs/antigravity-agent"
SOURCE_WRAPPER="$PROJECT_DIR/launchd/run-daily-stock.sh"

mkdir -p "$HOME/bin" "$LOG_DIR" "$TARGET_DIR"

sed "s|__PROJECT_DIR__|$PROJECT_DIR|g" "$SOURCE_WRAPPER" > "$WRAPPER_SCRIPT"
chmod +x "$WRAPPER_SCRIPT"

sed \
	-e "s|__WRAPPER_SCRIPT__|$WRAPPER_SCRIPT|g" \
	-e "s|__LOG_DIR__|$LOG_DIR|g" \
	"$SOURCE_PLIST" > "$TARGET_PLIST"

/usr/bin/python3 - <<'PY'
import re
from pathlib import Path

plist = Path.home() / "Library/LaunchAgents/com.antigravity-agent.daily-stock.plist"
text = plist.read_text()
text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
plist.write_text(text)
PY

plutil -lint "$TARGET_PLIST" >/dev/null

launchctl bootout "gui/$(id -u)/$PLIST_NAME" 2>/dev/null || true
for _ in 1 2 3 4 5; do
	if ! launchctl print "gui/$(id -u)/$PLIST_NAME" >/dev/null 2>&1; then
		break
	fi
	sleep 0.5
	launchctl bootout "gui/$(id -u)/$PLIST_NAME" 2>/dev/null || true
done
launchctl bootstrap "gui/$(id -u)" "$TARGET_PLIST"

echo "已安裝 launchd 排程（每天 22:00 / 晚上 10:00）"
echo "  wrapper：$WRAPPER_SCRIPT"
echo "  plist：  $TARGET_PLIST"
echo "  日誌：   $LOG_DIR/daily-stock.log"
echo ""
echo "手動測試："
echo "  $WRAPPER_SCRIPT"
echo "  launchctl kickstart -k gui/\$(id -u)/$PLIST_NAME"
echo "  tail -f $LOG_DIR/daily-stock.log"
