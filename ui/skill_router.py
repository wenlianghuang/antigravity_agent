"""Route chat prompts to project skills via keywords or slash commands."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

URL_PATTERN = re.compile(r"""https?://[^\s<>"']+""", re.IGNORECASE)
SLASH_COMMAND_PATTERN = re.compile(r"^/([a-z][\w-]*)(?:\s+(.*))?$", re.IGNORECASE)
DATE_PATTERN = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
STOCK_ID_PATTERN = re.compile(r"\b(\d{4,5})\b")

STOCK_KEYWORDS = re.compile(
    r"台股|籌碼|chip\s*report|tw[- ]?stock|watchlist|更新.*報表|股票報表",
    re.IGNORECASE,
)
URL_CHECKER_KEYWORDS = re.compile(
    r"網址|url|連線|檢查.*網|check.*url|url.*check|url-checker",
    re.IGNORECASE,
)
PROCESS_GUARDIAN_KEYWORDS = re.compile(
    r"cpu|高負載|程序|進程|process[- ]?guardian|清理.*程序|系統.*負載",
    re.IGNORECASE,
)
DEV_SERVER_KEYWORDS = re.compile(
    r"fastapi|dev[- ]?server|開發伺服器|啟動伺服器|啟動.*api|auto[- ]?developer",
    re.IGNORECASE,
)
JOURNAL_PODCAST_KEYWORDS = re.compile(
    r"journal\.?|the journal|"
    r"華爾街日報.*podcast|wsj.*podcast|journal[- ]?podcast",
    re.IGNORECASE,
)
PIVOT_PODCAST_KEYWORDS = re.compile(
    r"\bpivot\b|kara swisher|scott galloway|pivot[- ]?podcast",
    re.IGNORECASE,
)
US_TECH_NEWS_KEYWORDS = re.compile(
    r"美股科技|那斯達克|nasdaq|費城半導體|sox|半導體.*新聞|"
    r"科技.*新聞.*日報|tech.*news.*report|us[- ]?tech",
    re.IGNORECASE,
)
REPORT_GATE_KEYWORDS = re.compile(
    r"report[- ]?gate|報告品質|品質閉環|gate.*報告|驗證.*股報",
    re.IGNORECASE,
)
GENERIC_PODCAST_KEYWORDS = re.compile(
    r"podcast.*摘要|podcast.*总结|podcast.*總結",
    re.IGNORECASE,
)

PODCAST_FEED_LABELS: dict[str, str] = {
    "journal": "The Journal.",
    "pivot": "Pivot",
}

SLASH_ALIASES: dict[str, str] = {
    "stock": "stock-report",
    "stock-report": "stock-report",
    "chip": "stock-report",
    "url": "url-checker",
    "url-check": "url-checker",
    "check-url": "url-checker",
    "guardian": "process-guardian",
    "process-guardian": "process-guardian",
    "cpu": "process-guardian",
    "server": "dev-server",
    "dev-server": "dev-server",
    "dev": "dev-server",
    "journal": "podcast-summary",
    "journal-podcast": "podcast-summary",
    "pivot": "podcast-summary",
    "pivot-podcast": "podcast-summary",
    "podcast": "podcast-summary",
    "tech": "us-tech-news",
    "tech-news": "us-tech-news",
    "us-tech": "us-tech-news",
    "gate": "report-gate",
    "report-gate": "report-gate",
}

SLASH_PODCAST_FEED: dict[str, str] = {
    "journal": "journal",
    "journal-podcast": "journal",
    "pivot": "pivot",
    "pivot-podcast": "pivot",
    "podcast": "journal",
}


@dataclass(frozen=True)
class SkillRoute:
    skill_id: str
    label: str
    script: Path
    args: list[str]
    status: str
    system_message: str
    feed_id: str = ""


def _skills_dir(project_root: Path) -> Path:
    return project_root / ".agents" / "skills"


def _extract_url(text: str) -> str | None:
    match = URL_PATTERN.search(text)
    if not match:
        return None
    return match.group(0).rstrip(".,;:!?)】」")


def _extract_port(text: str) -> int | None:
    match = re.search(r"(?:port|埠|端口)\s*[:：]?\s*(\d{2,5})", text, re.IGNORECASE)
    if match:
        return int(match.group(1))
    match = re.search(r"\b(\d{4,5})\b", text)
    if match:
        port = int(match.group(1))
        if 1024 <= port <= 65535:
            return port
    return None


