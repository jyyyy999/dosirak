"""수업·과제 CRUD와 알림 계획(W6). 생성·수정·삭제는 커밋 뒤 data_changed 트리거를 발생시킨다."""

import logging
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import AwareDatetime
from sqlalchemy import or_, select, update

from app.blocks.reminder.record_reminder import replenish_reminders
from app.blocks.schedule.course_match import CourseRef, match_course
from app.db import utcnow
from app.deps import CurrentUser, DbSession
from app.engine import triggers
from app.engine.block import DataEntity
from app.engine.quiet import quiet_window, shift_fire_at
from app.models import Agent, Assignment, Course, NotificationKind, NotificationPlan
from app.schemas.data import NotificationAction, NotificationPlanItem
from app.schemas.schedule import (
    AssignmentCreate,
    AssignmentDetails,
    AssignmentImportItem,
    AssignmentImportRequest,
    AssignmentImportResult,
    AssignmentOut,
    AssignmentUpdate,
    CourseCreate,
    CourseOut,
    CourseUpdate,
    NotificationPlanOut,
)
from app.today.briefing import merges_briefings

logger = logging.getLogger(__name__)

courses_router = APIRouter(prefix="/courses", tags=["courses"])
assignments_router = APIRouter(prefix="/assignments", tags=["assignments"])
notifications_router = APIRouter(prefix="/notifications", tags=["notifications"])

DEFAULT_PLAN_DAYS = 7
_COURSE_NOT_NULL = ("name", "weekday", "start_time", "end_time", "notify_before_min")
_ASSIGNMENT_NOT_NULL = ("title", "due_at", "done")
MAX_ASSIGNMENT_TITLE = 200  # Assignment.title 길이


async def _emit_data_changed(user_id: int, entity: DataEntity) -> None:
    """커밋 뒤에 호출한다. 에이전트 실행이 실패해도 이미 저장된 변경은 되돌리지 않는다."""
    try:
        await triggers.emit_data_changed(user_id, entity)
    except Exception:
        logger.exception("data_changed(%s) 트리거 실행에 실패했습니다.", entity)


def _find_course(db: DbSession, user_id: int, course_id: int) -> Course:
    course = db.scalar(select(Course).where(Course.id == course_id, Course.user_id == user_id))
    if course is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "수업을 찾을 수 없습니다.")
    return course


def _find_assignment(db: DbSession, user_id: int, assignment_id: int) -> Assignment:
    assignment = db.scalar(
        select(Assignment).where(Assignment.id == assignment_id, Assignment.user_id == user_id)
    )
    if assignment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "과제를 찾을 수 없습니다.")
    return assignment


def _check_course_ref(db: DbSession, user_id: int, course_id: int | None) -> None:
    owned = course_id is None or db.scalar(
        select(Course.id).where(Course.id == course_id, Course.user_id == user_id)
    )
    if not owned:
        raise HTTPException(422, "존재하지 않는 수업입니다.")


def _reject_null(changes: dict[str, object], fields: tuple[str, ...]) -> None:
    nulls = [name for name in fields if name in changes and changes[name] is None]
    if nulls:
        raise HTTPException(422, f"null로 바꿀 수 없는 항목입니다: {nulls}")


# --- courses ----------------------------------------------------------------


@courses_router.get("", response_model=list[CourseOut])
def list_courses(user: CurrentUser, db: DbSession) -> list[Course]:
    query = (
        select(Course)
        .where(Course.user_id == user.id)
        .order_by(Course.weekday, Course.start_time, Course.id)
    )
    return list(db.scalars(query))


@courses_router.post("", response_model=CourseOut, status_code=status.HTTP_201_CREATED)
async def create_course(body: CourseCreate, user: CurrentUser, db: DbSession) -> Course:
    course = Course(user_id=user.id, **body.model_dump())
    db.add(course)
    db.commit()
    await _emit_data_changed(user.id, "courses")
    return course


@courses_router.get("/{course_id}", response_model=CourseOut)
def get_course(course_id: int, user: CurrentUser, db: DbSession) -> Course:
    return _find_course(db, user.id, course_id)


@courses_router.patch("/{course_id}", response_model=CourseOut)
async def update_course(
    course_id: int, body: CourseUpdate, user: CurrentUser, db: DbSession
) -> Course:
    course = _find_course(db, user.id, course_id)
    changes = body.model_dump(exclude_unset=True)
    _reject_null(changes, _COURSE_NOT_NULL)
    start = changes.get("start_time", course.start_time)
    end = changes.get("end_time", course.end_time)
    if end <= start:
        raise HTTPException(422, "end_time은 start_time보다 늦어야 합니다.")
    for name, value in changes.items():
        setattr(course, name, value)
    db.commit()
    await _emit_data_changed(user.id, "courses")
    return course


