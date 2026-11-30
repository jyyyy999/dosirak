from datetime import UTC, datetime, time

from app.blocks.schedule.plan import PlanAssignment, PlanCourse
from app.engine.block import SEOUL

# 2026-11-30 월요일 00:00 서울
NOW = datetime(2026, 11, 29, 15, 0, tzinfo=UTC)


def seoul(month: int, day: int, hour: int = 0, minute: int = 0, year: int = 2026) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=SEOUL)


def course(
    id: int = 1,
    name: str = "자료구조",
    weekday: int = 0,
    start: time = time(9, 0),
    room: str | None = None,
    notify: int = 10,
) -> PlanCourse:
    return PlanCourse(id, name, weekday, start, room, notify)


def assignment(
    id: int = 1,
    title: str = "과제 1",
    due_at: datetime | None = None,
    done: bool = False,
    course_id: int | None = None,
) -> PlanAssignment:
    return PlanAssignment(id, course_id, title, due_at or seoul(12, 3, 23, 59), done)
