"""Shared agy prompt instructions for single-stock analysis (tables + no chip repeat)."""

from __future__ import annotations

ANALYSIS_FORMAT_RULES = """
輸出格式（Markdown）：
- **不要**重複列出 CSV 籌碼數字（系統會自動在報告前段插入籌碼表格）
- **數字與清單用表、解釋與推理用文字**（見各章節說明）

## 一、籌碼解讀
**純文字** 2～4 句，解讀法人/主力/融資券/當沖方向與意義（勿重複列數字、勿用表格）。

## 二、近期新聞與事件
**必須使用 Markdown 表格**（此章節唯一必填表格）：
| 日期 | 標題 | 分類 | 摘要 |
（分類：利多 / 利空 / 中性；僅能引用提供的新聞）

## 三、籌碼與新聞交叉對照
**純文字** 2～4 點條列（`-` 開頭），說明籌碼與新聞是否一致或背離；**不要用表格**。

## 四、短線情境推演（下一個交易日）
**純文字** 2～3 種情境，每種用一小段或條列，須含「觸發條件」與「可觀察訊號」；
**不要用表格**；不可寫保證漲跌或目標價。

## 五、次日觀察重點
**純文字** 編號清單（3～5 項），每項一句話；**不要用表格**。

## 六、免責聲明
一句話免責。
""".strip()


def build_single_stock_analysis_prompt_suffix(
    *,
    stock_name: str,
    stock_id: str,
    csv_path: str,
    news_section: str,
) -> str:
    return (
        f"這是「單檔個股」分析任務：{stock_name}（{stock_id}）。\n"
        f"請先讀取 CSV 理解籌碼，結合下方新聞撰寫**分析正文**（Markdown）。\n"
        f"CSV 路徑：{csv_path}\n\n"
        f"{news_section}\n\n"
        f"{ANALYSIS_FORMAT_RULES}\n\n"
        "其他要求：\n"
        "- 新聞只能引用上方內容，不可臆造\n"
        "- 完整正文印在 stdout，不要只寫入檔案\n"
        "- 不要加「工作摘要」或工具操作說明\n"
        "- 不要寫「跨股票對照」章節\n"
    )