@courses_router.delete("/{course_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_course(course_id: int, user: CurrentUser, db: DbSession) -> None:
    course = _find_course(db, user.id, course_id)
    # SQLite는 FK 제약(ON DELETE SET NULL)을 기본으로 켜지 않아서 직접 끊는다.
    db.execute(
        update(Assignment)
        .where(Assignment.user_id == user.id, Assignment.course_id == course.id)
        .values(course_id=None)
    )
    db.delete(course)
    db.commit()
    await _emit_data_changed(user.id, "courses")


# --- assignments ------------------------------------------------------------


@assignments_router.get("", response_model=list[AssignmentOut])
def list_assignments(
    user: CurrentUser,
    db: DbSession,
    course_id: Annotated[int | None, Query()] = None,
    done: Annotated[bool | None, Query()] = None,
) -> list[Assignment]:
    """due_at 오름차순."""
    query = select(Assignment).where(Assignment.user_id == user.id)
    if course_id is not None:
        query = query.where(Assignment.course_id == course_id)
    if done is not None:
        query = query.where(Assignment.done.is_(done))
    return list(db.scalars(query.order_by(Assignment.due_at, Assignment.id)))


@assignments_router.post("", response_model=AssignmentOut, status_code=status.HTTP_201_CREATED)
async def create_assignment(body: AssignmentCreate, user: CurrentUser, db: DbSession) -> Assignment:
    _check_course_ref(db, user.id, body.course_id)
    assignment = Assignment(user_id=user.id, **body.model_dump())
    db.add(assignment)
    db.commit()
    await _emit_data_changed(user.id, "assignments")
    return assignment


@assignments_router.post("/import", response_model=AssignmentImportResult)
async def import_assignments(
    body: AssignmentImportRequest, user: CurrentUser, db: DbSession
) -> AssignmentImportResult:
    """폰이 학교 사이트 화면에서 읽고 사용자가 고른 과제를 한 번에 저장한다(X1).

    과목명은 시간표 수업과 맞추고(match_course), 못 찾으면 과목 없이 저장하되 과제명 앞에
    [과목명]을 붙여 남긴다(save_assignments 블록과 같은 규칙). (과목, 제목, 마감)이 이미 있으면
    건너뛰므로 같은 화면을 다시 가져와도 과제가 두 번 생기지 않는다. 건너뛴 과제는 비어 있는
    상세(설명·항목·첨부 이름 등, X2)만 채우고, 이미 있는 값은 덮지 않는다.
    """
    courses = [
        CourseRef(c.id, c.name)
        for c in db.scalars(select(Course).where(Course.user_id == user.id).order_by(Course.id))
    ]
    existing = {
        (a.course_id, a.title, a.due_at): a
        for a in db.scalars(select(Assignment).where(Assignment.user_id == user.id))
    }
    created: list[Assignment] = []
    created_ids: set[int] = set()  # 같은 요청 안에서 새로 만든 행(id()로 구분)
    filled_ids: set[int] = set()  # 상세를 채운 기존 행
    skipped = 0
    now = utcnow()
    for item in body.items:
        course_id = match_course(item.course_name, courses)
        title = item.title.strip()
        if course_id is None and item.course_name:
            prefixed = f"[{item.course_name.strip()}] {title}"
            title = prefixed if len(prefixed) <= MAX_ASSIGNMENT_TITLE else title
        key = (course_id, title, item.due_at)
        found = existing.get(key)
        if found is not None:
            skipped += 1
            if _fill_empty_details(found, item) and id(found) not in created_ids:
                filled_ids.add(id(found))
                found.imported_at = now
            continue
        row = Assignment(
            user_id=user.id,
            course_id=course_id,
            title=title,
            due_at=item.due_at,
            done=item.done or bool(item.submitted_at),
            imported_at=now,
        )
        _fill_empty_details(row, item)
        existing[key] = row
        created_ids.add(id(row))
        db.add(row)
        created.append(row)
    db.commit()
    updated = len(filled_ids)
    if created or updated:
        await _emit_data_changed(user.id, "assignments")
    return AssignmentImportResult(
        created=[AssignmentOut.model_validate(row) for row in created],
        skipped=skipped,
        updated=updated,
    )


def _fill_empty_details(row: Assignment, item: AssignmentImportItem) -> bool:
    """가져온 상세 중 row에 비어 있는 것만 채운다. 과제 내용을 하나라도 채웠으면 True.

    출처(source)도 비어 있으면 채우지만, 내용이 아니므로 True의 근거로 치지 않는다.
    """
    if item.source is not None and row.source is None:
        row.source = item.source
    changed = False
    simple = {
        "kind": item.kind,
        "description": item.description or None,
        "submitted_at": item.submitted_at,
    }
    for name, value in simple.items():
        if value is not None and not getattr(row, name):
            setattr(row, name, value)
            changed = True
    if item.details_json:
        current = AssignmentDetails.model_validate(row.details_json or {})
        fields = current.fields or item.details_json.fields
        attachments = current.attachments or item.details_json.attachments
        merged = AssignmentDetails(fields=fields, attachments=attachments)
        if merged != current:
            row.details_json = merged.model_dump()
            changed = True
    return changed


@assignments_router.get("/{assignment_id}", response_model=AssignmentOut)
def get_assignment(assignment_id: int, user: CurrentUser, db: DbSession) -> Assignment:
    return _find_assignment(db, user.id, assignment_id)


@assignments_router.patch("/{assignment_id}", response_model=AssignmentOut)
async def update_assignment(
    assignment_id: int, body: AssignmentUpdate, user: CurrentUser, db: DbSession
) -> Assignment:
    """done을 true/false로 보내면 완료 처리·취소가 된다."""
    assignment = _find_assignment(db, user.id, assignment_id)
    changes = body.model_dump(exclude_unset=True)
    _reject_null(changes, _ASSIGNMENT_NOT_NULL)
    if "course_id" in changes:
        _check_course_ref(db, user.id, changes["course_id"])
    for name, value in changes.items():
        setattr(assignment, name, value)
    db.commit()
    await _emit_data_changed(user.id, "assignments")
    return assignment


@assignments_router.delete("/{assignment_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_assignment(assignment_id: int, user: CurrentUser, db: DbSession) -> None:
    db.delete(_find_assignment(db, user.id, assignment_id))
    db.commit()
    await _emit_data_changed(user.id, "assignments")


# --- notifications ----------------------------------------------------------


@notifications_router.get("/plan", response_model=NotificationPlanOut)
def get_notification_plan(
    user: CurrentUser,
    db: DbSession,
    from_: Annotated[AwareDatetime | None, Query(alias="from")] = None,
    to: Annotated[AwareDatetime | None, Query()] = None,
) -> NotificationPlanOut:
    """fire_at이 [from, to) 안인 알림 계획. 기본은 지금부터 7일.

    에이전트의 반복 알림(agent_id가 있는 계획)은 켜져 있는 에이전트 것만 돌려준다.
    """
    now = utcnow()
    start = from_ or now
    end = to or start + timedelta(days=DEFAULT_PLAN_DAYS)
    if end <= start:
        raise HTTPException(422, "to는 from보다 늦어야 합니다.")
    replenish_reminders(db, user.id, now)
    db.commit()
    # 통합 브리핑을 켜면 반찬별 브리핑은 폰에 내려주지 않는다(설정으로 되돌릴 수 있다).
    merged = (
        (NotificationPlan.kind != NotificationKind.BRIEFING,)
        if merges_briefings(db, user.id)
        else ()
    )
    rows = db.scalars(
        select(NotificationPlan)
        .where(
            *merged,
            NotificationPlan.user_id == user.id,
            NotificationPlan.fire_at >= start,
            NotificationPlan.fire_at < end,
            or_(
                NotificationPlan.agent_id.is_(None),
                NotificationPlan.agent_id.in_(
                    select(Agent.id).where(Agent.user_id == user.id, Agent.enabled.is_(True))
                ),
            ),
        )
        .order_by(NotificationPlan.fire_at, NotificationPlan.id)
    )
    # 조용한 시간 안의 알림은 끝나는 시각으로 미룬다(계속 알림은 자기 설정이 우선).
    window = quiet_window(db, user.id)
    items = [
        NotificationPlanItem(
            plan_id=row.plan_id,
            fire_at=shift_fire_at(window, row.plan_id, row.fire_at),
            title=row.title,
            body=row.body,
            deeplink=row.deeplink,
            kind=NotificationKind(row.kind),
            agent_id=row.agent_id,
            actions=[NotificationAction.model_validate(a) for a in row.actions]
            if row.actions
            else None,
        )
        for row in rows
    ]
    items.sort(key=lambda item: item.fire_at)  # 옮긴 뒤에도 시각순(같은 시각은 원래 순서)
    return NotificationPlanOut(generated_at=now, items=items)
