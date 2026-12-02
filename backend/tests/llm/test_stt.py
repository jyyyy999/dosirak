"""STT 래퍼(call_stt)·오디오 검사/분할·OpenAI 받아쓰기 어댑터. 실제 네트워크는 쓰지 않는다."""

import functools
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import httpx
import openai
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.llm import LLMUnavailable, stt
from app.llm.audio import AudioFormatError, probe_audio, sniff_audio_format, split_for_upload
from app.llm.stt import STTSettings, call_stt, stt_cost_krw
from app.llm.stt_providers import (
    OpenAISTTProvider,
    STTProviderError,
    STTRequest,
    STTResult,
    STTSegmentResult,
)
from app.models import LLMUsage
from app.schemas.data import InputFile
from tests.llm.audio_samples import make_silence, make_tone
from tests.llm.conftest import Ctx

# --- 오디오 검사·분할 -----------------------------------------------------------


@pytest.mark.parametrize("fmt", ["m4a", "mp3", "wav"])
def test_probe_reads_format_and_duration(fmt: Any) -> None:
    info = probe_audio(make_tone(fmt, 3))
    assert info.format == fmt
    assert info.duration_seconds == pytest.approx(3, abs=0.15)


@pytest.mark.parametrize(
    "content",
    [b"", b"hello world, not audio", b"%PDF-1.7 ....", b"\x89PNG\r\n\x1a\n0000"],
)
def test_unknown_bytes_are_rejected(content: bytes) -> None:
    assert sniff_audio_format(content) is None
    with pytest.raises(AudioFormatError, match="m4a, mp3, wav"):
        probe_audio(content)


def test_broken_audio_with_valid_header_is_rejected() -> None:
    with pytest.raises(AudioFormatError):
        probe_audio(b"RIFF\x00\x00\x00\x00WAVEjunkjunkjunk")


def test_small_file_is_sent_as_is() -> None:
    content = make_tone("wav", 2)
    (part,) = split_for_upload(content, "lecture.wav")
    assert part.content == content and part.filename == "lecture.wav"
    assert part.content_type == "audio/wav" and part.start_seconds == 0


@pytest.mark.parametrize("fmt", ["m4a", "wav"])
def test_large_file_is_split_into_m4a_parts_with_offsets(fmt: Any) -> None:
    content = make_silence(fmt, 25)
    parts = split_for_upload(content, "x", max_bytes=len(content) - 1, part_seconds=10)
    assert [p.index for p in parts] == [0, 1, 2]
    assert all(p.content_type == "audio/mp4" and p.filename.endswith(".m4a") for p in parts)
    assert all(len(p.content) < len(content) for p in parts)
    # 조각 시작 = 앞 조각들의 길이 합, 전체 길이는 원본과 같다.
    assert parts[1].start_seconds == pytest.approx(parts[0].duration_seconds)
    assert parts[2].start_seconds == pytest.approx(
        parts[0].duration_seconds + parts[1].duration_seconds
    )
    assert sum(p.duration_seconds for p in parts) == pytest.approx(25, abs=0.2)
    for part in parts:  # 조각마다 혼자서 읽히는 m4a다
        assert probe_audio(part.content).duration_seconds == pytest.approx(
            part.duration_seconds, abs=0.1
        )


# --- 비용 -----------------------------------------------------------------------


def test_cost_is_minutes_times_unit_price_in_won() -> None:
    assert stt_cost_krw("whisper-1", 600) == 87  # 10분 × $0.006 × 1450
    assert stt_cost_krw("whisper-1", 59.746) == 9  # 8.66원 → 반올림
    assert stt_cost_krw("gpt-4o-mini-transcribe", 3600) == 261
    assert stt_cost_krw("gpt-4o-transcribe-2026-03-01", 60) == 9  # 날짜 접미사
    assert stt_cost_krw("unknown-stt", 60) is None


# --- call_stt -------------------------------------------------------------------


@dataclass
class FakeSTT:
    """조각마다 결과를 만들어 주는 가짜 STT. fail_on에 있는 조각 순번은 실패한다."""

    name: str = "fake"
    requests: list[STTRequest] = field(default_factory=list)
    fail_on: set[int] = field(default_factory=set)
    with_segments: bool = True

    async def transcribe(self, request: STTRequest) -> STTResult:
        index = len(self.requests)
        self.requests.append(request)
        if index in self.fail_on:
            raise STTProviderError("APITimeoutError: timeout")
        segments = (
            [
                STTSegmentResult(0.0, 4.0, f" 조각{index} 앞 "),
                STTSegmentResult(5.0, 9.5, f"조각{index} 뒤"),
            ]
            if self.with_segments
            else []
        )
        return STTResult(
            text=f"조각{index} 앞 조각{index} 뒤", model=request.model, segments=segments
        )


