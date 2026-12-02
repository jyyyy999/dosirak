"""voice_input·chunk_text·summary_record 블록과 llm_summarize map-reduce. STT·LLM은 가짜."""

import base64
import copy
from datetime import time
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.blocks.generic.llm_summarize import LLMSummarize
from app.blocks.media.chunk_text import ChunkText
from app.blocks.media.chunking import (
    chunk_by_chars,
    chunk_by_time,
    estimate_segments,
    refine_segments,
    split_sentences,
)
from app.blocks.media.keys import CHUNKS, TRANSCRIPT, LectureTranscript, TextChunk
from app.blocks.media.summary_record import SummaryRecord, truncate_text
from app.blocks.media.voice_input import VoiceInput
from app.engine.block import RunContext
from app.llm import stt
from app.llm.stt import STTSettings, Transcript, TranscriptSegment
from app.llm.stt_providers import STTRequest, STTResult, STTSegmentResult
from app.models import Course, LLMUsage
from app.records.validation import MAX_TEXT_CHARS
from app.schemas.data import DataKey, InputFile, RecordCandidate
from app.templates import load_template
from tests.llm.audio_samples import make_silence, make_tone
from tests.media.helpers import NOW, ScriptedLLM, template_ctx, unavailable


def seg(start: float, end: float, text: str) -> TranscriptSegment:
    return TranscriptSegment(start=start, end=end, text=text)


def transcript(
    segments: list[TranscriptSegment], duration: float, **extra: Any
) -> LectureTranscript:
    return LectureTranscript(
        text=" ".join(s.text for s in segments),
        duration_seconds=duration,
        language="ko",
        model="whisper-1",
        segments=segments,
        **extra,
    )


# --- 순수 분할 함수 -------------------------------------------------------------


def test_split_sentences_keeps_quotes_and_newlines() -> None:
    assert split_sentences('스택은 "LIFO"입니다." 큐는요? 선입선출!\n다음 시간') == [
        '스택은 "LIFO"입니다."', "큐는요?", "선입선출!", "다음 시간",
    ]  # fmt: skip


def test_chunk_by_chars_respects_size_and_sentences() -> None:
    text = "가나다라마. " * 10 + "바" * 25
    chunks = chunk_by_chars(text, 20)
    assert all(len(c.text) <= 20 for c in chunks)
    assert chunks[0].text == "가나다라마. 가나다라마. 가나다라마."
    assert [c.index for c in chunks] == list(range(1, len(chunks) + 1))
    assert "".join(c.text for c in chunks[-2:]) == "바" * 25  # 긴 문장은 잘라서 넣는다
    assert all(c.start_seconds is None for c in chunks)


def test_chunk_by_time_groups_by_window_and_skips_silence() -> None:
    segments = [
        seg(0, 30, "도입"),
        seg(1190, 1210, "스택"),
        seg(1250, 1300, "큐"),
        seg(3000, 3010, "정리"),  # 40~60분 구간: 20~40분에는 말이 없음
    ]
    chunks = chunk_by_time(segments, 1200, 3050)
    assert [(c.index, c.text, c.start_seconds, c.end_seconds) for c in chunks] == [
        (1, "도입 스택", 0, 1200),
        (2, "큐", 1200, 2400),
        (3, "정리", 2400, 3050),
    ]
    assert chunks[2].label(3) == "0:40:00~0:50:50"
    assert TextChunk(index=2, text="x").label(5) == "조각 2/5"


def test_estimate_and_refine_coarse_segments() -> None:
    estimated = estimate_segments("하나. 둘둘. 셋셋셋.", 90)
    assert [round(s.start) for s in estimated] == [0, 27, 54]  # 글자 수 비율(3·3·4자)
    coarse = [seg(600, 1800, "앞부분 설명. 뒷부분 설명.")]  # 구간 없는 모델의 조각 단위 결과
    refined = refine_segments(coarse, 600)
    assert [(s.start, s.text) for s in refined] == [(600, "앞부분 설명."), (1200, "뒷부분 설명.")]


# --- chunk_text -------------------------------------------------------------------


async def run_block(block: Any, ctx: RunContext, data: dict[str, Any], **config: Any) -> Any:
    return await block.run(ctx, data, block.parse_config(config))


async def test_chunk_text_by_minutes_from_transcript(db: Session) -> None:
    ctx = template_ctx(db, "lecture_summary")
    data = {TRANSCRIPT: transcript([seg(0, 10, "가"), seg(1300, 1310, "나")], 1500)}
    out = await run_block(ChunkText(), ctx, data, minutes=20)
    assert [(c.text, c.start_seconds, c.end_seconds) for c in out[CHUNKS]] == [
        ("가", 0, 1200),
        ("나", 1200, 1500),
    ]


