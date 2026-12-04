"""주간·월간 리포트 결과, 한국어 코멘트와 푸시."""

import json
import re
from datetime import timedelta
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.blocks.ledger_report.budget import configured_monthly_budget, month_key
from app.blocks.ledger_report.service import (
    Period,
    SpendingSummary,
    month_period,
    previous_period,
    summarize_spending,
    week_period,
)
from app.engine.block import Block, RunContext, register_block
from app.llm import LLMMessage, LLMUnavailable
from app.llm.usage import DailyLLMLimitReached
from app.schemas.data import DataKey, PushItem
from app.schemas.reports import CategoryAmount, MonthlyReport, WeeklyReport


class ReportConfig(BaseModel):
    """월간 리포트"""

    model_config = ConfigDict(extra="forbid")

    top_merchants: int = Field(
        title="상위 가맹점 수",
        json_schema_extra={"unit": "곳"},
        default=5,
        strict=True,
        ge=0,
        le=5,
        description="상위 가맹점 수",
    )
    use_comment: bool = Field(
        title="한 줄 설명", default=True, description="LLM으로 코멘트를 작성할지 여부"
    )
    tone: Literal["반말", "존댓말"] = Field(
        title="말투", default="존댓말", description="코멘트와 푸시 말투"
    )
    highlight_categories: list[str] = Field(
        title="먼저 볼 지출 항목", default_factory=list, description="코멘트에서 우선 다룰 카테고리"
    )


class WeeklyReportConfig(ReportConfig):
    """주간 리포트"""

    compare_prev_week: bool = Field(
        title="지난주와 비교", default=True, description="지난주 지출과 비교할지 여부"
    )


CommentLine = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[^\r\n]+$")]


class ReportComment(BaseModel):
    lines: list[CommentLine] = Field(min_length=3, max_length=4)


def weekly_response(period: Period, summary: SpendingSummary) -> WeeklyReport:
    return WeeklyReport(
        week_start=period.start,
        week_end=period.end - timedelta(days=1),
        total_spent=summary.total_spent,
        transaction_count=summary.transaction_count,
        daily=summary.daily,
        by_category=_current_categories(summary),
        top_merchants=summary.top_merchants,
        prev_week_total_spent=summary.previous_total_spent or 0,
    )


def monthly_response(period: Period, summary: SpendingSummary, budget: int | None) -> MonthlyReport:
    return MonthlyReport(
        month=month_key(period.start),
        total_spent=summary.total_spent,
        transaction_count=summary.transaction_count,
        daily=summary.daily,
        by_category=_current_categories(summary),
        budget=budget,
        budget_used_percent=summary.total_spent * 100 // budget if budget is not None else None,
    )


def _current_categories(summary: SpendingSummary) -> list[CategoryAmount]:
    return [
        CategoryAmount(category=item.category, amount=item.amount, count=item.count)
        for item in summary.by_category
        if item.count > 0
    ]


async def _comment(
    ctx: RunContext, block: str, summary: SpendingSummary, config: ReportConfig
) -> str | None:
    if not config.use_comment:
        return None

    categories = {item.category: item for item in summary.by_category}
    highlights = [
        categories[name]
        for name in dict.fromkeys(config.highlight_categories)
        if name in categories
    ]
    numbers: dict[str, int | list[int] | list[list[int]]] = {
        "total_spent": summary.total_spent,
        "transaction_count": summary.transaction_count,
        "daily_average": summary.daily_average,
        "highlighted_amount_share_and_change": [
            [item.amount, item.share_percent]
            if item.change_amount is None
            else [item.amount, item.share_percent, item.change_amount]
            for item in highlights
        ],
        "daily_amounts": [day.amount for day in summary.daily],
    }
    if summary.previous_total_spent is not None:
        numbers["previous_total_spent"] = summary.previous_total_spent
    messages: list[LLMMessage] = [
        {
            "role": "system",
            "content": (
                f"주어진 정수 집계만 보고 한국어 {config.tone}로 지출 코멘트를 3~4줄 작성하세요. "
                "금액은 원, 비중은 정수 퍼센트입니다. "
                "강조 목록의 각 행에 금액과 비중, 비교 가능한 경우에는 증감액도 순서대로 나옵니다. "
                "강조 항목을 언급할 때는 항목명 대신 {1}, {2}처럼 목록의 순번을 쓰세요. "
                "자료에 없는 수치나 원인을 추측하지 마세요. JSON의 lines 목록으로 답하세요."
            ),
        },
        {"role": "user", "content": json.dumps(numbers)},
    ]
    try:
        comment = await ctx.call_llm(
            block, messages, model_tier="small", response_schema=ReportComment
        )
    except DailyLLMLimitReached:
        raise
    except LLMUnavailable:
        return None
    text = "\n".join(comment.lines)
    # 치환을 한 번에 하여 카테고리명에 포함된 중괄호를 다시 해석하지 않는다.
    return _replace_highlight_labels(text, [item.category for item in highlights])