@pytest.fixture
def stt_settings(monkeypatch: pytest.MonkeyPatch) -> STTSettings:
    settings = STTSettings(_env_file=None, openai_api_key="test-key")  # type: ignore[call-arg]
    monkeypatch.setattr(stt, "get_stt_settings", lambda: settings)
    return settings


@pytest.fixture
def fake_stt(monkeypatch: pytest.MonkeyPatch, stt_settings: STTSettings) -> FakeSTT:
    fake = FakeSTT()
    monkeypatch.setattr(stt, "get_stt_provider", lambda settings: fake)
    return fake


def usage_rows(db: Session) -> list[LLMUsage]:
    return list(db.scalars(select(LLMUsage).order_by(LLMUsage.id)))


async def test_missing_key_is_llm_unavailable(
    monkeypatch: pytest.MonkeyPatch, ctx: Ctx, db: Session
) -> None:
    settings = STTSettings(_env_file=None, openai_api_key=None)  # type: ignore[call-arg]
    monkeypatch.setattr(stt, "get_stt_settings", lambda: settings)
    audio = InputFile(filename="a.wav", content_type="audio/wav", content=make_tone("wav", 1))
    with pytest.raises(LLMUnavailable, match="OPENAI_API_KEY"):
        await call_stt(ctx, "voice_input", audio)
    assert usage_rows(db) == []


async def test_single_part_transcript_and_usage(fake_stt: FakeSTT, ctx: Ctx, db: Session) -> None:
    audio = InputFile(filename="a.m4a", content_type="audio/mp4", content=make_tone("m4a", 10))
    transcript = await call_stt(ctx, "voice_input", audio, language="ko")
    (request,) = fake_stt.requests
    assert (request.model, request.language, request.filename) == ("whisper-1", "ko", "a.m4a")
    assert transcript.text == "조각0 앞 조각0 뒤"
    assert [(s.start, s.end, s.text) for s in transcript.segments] == [
        (0.0, 4.0, "조각0 앞"),
        (5.0, 9.5, "조각0 뒤"),
    ]
    assert transcript.duration_seconds == pytest.approx(10, abs=0.1)
    (row,) = usage_rows(db)
    assert (row.block, row.model, row.input_tokens, row.output_tokens) == (
        "voice_input", "whisper-1", 0, 0,
    )  # fmt: skip
    assert row.cost_krw == 1  # 10초 = 1.45원 → 1원
    assert (row.user_id, row.agent_id) == (ctx.user_id, ctx.agent_id)


