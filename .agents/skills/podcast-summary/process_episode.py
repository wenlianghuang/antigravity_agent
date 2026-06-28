#!/usr/bin/env python3
"""Generic podcast pipeline: RSS → transcript → zh-TW summary → PDF."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Literal

import requests
from bs4 import BeautifulSoup

PODSCRIPTS_BASE = "https://podscripts.co/podcasts"
USER_AGENT = "antigravity-agent/podcast-summary (+https://github.com/local)"
FEEDS_PATH = Path(__file__).with_name("feeds.json")

SourceMode = Literal["auto", "podscripts", "whisper-api", "whisper-local"]
SummaryBackend = Literal["auto", "agy", "openai"]


@dataclass(frozen=True)
class FeedConfig:
    feed_id: str
    name: str
    rss_url: str
    podscripts_slug: str
    output_dir: Path

    @property
    def podscripts_base(self) -> str:
        return f"{PODSCRIPTS_BASE}/{self.podscripts_slug}"


@dataclass(frozen=True)
class Episode:
    title: str
    guid: str
    pub_date: datetime
    audio_url: str

    @property
    def slug(self) -> str:
        return slugify(self.title)

    @property
    def date_str(self) -> str:
        return self.pub_date.strftime("%Y-%m-%d")


def slugify(title: str) -> str:
    text = title.lower().replace("'", "").replace("'", "")
    text = re.sub(r"[^a-z0-9\s-]", "", text)
    return re.sub(r"\s+", "-", text.strip())


def project_root() -> Path:
    return Path(__file__).resolve().parents[3]


def _progress(message: str) -> None:
    print(f"PROGRESS: {message}", file=sys.stderr)


def load_feeds(path: Path | None = None) -> dict[str, FeedConfig]:
    feeds_file = path or FEEDS_PATH
    if not feeds_file.exists():
        raise RuntimeError(f"找不到 feeds 設定：{feeds_file}")
    raw = json.loads(feeds_file.read_text(encoding="utf-8"))
    feeds: dict[str, FeedConfig] = {}
    for feed_id, item in raw.items():
        feeds[feed_id] = FeedConfig(
            feed_id=feed_id,
            name=str(item["name"]),
            rss_url=str(item["rss_url"]),
            podscripts_slug=str(item["podscripts_slug"]),
            output_dir=Path(str(item["output_dir"])),
        )
    return feeds


def get_feed(feed_id: str, path: Path | None = None) -> FeedConfig:
    feeds = load_feeds(path)
    if feed_id not in feeds:
        known = ", ".join(sorted(feeds))
        raise RuntimeError(f"未知 feed：{feed_id!r}（可用：{known}）")
    return feeds[feed_id]


def resolve_output_dir(feed: FeedConfig, override: Path | None) -> Path:
    output_dir = override or feed.output_dir
    if not output_dir.is_absolute():
        output_dir = project_root() / output_dir
    return output_dir


def fetch_episodes(feed: FeedConfig, *, limit: int = 20) -> list[Episode]:
    response = requests.get(
        feed.rss_url,
        timeout=60,
        headers={"User-Agent": USER_AGENT},
    )
    response.raise_for_status()
    root = ET.fromstring(response.content)
    episodes: list[Episode] = []
    for item in root.findall(".//item")[:limit]:
        title = (item.findtext("title") or "").strip()
        guid = (item.findtext("guid") or "").strip()
        pub_raw = (item.findtext("pubDate") or "").strip()
        enclosure = item.find("enclosure")
        audio_url = enclosure.get("url", "").strip() if enclosure is not None else ""
        if not title or not guid:
            continue
        try:
            pub_date = parsedate_to_datetime(pub_raw)
        except (TypeError, ValueError):
            pub_date = datetime.now()
        if pub_date.tzinfo:
            pub_date = pub_date.replace(tzinfo=None)
        episodes.append(
            Episode(title=title, guid=guid, pub_date=pub_date, audio_url=audio_url)
        )
    if not episodes:
        raise RuntimeError(f"RSS 未回傳任何集數：{feed.feed_id}")
    return episodes


def fetch_podscripts_transcript(feed: FeedConfig, title: str) -> str | None:
    slug = slugify(title)
    url = f"{feed.podscripts_base}/{slug}"
    response = requests.get(url, timeout=60, headers={"User-Agent": USER_AGENT})
    if response.status_code != 200:
        return None
    soup = BeautifulSoup(response.text, "html.parser")
    spans = soup.select("span.transcript-text")
    if not spans:
        return None
    parts: list[str] = []
    for span in spans:
        text = span.get_text(" ", strip=True)
        if not text or text.startswith("Starting point is"):
            continue
        parts.append(text)
    transcript = " ".join(parts).strip()
    return transcript or None


def download_audio(episode: Episode, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    if not episode.audio_url:
        raise RuntimeError("此集 RSS 未提供音檔 URL")
    print(f"下載音檔：{episode.audio_url}", file=sys.stderr)
    _progress("下載音檔中…")
    with requests.get(
        episode.audio_url,
        stream=True,
        timeout=300,
        headers={"User-Agent": USER_AGENT},
    ) as response:
        response.raise_for_status()
        with dest.open("wb") as handle:
            for chunk in response.iter_content(chunk_size=1024 * 256):
                if chunk:
                    handle.write(chunk)
    return dest


def transcribe_whisper_api(audio_path: Path, *, api_key: str, model: str) -> str:
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise RuntimeError(
            "whisper-api 需要 openai 套件：uv sync --extra podcast-openai"
        ) from exc

    client = OpenAI(api_key=api_key)
    with audio_path.open("rb") as handle:
        result = client.audio.transcriptions.create(
            model=model,
            file=handle,
            language="en",
            response_format="text",
        )
    if isinstance(result, str):
        return result.strip()
    return str(result).strip()


def transcribe_whisper_local(audio_path: Path, *, model_size: str) -> str:
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError(
            "whisper-local 需要 faster-whisper：uv sync --extra podcast"
        ) from exc

    device, compute_type = _whisper_runtime()
    print(
        f"載入 Whisper 模型 {model_size!r}（{device}/{compute_type}）…",
        file=sys.stderr,
    )
    whisper = WhisperModel(model_size, device=device, compute_type=compute_type)
    segments, info = whisper.transcribe(str(audio_path), language="en")
    duration = getattr(info, "duration", None)
    parts: list[str] = []
    for segment in segments:
        parts.append(segment.text.strip())
        if duration:
            pct = min(100, int(segment.end / duration * 100))
            print(
                f"\r轉錄進度 {segment.end:.0f}/{duration:.0f}s ({pct}%)",
                file=sys.stderr,
                end="",
            )
    print(file=sys.stderr)
    return " ".join(parts).strip()


def _whisper_runtime() -> tuple[str, str]:
    try:
        import torch

        if torch.cuda.is_available():
            return "cuda", "float16"
    except ImportError:
        pass
    return "cpu", "int8"


def resolve_transcript(
    feed: FeedConfig,
    episode: Episode,
    *,
    source: SourceMode,
    output_dir: Path,
    api_key: str,
    whisper_model: str,
    whisper_local_size: str,
) -> tuple[str, str]:
    if source == "podscripts":
        print("嘗試 Podscripts 逐字稿…", file=sys.stderr)
        _progress("取得 Podscripts 逐字稿…")
        transcript = fetch_podscripts_transcript(feed, episode.title)
        if transcript:
            return transcript, "podscripts"
        raise RuntimeError(f"Podscripts 找不到逐字稿：{episode.title}")

    if source in ("whisper-local", "whisper-api"):
        mode = source
        return _transcribe_with_whisper(
            episode,
            output_dir=output_dir,
            api_key=api_key,
            whisper_model=whisper_model,
            whisper_local_size=whisper_local_size,
            mode=mode,
        )

    try:
        return _transcribe_with_whisper(
            episode,
            output_dir=output_dir,
            api_key=api_key,
            whisper_model=whisper_model,
            whisper_local_size=whisper_local_size,
            mode="whisper-local",
        )
    except RuntimeError as exc:
        print(f"本機 Whisper 失敗（{exc}），改試 Podscripts…", file=sys.stderr)
        transcript = fetch_podscripts_transcript(feed, episode.title)
        if transcript:
            return transcript, "podscripts"
        raise


def _transcribe_with_whisper(
    episode: Episode,
    *,
    output_dir: Path,
    api_key: str,
    whisper_model: str,
    whisper_local_size: str,
    mode: Literal["whisper-api", "whisper-local"],
) -> tuple[str, str]:
    audio_path = output_dir / "audio" / f"{episode.date_str}_{episode.slug}.mp3"
    download_audio(episode, audio_path)
    print(f"Whisper 轉錄（{mode}）…", file=sys.stderr)
    _progress("Whisper 轉錄中…")
    if mode == "whisper-api":
        if not api_key:
            raise RuntimeError("whisper-api 需要 OPENAI_API_KEY")
        text = transcribe_whisper_api(
            audio_path, api_key=api_key, model=whisper_model
        )
    else:
        text = transcribe_whisper_local(audio_path, model_size=whisper_local_size)
    if not text:
        raise RuntimeError("Whisper 轉錄結果為空")
    return text, mode


SUMMARY_USER_TEMPLATE = """集數標題：{title}
發布日期：{pub_date}
Podcast：{feed_name}

