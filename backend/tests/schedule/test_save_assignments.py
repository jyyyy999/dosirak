"""save_assignments 블록: 과제 저장·과목 매칭·확인 대기·중복·알림 갱신 예약."""

from collections.abc import Iterator
from datetime import UTC, datetime, time
from typing import Any

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.blocks import load_blocks
from app.blocks.schedule import emit
from app.blocks.schedule.save_assignments import SAVED_ASSIGNMENT_IDS, SaveAssignmentsBlock
from app.db import Base
from app.engine.block import RunContext, merge_step_output, validate_agent_config
from app.models import Agent, Assignment, Course, User
from app.records.service import sync_collections
from app.schemas.data import DataKey, RecordCandidate
from app.templates import load_template

from .helpers import NOW, seoul

NOTICE = load_template("assignment_notice")["collections"][0]


@pytest.fixture
def emitted(monkeypatch: pytest.MonkeyPatch) -> list[tuple[int, str]]:
    """data_changed 실행 대신 호출 기록만 남긴다(실제 엔진·SessionLocal을 건드리지 않는다)."""
    calls: list[tuple[int, str]] = []

    async def fake(user_id: int, entity: str) -> None:
        calls.append((user_id, entity))

    monkeypatch.setattr(emit, "_emit", fake)
    return calls


@pytest.fixture
def ctx(emitted: list[tuple[int, str]]) -> Iterator[RunContext]:
    load_blocks()
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        user = User(device_token="a" * 64)
        db.add(user)
        db.flush()
        agent = Agent(name="과제 공지", user_id=user.id)
        db.add(agent)
        db.flush()
        config = validate_agent_config(load_template("assignment_notice"))
        sync_collections(db, user_id=user.id, agent_id=agent.id, collections=config.collections)
        db.add(
            Course(
                user_id=user.id, name="자료구조", weekday=0, start_time=time(9), end_time=time(10)
            )
        )
        db.commit()
        yield RunContext(user.id, db, agent.id, NOW)
    engine.dispose()


def candidate(
    title: str = "과제 1",
    course: str | None = "자료구조",
    due: datetime | None = None,
    confidence: float | None = 0.95,
    **extra: Any,
) -> dict[str, Any]:
    data: dict[str, Any] = {"title": title, "due_at": (due or seoul(12, 5, 23, 59)).isoformat()}
    if course is not None:
        data["course"] = course
    return {"collection": "assignment_notice", "data": data, "confidence": confidence, **extra}


async def run(ctx: RunContext, records: list[Any], **config: Any) -> dict[str, Any]:
    block = SaveAssignmentsBlock()
    data = {DataKey.RECORDS: records}
    settings = block.parse_config({"confirm_before_save": False, **config})
    return merge_step_output(block, data, await block.run(ctx, data, settings))


def assignments(ctx: RunContext) -> list[Assignment]:
    query = select(Assignment).where(Assignment.user_id == ctx.user_id).order_by(Assignment.id)
    return list(ctx.db.scalars(query))


async def test_saves_with_course_match(ctx: RunContext) -> None:
    out = await run(ctx, [candidate()])
    (row,) = assignments(ctx)
    course = ctx.db.scalar(select(Course.id))
    assert (row.course_id, row.title, row.done) == (course, "과제 1", False)
    assert row.due_at == seoul(12, 5, 23, 59)
    assert out[SAVED_ASSIGNMENT_IDS] == [row.id]
    assert out[DataKey.RECORDS] == []


async def test_unmatched_course_is_uncategorized_and_keeps_name_in_title(ctx: RunContext) -> None:
    await run(ctx, [candidate(title="보고서", course="물리학")])
    (row,) = assignments(ctx)
    assert row.course_id is None and row.title == "[물리학] 보고서"


async def test_no_course_text_is_plain_uncategorized(ctx: RunContext) -> None:
    await run(ctx, [candidate(title="보고서", course=None)])
    (row,) = assignments(ctx)
    assert row.course_id is None and row.title == "보고서"


async def test_confirm_before_save_keeps_everything_pending(
    ctx: RunContext, emitted: list[tuple[int, str]]
) -> None:
    out = await run(ctx, [candidate(), candidate(title="과제 2")], confirm_before_save=True)
    assert assignments(ctx) == []
    first = out[DataKey.RECORDS][0]
    assert first["pending_reason"] == "저장 전 확인이 필요합니다."
    # 앱이 그대로 POST /assignments로 확정할 수 있는 모양
    course = ctx.db.scalar(select(Course.id))
    assert first["assignment"] == {
        "course_id": course,
        "title": "과제 1",
        "due_at": seoul(12, 5, 23, 59).astimezone(UTC).isoformat(),
    }
    ctx.db.commit()
    assert emitted == []  # 저장한 것이 없으면 알림 계획을 건드리지 않는다