def _replace_highlight_labels(text: str, categories: list[str]) -> str:
    def label(match: re.Match[str]) -> str:
        index = int(match[1]) - 1
        return " ".join(categories[index].split()) if index < len(categories) else match[0]

    return re.sub(r"\{([1-9][0-9]{0,5})\}", label, text)


def _format_won(amount: int) -> str:
    ten_thousands, remainder = divmod(amount, 10_000)
    if not ten_thousands:
        return f"{amount:,}원"
    thousands, rest = divmod(remainder, 1_000)
    remainder_parts = [f"{thousands}천" if thousands else "", str(rest) if rest else ""]
    tail = "".join(remainder_parts)
    return f"{ten_thousands:,}만 {tail}원" if tail else f"{ten_thousands:,}만원"


def _push_body(period_label: str, amount: int, tone: str) -> str:
    if amount < 0:
        ending = "더 많았어요." if tone == "존댓말" else "더 많았어."
        return f"{period_label} 취소·환불 금액이 지출보다 {_format_won(-amount)} {ending}"
    ending = "썼어요." if tone == "존댓말" else "썼어."
    return f"{period_label} {_format_won(amount)} {ending}"


async def _run_report(
    ctx: RunContext,
    data: dict[str, Any],
    config: ReportConfig,
    *,
    block: str,
    monthly: bool,
    compare_previous: bool,
) -> dict[str, Any]:
    today = ctx.now_local.date()
    period = month_period(today) if monthly else week_period(today)
    previous = previous_period(period, monthly=monthly) if compare_previous else None
    summary = summarize_spending(ctx.db, user_id=ctx.user_id, period=period, previous=previous)
    if monthly:
        budget = configured_monthly_budget(ctx.db, user_id=ctx.user_id, agent_id=ctx.agent_id)
        base = monthly_response(period, summary, budget)
        period_label, title, route = "이번 달", "월간 가계부 리포트", "monthly"
    else:
        base = weekly_response(period, summary)
        period_label, title, route = "이번 주", "주간 가계부 리포트", "weekly"

    details = summary.model_dump(mode="json")
    details["top_merchants"] = details["top_merchants"][: config.top_merchants]
    comment = await _comment(ctx, block, summary, config)
    item = PushItem(
        title=title,
        body=_push_body(period_label, summary.total_spent, config.tone),
        deeplink=f"dosirak://ledger/report/{route}",
    )
    return {
        DataKey.REPORT: {**base.model_dump(mode="json"), **details, "comment": comment},
        DataKey.PUSH: [*data.get(DataKey.PUSH, []), item],
    }


@register_block
class WeeklyReportBlock(Block[WeeklyReportConfig]):
    name = "weekly_report"
    description = "이번 주 지출을 집계하고 리포트 요약 푸시를 추가한다."
    config_schema = WeeklyReportConfig
    input_keys = (DataKey.PUSH,)
    output_keys = (DataKey.REPORT, DataKey.PUSH)

    async def run(
        self, ctx: RunContext, data: dict[str, Any], config: WeeklyReportConfig
    ) -> dict[str, Any]:
        return await _run_report(
            ctx,
            data,
            config,
            block=self.name,
            monthly=False,
            compare_previous=config.compare_prev_week,
        )


@register_block
class MonthlyReportBlock(Block[ReportConfig]):
    name = "monthly_report"
    description = "이번 달 지출을 집계하고 리포트 요약 푸시를 추가한다."
    config_schema = ReportConfig
    input_keys = (DataKey.PUSH,)
    output_keys = (DataKey.REPORT, DataKey.PUSH)

    async def run(
        self, ctx: RunContext, data: dict[str, Any], config: ReportConfig
    ) -> dict[str, Any]:
        return await _run_report(
            ctx, data, config, block=self.name, monthly=True, compare_previous=True
        )