async def test_large_audio_is_split_and_timestamps_are_shifted(
    fake_stt: FakeSTT, ctx: Ctx, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    content = make_silence("m4a", 41 * 60)
    monkeypatch.setattr(
        stt, "split_for_upload", functools.partial(split_for_upload, max_bytes=len(content) - 1)
    )
    audio = InputFile(filename="lecture.m4a", content_type="audio/mp4", content=content)
    transcript = await call_stt(ctx, "voice_input", audio)

    assert len(fake_stt.requests) == 5  # 10분 × 4 + 1분
    assert all(r.content_type == "audio/mp4" for r in fake_stt.requests)
    starts = [s.start for s in transcript.segments if s.text.endswith("앞")]
    assert starts == pytest.approx([0, 600.06, 1200.13, 1800.19, 2400.25], abs=0.05)
    assert transcript.duration_seconds == pytest.approx(2460, abs=0.5)
    assert transcript.text.splitlines()[0] == "조각0 앞 조각0 뒤"
    rows = usage_rows(db)
    assert len(rows) == 5 and {r.block for r in rows} == {"voice_input"}
    assert [r.cost_krw for r in rows] == [87, 87, 87, 87, 9]


async def test_parts_without_segments_become_one_segment_each(
    fake_stt: FakeSTT, ctx: Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_stt.with_segments = False
    content = make_silence("m4a", 25)
    monkeypatch.setattr(
        stt,
        "split_for_upload",
        functools.partial(split_for_upload, max_bytes=len(content) - 1, part_seconds=10),
    )
    audio = InputFile(filename="a.m4a", content_type="audio/mp4", content=content)
    transcript = await call_stt(ctx, "voice_input", audio)
    assert [round(s.start) for s in transcript.segments] == [0, 10, 20]
    assert transcript.segments[0].text == "조각0 앞 조각0 뒤"


async def test_failed_part_records_spent_usage_then_raises(
    fake_stt: FakeSTT, ctx: Ctx, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_stt.fail_on = {1}
    content = make_silence("m4a", 25)
    monkeypatch.setattr(
        stt,
        "split_for_upload",
        functools.partial(split_for_upload, max_bytes=len(content) - 1, part_seconds=10),
    )
    audio = InputFile(filename="a.m4a", content_type="audio/mp4", content=content)
    with pytest.raises(LLMUnavailable, match="받아쓰기에 실패"):
        await call_stt(ctx, "voice_input", audio)
    assert len(usage_rows(db)) == 2  # 성공한 두 조각은 이미 과금됐다


async def test_invalid_audio_raises_format_error(fake_stt: FakeSTT, ctx: Ctx) -> None:
    audio = InputFile(filename="a.txt", content_type="text/plain", content=b"not audio at all")
    with pytest.raises(AudioFormatError):
        await call_stt(ctx, "voice_input", audio)
    assert fake_stt.requests == []


# --- OpenAI 어댑터 ----------------------------------------------------------------


class FakeTranscriptions:
    def __init__(self, response: Any = None, error: Exception | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self.response = response
        self.error = error

    async def create(self, **params: Any) -> Any:
        self.calls.append(params)
        if self.error:
            raise self.error
        return self.response


class FakeClient:
    def __init__(self, transcriptions: FakeTranscriptions) -> None:
        self.audio = SimpleNamespace(transcriptions=transcriptions)

    async def __aenter__(self) -> "FakeClient":
        return self

    async def __aexit__(self, *args: Any) -> None:
        return None


def request(model: str) -> STTRequest:
    return STTRequest(
        model=model, filename="p.m4a", content_type="audio/mp4", content=b"x", language="ko"
    )


async def test_openai_whisper_asks_for_segments() -> None:
    response = SimpleNamespace(
        text="안녕하세요",
        duration=12.5,
        segments=[SimpleNamespace(start=0.0, end=2.0, text="안녕하세요")],
    )
    calls = FakeTranscriptions(response)
    provider = OpenAISTTProvider("k", 10, client_factory=lambda: FakeClient(calls))
    result = await provider.transcribe(request("whisper-1"))
    (params,) = calls.calls
    assert params["response_format"] == "verbose_json"
    assert params["timestamp_granularities"] == ["segment"]
    assert params["file"] == ("p.m4a", b"x", "audio/mp4") and params["language"] == "ko"
    assert result.text == "안녕하세요" and result.duration_seconds == 12.5
    assert result.segments == [STTSegmentResult(0.0, 2.0, "안녕하세요")]


async def test_openai_gpt4o_transcribe_uses_plain_json() -> None:
    calls = FakeTranscriptions(SimpleNamespace(text="텍스트"))
    provider = OpenAISTTProvider("k", 10, client_factory=lambda: FakeClient(calls))
    result = await provider.transcribe(request("gpt-4o-transcribe"))
    assert calls.calls[0]["response_format"] == "json"
    assert "timestamp_granularities" not in calls.calls[0]
    assert result.segments == [] and result.duration_seconds is None


async def test_openai_errors_become_provider_errors() -> None:
    error = openai.APIConnectionError(request=httpx.Request("POST", "https://example.invalid"))
    calls = FakeTranscriptions(error=error)
    provider = OpenAISTTProvider("k", 10, client_factory=lambda: FakeClient(calls))
    with pytest.raises(STTProviderError, match="APIConnectionError"):
        await provider.transcribe(request("whisper-1"))


def test_settings_default_model_and_blank_key() -> None:
    settings = STTSettings(_env_file=None, openai_api_key="  ")  # type: ignore[call-arg]
    assert settings.model() == "whisper-1" and settings.api_key() is None
    custom = STTSettings(_env_file=None, stt_model=" gpt-4o-transcribe ")  # type: ignore[call-arg]
    assert custom.model() == "gpt-4o-transcribe"
