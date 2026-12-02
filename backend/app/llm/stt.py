"""STT(음성 → 텍스트) 래퍼. 받아쓰기는 반드시 `call_stt()`를 거친다(SDK 직접 호출 금지).

흐름: 설정 읽기 → 키 확인 → 오디오 검사·분할(25MB 초과 시) → 조각별 받아쓰기(동시 실행)
→ 조각마다 LLMUsage 한 행(오디오 길이 기반 비용) → 원본 기준 타임스탬프로 합치기.

설정(환경변수, 리포 루트 `.env.example` 참고)
- STT_PROVIDER: openai(기본). 현재 openai만 지원한다.
- STT_MODEL: 비우면 whisper-1(구간 타임스탬프를 준다). gpt-4o-transcribe 등도 쓸 수 있다.
- OPENAI_API_KEY: 없으면 LLMUnavailable.
- STT_TIMEOUT_SECONDS, STT_MAX_CONCURRENCY: 조각 하나의 제한 시간, 동시에 보낼 조각 수.

비용: pricing.toml의 [stt."모델"] usd_per_minute × 조각 길이(초, 우리가 디코딩해 잰 값).
LLMUsage의 토큰 수는 0으로 남긴다(오디오는 토큰으로 과금하지 않는다).
"""

import asyncio
import logging
import re
import tomllib
from decimal import ROUND_HALF_UP, Decimal
from functools import cache, lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.llm import LLMContext, LLMUnavailable
from app.llm.audio import AudioPart, split_for_upload
from app.llm.pricing import PRICING_FILE
from app.llm.stt_providers import (
    OpenAISTTProvider,
    STTProvider,
    STTProviderError,
    STTRequest,
    STTResult,
)
from app.llm.usage import record_usage
from app.schemas.data import InputFile

logger = logging.getLogger(__name__)

STTProviderName = Literal["openai"]
DEFAULT_STT_MODELS: dict[STTProviderName, str] = {"openai": "whisper-1"}


class STTSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    stt_provider: STTProviderName = "openai"
    stt_model: str | None = None
    openai_api_key: SecretStr | None = None
    # 조각(최대 10분) 하나의 제한 시간. SDK가 429·5xx·연결 오류를 기본 2회 재시도한다.
    stt_timeout_seconds: float = 300.0
    stt_max_concurrency: int = Field(default=4, ge=1, le=16)

    def model(self) -> str:
        if self.stt_model and self.stt_model.strip():
            return self.stt_model.strip()
        return DEFAULT_STT_MODELS[self.stt_provider]

    def api_key(self) -> str | None:
        if self.openai_api_key is None:
            return None
        return self.openai_api_key.get_secret_value().strip() or None


@lru_cache
def get_stt_settings() -> STTSettings:
    return STTSettings()


class TranscriptSegment(BaseModel):
    """받아쓴 구간 하나. start·end는 원본 녹음 기준 초."""

    start: float = Field(ge=0)
    end: float = Field(ge=0)
    text: str


class Transcript(BaseModel):
    """call_stt 결과. segments는 시간순이고, 모델이 구간을 주지 않으면 조각 단위 구간이다."""

    text: str
    duration_seconds: float = Field(ge=0)
    language: str
    model: str
    segments: list[TranscriptSegment] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# 비용
# ---------------------------------------------------------------------------


@cache
def _stt_prices(path: Path = PRICING_FILE) -> tuple[Decimal, dict[str, Decimal]]:
    raw = tomllib.loads(path.read_text("utf-8"), parse_float=Decimal)
    prices = {name: Decimal(entry["usd_per_minute"]) for name, entry in raw.get("stt", {}).items()}
    return Decimal(raw["usd_krw"]), prices


def stt_cost_krw(model: str, seconds: float) -> int | None:
    """원 단위 정수 비용(반올림). 단가표에 없는 모델이면 None."""
    usd_krw, prices = _stt_prices()
    price = prices.get(model)
    if price is None:
        candidates = [key for key in prices if model.startswith(f"{key}-")]
        if not candidates:
            return None
        price = prices[max(candidates, key=len)]
    minutes = Decimal(str(round(seconds, 3))) / Decimal(60)
    return int((minutes * price * usd_krw).quantize(Decimal(1), rounding=ROUND_HALF_UP))


# ---------------------------------------------------------------------------
# 호출
# ---------------------------------------------------------------------------