def should_run_stock_report(prompt: str) -> bool:
    return bool(STOCK_KEYWORDS.search(prompt))


def _parse_stock_report_args(args_text: str) -> list[str]:
    text = (args_text or "").strip()
    if not text:
        return []

    args: list[str] = []

    # date
    date_match = DATE_PATTERN.search(text)
    if date_match:
        date_str = date_match.group(1)
        args.extend(["--date", date_str])
        # remove date token to avoid accidentally treating "2026" as stock id
        text = text.replace(date_str, " ")

    # stocks: accept "2409" "2409 2330" "2409,2330"
    normalized = re.sub(r"[，、;]+", ",", text)
    stock_ids = STOCK_ID_PATTERN.findall(normalized)
    if stock_ids:
        # de-dup while preserving order
        seen: set[str] = set()
        unique = []
        for sid in stock_ids:
            if sid not in seen:
                unique.append(sid)
                seen.add(sid)
        args.extend(["--stocks", ",".join(unique)])

    if "skip-major" in text or "skip_major" in text or "略過主力" in text:
        args.append("--skip-major")

    return args


def route_prompt(prompt: str, project_root: Path) -> SkillRoute | None:
    """Return a skill route for *prompt*, or None to fall back to agy."""
    stripped = prompt.strip()
    if not stripped:
        return None

    skills = _skills_dir(project_root)
    slash_match = SLASH_COMMAND_PATTERN.match(stripped)
    if slash_match:
        return _route_slash(
            slash_match.group(1).lower(),
            (slash_match.group(2) or "").strip(),
            skills,
        )

    if should_run_stock_report(stripped):
        return _stock_route(skills)

    if URL_CHECKER_KEYWORDS.search(stripped) or _extract_url(stripped):
        return _url_checker_route(stripped, skills)

    if PROCESS_GUARDIAN_KEYWORDS.search(stripped):
        return _process_guardian_route(skills)

    if DEV_SERVER_KEYWORDS.search(stripped):
        return _dev_server_route(stripped, skills)

    if JOURNAL_PODCAST_KEYWORDS.search(stripped):
        return _podcast_route(skills, "journal", "")

    if PIVOT_PODCAST_KEYWORDS.search(stripped):
        return _podcast_route(skills, "pivot", "")

    if US_TECH_NEWS_KEYWORDS.search(stripped):
        return _tech_news_route(skills, "")

    if REPORT_GATE_KEYWORDS.search(stripped):
        return _report_gate_route(skills, stripped)

    if GENERIC_PODCAST_KEYWORDS.search(stripped):
        return _podcast_route(skills, "journal", "")

    return None


def _route_slash(alias: str, args_text: str, skills: Path) -> SkillRoute | None:
    skill_id = SLASH_ALIASES.get(alias)
    if skill_id == "stock-report":
        return _stock_route(skills, args_text)
    if skill_id == "url-checker":
        url = _extract_url(args_text) or args_text.strip()
        if not url:
            return SkillRoute(
                skill_id="url-checker",
                label="URL Checker",
                script=skills / "url-checker" / "check_url.py",
                args=[],
                status="",
                system_message="請提供要檢查的網址，例如：/url https://example.com",
            )
        return _url_checker_route(url, skills, explicit_url=url)
    if skill_id == "process-guardian":
        return _process_guardian_route(skills)
    if skill_id == "dev-server":
        return _dev_server_route(args_text, skills)
    if skill_id == "podcast-summary":
        feed_id = SLASH_PODCAST_FEED.get(alias, "journal")
        return _podcast_route(skills, feed_id, args_text)
    if skill_id == "us-tech-news":
        return _tech_news_route(skills, args_text)
    if skill_id == "report-gate":
        return _report_gate_route(skills, args_text)
    return None


def _stock_route(skills: Path, args_text: str = "") -> SkillRoute:
    script = skills / "tw-stock-report" / "fetch_chip_report.py"
    args = _parse_stock_report_args(args_text)
    suffix = f"（{args_text}）" if args_text.strip() else ""
    return SkillRoute(
        skill_id="stock-report",
        label="台股籌碼報表",
        script=script,
        args=args,
        status="抓取籌碼資料…",
        system_message=f"偵測到台股籌碼需求：執行 tw-stock-report 抓取資料…{suffix}",
    )


