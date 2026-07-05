#!/usr/bin/env python3
"""PyQt6 chat UI backed by Antigravity CLI (agy) with auto-approved permissions."""

from __future__ import annotations

import os
import re
import shutil
import sys
from pathlib import Path

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QFont, QKeySequence, QShortcut, QTextCursor
from PyQt6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from agy_output import (
    agy_output_usable,
    brief_chat_text,
    clean_agy_output,
    output_lengths,
    write_bg_agy_raw_log,
)
from background_jobs import BackgroundSummaryManager
from podcast_jobs import BackgroundPodcastManager
from podcast_output import (
    extract_podcast_artifacts,
    extract_summary_teaser,
    open_local_file,
    podcast_progress_status,
)
from tech_output import (
    extract_summary_teaser as extract_tech_teaser,
    extract_tech_artifacts,
    tech_progress_status,
)
from pty_runner import PipeProcessRunner, PtyProcessRunner
from report_pdf import ReportMeta, summary_paths_for_csv, write_summary_artifacts
from skill_router import (
    SkillRoute,
    format_skill_help,
    route_prompt,
    skill_env,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
AGY_LOG_DIR = PROJECT_ROOT / "reports" / ".agy_logs"
STOCK_REPORT_SCRIPT = (
    PROJECT_ROOT / ".agents" / "skills" / "tw-stock-report" / "fetch_chip_report.py"
)
PODCAST_SUMMARY_SCRIPT = (
    PROJECT_ROOT / ".agents" / "skills" / "podcast-summary" / "process_episode.py"
)
US_TECH_NEWS_SCRIPT = (
    PROJECT_ROOT / ".agents" / "skills" / "us-tech-news" / "process_report.py"
)
REPORT_PATH_PATTERN = re.compile(r"輸出檔案:\s*(.+)")
AGY_UI_TIMEOUT_MS = int(os.environ.get("AGY_UI_TIMEOUT_MS", "120000"))
TYPEWRITER_INTERVAL_MS = 20
TYPEWRITER_CHARS_PER_TICK = 3


def resolve_agy_bin() -> str:
    custom = os.environ.get("AGY_BIN", "").strip()
    if custom:
        return custom
    found = shutil.which("agy")
    if not found:
        raise FileNotFoundError("找不到 agy 指令，請先安裝 Antigravity CLI 或設定 AGY_BIN")
    return found


def _is_snapshot_stock_csv(path: Path) -> bool:
    name = path.name
    return name.startswith("tw_stock_") and name.endswith(".csv") and "_history" not in name


def extract_report_paths(script_output: str) -> list[Path]:
    paths = [
        Path(match.group(1).strip())
        for match in REPORT_PATH_PATTERN.finditer(script_output)
        if _is_snapshot_stock_csv(Path(match.group(1).strip()))
    ]
    if paths:
        return paths

    stock_root = PROJECT_ROOT / "reports" / "stock"
    if not stock_root.exists():
        return []

    date_dirs = sorted(
        (path for path in stock_root.iterdir() if path.is_dir()),
        key=lambda path: path.name,
    )
    if not date_dirs:
        return []

    latest_dir = date_dirs[-1]
    return sorted(
        path for path in latest_dir.glob("tw_stock_*.csv") if _is_snapshot_stock_csv(path)
    )


def extract_report_path(script_output: str) -> Path | None:
    paths = extract_report_paths(script_output)
    return paths[0] if paths else None


def _parse_csv_rows(csv_text: str) -> list[dict[str, str]]:
    import csv
    from io import StringIO

    return list(csv.DictReader(StringIO(csv_text)))


def _fetch_stock_news_text(row: dict[str, str]) -> str | None:
    stock_id = str(row.get("代碼", "")).strip()
    if not stock_id:
        return None

    skill_dir = PROJECT_ROOT / ".agents" / "skills" / "tw-stock-report"
    if str(skill_dir) not in sys.path:
        sys.path.insert(0, str(skill_dir))

    from stock_news import fetch_news_text

    return fetch_news_text(
        stock_id,
        str(row.get("名稱", stock_id)).strip(),
        str(row.get("日期", "")).strip(),
    )


def build_single_stock_deep_prompt(
    user_prompt: str,
    csv_path: Path,
    stock_id: str,
    stock_name: str,
    news_text: str | None,
) -> str:
    from stock_prompts import build_single_stock_analysis_prompt_suffix

    if news_text:
        news_section = (
            "以下為系統已擷取的近期新聞（請在分析中引用，不可臆造未列出的新聞）：\n\n"
            f"{news_text}\n"
        )
    else:
        news_section = (
            "近期新聞：未取得（請僅依 CSV 籌碼分析，並註明缺少新聞來源）。\n"
        )
    history_path = csv_path.with_name(f"{csv_path.stem}_history.csv")
    suffix = build_single_stock_analysis_prompt_suffix(
        stock_name=stock_name,
        stock_id=stock_id,
        csv_path=str(csv_path),
        history_csv_path=str(history_path) if history_path.exists() else None,
        news_section=news_section,
    )
    return f"使用者請求：{user_prompt}\n\n{suffix}\n"


def build_multi_stock_deep_prompt(user_prompt: str, csv_path: Path) -> str:
    return (
        f"使用者請求：{user_prompt}\n\n"
        f"請讀取以下 CSV 檔案（成交量與買賣超單位：張，1張=1000股），"
        f"撰寫繁體中文「深度籌碼分析報告」，"
        f"並將完整報告正文直接輸出到 stdout（Markdown）。\n\n"
        f"CSV 路徑：{csv_path}\n\n"
        "報告須包含：\n"
        "1. 籌碼面解讀：收盤價與漲跌、三大法人、融資融券、當沖佔比；"
        "若「主力_擷取狀態」為 ok，解讀主力買賣超與佔成交量\n"
        "2. 籌碼面風險與短線觀察（客觀描述，勿給明確買賣建議）\n"
        "3. 資料來源（CSV 檔名）\n\n"
        "流程與輸出要求：\n"
        "- 必須先讀取 CSV 再分析，不可臆測資料\n"
        "- 完成初稿後自我檢查數字是否與 CSV 一致，修正後再輸出最終版\n"
        "- 完整報告必須印在 stdout，不要只寫入檔案\n"
        "- 不要加「工作摘要」、「本次工作摘要」或工具操作說明\n"
    )


def build_deep_summary_prompt(
    user_prompt: str, csv_path: Path, csv_text: str
) -> str:
    rows = _parse_csv_rows(csv_text)
    if len(rows) == 1:
        row = rows[0]
        stock_id = str(row.get("代碼", "")).strip()
        stock_name = str(row.get("名稱", stock_id)).strip()
        news_text = _fetch_stock_news_text(row)
        return build_single_stock_deep_prompt(
            user_prompt, csv_path, stock_id, stock_name, news_text
        )
    return build_multi_stock_deep_prompt(user_prompt, csv_path)


def build_brief_stock_notice(csv_path: Path, csv_text: str) -> str:
    rows = _parse_csv_rows(csv_text)
    if len(rows) == 1:
        row = rows[0]
        name = row.get("名稱", "")
        code = row.get("代碼", "")
        trade_date = row.get("日期", "")
        history_path = csv_path.with_name(f"{csv_path.stem}_history.csv")
        lookback = row.get("回看天數", "")
        lookback_note = f"（回看 {lookback} 日）" if lookback else ""
        history_note = (
            f"\n歷史明細：{history_path}"
            if history_path.exists()
            else ""
        )
        return (
            f"{name}（{code}）{trade_date} 籌碼已寫入{lookback_note}：{csv_path}"
            f"{history_note}\n"
            f"背景 agy 分析完成後將產生 {csv_path.stem}.md / .pdf。"
        )
    codes = "、".join(
        f"{row.get('名稱', '')}（{row.get('代碼', '')}）"
        for row in rows
        if row.get("代碼")
    )
    report_dir = csv_path.parent
    lines = [
        f"籌碼資料已寫入：{report_dir}",
        f"共 {len(rows)} 檔 CSV；agy 分析完成後將產生同名的 .md / .pdf。",
    ]
    if codes:
        lines.insert(1, f"股票：{codes}")
    return "\n".join(lines)


def escape_html(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\n", "<br>")
    )


class ChatWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self._script_runner = PipeProcessRunner(self)
        self._agy_runner = PtyProcessRunner(self)
        self._bg_manager = BackgroundSummaryManager(resolve_agy_bin, PROJECT_ROOT, self)
        self._podcast_bg_manager = BackgroundPodcastManager(PROJECT_ROOT, self)
        self._active_podcast_job_id = ""
        self._active_podcast_feed_id = ""
        self._podcast_status = ""
        self._agy_session_active = False
        self._run_mode = "idle"
        self._active_skill_id = ""
        self._output_buffer = ""
        self._pending_user_prompt = ""
        self._stream_chunk_count = 0
        self._stream_had_live_output = False
        self._cancel_requested = False
        self._typewriter_full_text = ""
        self._typewriter_index = 0
        self._typewriter_on_complete = None

        self._agy_timeout_timer = QTimer(self)
        self._agy_timeout_timer.setSingleShot(True)
        self._agy_timeout_timer.timeout.connect(self._on_agy_timeout)

        self._typewriter_timer = QTimer(self)
        self._typewriter_timer.timeout.connect(self._on_typewriter_tick)

        self._build_ui()
        self._wire_events()

    def _build_ui(self) -> None:
        self.setWindowTitle("Antigravity Chat")
        self.resize(920, 680)

        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)

        hint = QLabel(
            "輸入問題或 slash 指令（/stock、/url、/guardian、/server、/journal、/pivot）。"
            "台股籌碼會先抓取 CSV，並於背景執行 agy 分析（完成後顯示 .md / .pdf 路徑）；"
            "Journal / Pivot 於背景執行（Whisper + 摘要），完成後顯示簡短預覽與 PDF 連結；"
            "其他 skill 直接執行對應腳本；未匹配時交給 agy CLI。"
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #666; padding: 4px 0;")
        layout.addWidget(hint)

        self.chat_view = QTextEdit()
        self.chat_view.setReadOnly(True)
        self.chat_view.setFont(QFont("Menlo", 12))
        layout.addWidget(self.chat_view, stretch=1)

        self.live_panel = QTextEdit()
        self.live_panel.setReadOnly(True)
        self.live_panel.setFont(QFont("Menlo", 12))
        self.live_panel.setPlaceholderText("Agent 回覆將即時顯示於此…")
        self.live_panel.setStyleSheet(
            "background: #f8f8f8; border: 1px solid #ddd; border-radius: 6px; padding: 6px;"
        )
        self.live_panel.setVisible(False)
        self.live_panel.setMaximumHeight(0)
        layout.addWidget(self.live_panel)

        input_row = QHBoxLayout()
        self.prompt_input = QLineEdit()
        self.prompt_input.setPlaceholderText(
            "輸入問題或 /stock、/url https://…、/guardian、/server、/journal、/pivot"
        )
        input_row.addWidget(self.prompt_input, stretch=1)

        self.open_podcast_pdf_button = QPushButton("開啟 Podcast PDF")
        self.open_podcast_pdf_button.setEnabled(False)
        self.open_podcast_pdf_button.clicked.connect(self._on_open_podcast_pdf)
        self._latest_podcast_pdf: Path | None = None
        input_row.addWidget(self.open_podcast_pdf_button)

        self.send_button = QPushButton("送出")
        self.cancel_button = QPushButton("取消")
        self.cancel_button.setEnabled(False)
        input_row.addWidget(self.send_button)
        input_row.addWidget(self.cancel_button)
        layout.addLayout(input_row)

        self.status_label = QLabel("就緒")
        self.status_label.setStyleSheet("color: #444; padding-top: 4px;")
        layout.addWidget(self.status_label)

        self._append_message("system", "歡迎使用 Antigravity Chat UI。")
        self._append_message(
            "system",
            f"專案目錄：{PROJECT_ROOT}\nagy：{self._safe_agy_path()}\n\n{format_skill_help()}",
        )

    def _safe_agy_path(self) -> str:
        try:
            return resolve_agy_bin()
        except FileNotFoundError:
            return "（未安裝）"

    def _wire_events(self) -> None:
        self.send_button.clicked.connect(self._on_send)
        self.cancel_button.clicked.connect(self._on_cancel)
        for runner in (self._script_runner, self._agy_runner):
            runner.output.connect(self._on_runner_output)
            runner.finished.connect(self._on_runner_finished)
        self._bg_manager.job_started.connect(self._on_bg_job_started)
        self._bg_manager.job_finished.connect(self._on_bg_job_finished)
        self._podcast_bg_manager.job_started.connect(self._on_podcast_job_started)
        self._podcast_bg_manager.job_output.connect(self._on_podcast_job_output)
        self._podcast_bg_manager.job_finished.connect(self._on_podcast_job_finished)

        send_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Return), self)
        send_shortcut.activated.connect(self._on_send)

    def _append_message(self, role: str, text: str) -> None:
        styles = {
            "user": ("#e8f1ff", "#123b80", "你"),
            "assistant": ("#f4f4f4", "#222", "Agent"),
            "system": ("#fff8e8", "#6a4d00", "系統"),
        }
        bg, fg, label = styles.get(role, styles["assistant"])
        block = (
            f'<div style="margin: 10px 0; padding: 10px 12px; background:{bg}; '
            f'color:{fg}; border-radius: 8px;">'
            f'<div style="font-weight: 600; margin-bottom: 6px;">{label}</div>'
            f'<div>{escape_html(text)}</div></div>'
        )
        self.chat_view.append(block)
        self.chat_view.verticalScrollBar().setValue(
            self.chat_view.verticalScrollBar().maximum()
        )

    def _show_live_panel(self, visible: bool) -> None:
        self.live_panel.setVisible(visible)
        self.live_panel.setMaximumHeight(180 if visible else 0)
        if visible:
            self.live_panel.clear()
        else:
            self.live_panel.clear()

    def _append_live_chunk(self, chunk: str) -> None:
        if not chunk:
            return
        self._stream_had_live_output = True
        cursor = self.live_panel.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(chunk)
        self.live_panel.setTextCursor(cursor)
        self.live_panel.verticalScrollBar().setValue(
            self.live_panel.verticalScrollBar().maximum()
        )

    def _set_live_panel_text(self, text: str) -> None:
        self.live_panel.setPlainText(text)
        self.live_panel.verticalScrollBar().setValue(
            self.live_panel.verticalScrollBar().maximum()
        )

    def _foreground_busy(self) -> bool:
        return self._script_runner.is_running() or self._agy_runner.is_running()

    def _set_busy(self, busy: bool, status: str) -> None:
        self.send_button.setEnabled(not busy)
        self.prompt_input.setEnabled(not busy)
        self._refresh_cancel_button(foreground_busy=busy)
        self.status_label.setText(status)

    def _refresh_cancel_button(self, *, foreground_busy: bool | None = None) -> None:
        if foreground_busy is None:
            foreground_busy = (
                self._foreground_busy() or self._typewriter_timer.isActive()
            )
        bg_busy = (
            self._bg_manager.active_count() > 0
            or self._podcast_bg_manager.active_count() > 0
        )
        self.cancel_button.setEnabled(foreground_busy or bg_busy)

    def _is_agy_mode(self) -> bool:
        return self._run_mode == "agy"

    def _idle_status(self) -> str:
        stock_bg = self._bg_manager.active_count()
        journal_bg = self._podcast_bg_manager.active_count()
        if stock_bg or journal_bg:
            parts: list[str] = []
            if stock_bg:
                parts.append(f"籌碼 {stock_bg}")
            if journal_bg:
                parts.append(f"Podcast {journal_bg}")
            return f"就緒（背景：{', '.join(parts)}）"
        return "就緒"

    def _reset_stream_state(self) -> None:
        self._stream_chunk_count = 0
        self._stream_had_live_output = False
        self._cancel_requested = False

    def _start_agy_timeout(self) -> None:
        self._agy_timeout_timer.start(AGY_UI_TIMEOUT_MS)

    def _stop_agy_timeout(self) -> None:
        self._agy_timeout_timer.stop()

    def _on_agy_timeout(self) -> None:
        if not self._agy_runner.is_running() or not self._is_agy_mode():
            return
        self._append_message(
            "system",
            f"agy 超過 {AGY_UI_TIMEOUT_MS // 1000} 秒仍無完成，已中止。",
        )
        self._cancel_requested = True
        self._agy_runner.kill()

    def _on_send(self) -> None:
        if self._foreground_busy() or self._typewriter_timer.isActive():
            return

        prompt = self.prompt_input.text().strip()
        if not prompt:
            return

        self.prompt_input.clear()
        self._append_message("user", prompt)
        self._pending_user_prompt = prompt

        route = route_prompt(prompt, PROJECT_ROOT)
        if route is None:
            self._start_agy(prompt)
        elif route.skill_id == "stock-report":
            self._start_stock_report(route)
        elif route.skill_id == "podcast-summary":
            self._start_podcast_summary(route)
        elif route.skill_id == "us-tech-news":
            self._start_tech_news(route)
        elif not route.args and route.skill_id == "url-checker":
            self._append_message("system", route.system_message)
        else:
            self._start_skill(route, prompt)

    def _start_stock_report(self, route: SkillRoute | None = None) -> None:
        if not STOCK_REPORT_SCRIPT.exists():
            self._append_message("system", f"找不到腳本：{STOCK_REPORT_SCRIPT}")
            return

        python_bin = sys.executable
        args = [str(STOCK_REPORT_SCRIPT)]
        if route and route.args:
            args.extend(route.args)
        self._append_message(
            "system",
            (route.system_message if route else "偵測到台股籌碼需求：執行 tw-stock-report 抓取資料…"),
        )
        self._run_mode = "stock_script"
        self._active_skill_id = "stock-report"
        self._output_buffer = ""
        self._reset_stream_state()
        self._show_live_panel(False)
        self._set_busy(True, "抓取籌碼資料…")
        self._script_runner.start(python_bin, args, PROJECT_ROOT)

    def _start_podcast_summary(self, route: SkillRoute) -> None:
        if not PODCAST_SUMMARY_SCRIPT.exists():
            self._append_message("system", f"找不到腳本：{PODCAST_SUMMARY_SCRIPT}")
            return

        feed_id = route.feed_id or "journal"
        job_id = BackgroundPodcastManager.make_job_id(feed_id)
        started = self._podcast_bg_manager.start_job(
            job_id,
            feed_id,
            PODCAST_SUMMARY_SCRIPT,
            route.args,
        )
        if not started:
            self._append_message("system", "無法啟動 Podcast 背景任務。")
            return

        self._active_podcast_job_id = job_id
        self._active_podcast_feed_id = feed_id
        self._podcast_status = route.status
        self._append_message("system", route.system_message)
        self._append_message(
            "system",
            "處理中：RSS → 本機 Whisper 轉錄 → agy 繁中摘要 → PDF。"
            "你可以繼續輸入其他問題；進度顯示於下方即時面板。",
        )
        self._show_live_panel(True)
        self._set_live_panel_text("")
        self.status_label.setText(route.status)
        self._refresh_cancel_button()

    def _start_tech_news(self, route: SkillRoute) -> None:
        if not US_TECH_NEWS_SCRIPT.exists():
            self._append_message("system", f"找不到腳本：{US_TECH_NEWS_SCRIPT}")
            return

        job_id = BackgroundPodcastManager.make_job_id("tech")
        started = self._podcast_bg_manager.start_job(
            job_id,
            "tech",
            US_TECH_NEWS_SCRIPT,
            route.args,
        )
        if not started:
            self._append_message("system", "無法啟動美股科技市場日報背景任務。")
            return

        self._active_podcast_job_id = job_id
        self._active_podcast_feed_id = "tech"
        self._podcast_status = route.status
        self._append_message("system", route.system_message)
        self._append_message(
            "system",
            "處理中：RSS 抓取 → 指數快照 → agy 繁中市場日報 → PDF。"
            "你可以繼續輸入其他問題；進度顯示於下方即時面板。",
        )
        self._show_live_panel(True)
        self._set_live_panel_text("")
        self.status_label.setText(route.status)
        self._refresh_cancel_button()

    def _start_skill(self, route: SkillRoute, prompt: str) -> None:
        if not route.script.exists():
            self._append_message("system", f"找不到腳本：{route.script}")
            return

        python_bin = sys.executable
        args = [str(route.script), *route.args]
        self._append_message("system", route.system_message)
        self._run_mode = "skill_script"
        self._active_skill_id = route.skill_id
        self._output_buffer = ""
        self._reset_stream_state()
        show_live = route.skill_id == "dev-server"
        self._show_live_panel(show_live)
        self._set_busy(True, route.status)
        env = skill_env(route, prompt)
        self._script_runner.start(python_bin, args, PROJECT_ROOT, env=env)

    def _start_agy(self, prompt: str) -> None:
        try:
            agy_bin = resolve_agy_bin()
        except FileNotFoundError as exc:
            self._append_message("system", str(exc))
            return

        args = [
            "-p",
            prompt,
            "--dangerously-skip-permissions",
            "--print-timeout",
            "10m",
        ]
        if self._agy_session_active:
            args = ["-c", *args]

        self._run_mode = "agy"
        self._output_buffer = ""
        self._reset_stream_state()
        self._show_live_panel(True)
        self._set_busy(True, "agy 執行中（PTY 即時輸出，已自動核准權限）…")
        self._start_agy_timeout()
        self._agy_runner.start(agy_bin, args, PROJECT_ROOT)

    def _enqueue_background_summary(self, csv_path: Path, csv_text: str) -> None:
        prompt = build_deep_summary_prompt(self._pending_user_prompt, csv_path, csv_text)
        rows = _parse_csv_rows(csv_text)
        mode_label = (
            f"單檔 {rows[0].get('名稱', '')}（{rows[0].get('代碼', '')}）"
            if len(rows) == 1
            else f"{len(rows)} 檔比較"
        )
        job_id = BackgroundSummaryManager.make_job_id(csv_path)
        started = self._bg_manager.start_job(job_id, prompt, csv_path, csv_text)
        if started:
            self._append_message(
                "system",
                f"背景 agy 分析已啟動（{csv_path.name}，{mode_label}），"
                "完成後將寫入同目錄的 .md 與 .pdf。",
            )
            if not self._foreground_busy() and not self._typewriter_timer.isActive():
                self.status_label.setText(self._idle_status())
            return

        self._append_message(
            "system",
            "無法啟動背景 agy（可能未安裝 agy），僅保留 CSV 資料。",
        )

    def _on_bg_job_started(self, job_id: str, csv_name: str) -> None:
        self._refresh_cancel_button()
        if not self._foreground_busy() and not self._typewriter_timer.isActive():
            self.status_label.setText(self._idle_status())

    def _on_bg_job_finished(
        self,
        job_id: str,
        exit_code: int,
        text: str,
        csv_path: Path,
        csv_text: str,
        duration_sec: float,
    ) -> None:
        if exit_code == 0 and agy_output_usable(text):
            summary_text = clean_agy_output(text)
            meta = ReportMeta(
                source="agy 深度分析",
                version="deep",
                duration_sec=duration_sec,
                job_id=job_id,
                exit_code=exit_code,
            )
            md_path, pdf_path = write_summary_artifacts(csv_path, summary_text, meta)
            lines = [
                f"agy 分析完成（{csv_path.stem}，耗時 {duration_sec:.1f} 秒）",
                f"Markdown：{md_path}",
            ]
            if pdf_path:
                lines.append(f"PDF：{pdf_path}")
            else:
                lines.append("PDF：產生失敗（請確認已安裝 fpdf2 且系統有中文字型）")
            self._append_message("system", "\n".join(lines))
        else:
            raw_len, cleaned_len = output_lengths(text)
            log_path = write_bg_agy_raw_log(AGY_LOG_DIR, job_id, text)
            if exit_code != 0:
                reason = f"exit {exit_code}"
            else:
                reason = f"stdout 僅 {raw_len} 字（清理後 {cleaned_len} 字）"
            self._append_message(
                "system",
                f"agy 分析未完成（{csv_path.name}，{reason}，耗時 {duration_sec:.1f} 秒）。\n"
                f"CSV 仍保留：{csv_path}\n"
                f"原始輸出 log：{log_path}",
            )

        if not self._foreground_busy() and not self._typewriter_timer.isActive():
            self.status_label.setText(self._idle_status())
        self._refresh_cancel_button()

    def _on_podcast_job_started(self, job_id: str, feed_id: str) -> None:
        self._refresh_cancel_button()
        if job_id == self._active_podcast_job_id:
            self.status_label.setText(
                self._podcast_status or f"Podcast ({feed_id}) 背景處理中…"
            )

    def _on_podcast_job_output(self, job_id: str, chunk: str) -> None:
        if job_id != self._active_podcast_job_id:
            return
        self._append_live_chunk(chunk)
        if self._active_podcast_feed_id == "tech":
            self._podcast_status = tech_progress_status(
                chunk, current=self._podcast_status
            )
        else:
            self._podcast_status = podcast_progress_status(
                chunk, current=self._podcast_status
            )
        self.status_label.setText(self._podcast_status)

    def _on_podcast_job_finished(
        self,
        job_id: str,
        feed_id: str,
        exit_code: int,
        output: str,
        duration_sec: float,
    ) -> None:
        if job_id == self._active_podcast_job_id:
            self._active_podcast_job_id = ""
            self._active_podcast_feed_id = ""
            self._show_live_panel(False)

        feed_label = feed_id or "podcast"
        if feed_id == "tech":
            feed_label = "美股科技市場日報"
        if exit_code != 0:
            task_name = "Podcast" if feed_id != "tech" else "美股科技市場日報"
            self._append_message(
                "system",
                f"{task_name} 背景任務失敗（{feed_label}，{job_id}，exit {exit_code}，"
                f"耗時 {duration_sec:.1f} 秒）。",
            )
            if output:
                tail = output[-2000:] if len(output) > 2000 else output
                self._append_message("assistant", tail)
        elif feed_id == "tech":
            artifacts = extract_tech_artifacts(output)
            if artifacts.summary_md and artifacts.summary_md.exists():
                teaser = extract_tech_teaser(artifacts.summary_md)
                lines = [
                    f"美股科技市場日報已完成（耗時 {duration_sec:.1f} 秒）。",
                    "完整報告請查閱以下檔案：",
                ]
                if artifacts.raw_txt:
                    lines.append(f"原始資料：{artifacts.raw_txt}")
                lines.append(f"Markdown：{artifacts.summary_md}")
                if artifacts.summary_html:
                    lines.append(f"HTML：{artifacts.summary_html}")
                    html_uri = artifacts.summary_html.resolve().as_uri()
                    lines.append(f"HTML 連結：{html_uri}")
                if artifacts.summary_pdf:
                    lines.append(f"PDF：{artifacts.summary_pdf}")
                    self._set_latest_podcast_pdf(artifacts.summary_pdf)
                    pdf_uri = artifacts.summary_pdf.resolve().as_uri()
                    lines.append(f"PDF 連結：{pdf_uri}")
                else:
                    self._set_latest_podcast_pdf(None)
                    if not artifacts.summary_html:
                        lines.append("PDF：未產生（請確認 fpdf2 與中文字型）")
                self._append_message("system", "\n".join(lines))
                if teaser:
                    self._append_message("assistant", teaser)
            elif artifacts.raw_txt:
                self._append_message(
                    "system",
                    f"原始新聞資料已抓取（耗時 {duration_sec:.1f} 秒）。\n"
                    f"原始資料：{artifacts.raw_txt}",
                )
            elif output:
                self._append_message("assistant", brief_chat_text(output))
            else:
                self._append_message("system", "市場日報任務完成，但找不到輸出檔案。")
        else:
            artifacts = extract_podcast_artifacts(output)
            if artifacts.summary_md and artifacts.summary_md.exists():
                teaser = extract_summary_teaser(artifacts.summary_md)
                lines = [
                    f"{feed_label} 摘要已完成（耗時 {duration_sec:.1f} 秒）。",
                    "完整報告請查閱以下檔案：",
                ]
                if artifacts.transcript:
                    lines.append(f"逐字稿：{artifacts.transcript}")
                lines.append(f"Markdown：{artifacts.summary_md}")
                if artifacts.summary_pdf:
                    lines.append(f"PDF：{artifacts.summary_pdf}")
                    self._set_latest_podcast_pdf(artifacts.summary_pdf)
                    pdf_uri = artifacts.summary_pdf.resolve().as_uri()
                    lines.append(f"PDF 連結：{pdf_uri}")
                else:
                    self._set_latest_podcast_pdf(None)
                    lines.append("PDF：未產生（請確認 fpdf2 與中文字型）")
                self._append_message("system", "\n".join(lines))
                if teaser:
                    self._append_message("assistant", teaser)
            elif artifacts.transcript:
                self._append_message(
                    "system",
                    f"{feed_label} 逐字稿已完成（耗時 {duration_sec:.1f} 秒）。\n"
                    f"逐字稿：{artifacts.transcript}",
                )
            elif output:
                self._append_message("assistant", brief_chat_text(output))
            else:
                self._append_message("system", "Podcast 任務完成，但找不到輸出檔案。")

        if not self._foreground_busy() and not self._typewriter_timer.isActive():
            self.status_label.setText(self._idle_status())
        self._refresh_cancel_button()

    def _set_latest_podcast_pdf(self, path: Path | None) -> None:
        self._latest_podcast_pdf = path
        self.open_podcast_pdf_button.setEnabled(path is not None and path.exists())

    def _on_open_podcast_pdf(self) -> None:
        if self._latest_podcast_pdf is None:
            return
        if not open_local_file(self._latest_podcast_pdf):
            self._append_message(
                "system",
                f"無法開啟 PDF：{self._latest_podcast_pdf}",
            )

    def _handle_skill_script_finished(self, exit_code: int) -> None:
        text = self._output_buffer.strip()
        skill_id = self._active_skill_id
        self._show_live_panel(False)

        if exit_code != 0:
            self._set_busy(False, f"結束（exit {exit_code}）")
            self._append_message(
                "system",
                f"{skill_id} 執行失敗，exit code = {exit_code}",
            )
            if text:
                self._append_message("assistant", text)
        elif text:
            self._append_message("assistant", text)
            self._set_busy(False, "完成")
        else:
            self._append_message("assistant", "（執行完成，但沒有文字輸出）")
            self._set_busy(False, "完成")

        self._run_mode = "idle"
        self._active_skill_id = ""

    def _handle_stock_script_finished(self, exit_code: int) -> None:
        text = self._output_buffer.strip()
        if exit_code != 0:
            self._set_busy(False, f"結束（exit {exit_code}）")
            self._append_message("system", f"籌碼腳本失敗，exit code = {exit_code}")
            if text:
                self._append_message("assistant", brief_chat_text(text))
            self._run_mode = "idle"
            return

        csv_paths = extract_report_paths(text)
        if not csv_paths:
            self._set_busy(False, "完成")
            self._append_message("system", "腳本完成但找不到輸出 CSV。")
            self._run_mode = "idle"
            return

        notices: list[str] = []
        for csv_path in csv_paths:
            if not csv_path.exists():
                continue
            csv_text = csv_path.read_text(encoding="utf-8-sig")
            notices.append(build_brief_stock_notice(csv_path, csv_text))
            self._enqueue_background_summary(csv_path, csv_text)

        if notices:
            self._append_message("system", "\n\n".join(notices))

        self._run_mode = "idle"
        self._set_busy(False, self._idle_status())

    def _finalize_assistant_message(self, text: str, *, used_typewriter: bool) -> None:
        self._show_live_panel(False)
        self._append_message("assistant", text)
        suffix = "（打字機效果）" if used_typewriter else ""
        self._set_busy(False, f"完成{suffix}" if not self._bg_manager.active_count() else self._idle_status())

    def _start_typewriter(self, text: str, on_complete) -> None:
        self._typewriter_full_text = text
        self._typewriter_index = 0
        self._typewriter_on_complete = on_complete
        self._show_live_panel(True)
        self._set_live_panel_text("")
        self._set_busy(True, "打字機輸出中…")
        self._typewriter_timer.start(TYPEWRITER_INTERVAL_MS)

    def _on_typewriter_tick(self) -> None:
        self._typewriter_index += TYPEWRITER_CHARS_PER_TICK
        partial = self._typewriter_full_text[: self._typewriter_index]
        self._set_live_panel_text(partial)

        if self._typewriter_index >= len(self._typewriter_full_text):
            self._typewriter_timer.stop()
            on_complete = self._typewriter_on_complete
            self._typewriter_on_complete = None
            if on_complete:
                on_complete(self._typewriter_full_text)

    def _chat_text_from_agy(self, text: str) -> str:
        return brief_chat_text(clean_agy_output(text))

    def _present_agy_response(self, text: str, *, exit_code: int) -> None:
        self._stop_agy_timeout()

        if exit_code == 0 and text:
            display_text = self._chat_text_from_agy(text)
            use_typewriter = (
                self._stream_chunk_count <= 1
                and not self._stream_had_live_output
                and len(display_text) <= 500
            )
            if use_typewriter:
                def _done(final_text: str) -> None:
                    self._agy_session_active = True
                    self._finalize_assistant_message(final_text, used_typewriter=True)
                    self._run_mode = "idle"

                self._start_typewriter(display_text, _done)
                return

            self._agy_session_active = True
            self._finalize_assistant_message(display_text, used_typewriter=False)
        elif self._cancel_requested:
            self._show_live_panel(False)
            self._set_busy(False, "已取消")
            self._append_message("system", "已取消執行。")
            if text:
                self._append_message("assistant", brief_chat_text(text))
        elif exit_code == 0:
            self._show_live_panel(False)
            self._append_message("assistant", "（執行完成，但沒有文字輸出）")
            self._set_busy(False, "完成")
        else:
            self._show_live_panel(False)
            self._set_busy(False, f"結束（exit {exit_code}）")
            self._append_message("system", f"agy 執行失敗，exit code = {exit_code}")
            if text:
                self._append_message("assistant", brief_chat_text(text))

        self._run_mode = "idle"

    def _on_runner_output(self, chunk: str) -> None:
        self._output_buffer += chunk
        self._stream_chunk_count += 1
        size = len(self._output_buffer.strip())
        if self._is_agy_mode():
            self._append_live_chunk(chunk)
            if size:
                self.status_label.setText(f"執行中… 已接收 {size} 字元")
        elif self._run_mode == "skill_script" and self._active_skill_id == "dev-server":
            self._append_live_chunk(chunk)
            if size:
                self.status_label.setText(f"執行中… 已接收 {size} 字元")
        elif size:
            self.status_label.setText(f"執行中… 已接收 {size} 字元")

    def _on_runner_finished(self, exit_code: int) -> None:
        if self._typewriter_timer.isActive():
            self._typewriter_timer.stop()

        if self._run_mode == "stock_script":
            self._handle_stock_script_finished(exit_code)
            return

        if self._run_mode == "skill_script":
            self._handle_skill_script_finished(exit_code)
            return

        if self._is_agy_mode():
            text = clean_agy_output(self._output_buffer.strip())
            self._present_agy_response(text, exit_code=exit_code)
            return

        self._run_mode = "idle"

    def _on_cancel(self) -> None:
        if self._typewriter_timer.isActive():
            self._typewriter_timer.stop()
            self._typewriter_on_complete = None
            self._show_live_panel(False)
            self._set_busy(False, self._idle_status())
            self._append_message("system", "已取消打字機輸出。")
            return

        if self._agy_runner.is_running():
            self._cancel_requested = True
            self._stop_agy_timeout()
            self._agy_runner.kill()
            return

        if self._script_runner.is_running():
            self._cancel_requested = True
            self._script_runner.kill()
            return

        if self._bg_manager.active_count():
            cancelled = self._bg_manager.cancel_all()
            self._append_message("system", f"已取消 {cancelled} 項背景深度分析。")

        podcast_cancelled = 0
        if self._podcast_bg_manager.active_count():
            podcast_cancelled = self._podcast_bg_manager.cancel_all()
            self._active_podcast_job_id = ""
            self._active_podcast_feed_id = ""
            self._show_live_panel(False)
            self._append_message(
                "system",
                f"已取消 {podcast_cancelled} 項 Podcast 背景任務。",
            )

        if not self._foreground_busy() and not self._typewriter_timer.isActive():
            self.status_label.setText(self._idle_status())
        self._refresh_cancel_button()


def main() -> int:
    app = QApplication(sys.argv)
    window = ChatWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
