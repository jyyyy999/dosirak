"""summary_record 블록: 요약('summary')을 컬렉션 기록 후보('records')로 만든다.

강의 요약이면 날짜(녹음 날짜), 과목(앱에서 고른 과목 또는 녹음 시각의 시간표 수업), 요약,
원문 길이(분)를 채운다. 저장은 다음 단계의 save_records가 한다.
"""

import math
from datetime import datetime, timedelta
from typing import Any

from pydantic import Field
from sqlalchemy import select

from app.blocks.schedule.course_match import CourseRef, match_course
from app.engine.block import SEOUL, Block, EmptyConfig, RunContext, register_block
from app.models import Course
from app.records.spec import CollectionField
from app.records.validation import MAX_TEXT_CHARS
from app.schemas.data import DataKey, RecordCandidate

from .keys import COURSE, TRANSCRIPT, LectureTranscript, recorded_at_or

TRUNCATED_NOTE = "\n…(기록 글자 수 제한으로 이하 생략)"
# 녹음을 수업 시작 조금 전에 켜도 그 수업으로 본다.
EARLY_START = timedelta(minutes=15)


class SummaryRecordConfig(EmptyConfig):
    collection: str = Field(
        title="기록할 냉장고", min_length=1, description="기록을 만들 컬렉션 키"
    )
    summary_field: str = Field(
        title="요약 항목", default="summary", description="요약을 넣을 필드 키(text)"
    )
    date_field: str | None = Field(
        title="날짜 항목",
        default="date",
        description="녹음 날짜를 넣을 필드 키(date·datetime). null이면 안 넣음",
    )
    course_field: str | None = Field(
        title="과목 항목",
        default="course",
        description="과목을 넣을 필드 키(select·text). null이면 안 넣음",
    )
    duration_field: str | None = Field(
        title="녹음 길이 항목",
        default="duration_min",
        description="원문(녹음) 길이(분)를 넣을 필드 키. null이면 안 넣음",
    )
    fallback_course: str = Field(
        title="기본 과목",
        default="기타",
        min_length=1,
        max_length=50,
        description="과목을 못 찾았거나 select 선택지에 없을 때 넣을 값(선택지에 있어야 함)",
    )


def truncate_text(text: str, limit: int = MAX_TEXT_CHARS) -> str:
    """limit자를 넘으면 줄 경계에서 자르고 생략 표시를 붙인다."""
    text = text.strip()
    if len(text) <= limit:
        return text
    room = limit - len(TRUNCATED_NOTE)
    cut = text.rfind("\n", 0, room)
    return text[: cut if cut > room // 2 else room].rstrip() + TRUNCATED_NOTE


def course_at(courses: list[Course], moment: datetime) -> str | None:
    """녹음 시작 시각(서울)에 진행 중인(또는 15분 안에 시작하는) 수업 이름."""
    local = moment.astimezone(SEOUL)
    for course in sorted(courses, key=lambda c: (c.start_time, c.id)):
        if course.weekday != local.weekday():
            continue
        start = datetime.combine(local.date(), course.start_time, SEOUL)
        end = datetime.combine(local.date(), course.end_time, SEOUL)
        if start - EARLY_START <= local < end:
            return course.name
    return None


def resolve_course(chosen: str | None, courses: list[Course], recorded_at: datetime) -> str | None:
    """앱에서 고른 과목(시간표 이름으로 맞춤) → 없으면 녹음 시각의 수업."""
    if chosen and chosen.strip():
        refs = [CourseRef(c.id, c.name) for c in courses]
        matched = match_course(chosen, refs)
        by_id = {c.id: c.name for c in courses}
        return by_id[matched] if matched is not None else chosen.strip()
    return course_at(courses, recorded_at)


def course_value(field: CollectionField, name: str | None, fallback: str) -> str | None:
    if field.type != "select":
        return name or None
    options = field.options or []
    if name in options:
        return name
    return fallback if fallback in options else None


def _date_value(field: CollectionField, moment: datetime) -> str | None:
    if field.type == "date":
        return moment.astimezone(SEOUL).date().isoformat()
    if field.type == "datetime":
        return moment.isoformat()
    return None


@register_block
class SummaryRecord(Block[SummaryRecordConfig]):
    name = "summary_record"
    description = (
        "요약('summary')을 컬렉션 기록 후보('records')로 만든다. 받아쓰기('transcript')가 있으면 "
        "녹음 날짜·원문 길이(분)를, 과목 필드가 있으면 앱에서 고른 과목('course') 또는 녹음 시각의 "
        "시간표 수업을 채운다. llm_summarize 다음, save_records 앞에 쓴다. 요약이 없으면 건너뛴다."
    )
    config_schema = SummaryRecordConfig
    input_keys = ()
    output_keys = (DataKey.RECORDS,)

    async def run(
        self, ctx: RunContext, data: dict[str, Any], config: SummaryRecordConfig
    ) -> dict[str, Any]:
        summary = data.get(DataKey.SUMMARY)
        if not isinstance(summary, str) or not summary.strip():
            return {}
        view = ctx.get_collection(config.collection)
        if view is None:
            raise ValueError(f"컬렉션 '{config.collection}'을 찾을 수 없습니다.")
        fields = view.spec.field_map()
        raw = data.get(TRANSCRIPT)
        transcript = LectureTranscript.model_validate(raw) if raw is not None else None
        recorded_at = recorded_at_or(transcript, ctx.now)

        values: dict[str, Any] = {config.summary_field: truncate_text(summary)}
        if config.date_field in fields:
            date_value = _date_value(fields[config.date_field], recorded_at)
            if date_value is not None:
                values[config.date_field] = date_value
        if config.duration_field in fields and transcript and transcript.duration_seconds > 0:
            values[config.duration_field] = max(
                1, math.floor(transcript.duration_seconds / 60 + 0.5)
            )
        if config.course_field in fields:
            courses = list(ctx.db.scalars(select(Course).where(Course.user_id == ctx.user_id)))
            chosen = data.get(COURSE)
            name = resolve_course(chosen if isinstance(chosen, str) else None, courses, recorded_at)
            value = course_value(fields[config.course_field], name, config.fallback_course)
            if value is not None:
                values[config.course_field] = value
            if name and value != name:
                # 선택지에 없는 과목은 요약 첫 줄에 남겨 잃어버리지 않게 한다.
                values[config.summary_field] = truncate_text(f"과목: {name}\n\n{summary}")

        candidate = RecordCandidate(
            collection=view.key, occurred_at=recorded_at, data=values, confidence=None
        )
        return {DataKey.RECORDS: [*data.get(DataKey.RECORDS, []), candidate]}
