"""save_assignments 블록: llm_extract가 뽑은 과제 후보를 과제(Assignment)로 저장한다.

흐름: 과제 공지 텍스트 → llm_extract(과목·과제명·마감일시, 컬렉션 스키마 사용) → 이 블록.
추출용 컬렉션(기본 assignment_notice)은 구조화 출력 스키마를 빌리는 용도라 기록은 남기지 않는다.
"""

from datetime import datetime
from functools import partial
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.blocks.schedule.course_match import CourseRef, match_course
from app.engine import triggers
from app.engine.block import Block, RunContext, register_block
from app.engine.runner import after_commit
from app.models import Assignment, Course
from app.records.validation import validate_record
from app.schemas.data import DataKey, RecordCandidate

SAVED_ASSIGNMENT_IDS = "saved_assignment_ids"
MAX_TITLE_CHARS = 200  # Assignment.title 길이
FIELD_COURSE, FIELD_TITLE, FIELD_DUE = "course", "title", "due_at"


class SaveAssignmentsConfig(BaseModel):
    """과제 공지 저장"""

    model_config = ConfigDict(extra="forbid")

    collection: str = Field(
        title="과제 기록",
        default="assignment_notice",
        min_length=1,
        description=(
            "llm_extract가 과제를 추출한 컬렉션 key. 이 컬렉션의 course(과목)·title(과제명)·"
            "due_at(마감일시) 필드를 읽는다"
        ),
    )
    min_confidence: float = Field(
        title="최소 확신도",
        default=0.7,
        ge=0,
        le=1,
        description="자동 저장할 최소 추출 신뢰도. 낮으면 확인 대기",
    )
    confirm_before_save: bool = Field(
        title="저장 전 확인",
        default=True,
        description="true면 저장 전에 모든 후보를 확인 대기(records)로 남긴다. false면 바로 저장",
    )


def _pending(
    payload: dict[str, Any], reason: str, assignment: dict[str, Any] | None
) -> dict[str, Any]:
    """확인 대기 후보. assignment가 있으면 앱이 그대로 POST /assignments로 확정할 수 있다."""
    extra = {"assignment": assignment} if assignment else {}
    return {**payload, "pending_reason": reason, **extra}


@register_block
class SaveAssignmentsBlock(Block[SaveAssignmentsConfig]):
    name = "save_assignments"
    description = (
        "llm_extract가 'records'에 담은 과제 후보(과목·과제명·마감일시)를 수업·과제 화면의 "
        "과제로 저장한다. 과목명은 시간표의 수업과 맞추고(이름이 같거나 하나만 겹칠 때), 못 찾으면 "
        "미분류로 저장하며 과목명은 과제명 앞에 [과목]으로 남긴다. 같은 과제명·마감이 이미 있으면 "
        "건너뛴다. confirm_before_save가 true(기본)면 저장하지 않고 확인 대기 목록(records)에 "
        "사유와 함께 남기고, 신뢰도가 낮거나 마감이 이미 지난 후보도 확인 대기로 남긴다. "
        "저장하면 수업·과제 알림 계획이 갱신된다. 과제 공지 정리에 쓴다."
    )
    config_schema = SaveAssignmentsConfig
    input_keys = ()
    output_keys = (DataKey.RECORDS, SAVED_ASSIGNMENT_IDS)

    async def run(
        self, ctx: RunContext, data: dict[str, Any], config: SaveAssignmentsConfig
    ) -> dict[str, Any]:
        incoming = data.get(DataKey.RECORDS)
        if not incoming:
            return {}
        mine: list[dict[str, Any]] = []
        others: list[Any] = []
        for raw in incoming:
            payload = raw.model_dump(mode="json") if isinstance(raw, RecordCandidate) else raw
            if isinstance(payload, dict) and payload.get("collection") == config.collection:
                mine.append(payload)
            else:
                others.append(raw)
        if not mine:
            return {}
        view = ctx.get_collection(config.collection)
        if view is None:
            raise ValueError(f"컬렉션 '{config.collection}'을 찾을 수 없습니다.")

        courses = [
            CourseRef(c.id, c.name)
            for c in ctx.db.scalars(
                select(Course).where(Course.user_id == ctx.user_id).order_by(Course.id)
            )
        ]
        existing = {
            (a.title, a.due_at)
            for a in ctx.db.scalars(select(Assignment).where(Assignment.user_id == ctx.user_id))
        }
        saved: list[int] = list(data.get(SAVED_ASSIGNMENT_IDS, []))
        pending: list[dict[str, Any]] = []
        for payload in mine:
            assignment: dict[str, Any] | None = None
            try:
                item = RecordCandidate.model_validate(payload)
                values = validate_record(view.spec, item.data)
                title = values.get(FIELD_TITLE)
                due_raw = values.get(FIELD_DUE)
                if not title or not due_raw:
                    raise ValueError("과제명과 마감일시가 필요합니다.")
                due_at = datetime.fromisoformat(due_raw)
                course_name = values.get(FIELD_COURSE)
                course_id = match_course(course_name, courses)
                if course_id is None and course_name:
                    title = f"[{course_name}] {title}"
                assignment = {"course_id": course_id, "title": title, "due_at": due_at.isoformat()}
                if len(title) > MAX_TITLE_CHARS:
                    raise ValueError(f"과제명이 {MAX_TITLE_CHARS}자를 넘습니다.")
                if (title, due_at) in existing:
                    continue  # 같은 공지를 다시 넣어도 과제가 두 번 생기지 않는다.
                if item.confidence is not None and item.confidence < config.min_confidence:
                    raise ValueError("추출 신뢰도가 낮아 확인이 필요합니다.")
                if due_at <= ctx.now:
                    raise ValueError("마감일시가 이미 지났습니다. 날짜를 확인해 주세요.")
                if item.pending_reason or config.confirm_before_save:
                    raise ValueError(item.pending_reason or "저장 전 확인이 필요합니다.")
                row = Assignment(
                    user_id=ctx.user_id, course_id=course_id, title=title, due_at=due_at
                )
                ctx.db.add(row)
                ctx.db.flush()
                saved.append(row.id)
                existing.add((title, due_at))
            except ValueError as exc:
                pending.append(_pending(payload, str(exc), assignment))
        if len(saved) > len(data.get(SAVED_ASSIGNMENT_IDS, [])):
            after_commit(
                ctx.db,
                ("assignments", ctx.user_id),
                partial(triggers.emit_data_changed, ctx.user_id, "assignments"),
            )
        return {DataKey.RECORDS: [*others, *pending], SAVED_ASSIGNMENT_IDS: saved}
