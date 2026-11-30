"""schedule_plan 블록: DB 읽기·교체 저장, 사용자 분리, 엔진 병합 규칙."""

from datetime import time as dtime
from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.blocks import load_blocks
from app.blocks.schedule.config import SchedulePlanConfig
from app.blocks.schedule.schedule_plan import SchedulePlanBlock
from app.engine.block import BLOCK_REGISTRY, RunContext, merge_step_output, validate_agent_config
from app.models import Assignment, Course, NotificationKind, NotificationPlan, User
from app.schemas.data import DataKey, NotificationPlanItem

from .helpers import NOW, seoul


@pytest.fixture
def users(db: Session) -> tuple[int, int]:
    first, second = User(device_token="a" * 64), User(device_token="b" * 64)
    db.add_all([first, second])
    db.commit()
    return first.id, second.id


def ctx(db: Session, user_id: int) -> RunContext:
    return RunContext(user_id=user_id, db=db, agent_id=None, now=NOW)


async def run_block(db: Session, user_id: int, **config: object) -> list[NotificationPlanItem]:
    block = SchedulePlanBlock()
    settings = block.parse_config({"briefing_enabled": False, **config})
    output = await block.run(ctx(db, user_id), {}, settings)
    db.commit()
    return output[DataKey.NOTIFICATIONS]


def stored(db: Session, user_id: int) -> list[NotificationPlan]:
    query = select(NotificationPlan).where(NotificationPlan.user_id == user_id)
    return list(db.scalars(query.order_by(NotificationPlan.fire_at, NotificationPlan.id)))


def add_assignment(db: Session, user_id: int, **kwargs: object) -> Assignment:
    row = Assignment(
        user_id=user_id,
        title=kwargs.pop("title", "과제 1"),
        due_at=kwargs.pop("due_at", seoul(12, 3, 23, 59)),
        **kwargs,
    )
    db.add(row)
    db.commit()
    return row


def add_course(db: Session, user_id: int, **kwargs: object) -> Course:
    row = Course(
        user_id=user_id,
        name=kwargs.pop("name", "자료구조"),
        weekday=kwargs.pop("weekday", 0),
        start_time=kwargs.pop("start_time", dtime(9, 0)),
        end_time=kwargs.pop("end_time", dtime(10, 15)),
        **kwargs,
    )
    db.add(row)
    db.commit()
    return row


def test_block_is_registered_with_contract() -> None:
    load_blocks()
    block = BLOCK_REGISTRY["schedule_plan"]
    assert block.output_keys == (DataKey.NOTIFICATIONS,)
    assert block.input_keys == ()
    validate_agent_config(
        {
            "name": "수업 알림",
            "steps": [
                {
                    "block": "schedule_plan",
                    "config": {"days_ahead": 7, "assignment_remind_before_hours": [24, 1]},
                }
            ],
        }
    )


async def test_run_saves_plan_for_user(db: Session, users: tuple[int, int]) -> None:
    user, _ = users
    add_course(db, user, weekday=0, notify_before_min=10)
    add_assignment(db, user)
    items = await run_block(db, user, days_ahead=7)
    rows = stored(db, user)
    assert [r.plan_id for r in rows] == [i.plan_id for i in items]
    assert len(items) == 4  # 수업 1 + 과제 3
    assert {r.kind for r in rows} == {"class", "assignment"}
    assert rows[0].fire_at == seoul(11, 30, 8, 50)
    assert rows[0].title == "자료구조 수업 10분 전"
    assert rows[0].deeplink == "dosirak://timetable?course=1"


async def test_output_merges_via_engine_rule(db: Session, users: tuple[int, int]) -> None:
    user, _ = users
    add_assignment(db, user)
    block = SchedulePlanBlock()
    items = await run_block(db, user)
    merged = merge_step_output(block, {"x": 1}, {DataKey.NOTIFICATIONS: items})
    assert merged["x"] == 1
    assert merged[DataKey.NOTIFICATIONS] == items


