"""Validate single-stock agy report body against CSV and required sections."""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class ValidationIssue:
    code: str
    message: str


@dataclass
class ValidationResult:
    passed: bool
    issues: list[ValidationIssue] = field(default_factory=list)

    def summary_lines(self) -> list[str]:
        return [issue.message for issue in self.issues]


MIN_BODY_CHARS = 120

SECTION_CHECKS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("chip", "籌碼面解讀", ("籌碼",)),
    ("news", "近期新聞與事件", ("新聞", "事件")),
    ("cross", "籌碼與新聞交叉對照", ("交叉", "對照", "背離", "一致")),
    ("scenarios", "短線情境推演", ("情境推演", "情境", "下一個交易日")),
    ("watch", "次日觀察重點", ("觀察", "次日")),
    ("disclaimer", "免責聲明", ("免責",)),
)

FORBIDDEN_PHRASES = (
    "工作摘要",
    "本次工作摘要",
    "跨股票對照",
)


def _normalize(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _section_present(body: str, keywords: tuple[str, ...]) -> bool:
    return any(keyword in body for keyword in keywords)


def _value_variants(raw: str) -> list[str]:
    text = str(raw).strip()
    if not text:
        return []

    variants = {text}
    try:
        if "." in text:
            number = float(text)
            variants.add(str(number))
            if number == int(number):
                variants.add(str(int(number)))
        else:
            number = int(text.replace(",", ""))
            variants.add(str(number))
            variants.add(f"{number:,}")
    except ValueError:
        pass
    return [variant for variant in variants if variant]


def _number_mentioned(raw: str, body: str) -> bool:
    normalized_body = _normalize(body)
    for variant in _value_variants(raw):
        if variant in body or _normalize(variant) in normalized_body:
            return True
    return False


def validate_single_stock_report(
    body: str,
    row: dict[str, str],
    *,
    has_news: bool,
) -> ValidationResult:
    issues: list[ValidationIssue] = []
    text = body.strip()

    if len(text) < MIN_BODY_CHARS:
        issues.append(
            ValidationIssue(
                "too_short",
                f"報告正文過短（{len(text)} 字，至少需要 {MIN_BODY_CHARS} 字）",
            )
        )

    stock_id = str(row.get("代碼", "")).strip()
    stock_name = str(row.get("名稱", "")).strip()
    if stock_id and stock_id not in text:
        issues.append(
            ValidationIssue("missing_stock_id", f"報告未提及股票代碼 {stock_id}")
        )
    if stock_name and stock_name not in text:
        issues.append(
            ValidationIssue("missing_stock_name", f"報告未提及股票名稱 {stock_name}")
        )

    for code, label, keywords in SECTION_CHECKS:
        if code == "news" and not has_news:
            if not (
                _section_present(text, keywords)
                or "未取得" in text
                or "缺少新聞" in text
            ):
                issues.append(
                    ValidationIssue(
                        "missing_news_note",
                        "未取得新聞時，報告應註明缺少新聞來源或僅依 CSV 分析",
                    )
                )
            continue
        if not _section_present(text, keywords):
            issues.append(
                ValidationIssue(
                    f"missing_{code}",
                    f"缺少必要內容：{label}",
                )
            )

    for phrase in FORBIDDEN_PHRASES:
        if phrase in text:
            issues.append(
                ValidationIssue(
                    "forbidden_phrase",
                    f"報告不應包含「{phrase}」",
                )
            )

    numeric_fields = (
        ("收盤價", "收盤價"),
        ("成交量_張", "成交量"),
        ("外資買賣超_張", "外資"),
    )
    for field, label in numeric_fields:
        value = str(row.get(field, "")).strip()
        if value and not _number_mentioned(value, text):
            issues.append(
                ValidationIssue(
                    f"mismatch_{field}",
                    f"報告未正確引用 CSV 的{label}（{value}）",
                )
            )

    major_status = str(row.get("主力_擷取狀態", "")).strip().lower()
    if major_status == "ok":
        major_value = str(row.get("主力買賣超_張", "")).strip()
        if major_value and not _number_mentioned(major_value, text):
            issues.append(
                ValidationIssue(
                    "missing_major_flow",
                    f"主力_擷取狀態為 ok，但報告未引用主力買賣超（{major_value} 張）",
                )
            )

    return ValidationResult(passed=not issues, issues=issues)