async def test_low_confidence_past_due_and_invalid_go_pending(ctx: RunContext) -> None:
    out = await run(
        ctx,
        [
            candidate(title="낮은 신뢰도", confidence=0.3),
            candidate(title="지난 과제", due=seoul(11, 1, 12)),
            {"collection": "assignment_notice", "data": {"title": "마감 없음"}, "confidence": 0.9},
            candidate(title="정상"),
        ],
    )
    reasons = {r["data"]["title"]: r["pending_reason"] for r in out[DataKey.RECORDS]}
    assert reasons["낮은 신뢰도"] == "추출 신뢰도가 낮아 확인이 필요합니다."
    assert "이미 지났" in reasons["지난 과제"]
    assert "due_at" in reasons["마감 없음"]
    assert [a.title for a in assignments(ctx)] == ["정상"]


async def test_duplicates_are_skipped_in_batch_and_across_runs(ctx: RunContext) -> None:
    await run(ctx, [candidate(), candidate()])
    assert len(assignments(ctx)) == 1
    out = await run(ctx, [candidate()])
    assert len(assignments(ctx)) == 1
    assert out[SAVED_ASSIGNMENT_IDS] == []
    await run(ctx, [candidate(due=seoul(12, 6, 23, 59))])
    assert len(assignments(ctx)) == 2


async def test_title_too_long_goes_pending(ctx: RunContext) -> None:
    out = await run(ctx, [candidate(title="가" * 201)])
    assert assignments(ctx) == [] and "200자" in out[DataKey.RECORDS][0]["pending_reason"]


async def test_other_collections_and_models_pass_through(ctx: RunContext) -> None:
    other = {"collection": "workout", "data": {"exercise": "벤치"}}
    model = RecordCandidate(
        collection="assignment_notice",
        data={"title": "모델 후보", "due_at": seoul(12, 5, 23, 59).isoformat()},
        confidence=0.9,
    )
    out = await run(ctx, [other, model])
    assert out[DataKey.RECORDS] == [other]
    assert [a.title for a in assignments(ctx)] == ["모델 후보"]


async def test_nothing_to_do_returns_empty(ctx: RunContext) -> None:
    block = SaveAssignmentsBlock()
    config = block.parse_config({})
    assert await block.run(ctx, {}, config) == {}
    assert await block.run(ctx, {DataKey.RECORDS: []}, config) == {}
    other = {DataKey.RECORDS: [{"collection": "workout", "data": {}}]}
    assert await block.run(ctx, other, config) == {}


async def test_missing_collection_is_an_error(ctx: RunContext) -> None:
    # 설정한 컬렉션의 후보가 없으면 할 일이 없으므로 에러가 아니다.
    assert await run(ctx, [candidate()], collection="없는컬렉션") == {
        DataKey.RECORDS: [candidate()]
    }
    # 후보가 있는데 그 컬렉션이 이 에이전트에 없으면 설정 오류다.
    stray = {**candidate(), "collection": "없는컬렉션"}
    with pytest.raises(ValueError, match="찾을 수 없습니다"):
        await run(ctx, [stray], collection="없는컬렉션")


async def test_users_are_isolated(ctx: RunContext) -> None:
    stranger = User(device_token="b" * 64)
    ctx.db.add(stranger)
    ctx.db.flush()
    ctx.db.add(
        Course(user_id=stranger.id, name="물리학", weekday=1, start_time=time(9), end_time=time(10))
    )
    ctx.db.add(Assignment(user_id=stranger.id, title="과제 1", due_at=seoul(12, 5, 23, 59)))
    ctx.db.commit()
    await run(ctx, [candidate(), candidate(title="보고서", course="물리학")])
    titles = {a.title for a in assignments(ctx)}
    # 남의 과제와 같아도 중복이 아니고, 남의 수업에는 붙지 않는다.
    assert titles == {"과제 1", "[물리학] 보고서"}


async def test_emit_is_scheduled_only_after_commit(
    ctx: RunContext, emitted: list[tuple[int, str]]
) -> None:
    import asyncio

    await run(ctx, [candidate()])
    await asyncio.sleep(0)
    assert emitted == []  # flush만 했으므로 아직
    ctx.db.commit()
    await asyncio.sleep(0)
    assert emitted == [(ctx.user_id, "assignments")]
    ctx.db.commit()
    await asyncio.sleep(0)
    assert len(emitted) == 1  # 한 번만


async def test_emit_is_dropped_on_rollback(ctx: RunContext, emitted: list[tuple[int, str]]) -> None:
    import asyncio

    await run(ctx, [candidate()])
    ctx.db.rollback()
    ctx.db.commit()
    await asyncio.sleep(0)
    assert emitted == [] and assignments(ctx) == []