async def test_chunk_text_estimates_when_transcript_has_no_segments(db: Session) -> None:
    ctx = template_ctx(db, "lecture_summary")
    raw = transcript([], 2400).model_copy(update={"text": "첫째 문장입니다. 둘째 문장입니다."})
    out = await run_block(ChunkText(), ctx, {TRANSCRIPT: raw.model_dump()}, minutes=20)
    assert [c.start_seconds for c in out[CHUNKS]] == [0, 1200]


async def test_chunk_text_falls_back_to_chars_for_plain_text(db: Session) -> None:
    ctx = template_ctx(db, "lecture_summary")
    out = await run_block(ChunkText(), ctx, {DataKey.TEXT: "가. " * 300}, minutes=20, chars=200)
    assert len(out[CHUNKS]) > 1 and all(len(c.text) <= 200 for c in out[CHUNKS])
    assert await run_block(ChunkText(), ctx, {}) == {}


# --- voice_input -----------------------------------------------------------------


class FakeSTT:
    name = "fake"

    def __init__(self, text: str = "오늘은 스택을 배웁니다. 시험에 나옵니다.") -> None:
        self.text = text
        self.requests: list[STTRequest] = []

    async def transcribe(self, request: STTRequest) -> STTResult:
        self.requests.append(request)
        segments = [STTSegmentResult(0.0, 3.0, self.text)] if self.text else []
        return STTResult(text=self.text, model=request.model, segments=segments)


@pytest.fixture
def fake_stt(monkeypatch: pytest.MonkeyPatch) -> FakeSTT:
    fake = FakeSTT()
    settings = STTSettings(_env_file=None, openai_api_key="k")  # type: ignore[call-arg]
    monkeypatch.setattr(stt, "get_stt_settings", lambda: settings)
    monkeypatch.setattr(stt, "get_stt_provider", lambda _s: fake)
    return fake


def payload(content: bytes, **extra: Any) -> dict[str, Any]:
    return {
        "filename": "lecture.m4a",
        "content_type": "audio/mp4",
        "data_base64": base64.b64encode(content).decode(),
        **extra,
    }


async def test_voice_input_transcribes_base64_audio(db: Session, fake_stt: FakeSTT) -> None:
    ctx = template_ctx(db, "lecture_summary")
    data = {"audio": payload(make_tone("m4a", 4), recorded_at="2026-12-02T10:01:00+09:00")}
    out = await run_block(VoiceInput(), ctx, data)
    assert out[DataKey.TEXT] == "오늘은 스택을 배웁니다. 시험에 나옵니다."
    result = out[TRANSCRIPT]
    assert isinstance(result, LectureTranscript)
    assert result.recorded_at is not None and result.recorded_at.isoformat() == (
        "2026-12-02T10:01:00+09:00"
    )
    assert result.duration_seconds == pytest.approx(4, abs=0.1)
    (request,) = fake_stt.requests
    assert request.language == "ko" and request.filename == "lecture.m4a"
    assert db.query(LLMUsage).filter_by(block="voice_input").count() == 1


async def test_voice_input_accepts_input_file(db: Session, fake_stt: FakeSTT) -> None:
    ctx = template_ctx(db, "lecture_summary")
    file = InputFile(filename="a.mp3", content_type="audio/mpeg", content=make_tone("mp3", 2))
    out = await run_block(VoiceInput(), ctx, {"audio": file}, language="en")
    assert out[TRANSCRIPT].recorded_at is None
    assert fake_stt.requests[0].language == "en"


async def test_voice_input_skips_without_audio(db: Session, fake_stt: FakeSTT) -> None:
    ctx = template_ctx(db, "lecture_summary")
    assert await run_block(VoiceInput(), ctx, {DataKey.TEXT: "글"}) == {}
    assert fake_stt.requests == []


@pytest.mark.parametrize(
    ("audio", "message"),
    [
        ({"data_base64": "!!!"}, "base64"),
        ({"data_base64": "", "filename": "a"}, "형식"),
        ({"data_base64": "aGk=", "unknown": 1}, "형식"),
        ("문자열", "형식"),
    ],
)
async def test_voice_input_rejects_bad_payload(
    db: Session, fake_stt: FakeSTT, audio: Any, message: str
) -> None:
    ctx = template_ctx(db, "lecture_summary")
    with pytest.raises(ValueError, match=message):
        await run_block(VoiceInput(), ctx, {"audio": audio})
    assert fake_stt.requests == []