def _url_checker_route(
    prompt: str,
    skills: Path,
    *,
    explicit_url: str | None = None,
) -> SkillRoute:
    script = skills / "url-checker" / "check_url.py"
    url = explicit_url or _extract_url(prompt)
    if not url:
        return SkillRoute(
            skill_id="url-checker",
            label="URL Checker",
            script=script,
            args=[],
            status="",
            system_message="偵測到網址檢查需求，但找不到 URL。請在訊息中包含 https://…",
        )
    return SkillRoute(
        skill_id="url-checker",
        label="URL Checker",
        script=script,
        args=[url],
        status=f"檢查網址 {url}…",
        system_message=f"偵測到網址檢查需求：執行 url-checker（{url}）…",
    )


def _process_guardian_route(skills: Path) -> SkillRoute:
    script = skills / "process-guardian" / "kill_high_cpu.py"
    return SkillRoute(
        skill_id="process-guardian",
        label="Process Guardian",
        script=script,
        args=[],
        status="掃描高 CPU 程序…",
        system_message="偵測到系統監控需求：執行 process-guardian…",
    )


def _parse_podcast_cli_args(args_text: str) -> list[str]:
    text = args_text.strip()
    if not text:
        return ["--latest"]

    args: list[str] = []
    tokens = text.split()
    i = 0
    while i < len(tokens):
        token = tokens[i]
        lower = token.lower()
        if lower in ("latest", "--latest"):
            args.append("--latest")
        elif lower in ("force", "--force"):
            args.append("--force")
        elif lower in ("skip-summary", "--skip-summary"):
            args.append("--skip-summary")
        elif lower in ("index", "--index"):
            if i + 1 < len(tokens):
                i += 1
                args.extend(["--index", tokens[i]])
        elif lower in ("source", "--source"):
            if i + 1 < len(tokens):
                i += 1
                args.extend(["--source", tokens[i]])
        elif lower == "podscripts":
            args.extend(["--source", "podscripts"])
        elif lower in ("whisper", "whisper-local"):
            args.extend(["--source", "whisper-local"])
        elif lower.isdigit() and not args:
            args.extend(["--index", lower])
        i += 1

    if not args:
        return ["--latest"]
    if "--latest" not in args and "--index" not in args:
        args.insert(0, "--latest")
    return args


def _parse_report_gate_args(args_text: str) -> list[str]:
    text = (args_text or "").strip()
    if not text:
        return []

    args: list[str] = []
    date_match = DATE_PATTERN.search(text)
    if date_match:
        args.extend(["--date", date_match.group(1)])
        text = text.replace(date_match.group(1), " ")

    tokens = text.split()
    i = 0
    while i < len(tokens):
        token = tokens[i]
        lower = token.lower()
        if lower in ("validate-only", "--validate-only"):
            args.append("--validate-only")
        elif lower in ("skip-pdf", "--skip-pdf"):
            args.append("--skip-pdf")
        elif lower in ("date", "--date") and i + 1 < len(tokens):
            i += 1
            args.extend(["--date", tokens[i]])
        elif lower in ("max-rounds", "--max-rounds") and i + 1 < len(tokens):
            i += 1
            args.extend(["--max-rounds", tokens[i]])
        elif lower in ("csv", "--csv") and i + 1 < len(tokens):
            i += 1
            args.extend(["--csv", tokens[i]])
        elif STOCK_ID_PATTERN.fullmatch(token):
            args.append(token)
        i += 1
    return args


def _report_gate_route(skills: Path, args_text: str = "") -> SkillRoute:
    script = skills / "report-gate" / "report_gate.py"
    cli_args = _parse_report_gate_args(args_text)
    stock_ids = [arg for arg in cli_args if STOCK_ID_PATTERN.fullmatch(arg)]
    status = "Report Gate：agy 產報 + 品質驗證閉環…"
    if "--validate-only" in cli_args:
        status = "Report Gate：驗證既有股報…"
    hint = " ".join(cli_args) if cli_args else "(請提供代碼，例如 /gate 2409)"
    label = f"Report Gate（{stock_ids[0]}）" if stock_ids else "Report Gate"
    return SkillRoute(
        skill_id="report-gate",
        label=label,
        script=script,
        args=cli_args,
        status=status,
        system_message=(
            f"Report Gate 已啟動（CSV → agy → 驗證 → 必要時修正）。"
            f"參數：{hint}"
        ),
    )


