"""Route chat prompts to project skills via keywords or slash commands."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

URL_PATTERN = re.compile(r"""https?://[^\s<>"']+""", re.IGNORECASE)
SLASH_COMMAND_PATTERN = re.compile(r"^/([a-z][\w-]*)(?:\s+(.*))?$", re.IGNORECASE)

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
}


@dataclass(frozen=True)
class SkillRoute:
    skill_id: str
    label: str
    script: Path
    args: list[str]
    status: str
    system_message: str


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

    return None


def _route_slash(alias: str, args_text: str, skills: Path) -> SkillRoute | None:
    skill_id = SLASH_ALIASES.get(alias)
    if skill_id == "stock-report":
        return _stock_route(skills)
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
    return None


def _stock_route(skills: Path) -> SkillRoute:
    script = skills / "tw-stock-report" / "fetch_chip_report.py"
    return SkillRoute(
        skill_id="stock-report",
        label="台股籌碼報表",
        script=script,
        args=[],
        status="抓取籌碼資料…",
        system_message="偵測到台股籌碼需求：執行 tw-stock-report 抓取資料…",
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
        "也可用自然語言描述需求；未匹配時會交給 agy。",
    ]
    return "\n".join(lines)