async def test_voice_input_rejects_unsupported_format(db: Session, fake_stt: FakeSTT) -> None:
    ctx = template_ctx(db, "lecture_summary")
    with pytest.raises(ValueError, match="m4a, mp3, wav"):
        await run_block(VoiceInput(), ctx, {"audio": payload(b"OggS\x00\x02 not supported")})


async def test_voice_input_rejects_too_long_recording(db: Session, fake_stt: FakeSTT) -> None:
    ctx = template_ctx(db, "lecture_summary")
    with pytest.raises(ValueError, match="1분까지"):
        await run_block(
            VoiceInput(), ctx, {"audio": payload(make_silence("m4a", 70))}, max_minutes=1
        )
    assert fake_stt.requests == []  # 받아쓰기 전에 거른다(비용 없음)


def test_voice_input_max_is_three_hours() -> None:
    with pytest.raises(ValueError):
        VoiceInput().parse_config({"max_minutes": 181})


async def test_voice_input_rejects_silent_transcript(db: Session, fake_stt: FakeSTT) -> None:
    fake_stt.text = ""
    ctx = template_ctx(db, "lecture_summary")
    with pytest.raises(ValueError, match="말소리"):
        await run_block(VoiceInput(), ctx, {"audio": payload(make_tone("wav", 1))})


# --- summary_record ---------------------------------------------------------------


def lecture_collections(options: list[str]) -> list[dict[str, Any]]:
    collections = copy.deepcopy(load_template("lecture_summary")["collections"])
    course = next(f for f in collections[0]["fields"] if f["key"] == "course")
    course["options"] = options
    return collections


def add_course(db: Session, ctx: RunContext, name: str, weekday: int, start: str, end: str) -> None:
    db.add(
        Course(
            user_id=ctx.user_id,
            name=name,
            weekday=weekday,
            start_time=time.fromisoformat(start),
            end_time=time.fromisoformat(end),
        )
    )
    db.flush()


async def test_summary_record_uses_timetable_course_at_recording_time(db: Session) -> None:
    ctx = template_ctx(db, "lecture_summary", collections=lecture_collections(["자료구조", "기타"]))
    add_course(db, ctx, "자료구조", 2, "10:00", "11:15")  # 수요일
    add_course(db, ctx, "운영체제", 2, "13:00", "14:15")
    data = {
        DataKey.SUMMARY: "## 핵심 개념\n| 개념 | 설명 |",
        TRANSCRIPT: transcript([seg(0, 5, "가")], 75 * 60 + 29, recorded_at=NOW),
    }
    out = await run_block(SummaryRecord(), ctx, data, collection="lecture_notes")
    (candidate,) = out[DataKey.RECORDS]
    assert isinstance(candidate, RecordCandidate)
    assert candidate.occurred_at == NOW
    assert candidate.data == {
        "summary": "## 핵심 개념\n| 개념 | 설명 |",
        "date": "2026-12-02",
        "course": "자료구조",
        "duration_min": 75,
    }


async def test_summary_record_prefers_course_chosen_in_app(db: Session) -> None:
    ctx = template_ctx(db, "lecture_summary", collections=lecture_collections(["운영체제", "기타"]))
    add_course(db, ctx, "운영체제", 4, "09:00", "10:15")
    data = {DataKey.SUMMARY: "요약", "course": "운영 체제"}  # 띄어쓰기가 달라도 시간표 이름으로
    out = await run_block(SummaryRecord(), ctx, data, collection="lecture_notes")
    assert out[DataKey.RECORDS][0].data["course"] == "운영체제"
    assert "duration_min" not in out[DataKey.RECORDS][0].data  # 녹음이 아니면 길이 없음


async def test_summary_record_unknown_course_falls_back_and_keeps_name(db: Session) -> None:
    ctx = template_ctx(db, "lecture_summary")  # 템플릿 기본 선택지는 ["기타"]
    add_course(db, ctx, "자료구조", 2, "10:00", "11:15")
    out = await run_block(
        SummaryRecord(), ctx, {DataKey.SUMMARY: "요약 본문"}, collection="lecture_notes"
    )
    (candidate,) = out[DataKey.RECORDS]
    assert candidate.data["course"] == "기타"
    assert candidate.data["summary"] == "과목: 자료구조\n\n요약 본문"