async def test_rerun_replaces_plan_when_assignment_done(
    db: Session, users: tuple[int, int]
) -> None:
    user, _ = users
    assignment = add_assignment(db, user)
    await run_block(db, user)
    assert len(stored(db, user)) == 3

    assignment.done = True
    db.commit()
    assert await run_block(db, user) == []
    assert stored(db, user) == []


async def test_rerun_keeps_same_rows_when_nothing_changed(
    db: Session, users: tuple[int, int]
) -> None:
    user, _ = users
    add_assignment(db, user)
    await run_block(db, user)
    before = {r.plan_id: r.id for r in stored(db, user)}
    await run_block(db, user)
    assert {r.plan_id: r.id for r in stored(db, user)} == before


async def test_rerun_changes_only_what_changed(db: Session, users: tuple[int, int]) -> None:
    user, _ = users
    assignment = add_assignment(db, user)
    await run_block(db, user)
    before = {r.plan_id for r in stored(db, user)}

    assignment.title = "수정한 과제"
    db.commit()
    await run_block(db, user)
    after = {r.plan_id for r in stored(db, user)}
    assert len(after) == 3
    assert after.isdisjoint(before)  # 본문이 바뀌면 plan_id도 바뀐다
    assert all("수정한 과제" in r.body for r in stored(db, user))


async def test_deleted_course_disappears_from_plan(db: Session, users: tuple[int, int]) -> None:
    user, _ = users
    course = add_course(db, user)
    await run_block(db, user)
    assert len(stored(db, user)) == 1
    db.delete(course)
    db.commit()
    await run_block(db, user)
    assert stored(db, user) == []


async def test_users_are_isolated(db: Session, users: tuple[int, int]) -> None:
    first, second = users
    add_course(db, first, name="내 수업")
    add_assignment(db, first, title="내 과제")
    add_course(db, second, name="남의 수업", weekday=2)
    add_assignment(db, second, title="남의 과제", due_at=seoul(12, 2, 12, 0))

    mine = await run_block(db, first)
    assert all("남의" not in i.title + i.body for i in mine)

    await run_block(db, second)
    # 두 번째 사용자의 교체 저장이 첫 번째 사용자의 계획을 건드리지 않는다.
    assert [r.plan_id for r in stored(db, first)] == [i.plan_id for i in mine]
    assert all("남의" in r.title + r.body for r in stored(db, second))

    # 첫 번째 사용자의 데이터가 사라져도 두 번째 사용자의 계획은 남는다.
    for row in db.scalars(select(Course).where(Course.user_id == first)):
        db.delete(row)
    for row in db.scalars(select(Assignment).where(Assignment.user_id == first)):
        db.delete(row)
    db.commit()
    await run_block(db, first)
    assert stored(db, first) == []
    assert len(stored(db, second)) > 0


async def test_done_and_overdue_assignments_not_stored(db: Session, users: tuple[int, int]) -> None:
    user, _ = users
    add_assignment(db, user, title="끝낸 과제", done=True)
    add_assignment(db, user, title="지난 과제", due_at=NOW - timedelta(days=1))
    assert await run_block(db, user) == []
    assert stored(db, user) == []


async def test_briefing_stored_with_briefing_kind(db: Session, users: tuple[int, int]) -> None:
    user, _ = users
    add_course(db, user, weekday=0)
    items = await run_block(db, user, days_ahead=1, briefing_enabled=True)
    briefs = [i for i in items if i.plan_id.startswith("briefing-")]
    assert len(briefs) == 1
    assert briefs[0].kind in (NotificationKind.OTHER, getattr(NotificationKind, "BRIEFING", None))
    row = next(r for r in stored(db, user) if r.plan_id == briefs[0].plan_id)
    assert row.body == "수업 1개: 09:00 자료구조"


def test_config_default_matches_block_parse() -> None:
    assert SchedulePlanBlock().parse_config({}) == SchedulePlanConfig()
