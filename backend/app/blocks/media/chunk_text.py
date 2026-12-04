"""chunk_text 블록: 받아쓰기(또는 긴 글)를 분·글자 단위 조각으로 나눠 'chunks'를 만든다."""

from typing import Any, Literal

from pydantic import Field

from app.engine.block import Block, EmptyConfig, RunContext, register_block
from app.schemas.data import DataKey

from .chunking import chunk_by_chars, chunk_by_time, estimate_segments, refine_segments
from .keys import CHUNKS, TRANSCRIPT, LectureTranscript


class ChunkTextConfig(EmptyConfig):
    unit: Literal["minutes", "chars"] = Field(
        title="나누는 기준",
        default="minutes",
        description=(
            "나누는 기준. minutes=녹음 시간 단위(받아쓰기 'transcript'가 있을 때), "
            "chars=글자 수 단위. 시간 정보가 없는 글은 minutes여도 글자 수로 나눈다"
        ),
    )
    minutes: int = Field(
        title="조각 길이",
        json_schema_extra={"unit": "분"},
        default=20,
        ge=1,
        le=180,
        description="unit=minutes일 때 조각 길이(분)",
    )
    chars: int = Field(
        title="조각 글자 수",
        json_schema_extra={"unit": "자"},
        default=6000,
        ge=200,
        le=50_000,
        description="unit=chars(또는 시간 정보 없음)일 때 글자 수",
    )


@register_block
class ChunkText(Block[ChunkTextConfig]):
    name = "chunk_text"
    description = (
        "긴 받아쓰기('transcript') 또는 글('text')을 분 단위(예: 20분) 또는 글자 수 단위 조각으로 "
        "나눠 'chunks'를 만든다. llm_summarize는 'chunks'가 있으면 조각별로 요약한 뒤 합친다. "
        "강의·회의처럼 긴 녹음을 요약할 때 voice_input 다음에 쓴다. 입력이 없으면 건너뛴다."
    )
    config_schema = ChunkTextConfig
    input_keys = ()
    output_keys = (CHUNKS,)

    async def run(
        self, ctx: RunContext, data: dict[str, Any], config: ChunkTextConfig
    ) -> dict[str, Any]:
        raw = data.get(TRANSCRIPT)
        transcript = LectureTranscript.model_validate(raw) if raw is not None else None
        text = transcript.text if transcript else data.get(DataKey.TEXT)
        if not isinstance(text, str) or not text.strip():
            return {}
        if config.unit == "minutes" and transcript and transcript.duration_seconds > 0:
            window = config.minutes * 60
            segments = transcript.segments or estimate_segments(
                transcript.text, transcript.duration_seconds
            )
            chunks = chunk_by_time(
                refine_segments(segments, window), window, transcript.duration_seconds
            )
            if chunks:
                return {CHUNKS: chunks}
        return {CHUNKS: chunk_by_chars(text, config.chars)}