async def test_summary_record_without_course_or_summary(db: Session) -> None:
    ctx = template_ctx(db, "lecture_summary")
    out = await run_block(
        SummaryRecord(), ctx, {DataKey.SUMMARY: "요약"}, collection="lecture_notes"
    )
    assert out[DataKey.RECORDS][0].data == {
        "summary": "요약",
        "date": "2026-12-02",
        "course": "기타",
    }
    assert await run_block(SummaryRecord(), ctx, {}, collection="lecture_notes") == {}
    with pytest.raises(ValueError, match="컬렉션"):
        await run_block(SummaryRecord(), ctx, {DataKey.SUMMARY: "요약"}, collection="nope")


def test_truncate_text_cuts_on_line_boundary() -> None:
    text = "\n".join(f"{i:04d} " + "가" * 95 for i in range(40))  # 약 4000자
    cut = truncate_text(text)
    assert len(cut) <= MAX_TEXT_CHARS and cut.endswith("이하 생략)")
    assert cut.split("\n…")[0].splitlines()[-1].endswith("가")  # 줄 중간에서 자르지 않음
    assert truncate_text("짧은 글") == "짧은 글"


# --- llm_summarize map-reduce -----------------------------------------------------


def chunks(*texts: str) -> list[TextChunk]:
    return [
        TextChunk(index=i, text=t, start_seconds=(i - 1) * 1200, end_seconds=i * 1200)
        for i, t in enumerate(texts, start=1)
    ]


def lecture_llm(system: str, user: str) -> str:
    if "한 부분(" in system:
        return f"부분요약<{user}>"
    return "## 핵심 개념\n최종"


async def test_llm_summarize_maps_each_chunk_then_reduces(db: Session) -> None:
    llm = ScriptedLLM(lecture_llm)
    ctx = template_ctx(db, "lecture_summary", llm=llm)
    config = load_template("lecture_summary")["steps"][2]["config"]
    data = {CHUNKS: chunks("스택", "큐", "트리"), DataKey.TEXT: "전체 원문"}
    out = await run_block(LLMSummarize(), ctx, data, **config)
    assert out == {DataKey.SUMMARY: "## 핵심 개념\n최종"}
    maps, reduce = llm.calls[:3], llm.calls[3]
    assert [c["user"] for c in maps] == ["스택", "큐", "트리"]
    assert "0:20:00~0:40:00" in maps[1]["system"] and "예상문제" in maps[1]["system"]
    assert reduce["user"] == (
        "[0:00:00~0:20:00]\n부분요약<스택>\n\n[0:20:00~0:40:00]\n부분요약<큐>\n\n"
        "[0:40:00~1:00:00]\n부분요약<트리>"
    )
    assert "최대 2000자" in reduce["system"] and "⭐" in reduce["system"]
    assert {c["block"] for c in llm.calls} == {"llm_summarize"} and len(llm.calls) == 4


async def test_llm_summarize_single_chunk_is_one_call(db: Session) -> None:
    llm = ScriptedLLM(lecture_llm)
    ctx = template_ctx(db, "lecture_summary", llm=llm)
    out = await run_block(LLMSummarize(), ctx, {CHUNKS: [{"index": 1, "text": "짧은 강의"}]})
    assert out[DataKey.SUMMARY] == "## 핵심 개념\n최종"
    assert [c["user"] for c in llm.calls] == ["짧은 강의"]


async def test_llm_summarize_chunks_without_llm_keeps_raw_text(db: Session) -> None:
    ctx = template_ctx(db, "lecture_summary", llm=ScriptedLLM(unavailable))
    out = await run_block(LLMSummarize(), ctx, {CHUNKS: chunks("스택 설명", "큐 설명")})
    assert out[DataKey.SUMMARY] == "요약을 만들지 못해 원문 앞부분을 남깁니다.\n스택 설명 큐 설명"


async def test_llm_summarize_reduce_failure_keeps_partials(db: Session) -> None:
    def reply(system: str, user: str) -> str | Exception:
        return f"부분<{user}>" if "한 부분(" in system else unavailable(system, user)

    ctx = template_ctx(db, "lecture_summary", llm=ScriptedLLM(reply))
    out = await run_block(LLMSummarize(), ctx, {CHUNKS: chunks("가", "나")})
    assert out[DataKey.SUMMARY].startswith("최종 요약을 만들지 못해 부분 요약을 남깁니다.\n")
    assert "부분<가>" in out[DataKey.SUMMARY] and "부분<나>" in out[DataKey.SUMMARY]


def test_transcript_model_round_trip() -> None:
    plain = Transcript(text="a", duration_seconds=1, language="ko", model="whisper-1")
    assert LectureTranscript.model_validate(plain.model_dump()).recorded_at is None