def load_stt_settings() -> STTSettings:
    try:
        return get_stt_settings()
    except ValidationError as exc:
        raise LLMUnavailable(f"STT 설정이 잘못되었습니다: {exc}") from exc


def get_stt_provider(settings: STTSettings) -> STTProvider:
    """설정의 STT 프로바이더. 키가 없으면 LLMUnavailable."""
    api_key = settings.api_key()
    if api_key is None:
        raise LLMUnavailable("OPENAI_API_KEY가 설정되지 않아 받아쓰기를 할 수 없습니다.")
    return OpenAISTTProvider(api_key=api_key, timeout=settings.stt_timeout_seconds)


_SPACES = re.compile(r"\s+")


def _clean(text: str) -> str:
    return _SPACES.sub(" ", text).strip()


def merge_parts(
    parts: list[AudioPart], results: list[STTResult], *, language: str, model: str
) -> Transcript:
    """조각 결과를 원본 기준 타임스탬프로 합친다. 구간이 없는 조각은 조각 전체를 한 구간으로."""
    segments: list[TranscriptSegment] = []
    for part, result in zip(parts, results, strict=True):
        part_end = part.start_seconds + part.duration_seconds
        if result.segments:
            for seg in result.segments:
                text = _clean(seg.text)
                if not text:
                    continue
                start = min(part.start_seconds + max(seg.start, 0.0), part_end)
                end = min(part.start_seconds + max(seg.end, seg.start, 0.0), part_end)
                segments.append(TranscriptSegment(start=start, end=max(end, start), text=text))
        elif _clean(result.text):
            segments.append(
                TranscriptSegment(start=part.start_seconds, end=part_end, text=_clean(result.text))
            )
    texts = [_clean(result.text) for result in results]
    duration = sum(part.duration_seconds for part in parts)
    return Transcript(
        text="\n".join(text for text in texts if text),
        duration_seconds=round(duration, 3),
        language=language,
        model=model,
        segments=segments,
    )


async def call_stt(
    ctx: LLMContext,
    block: str,
    audio: InputFile,
    language: str = "ko",
) -> Transcript:
    """녹음을 받아쓴다.

    Args:
        ctx: 사용자·에이전트·DB 세션(사용량 기록용).
        block: 호출한 블록 이름. LLMUsage.block에 기록된다.
        audio: m4a·mp3·wav 파일. 25MB를 넘으면 10분 조각으로 나눠 보낸다.
        language: ISO-639-1 언어 코드(기본 ko).

    Raises:
        LLMUnavailable: 키 없음, 프로바이더 장애·타임아웃(일부 조각만 실패해도).
        AudioFormatError: 지원하지 않거나 읽을 수 없는 오디오(ValueError).
    """
    settings = load_stt_settings()
    provider = get_stt_provider(settings)
    model = settings.model()
    parts = await asyncio.to_thread(split_for_upload, audio.content, audio.filename)

    limit = asyncio.Semaphore(settings.stt_max_concurrency)

    async def transcribe(part: AudioPart) -> STTResult:
        async with limit:
            return await provider.transcribe(
                STTRequest(
                    model=model,
                    filename=part.filename,
                    content_type=part.content_type,
                    content=part.content,
                    language=language,
                )
            )

    outcomes = await asyncio.gather(*(transcribe(p) for p in parts), return_exceptions=True)
    # 성공한 조각은 이미 과금됐으므로 일부가 실패해도 먼저 기록한다(DB 세션은 여기서만 쓴다).
    failures: list[BaseException] = []
    results: list[STTResult] = []
    for part, outcome in zip(parts, outcomes, strict=True):
        if isinstance(outcome, BaseException):
            failures.append(outcome)
            continue
        results.append(outcome)
        cost = stt_cost_krw(outcome.model, part.duration_seconds)
        if cost is None:
            logger.warning("pricing.toml에 STT 단가가 없는 모델입니다(비용 0): %s", outcome.model)
        record_usage(
            ctx.db,
            user_id=ctx.user_id,
            agent_id=ctx.agent_id,
            block=block,
            model=outcome.model,
            input_tokens=0,
            output_tokens=0,
            cost_krw=cost or 0,
        )
    if failures:
        first = failures[0]
        if isinstance(first, STTProviderError):
            raise LLMUnavailable(f"받아쓰기에 실패했습니다({provider.name}): {first}") from first
        raise first
    return merge_parts(parts, results, language=language, model=model)