def _parse_tech_cli_args(args_text: str) -> list[str]:
    text = args_text.strip()
    if not text:
        return []
    args: list[str] = []
    tokens = text.split()
    i = 0
    while i < len(tokens):
        token = tokens[i]
        lower = token.lower()
        if lower in ("force", "--force"):
            args.append("--force")
        elif lower in ("skip-summary", "--skip-summary"):
            args.append("--skip-summary")
        elif lower in ("skip-pdf", "--skip-pdf"):
            args.append("--skip-pdf")
        elif lower in ("skip-html", "--skip-html"):
            args.append("--skip-html")
        elif lower in ("render-slides", "--render-slides"):
            args.append("--render-slides")
        elif lower in ("validate-only", "--validate-only"):
            args.append("--validate-only")
        elif lower in ("max-rounds", "--max-rounds") and i + 1 < len(tokens):
            i += 1
            args.extend(["--max-rounds", tokens[i]])
        elif lower in ("hours", "--hours") and i + 1 < len(tokens):
            i += 1
            args.extend(["--hours", tokens[i]])
        i += 1
    return args


def _tech_news_route(skills: Path, args_text: str = "") -> SkillRoute:
    script = skills / "us-tech-news" / "process_report.py"
    cli_args = _parse_tech_cli_args(args_text)
    status = "背景產生美股科技市場日報…"
    if "--force" in cli_args:
        status = "背景重新產生美股科技市場日報…"
    hint = " ".join(cli_args) if cli_args else "(今日)"
    return SkillRoute(
        skill_id="us-tech-news",
        label="美股科技市場日報",
        script=script,
        args=cli_args,
        status=status,
        system_message=(
            f"美股科技市場日報已加入背景佇列（RSS → agy 驗證閉環 → slide HTML / PDF）。"
            f"參數：{hint}"
        ),
        feed_id="tech",
    )


def _podcast_route(
    skills: Path, feed_id: str, args_text: str = ""
) -> SkillRoute:
    script = skills / "podcast-summary" / "process_episode.py"
    cli_args = ["--feed", feed_id, *_parse_podcast_cli_args(args_text)]
    label = PODCAST_FEED_LABELS.get(feed_id, feed_id)
    status = f"背景處理 {label}…"
    if "--force" in cli_args:
        status = f"背景重新處理 {label}…"
    hint = " ".join(cli_args)
    return SkillRoute(
        skill_id="podcast-summary",
        label=f"{label} Podcast",
        script=script,
        args=cli_args,
        status=status,
        system_message=(
            f"{label} 已加入背景佇列（Whisper 轉錄 + agy 摘要）。"
            f"參數：{hint}"
        ),
        feed_id=feed_id,
    )


def _dev_server_route(prompt: str, skills: Path) -> SkillRoute:
    script = skills / "auto-developer" / "start_server.py"
    port = _extract_port(prompt)
    status = "啟動 FastAPI 開發伺服器…"
    if port:
        status = f"啟動 FastAPI 開發伺服器（port {port}）…"
    return SkillRoute(
        skill_id="dev-server",
        label="Auto Developer",
        script=script,
        args=[],
        status=status,
        system_message="偵測到開發伺服器需求：執行 auto-developer…",
        # port passed via env in chat_app when starting
    )


def skill_env(route: SkillRoute, prompt: str) -> dict[str, str] | None:
    """Optional extra environment variables for a skill run."""
    if route.skill_id != "dev-server":
        return None
    port = _extract_port(prompt)
    if port is None:
        return None
    import os

    env = dict(os.environ)
    env["SERVER_PORT"] = str(port)
    return env


def format_skill_help() -> str:
    lines = [
        "支援的 slash 指令：",
        "  /stock           台股籌碼報表",
        "  /url <網址>      檢查網址連線",
        "  /guardian        掃描高 CPU 程序",
        "  /server [port]   啟動 FastAPI 開發伺服器",
        "  /journal [選項]  The Journal. 摘要（背景）",
        "  /pivot [選項]    Pivot 摘要（背景）",
        "                   例：/pivot force | /pivot index 1 | /pivot podscripts",
        "  /tech [選項]     美股科技市場日報（背景）",
        "                   例：/tech force | /tech hours 72",
        "  /gate <代碼>     單檔股報品質閉環（agy + 驗證）",
        "                   例：/gate 2409 | /gate 2409 validate-only",
        "也可用自然語言描述需求；未匹配時會交給 agy。",
    ]
    return "\n".join(lines)
