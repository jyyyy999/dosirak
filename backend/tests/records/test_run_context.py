"""RunContext 기록 헬퍼: get_collection, add_records, query_records. 블록이 쓰는 공식 통로."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engine.block import AgentConfig, RunContext
from app.models import Agent, Record, User
from app.records.service import CollectionNotFound, sync_collections
from app.records.validation import RecordValidationError
from app.schemas.data import RecordCandidate
from tests.records.helpers import workout_config

NOW = datetime(2026, 12, 1, 3, 0, tzinfo=UTC)


def _agent(db: Session, token: str) -> tuple[int, int]:
    user = User(device_token=token)
    db.add(user)
    db.flush()
    agent = Agent(user_id=user.id, name="운동 일지")
    db.add(agent)
    db.flush()
    config = AgentConfig.model_validate(workout_config())
    sync_collections(db, user_id=user.id, agent_id=agent.id, collections=config.collections)
    db.commit()
    return user.id, agent.id


def _ctx(db: Session, user_id: int, agent_id: int | None) -> RunContext:
    return RunContext(user_id=user_id, db=db, agent_id=agent_id, now=NOW)


def test_get_collection(db: Session) -> None:
    user_id, agent_id = _agent(db, "a")
    view = _ctx(db, user_id, agent_id).get_collection("workout")
    assert view is not None
    assert view.name == "운동 기록"
    assert view.spec.field_map()["weight"].unit == "kg"
    assert _ctx(db, user_id, agent_id).get_collection("nope") is None
    assert _ctx(db, user_id, None).get_collection("workout") is None


def test_add_and_query_records(db: Session) -> None:
    user_id, agent_id = _agent(db, "a")
    ctx = _ctx(db, user_id, agent_id)
    earlier = NOW - timedelta(days=1)
    ids = ctx.add_records(
        "workout",
        [
            {"exercise": "스쿼트", "weight": 80, "reps": 5},
            RecordCandidate(
                collection="workout", occurred_at=earlier, data={"exercise": "벤치", "weight": 60}
            ),
        ],
    )
    db.commit()
    assert len(ids) == 2

    records = ctx.query_records("workout")
    assert [r.data["exercise"] for r in records] == ["스쿼트", "벤치"]
    assert records[0].occurred_at == NOW
    assert records[0].source == "agent"
    oldest_first = ctx.query_records("workout", newest_first=False, limit=1)
    assert [r.data["exercise"] for r in oldest_first] == ["벤치"]
    ranged = ctx.query_records("workout", start=NOW - timedelta(hours=1), end=NOW + timedelta(1))
    assert [r.id for r in ranged] == [ids[0]]


def test_add_records_is_all_or_nothing(db: Session) -> None:
    user_id, agent_id = _agent(db, "a")
    ctx = _ctx(db, user_id, agent_id)
    with pytest.raises(RecordValidationError) as info:
        ctx.add_records(
            "workout",
            [
                {"exercise": "ok"},
                {"exercise": "bad", "reps": 2.5},
                RecordCandidate(collection="sleep", data={}),
            ],
        )
    assert set(info.value.errors) == {"1.reps", "2"}
    assert db.scalar(select(func.count()).select_from(Record)) == 0


def test_add_records_rejects_unknown_source(db: Session) -> None:
    user_id, agent_id = _agent(db, "a")
    with pytest.raises(ValueError):
        _ctx(db, user_id, agent_id).add_records("workout", [{"exercise": "x"}], source="bogus")


def test_helpers_scoped_to_user_and_agent(db: Session) -> None:
    user_a, agent_a = _agent(db, "a")
    user_b, agent_b = _agent(db, "b")
    _ctx(db, user_a, agent_a).add_records("workout", [{"exercise": "A의 기록"}])
    db.commit()

    # 다른 사용자: 자기 에이전트 컬렉션만 보인다.
    assert _ctx(db, user_b, agent_b).query_records("workout") == []
    # 남의 agent_id를 줘도 user_id 범위 밖이라 없다.
    with pytest.raises(CollectionNotFound):
        _ctx(db, user_b, agent_a).query_records("workout")
    with pytest.raises(CollectionNotFound):
        _ctx(db, user_b, agent_a).add_records("workout", [{"exercise": "x"}])
    # 에이전트 밖 실행
    with pytest.raises(CollectionNotFound):
        _ctx(db, user_a, None).add_records("workout", [{"exercise": "x"}])


def test_archived_collection_readable_not_writable(db: Session) -> None:
    user_id, agent_id = _agent(db, "a")
    ctx = _ctx(db, user_id, agent_id)
    ctx.add_records("workout", [{"exercise": "x"}])
    sync_collections(db, user_id=user_id, agent_id=agent_id, collections=[])
    db.commit()
    assert ctx.get_collection("workout") is None
    assert len(ctx.query_records("workout")) == 1
    with pytest.raises(CollectionNotFound):
        ctx.add_records("workout", [{"exercise": "y"}])
