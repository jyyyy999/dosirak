"""voice_input 블록: 녹음(m4a·mp3·wav, 최대 3시간)을 받아써서 text와 transcript를 만든다."""

import base64
import binascii
from typing import Any

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

from app.engine.block import Block, EmptyConfig, RunContext, register_block
from app.llm.audio import AudioFormatError, probe_audio
from app.llm.stt import call_stt
from app.schemas.data import DataKey, InputFile

from .keys import AUDIO, TRANSCRIPT, LectureTranscript

MAX_MINUTES = 180
# 업로드 크기 상한. 앱은 모노 32kbps로 녹음해 3시간 ≈ 43MB다(고음질 녹음도 여유 있게 받는다).
MAX_AUDIO_BYTES = 300 * 1024 * 1024
# 컨테이너가 알려주는 길이는 반올림 오차가 있어 몇 초는 봐준다.
DURATION_GRACE_SECONDS = 5


class AudioPayload(BaseModel):
    """JSON 실행(/agents/{id}/run)으로 보내는 녹음.

    TODO(w1): 업로드 API(/agents/{id}/run/upload)가 kind "audio"를 받으면 앱은 multipart로 보내고
    이 JSON 경로는 지운다. 그때는 data["audio"]에 InputFile이 들어온다.
    """

    model_config = ConfigDict(extra="forbid")

    filename: str = Field(default="recording.m4a", max_length=200)
    content_type: str = Field(default="", max_length=100)
    data_base64: str = Field(min_length=1)
    recorded_at: AwareDatetime | None = None


class VoiceInputConfig(EmptyConfig):
    max_minutes: int = Field(
        title="최대 녹음 길이",
        json_schema_extra={"unit": "분"},
        default=MAX_MINUTES,
        ge=1,
        le=MAX_MINUTES,
        description="받을 수 있는 녹음 길이(분)",
    )
    language: str = Field(
        title="녹음 언어",
        default="ko",
        pattern=r"^[a-z]{2}$",
        description="녹음 언어(ISO 639-1, 예: ko, en)",
    )


def read_audio(value: Any) -> tuple[InputFile, AwareDatetime | None]:
    """data["audio"]를 InputFile로. 크기를 넘거나 형식이 틀리면 한국어 ValueError."""
    if isinstance(value, InputFile):
        file, recorded_at = value, None
    else:
        try:
            payload = AudioPayload.model_validate(value)
        except ValidationError as exc:
            raise ValueError("녹음 데이터 형식이 올바르지 않아요.") from exc
        if len(payload.data_base64) > MAX_AUDIO_BYTES * 4 // 3 + 4:
            raise ValueError("녹음 파일이 너무 커요(최대 300MB).")
        try:
            content = base64.b64decode(payload.data_base64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError("녹음 데이터를 읽을 수 없어요(base64).") from exc
        file = InputFile(
            filename=payload.filename, content_type=payload.content_type, content=content
        )
        recorded_at = payload.recorded_at
    if not file.content:
        raise ValueError("빈 녹음 파일이에요.")
    if len(file.content) > MAX_AUDIO_BYTES:
        raise ValueError("녹음 파일이 너무 커요(최대 300MB).")
    return file, recorded_at


@register_block
class VoiceInput(Block[VoiceInputConfig]):
    name = "voice_input"
    description = (
        "녹음 파일(입력 키 'audio', m4a·mp3·wav, 최대 3시간)을 받아써서 'text'(전체 글)와 "
        "'transcript'(시간 구간·길이·녹음 시각)를 만든다. 25MB가 넘는 녹음은 나눠서 받아쓴다. "
        "강의·회의 녹음 요약의 첫 단계로 쓴다. 'audio'가 없으면 아무것도 하지 않는다."
    )
    config_schema = VoiceInputConfig
    input_keys = ()
    output_keys = (DataKey.TEXT, TRANSCRIPT)

    async def run(
        self, ctx: RunContext, data: dict[str, Any], config: VoiceInputConfig
    ) -> dict[str, Any]:
        if AUDIO not in data:
            return {}
        file, recorded_at = read_audio(data[AUDIO])
        try:
            info = probe_audio(file.content)
        except AudioFormatError as exc:
            raise ValueError(str(exc)) from exc
        if info.duration_seconds > config.max_minutes * 60 + DURATION_GRACE_SECONDS:
            raise ValueError(
                f"녹음이 너무 길어요. {config.max_minutes}분까지 받을 수 있어요"
                f"(받은 녹음 {round(info.duration_seconds / 60)}분)."
            )
        transcript = await call_stt(ctx, self.name, file, language=config.language)
        if not transcript.text.strip():
            raise ValueError("녹음에서 말소리를 찾지 못했어요.")
        result = LectureTranscript(**transcript.model_dump(), recorded_at=recorded_at)
        return {DataKey.TEXT: transcript.text, TRANSCRIPT: result}
