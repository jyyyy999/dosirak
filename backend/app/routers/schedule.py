"""수업·과제 CRUD와 알림 계획(W6). 생성·수정·삭제는 data_changed 트리거를 발생시킨다."""

from typing import Annotated

from fastapi import APIRouter, Query, status
from pydantic import AwareDatetime

from app.deps import CurrentUser, DbSession
from app.routers._common import NOT_IMPLEMENTED_RESPONSE, not_implemented
from app.schemas.schedule import (
    AssignmentCreate,
    AssignmentOut,
    AssignmentUpdate,
    CourseCreate,
    CourseOut,
    CourseUpdate,
    NotificationPlanOut,
)

courses_router = APIRouter(prefix="/courses", tags=["courses"], responses=NOT_IMPLEMENTED_RESPONSE)
assignments_router = APIRouter(
    prefix="/assignments", tags=["assignments"], responses=NOT_IMPLEMENTED_RESPONSE
)
notifications_router = APIRouter(
    prefix="/notifications", tags=["notifications"], responses=NOT_IMPLEMENTED_RESPONSE
)


# --- courses ----------------------------------------------------------------


@courses_router.get("", response_model=list[CourseOut])
def list_courses(user: CurrentUser, db: DbSession) -> list[CourseOut]:
    not_implemented("W6")


@courses_router.post("", response_model=CourseOut, status_code=status.HTTP_201_CREATED)
def create_course(body: CourseCreate, user: CurrentUser, db: DbSession) -> CourseOut:
    not_implemented("W6")


@courses_router.get("/{course_id}", response_model=CourseOut)
def get_course(course_id: int, user: CurrentUser, db: DbSession) -> CourseOut:
    not_implemented("W6")


@courses_router.patch("/{course_id}", response_model=CourseOut)
def update_course(
    course_id: int, body: CourseUpdate, user: CurrentUser, db: DbSession
) -> CourseOut:
    not_implemented("W6")


@courses_router.delete("/{course_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_course(course_id: int, user: CurrentUser, db: DbSession) -> None:
    not_implemented("W6")


# --- assignments ------------------------------------------------------------


@assignments_router.get("", response_model=list[AssignmentOut])
def list_assignments(
    user: CurrentUser,
    db: DbSession,
    course_id: Annotated[int | None, Query()] = None,
    done: Annotated[bool | None, Query()] = None,
) -> list[AssignmentOut]:
    """due_at 오름차순."""
    not_implemented("W6")


@assignments_router.post("", response_model=AssignmentOut, status_code=status.HTTP_201_CREATED)
def create_assignment(body: AssignmentCreate, user: CurrentUser, db: DbSession) -> AssignmentOut:
    not_implemented("W6")


@assignments_router.get("/{assignment_id}", response_model=AssignmentOut)
def get_assignment(assignment_id: int, user: CurrentUser, db: DbSession) -> AssignmentOut:
    not_implemented("W6")


@assignments_router.patch("/{assignment_id}", response_model=AssignmentOut)
def update_assignment(
    assignment_id: int, body: AssignmentUpdate, user: CurrentUser, db: DbSession
) -> AssignmentOut:
    not_implemented("W6")


@assignments_router.delete("/{assignment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_assignment(assignment_id: int, user: CurrentUser, db: DbSession) -> None:
    not_implemented("W6")


# --- notifications ----------------------------------------------------------


@notifications_router.get("/plan", response_model=NotificationPlanOut)
def get_notification_plan(
    user: CurrentUser,
    db: DbSession,
    from_: Annotated[AwareDatetime | None, Query(alias="from")] = None,
    to: Annotated[AwareDatetime | None, Query()] = None,
) -> NotificationPlanOut:
    """fire_at이 [from, to) 안인 알림 계획. 기본은 지금부터 7일."""
    not_implemented("W6")
