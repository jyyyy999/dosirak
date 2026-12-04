import json
from typing import Any, Literal

from pydantic import Field

from app.engine.block import Block, RunContext, register_block
from app.llm import LLMMessage, LLMUnavailable
from app.llm.usage import DailyLLMLimitReached
from app.schemas.data import DataKey

from .reporting import PeriodConfig, period_data

# chunk_text(A2)가 만드는 조각 목록 키. 조각이 둘 이상이면 조각별 요약 후 합친다(map-reduce).
# TODO(w0): 공용 키가 되면 DataKey.CHUNKS로 옮긴다.
CHUNKS_KEY = "chunks"
MAP_PROMPT = (
    "긴 녹취·글의 한 부분({label})입니다. 나중에 다른 부분 요약과 합쳐 최종 요약을 만듭니다.\n"
    "이 부분의 핵심 내용, 강조된 말, 용어를 빠짐없이 개조식으로 정리하세요(지어내지 않기).\n"
    "최종 요약 지시(참고): {instructions}"
)


class SummarizeConfig(PeriodConfig):
    collection: str | None = Field(
        title="요약할 기록", default=None, description="기간 기록을 읽을 컬렉션 키"
    )
    style: str = Field(title="문체", default="", description="원하는 요약 문체")
    max_chars: int = Field(
        title="최대 글자 수",
        json_schema_extra={"unit": "자"},
        default=300,
        gt=0,
        description="요약문의 최대 글자 수",
    )

    format: Literal["개조식", "서술형", "표"] = Field(
        title="요약 형식", default="개조식", description="요약 형식"
    )
    length: str = Field(title="요약 길이", default="짧게", description="원하는 요약 길이")
    tone: str = Field(title="말투", default="담백하게", description="요약에 사용할 말투")
    instructions: str = Field(
        title="추가 지시", default="", description="요약에 반영할 추가 지시문"
    )
    style_examples: list[str] = Field(
        title="문체 예시", default_factory=list, description="문체 참고용 예시 노트"
    )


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
        chunks = [_chunk(item) for item in data.get(CHUNKS_KEY) or []]
        chunks = [chunk for chunk in chunks if chunk[1].strip()]
        if len(chunks) == 1:
            source = chunks[0][1]
        elif chunks:
            fallback = "요약을 만들지 못해 원문 앞부분을 남깁니다.\n" + " ".join(
                c[1] for c in chunks
            )
            try:
                source = await self._map(ctx, chunks, config)
            except DailyLLMLimitReached:
                raise
            except LLMUnavailable:
                return {DataKey.SUMMARY: fallback[: config.max_chars]}
            fallback = "최종 요약을 만들지 못해 부분 요약을 남깁니다.\n" + source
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
        except DailyLLMLimitReached:
            raise
        except LLMUnavailable:
            summary = fallback
        return {DataKey.SUMMARY: summary[: config.max_chars]}

    async def _map(
        self, ctx: RunContext, chunks: list[tuple[str, str]], config: SummarizeConfig
    ) -> str:
        """조각을 순서대로 요약해 다음 호출의 한도 검사에 직전 비용을 반영한다."""
        partials: list[str] = []
        for label, text in chunks:
            prompt = MAP_PROMPT.format(label=label, instructions=config.instructions or "없음")
            partial = await ctx.call_llm(
                self.name,
                [{"role": "system", "content": prompt}, {"role": "user", "content": text}],
                "small",
            )
            partials.append(f"[{label}]\n{partial.strip()}")
        return "\n\n".join(partials)


def _chunk(item: Any) -> tuple[str, str]:
    """chunks 항목(TextChunk 또는 dict) → (라벨, 글). 라벨은 '0:20:00~0:40:00' 또는 '조각 2'."""
    raw = item.model_dump() if hasattr(item, "model_dump") else dict(item)
    text = str(raw.get("text") or "")
    start, end = raw.get("start_seconds"), raw.get("end_seconds")
    if start is None or end is None:
        return f"조각 {raw.get('index', '?')}", text

    def clock(seconds: float) -> str:
        whole = int(seconds)
        return f"{whole // 3600:d}:{whole % 3600 // 60:02d}:{whole % 60:02d}"

    return f"{clock(start)}~{clock(end)}", text
