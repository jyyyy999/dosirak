from math import ceil
from typing import Any, Literal

from pydantic import Field, FiniteFloat, model_validator

from app.engine.block import SEOUL, Block, RunContext, register_block
from app.llm import LLMUnavailable
from app.llm.usage import DailyLLMLimitReached
from app.records.aggregate import period_window
from app.records.spec import PERIOD_LABELS
from app.schemas.data import DataKey, PushItem

from .reporting import PeriodConfig, numeric_total, period_data


class DigestConfig(PeriodConfig):
    collection: str = Field(title="냉장고 기록", min_length=1, description="집계할 컬렉션 키")
    title: str = Field(title="알림 제목", default="", description="푸시 알림 제목")
    summary_type: Literal["summary", "goal_remaining"] = Field(default="summary", title="요약 방식")
    target: int | FiniteFloat | None = Field(title="목표", default=None, gt=0)
    sum_field: str | None = Field(
        title="합산할 항목", default=None, description="합산할 숫자 필드. 비우면 기록 횟수"
    )
    use_llm: bool = Field(
        title="한 줄 설명", default=False, description="요약이 없을 때 집계에 한 줄 코멘트 추가"
    )

    @model_validator(mode="after")
    def check_goal(self) -> "DigestConfig":
        if self.summary_type == "goal_remaining" and self.target is None:
            raise ValueError("목표값을 정해 주세요.")
        return self


@register_block
class DigestReport(Block[DigestConfig]):
    name = "digest_report"
    description = "기간 집계와 요약을 컬렉션으로 연결되는 푸시 알림에 추가합니다."
    config_schema = DigestConfig
    input_keys = (DataKey.PUSH,)
    output_keys = (DataKey.PUSH,)

    async def run(
        self, ctx: RunContext, data: dict[str, Any], config: DigestConfig
    ) -> dict[str, Any]:
        view, rows, totals = period_data(ctx, config.collection, config.period)
        if config.summary_type == "goal_remaining":
            assert config.target is not None
            total, unit = numeric_total(view, rows, config.sum_field)
            remaining = max(0, config.target - total)
            today = ctx.now_local.date()
            _, end = period_window(config.period, today)
            days = (end.astimezone(SEOUL).date() - today).days
            field = view.spec.field_map().get(config.sum_field) if config.sum_field else None
            daily = (
                round(remaining / days, 2)
                if field and field.type in {"number", "computed"}
                else ceil(remaining / days)
            )
            totals = (
                f"{PERIOD_LABELS[config.period]} {config.target}{unit} 중 "
                f"{remaining}{unit} 남음, 하루 {daily}{unit}"
            )
        comment = data.get(DataKey.SUMMARY)
        if not comment and config.use_llm:
            try:
                comment = await ctx.call_llm(
                    self.name,
                    [
                        {
                            "role": "system",
                            "content": "주어진 집계만 근거로 한국어 한 문장을 작성하세요.",
                        },
                        {"role": "user", "content": f"{view.name}\n{totals}"},
                    ],
                    "small",
                )
            except DailyLLMLimitReached:
                raise
            except LLMUnavailable:
                pass
        item = PushItem(
            title=config.title or f"{view.name} {PERIOD_LABELS[config.period]} 요약",
            body=f"{totals}\n{comment}" if comment and comment != totals else totals,
            deeplink=f"dosirak://collections/{view.id}",
        )
        return {DataKey.PUSH: [*data.get(DataKey.PUSH, []), item.model_dump()]}
