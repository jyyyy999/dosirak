"""recurring_reminder 블록: DB 교체 저장, 에이전트별 분리, schedule_plan 공존, 버튼 검증."""

from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.blocks import load_blocks
from app.blocks.reminder.config import RecurringReminderConfig
from app.blocks.reminder.recurring_reminder import PAST_RETENTION, RecurringReminderBlock
from app.blocks.schedule.config import SchedulePlanConfig
from app.blocks.schedule.schedule_plan import SchedulePlanBlock
from app.engine.block import (
    BLOCK_REGISTRY,
    RunContext,
    merge_step_output,
    validate_agent_config,
)
from app.models import Assignment, NotificationKind, NotificationPlan
from app.schemas.data import DataKey

from .helpers import DONE_ACTION, NOW, Device, reminder_config, schedule

STEP_CONFIG: dict[str, Any] = {"schedules": [schedule(actions=[DONE_ACTION])], "days_ahead": 3}


@pytest.fixture
def me(client: TestClient) -> Device:
    return Device(client)


@pytest.fixture
def other(client: TestClient) -> Device:
    return Device(client)


def ctx(db: Session, device: Device, agent_id: int | None) -> RunContext:
    return RunContext(user_id=device.user_id, db=db, agent_id=agent_id, now=NOW)


async def run_block(
    db: Session, device: Device, agent_id: int | None, raw: dict[str, Any] | None = None
) -> list[Any]:
    block = RecurringReminderBlock()
    output = await block.run(ctx(db, device, agent_id), {}, block.parse_config(raw or STEP_CONFIG))
    db.commit()
    items: list[Any] = output[DataKey.NOTIFICATIONS]
    return items


def rows(db: Session, user_id: int, agent_id: int | None = None) -> list[NotificationPlan]:
    query = select(NotificationPlan).where(NotificationPlan.user_id == user_id)
    if agent_id is not None:
        query = query.where(NotificationPlan.agent_id == agent_id)
    db.expire_all()
    return list(db.scalars(query.order_by(NotificationPlan.fire_at, NotificationPlan.id)))


def titles(plans: list[NotificationPlan]) -> set[str]:
    return {plan.title for plan in plans}


# --- 등록·저장 ----------------------------------------------------------------


def test_block_is_registered_and_config_validates() -> None:
    load_blocks()
    block = BLOCK_REGISTRY["recurring_reminder"]
    assert block.output_keys == (DataKey.NOTIFICATIONS,)
    assert block.input_keys == ()
    validate_agent_config(reminder_config())


def test_config_with_unknown_action_collection_is_rejected_at_run_time(me: Device) -> None:
    config = reminder_config([schedule(actions=[{**DONE_ACTION, "record": {"collection": "x"}}])])
    agent_id = me.create_agent(config)
    response = me.call("POST", f"/agents/{agent_id}/run", json={"input": {}})
    assert response.json()["status"] == "failed"
    assert "'x'" in response.json()["error"]


async def test_saves_plan_rows_with_agent_kind_and_actions(db: Session, me: Device) -> None:
    agent_id = me.create_agent()
    items = await run_block(db, me, agent_id)

    stored = rows(db, me.user_id)
    assert [row.plan_id for row in stored] == [item.plan_id for item in items]
    assert len(stored) == 3  # NOW(월 12:00) 이후 3일 안의 09:00: 12/1, 12/2, 12/3
    first = stored[0]
    assert first.kind == NotificationKind.REMINDER
    assert first.agent_id == agent_id
    assert first.title == "약 먹을 시간"
    assert first.actions == [
        {
            "id": "done",
            "label": "먹었어요",
            "record": {"collection": "meds", "data": {"taken": True}},
        }
    ]


async def test_output_merges_after_existing_notifications(db: Session, me: Device) -> None:
    agent_id = me.create_agent()
    block = RecurringReminderBlock()
    output = await block.run(ctx(db, me, agent_id), {}, block.parse_config(STEP_CONFIG))
    merged = merge_step_output(block, {"notifications": []}, output)
    assert len(merged[DataKey.NOTIFICATIONS]) == 3


async def test_rerun_with_same_config_keeps_rows(db: Session, me: Device) -> None:
    agent_id = me.create_agent()
    await run_block(db, me, agent_id)
    before = {row.plan_id: row.id for row in rows(db, me.user_id)}
    await run_block(db, me, agent_id)
    assert {row.plan_id: row.id for row in rows(db, me.user_id)} == before


# --- 에이전트별 교체 ------------------------------------------------------------


async def test_each_agent_replaces_only_its_own_plan(db: Session, me: Device) -> None:
    first = me.create_agent()
    second = me.create_agent()
    await run_block(db, me, first, {**STEP_CONFIG, "schedules": [schedule(title="A")]})
    await run_block(db, me, second, {**STEP_CONFIG, "schedules": [schedule(title="B")]})
    assert titles(rows(db, me.user_id, first)) == {"A"}
    assert titles(rows(db, me.user_id, second)) == {"B"}

    # first의 제목을 바꿔 다시 실행하면 first 행만 바뀌고 second는 그대로다.
    second_before = [row.id for row in rows(db, me.user_id, second)]
    await run_block(db, me, first, {**STEP_CONFIG, "schedules": [schedule(title="A2")]})
    assert titles(rows(db, me.user_id, first)) == {"A2"}
    assert [row.id for row in rows(db, me.user_id, second)] == second_before
    assert len(rows(db, me.user_id)) == 6