請依下列結構撰寫摘要：

## 本集概要
（2–4 句話說明這集在講什麼）

## 重點整理
（條列 5–10 點，保留關鍵事實、數字、人名、公司名）

## 市場與投資觀點
（若與股市、產業、個股、總經有關請詳述；若本集無直接相關內容，請明確寫「本集未聚焦市場交易議題」並簡述其商業意涵）

## 值得後續關注
（2–4 點）

要求：
- 僅根據逐字稿內容，不可捏造
- 客觀中立，不提供買賣建議
- 忽略廣告與片尾 credits

--- 逐字稿 ---
{transcript}
"""


def summarize_transcript_openai(
    feed: FeedConfig,
    transcript: str,
    episode: Episode,
    *,
    api_key: str,
    model: str,
) -> str:
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise RuntimeError(
            "OpenAI 摘要需要 openai 套件：uv sync --extra podcast-openai"
        ) from exc

    system = (
        f"你是專業的美國商業與金融新聞分析師。"
        f"使用者會提供 Podcast「{feed.name}」的英文逐字稿。"
        f"請撰寫繁體中文（台灣用語）摘要文章，使用 Markdown 格式。"
    )
    client = OpenAI(api_key=api_key)
    trimmed = transcript
    max_chars = 120_000
    if len(trimmed) > max_chars:
        trimmed = trimmed[:max_chars] + "\n\n[…逐字稿已截斷…]"

    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system},
            {
                "role": "user",
                "content": SUMMARY_USER_TEMPLATE.format(
                    title=episode.title,
                    pub_date=episode.date_str,
                    feed_name=feed.name,
                    transcript=trimmed,
                ),
            },
        ],
        temperature=0.3,
    )
    content = response.choices[0].message.content
    if not content:
        raise RuntimeError("OpenAI 摘要回傳為空")
    return content.strip()


def resolve_agy_bin() -> str:
    custom = os.environ.get("AGY_BIN", "").strip()
    if custom:
        return custom
    found = shutil.which("agy")
    if not found:
        raise RuntimeError(
            "找不到 agy 指令。請安裝 Antigravity CLI 或設定 AGY_BIN；"
            "也可改用 --summary-backend openai 並設定 OPENAI_API_KEY"
        )
    return found


def _load_agy_helpers():
    ui_path = project_root() / "ui"
    if str(ui_path) not in sys.path:
        sys.path.insert(0, str(ui_path))
    from agy_output import agy_output_usable, clean_agy_output

    return clean_agy_output, agy_output_usable


def build_agy_summary_prompt(
    feed: FeedConfig, episode: Episode, transcript_path: Path
) -> str:
    return (
        f"請讀取以下 Podcast「{feed.name}」英文逐字稿檔案，"
        f"撰寫繁體中文（台灣用語）Markdown 摘要，"
        f"並將完整報告正文直接輸出到 stdout（Markdown）。\n\n"
        f"feed_id：{feed.feed_id}\n"
        f"集數標題：{episode.title}\n"
        f"發布日期：{episode.date_str}\n"
        f"逐字稿路徑：{transcript_path}\n\n"
        "報告須包含：\n"
        "## 本集概要\n"
        "## 重點整理\n"
        "## 市場與投資觀點\n"
        "## 值得後續關注\n\n"
        "要求：\n"
        "- 必須先讀取逐字稿再分析，不可臆測\n"
        "- 僅根據逐字稿內容，客觀中立，不提供買賣建議\n"
        "- 若本集無直接市場議題，請明確說明\n"
        "- 忽略廣告與片尾 credits\n"
        "- 完整報告必須印在 stdout，不要只寫入檔案\n"
        "- 不要加「工作摘要」或工具操作說明\n"
    )


def summarize_transcript_agy(
    feed: FeedConfig,
    transcript_path: Path,
    episode: Episode,
    *,
    timeout_sec: int = 900,
) -> str:
    agy_bin = resolve_agy_bin()
    prompt = build_agy_summary_prompt(feed, episode, transcript_path)
    print("agy 產生繁體中文摘要…", file=sys.stderr)
    _progress("agy 產生摘要中…")
    try:
        result = subprocess.run(
            [
                agy_bin,
                "-p",
                prompt,
                "--dangerously-skip-permissions",
                "--print-timeout",
                "15m",
            ],
            cwd=project_root(),
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"agy 逾時（>{timeout_sec}s）") from exc

    raw = result.stdout or result.stderr or ""
    clean_agy_output, agy_output_usable = _load_agy_helpers()
    summary = clean_agy_output(raw)
    if not agy_output_usable(summary):
        detail = summary[:200] if summary else "(空)"
        raise RuntimeError(
            f"agy 摘要失敗（exit {result.returncode}）：{detail}"
        )
    return summary


def resolve_summary_backend(
    backend: SummaryBackend,
    *,
    api_key: str,
) -> SummaryBackend:
    if backend != "auto":
        return backend
    if api_key:
        return "openai"
    return "agy"


def summarize_transcript(
    feed: FeedConfig,
    transcript: str,
    episode: Episode,
    transcript_path: Path,
    *,
    backend: SummaryBackend,
    api_key: str,
    model: str,
) -> tuple[str, str]:
    chosen = resolve_summary_backend(backend, api_key=api_key)
    if chosen == "openai":
        if not api_key:
            raise RuntimeError("openai 摘要需要 OPENAI_API_KEY")
        return (
            summarize_transcript_openai(
                feed, transcript, episode, api_key=api_key, model=model
            ),
            model,
        )
    return summarize_transcript_agy(feed, transcript_path, episode), "agy"


def load_state(state_path: Path) -> set[str]:
    if not state_path.exists():
        return set()
    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return set()
    return {str(g) for g in data.get("processed_guids", [])}


def save_state(state_path: Path, guids: set[str]) -> None:
    state_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "processed_guids": sorted(guids),
        "updated_at": datetime.now().isoformat(timespec="seconds"),
    }
    state_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def artifact_paths(output_dir: Path, episode: Episode) -> dict[str, Path]:
    prefix = f"{episode.date_str}_{episode.slug}"
    return {
        "transcript": output_dir / f"{prefix}_transcript.txt",
        "summary_md": output_dir / f"{prefix}_summary.md",
        "summary_pdf": output_dir / f"{prefix}_summary.pdf",
    }


def write_transcript(
    path: Path,
    feed: FeedConfig,
    episode: Episode,
    transcript: str,
    source: str,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    header = (
        f"Feed: {feed.feed_id}\n"
        f"Show: {feed.name}\n"
        f"Title: {episode.title}\n"
        f"Date: {episode.date_str}\n"
        f"GUID: {episode.guid}\n"
        f"Source: {source}\n\n"
    )
    path.write_text(header + transcript.strip() + "\n", encoding="utf-8")


def write_summary_markdown(
    path: Path,
    feed: FeedConfig,
    episode: Episode,
    body: str,
    *,
    transcript_source: str,
    model: str,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    content = (
        f"# Podcast 摘要\n\n"
        f"**feed_id：** {feed.feed_id}  \n"
        f"**來源：** {feed.name}  \n"
        f"**標題：** {episode.title}  \n"
        f"**日期：** {episode.date_str}  \n"
        f"**逐字稿來源：** {transcript_source}  \n"
        f"**摘要模型：** {model}\n\n"
        f"---\n\n"
        f"{body.strip()}\n"
    )
    path.write_text(content, encoding="utf-8")


def _find_cjk_font() -> tuple[Path, int] | None:
    candidates: list[tuple[Path, int]] = [
        (Path("/Library/Fonts/Arial Unicode.ttf"), 0),
        (Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf"), 0),
        (Path("/System/Library/Fonts/Supplemental/Songti.ttc"), 0),
        (Path("/System/Library/Fonts/PingFang.ttc"), 0),
    ]
    for path, index in candidates:
        if path.exists():
            return path, index
    return None


def plain_text_line(line: str) -> str:
    text = line.rstrip()
    if not text.strip():
        return ""
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
    text = re.sub(r"\*([^*]+)\*", r"\1", text)
    text = text.replace("---", "—")
    heading = re.match(r"^(#{1,6})\s+(.*)$", text)
    if heading:
        level = len(heading.group(1))
        prefix = " " * (level - 1) * 2
        return f"{prefix}{heading.group(2).strip()}"
    bullet = re.match(r"^(\s*)[*\-]\s+(.*)$", text)
    if bullet:
        indent = "  " * (len(bullet.group(1)) // 2 + 1)
        return f"{indent}• {bullet.group(2).strip()}"
    return text.strip()


def write_summary_pdf(
    path: Path, feed: FeedConfig, episode: Episode, body: str
) -> bool:
    font_info = _find_cjk_font()
    if not font_info:
        print("警告：找不到繁中字型，略過 PDF", file=sys.stderr)
        return False
    try:
        from fpdf import FPDF
        from fpdf.enums import XPos, YPos
    except ImportError:
        print("警告：未安裝 fpdf2，略過 PDF", file=sys.stderr)
        return False

    def write_line(pdf: FPDF, text: str, *, size: int, line_height: float) -> None:
        pdf.set_font("CJK", size=size)
        pdf.multi_cell(
            pdf.epw,
            line_height,
            text if text else " ",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )

    font_path, collection_index = font_info
    path.parent.mkdir(parents=True, exist_ok=True)
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.set_margins(15, 15, 15)
    pdf.add_page()
    pdf.add_font("CJK", "", str(font_path), collection_font_number=collection_index)
    write_line(pdf, f"{feed.name} 繁體中文摘要", size=14, line_height=8)
    pdf.ln(2)
    write_line(pdf, f"feed：{feed.feed_id}", size=10, line_height=6)
    write_line(pdf, f"標題：{episode.title}", size=10, line_height=6)
    write_line(pdf, f"日期：{episode.date_str}", size=10, line_height=6)
    pdf.ln(2)
    for line in body.strip().splitlines():
        write_line(pdf, plain_text_line(line), size=11, line_height=6)
    pdf.output(str(path))
    return True


def select_episode(
    episodes: list[Episode],
    *,
    index: int | None,
    guid: str | None,
    title_query: str | None,
    latest: bool,
    processed: set[str],
    force: bool,
) -> Episode:
    if guid:
        for episode in episodes:
            if episode.guid == guid:
                return episode
        raise RuntimeError(f"找不到 GUID：{guid}")

    if title_query:
        query = title_query.lower()
        for episode in episodes:
            if query in episode.title.lower():
                return episode
        raise RuntimeError(f"找不到標題包含「{title_query}」的集數")

    if latest:
        for episode in episodes:
            if force or episode.guid not in processed:
                return episode
        raise RuntimeError("所有 RSS 集數皆已處理，使用 --force 重新處理")

    idx = index if index is not None else 0
    if idx < 0 or idx >= len(episodes):
        raise RuntimeError(f"index 超出範圍（0–{len(episodes) - 1}）")
    return episodes[idx]


def build_parser(feed_ids: list[str]) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Podcast → 繁體中文摘要（Markdown / PDF）",
    )
    parser.add_argument(
        "--feed",
        choices=feed_ids,
        help=f"Podcast feed（{', '.join(feed_ids)}）",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="覆寫輸出目錄（預設依 feeds.json）",
    )
    parser.add_argument(
        "--list-feeds",
        action="store_true",
        help="列出可用 feed 並結束",
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--latest", action="store_true", help="處理最新未處理集數")
    group.add_argument("--index", type=int, help="RSS 集數索引（0=最新）")
    group.add_argument("--guid", help="指定 GUID")
    group.add_argument("--title", dest="title_query", help="標題關鍵字")
    parser.add_argument(
        "--source",
        choices=["auto", "podscripts", "whisper-api", "whisper-local"],
        default="whisper-local",
        help="逐字稿來源（預設 whisper-local）",
    )
    parser.add_argument(
        "--summary-backend",
        choices=["auto", "agy", "openai"],
        default="agy",
        help="摘要後端（預設 agy）",
    )
    parser.add_argument("--force", action="store_true", help="忽略已處理紀錄")
    parser.add_argument("--skip-summary", action="store_true", help="只抓逐字稿")
    parser.add_argument("--skip-pdf", action="store_true", help="不產生 PDF")
    parser.add_argument(
        "--model",
        default=os.environ.get("PODCAST_OPENAI_MODEL", "gpt-4o-mini"),
    )
    parser.add_argument(
        "--whisper-model",
        default=os.environ.get("PODCAST_WHISPER_MODEL", "whisper-1"),
    )
    parser.add_argument(
        "--whisper-local-size",
        default=os.environ.get("PODCAST_WHISPER_LOCAL_SIZE", "base"),
    )
    parser.add_argument("--rss-limit", type=int, default=20)
    return parser


def main(argv: list[str] | None = None) -> int:
    feeds = load_feeds()
    feed_ids = sorted(feeds)
    args = build_parser(feed_ids).parse_args(argv)

    if args.list_feeds:
        for feed_id in feed_ids:
            feed = feeds[feed_id]
            print(f"{feed_id}: {feed.name} → {feed.output_dir}")
        return 0

    if not args.feed:
        print("ERROR: 需要 --feed（或使用 --list-feeds）", file=sys.stderr)
        return 1

    feed = feeds[args.feed]
    output_dir = resolve_output_dir(feed, args.output)

    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    summary_backend: SummaryBackend = args.summary_backend
    if not args.skip_summary:
        chosen = resolve_summary_backend(summary_backend, api_key=api_key)
        if chosen == "openai" and not api_key:
            print("ERROR: openai 摘要需要 OPENAI_API_KEY", file=sys.stderr)
            return 1
        if chosen == "agy":
            try:
                resolve_agy_bin()
            except RuntimeError as exc:
                print(f"ERROR: {exc}", file=sys.stderr)
                return 1

    print(f"Feed：{feed.feed_id} ({feed.name})", file=sys.stderr)
    episodes = fetch_episodes(feed, limit=args.rss_limit)
    state_path = output_dir / "state.json"
    processed = load_state(state_path)

    use_latest = args.latest or (
        args.index is None and not args.guid and not args.title_query
    )
    try:
        episode = select_episode(
            episodes,
            index=args.index,
            guid=args.guid,
            title_query=args.title_query,
            latest=use_latest,
            processed=processed,
            force=args.force,
        )
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    paths = artifact_paths(output_dir, episode)
    print(f"集數：{episode.title} ({episode.date_str})", file=sys.stderr)
    _progress(f"處理集數：{episode.title}")

    try:
        transcript, transcript_source = resolve_transcript(
            feed,
            episode,
            source=args.source,
            output_dir=output_dir,
            api_key=api_key,
            whisper_model=args.whisper_model,
            whisper_local_size=args.whisper_local_size,
        )
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    write_transcript(
        paths["transcript"], feed, episode, transcript, transcript_source
    )
    print(f"逐字稿：{paths['transcript']}")

    if args.skip_summary:
        if not args.force:
            processed.add(episode.guid)
            save_state(state_path, processed)
        return 0

    print("產生繁體中文摘要…", file=sys.stderr)
    _progress("產生繁中摘要中…")
    try:
        summary, summary_model = summarize_transcript(
            feed,
            transcript,
            episode,
            paths["transcript"],
            backend=summary_backend,
            api_key=api_key,
            model=args.model,
        )
    except Exception as exc:
        print(f"ERROR: 摘要失敗：{exc}", file=sys.stderr)
        return 1

    write_summary_markdown(
        paths["summary_md"],
        feed,
        episode,
        summary,
        transcript_source=transcript_source,
        model=summary_model,
    )
    print(f"摘要 Markdown：{paths['summary_md']}")

    if not args.skip_pdf:
        if write_summary_pdf(paths["summary_pdf"], feed, episode, summary):
            print(f"摘要 PDF：{paths['summary_pdf']}")

    processed.add(episode.guid)
    save_state(state_path, processed)
    print("完成。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
