from typing import Any

from pydantic import Field

from app.engine.block import Block, RunContext, register_block
from app.llm import LLMUnavailable
from app.llm.usage import DailyLLMLimitReached
from app.records.spec import PERIOD_LABELS
from app.schemas.data import DataKey, PushItem

from .reporting import PeriodConfig, period_data


class DigestConfig(PeriodConfig):
    collection: str = Field(min_length=1, description="집계할 컬렉션 키")
    title: str = Field(default="", description="푸시 알림 제목")
    use_llm: bool = Field(default=False, description="요약이 없을 때 집계에 한 줄 코멘트 추가")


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
        view, _, totals = period_data(ctx, config.collection, config.period)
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