async def test_shrinking_the_schedule_removes_stale_rows(db: Session, me: Device) -> None:
    agent_id = me.create_agent()
    await run_block(db, me, agent_id, {**STEP_CONFIG, "days_ahead": 3})
    await run_block(db, me, agent_id, {**STEP_CONFIG, "days_ahead": 1})
    assert len(rows(db, me.user_id)) == 1


async def test_users_are_isolated(db: Session, me: Device, other: Device) -> None:
    mine = me.create_agent()
    theirs = other.create_agent()
    await run_block(db, me, mine)
    await run_block(db, other, theirs, {**STEP_CONFIG, "schedules": [schedule(title="남의 알림")]})
    await run_block(db, me, mine, {**STEP_CONFIG, "schedules": [schedule(title="새 제목")]})
    assert titles(rows(db, me.user_id)) == {"새 제목"}
    assert titles(rows(db, other.user_id)) == {"남의 알림"}
    assert len(rows(db, other.user_id)) == 3


async def test_past_plans_are_kept_for_late_taps_then_pruned(db: Session, me: Device) -> None:
    agent_id = me.create_agent()
    await run_block(db, me, agent_id)
    recent = NotificationPlan(
        user_id=me.user_id,
        plan_id="reminder:old:recent",
        fire_at=NOW - timedelta(days=1),
        title="어제",
        kind=NotificationKind.REMINDER,
        agent_id=agent_id,
    )
    stale = NotificationPlan(
        user_id=me.user_id,
        plan_id="reminder:old:stale",
        fire_at=NOW - PAST_RETENTION - timedelta(minutes=1),
        title="오래전",
        kind=NotificationKind.REMINDER,
        agent_id=agent_id,
    )
    db.add_all([recent, stale])
    db.commit()
    await run_block(db, me, agent_id)
    ids = {row.plan_id for row in rows(db, me.user_id)}
    assert "reminder:old:recent" in ids
    assert "reminder:old:stale" not in ids


# --- schedule_plan 공존 ---------------------------------------------------------


async def test_reminders_and_schedule_plan_coexist(db: Session, me: Device) -> None:
    agent_id = me.create_agent()
    db.add(Assignment(user_id=me.user_id, title="과제", due_at=NOW + timedelta(days=2)))
    db.commit()

    await run_block(db, me, agent_id)
    schedule_block = SchedulePlanBlock()
    config = SchedulePlanConfig(briefing_enabled=False)
    await schedule_block.run(ctx(db, me, None), {}, config)
    db.commit()

    kinds = [row.kind for row in rows(db, me.user_id)]
    assert kinds.count(NotificationKind.REMINDER) == 3
    assert kinds.count(NotificationKind.ASSIGNMENT) >= 1
    assert all(row.agent_id is None for row in rows(db, me.user_id) if row.kind != "reminder")

    # schedule_plan을 다시 돌려도(과제를 완료 처리해 계획이 비어도) 반복 알림은 남는다.
    assignment = db.scalars(select(Assignment)).one()
    assignment.done = True
    db.commit()
    await schedule_block.run(ctx(db, me, None), {}, config)
    db.commit()
    assert {row.kind for row in rows(db, me.user_id)} == {NotificationKind.REMINDER}

    # 반대로 반복 알림을 다시 만들어도 schedule_plan 계획은 지워지지 않는다.
    assignment.done = False
    db.commit()
    await schedule_block.run(ctx(db, me, None), {}, config)
    db.commit()
    await run_block(db, me, agent_id, {**STEP_CONFIG, "schedules": [schedule(title="바뀜")]})
    kinds = [row.kind for row in rows(db, me.user_id)]
    assert NotificationKind.ASSIGNMENT in kinds
    assert kinds.count(NotificationKind.REMINDER) == 3


# --- 실행 환경·버튼 검증 ---------------------------------------------------------


async def test_requires_an_agent(db: Session, me: Device) -> None:
    with pytest.raises(ValueError, match="에이전트 안에서만"):
        await run_block(db, me, None)


async def test_action_collection_must_exist_for_this_agent(db: Session, me: Device) -> None:
    agent_id = me.create_agent()
    action = {**DONE_ACTION, "record": {"collection": "nope", "data": {}}}
    with pytest.raises(ValueError, match="'nope'"):
        await run_block(db, me, agent_id, {"schedules": [schedule(actions=[action])]})
    assert rows(db, me.user_id) == []


async def test_action_data_is_validated_against_the_collection(db: Session, me: Device) -> None:
    agent_id = me.create_agent()
    action = {**DONE_ACTION, "record": {"collection": "meds", "data": {"taken": "맞아요"}}}
    with pytest.raises(ValueError, match="올바르지 않습니다"):
        await run_block(db, me, agent_id, {"schedules": [schedule(actions=[action])]})


async def test_another_users_collection_is_not_usable(
    db: Session, me: Device, other: Device
) -> None:
    other.create_agent()  # 다른 사용자에게도 meds 컬렉션이 있다.
    bare = me.create_agent(reminder_config(collections=[]) | {"steps": []})
    with pytest.raises(ValueError, match="'meds'"):
        await run_block(db, me, bare)


def test_schema_roundtrip_of_config_model() -> None:
    config = RecurringReminderConfig.model_validate(STEP_CONFIG)
    assert config.schedules[0].actions[0].record is not None
