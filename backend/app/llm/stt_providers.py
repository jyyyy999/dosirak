"""STT(음성 → 텍스트) 프로바이더 어댑터. 공식 SDK의 받아쓰기 API는 이 파일에서만 호출한다.

블록은 이 파일을 직접 쓰지 않고 app.llm.stt.call_stt()를 거친다(AGENTS.md: SDK 직접 호출 금지).
조각 분할·비용 기록·결과 합치기는 stt.py가 한다.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

import openai


class STTProviderError(Exception):
    """받아쓰기 호출 실패(네트워크, 인증, 429·5xx 재시도 소진, 잘못된 요청 등)."""


@dataclass(frozen=True)
class STTRequest:
    model: str
    filename: str
    content_type: str
    content: bytes
    language: str


@dataclass(frozen=True)
class STTSegmentResult:
    start: float  # 조각 안에서의 초
    end: float
    text: str


@dataclass(frozen=True)
class STTResult:
    text: str
    model: str
    segments: list[STTSegmentResult] = field(default_factory=list)
    duration_seconds: float | None = None  # 프로바이더가 알려준 조각 길이(없을 수 있음)


class STTProvider(Protocol):
    name: str

    async def transcribe(self, request: STTRequest) -> STTResult: ...


def supports_segments(model: str) -> bool:
    """구간 타임스탬프(verbose_json)를 주는 모델인지. gpt-4o-*-transcribe는 json만 준다."""
    return model.startswith("whisper")


class OpenAISTTProvider:
    name = "openai"

    def __init__(
        self,
        api_key: str,
        timeout: float,
        client_factory: Callable[[], Any] | None = None,
    ) -> None:
        self._client_factory = client_factory or (
            lambda: openai.AsyncOpenAI(api_key=api_key, timeout=timeout)
        )

    async def transcribe(self, request: STTRequest) -> STTResult:
        params: dict[str, Any] = {
            "model": request.model,
            "file": (request.filename, request.content, request.content_type),
            "language": request.language,
        }
        if supports_segments(request.model):
            params["response_format"] = "verbose_json"
            params["timestamp_granularities"] = ["segment"]
        else:
            params["response_format"] = "json"
        try:
            async with self._client_factory() as client:
                response = await client.audio.transcriptions.create(**params)
        except openai.APIError as exc:
            raise STTProviderError(f"{type(exc).__name__}: {exc}") from exc

        segments = [
            STTSegmentResult(start=float(s.start), end=float(s.end), text=str(s.text))
            for s in (getattr(response, "segments", None) or [])
        ]
        duration = getattr(response, "duration", None)
        return STTResult(
            text=str(getattr(response, "text", "") or ""),
            model=request.model,
            segments=segments,
            duration_seconds=float(duration) if duration is not None else None,
        )
