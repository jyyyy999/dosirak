import json
from typing import Any, Literal

from pydantic import Field

from app.engine.block import Block, RunContext, register_block
from app.llm import LLMMessage, LLMUnavailable
from app.schemas.data import DataKey

from .reporting import PeriodConfig, period_data


class SummarizeConfig(PeriodConfig):
    collection: str | None = Field(default=None, description="기간 기록을 읽을 컬렉션 키")
    style: str = Field(default="", description="원하는 요약 문체")
    max_chars: int = Field(default=300, gt=0, description="요약문의 최대 글자 수")

    format: Literal["개조식", "서술형", "표"] = Field(default="개조식", description="요약 형식")
    length: str = Field(default="짧게", description="원하는 요약 길이")
    tone: str = Field(default="담백하게", description="요약에 사용할 말투")
    instructions: str = Field(default="", description="요약에 반영할 추가 지시문")
    style_examples: list[str] = Field(default_factory=list, description="문체 참고용 예시 노트")


@register_block
class LLMSummarize(Block[SummarizeConfig]):
    name = "llm_summarize"
    description = "입력 텍스트 또는 기간 기록을 지정한 형식과 문체로 요약합니다."
    config_schema = SummarizeConfig
    input_keys = ()
    output_keys = (DataKey.SUMMARY,)

    async def run(
        self, ctx: RunContext, data: dict[str, Any], config: SummarizeConfig
    ) -> dict[str, Any]:
        source = data.get(DataKey.TEXT)
        fallback = "현재 요약을 생성할 수 없습니다."
        if not source and config.collection:
            _, rows, fallback = period_data(ctx, config.collection, config.period)
            source = [{"occurred_at": r.occurred_at.isoformat(), "data": r.data} for r in rows]
            if not rows:
                return {DataKey.SUMMARY: fallback[: config.max_chars]}
        if not source:
            return {DataKey.SUMMARY: "요약할 내용이 없습니다."[: config.max_chars]}
        prompt = (
            "사용자 메시지의 내용만 요약하세요. 예시 노트는 문체 참고용입니다.\n"
            f"최대 {config.max_chars}자. 문체: {config.style}\n"
            f"형식: {config.format}\n길이: {config.length}\n말투: {config.tone}\n"
            f"추가 지시문: {config.instructions}\n"
            f"예시 노트: {json.dumps(config.style_examples, ensure_ascii=False)}"
        )
        content = (
            source
            if isinstance(source, str)
            else json.dumps(source, ensure_ascii=False, default=str)
        )
        messages: list[LLMMessage] = [
            {"role": "system", "content": prompt},
            {"role": "user", "content": content},
        ]
        try:
            summary = await ctx.call_llm(self.name, messages, "small")
        except LLMUnavailable:
            summary = fallback
        return {DataKey.SUMMARY: summary[: config.max_chars]}
