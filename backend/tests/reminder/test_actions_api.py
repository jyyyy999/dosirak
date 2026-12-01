"""GET /notifications/plan의 반복 알림과 POST /notifications/actions: 기록, 중복, 사용자 분리."""

from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.db import utcnow
from app.models import Agent, Collection, NotificationActionClaim, NotificationPlan, Record
from app.routers import notification_actions

from .helpers import DONE_ACTION, Device, reminder_config, schedule

SKIP_ACTION: dict[str, Any] = {"id": "skip", "label": "건너뛰기"}
LATER_ACTION: dict[str, Any] = {
    "id": "later",
    "label": "이따 먹을게요",
    "record": {"collection": "meds", "data": {"taken": False, "memo": "미룸"}},
}


@pytest.fixture
def me(client: TestClient) -> Device:
    return Device(client)


@pytest.fixture
def other(client: TestClient) -> Device:
    return Device(client)


def post_action(device: Device, plan_id: str, action_id: str, **extra: Any) -> Any:
    return device.call(
        "POST", "/notifications/actions", json={"plan_id": plan_id, "action_id": action_id, **extra}
    )


@pytest.fixture
def plan_id(me: Device) -> str:
    """버튼 3개(기록 2 + 기록 없음 1)가 달린 반복 알림 중 가장 가까운 것."""
    config = reminder_config([schedule(actions=[DONE_ACTION, LATER_ACTION, SKIP_ACTION])])
    me.run_agent(me.create_agent(config))
    return str(me.plan()[0]["plan_id"])


def record_count(session_factory: sessionmaker[Session]) -> int:
    with session_factory() as db:
        return db.scalar(select(func.count()).select_from(Record)) or 0


# --- 계획 응답 -----------------------------------------------------------------


def test_plan_endpoint_returns_reminders_with_agent_and_actions(me: Device, plan_id: str) -> None:
    items = me.plan()
    assert len(items) >= 2
    first = items[0]
    assert first["plan_id"] == plan_id
    assert first["kind"] == "reminder"
    assert first["agent_id"] is not None
    assert [a["id"] for a in first["actions"]] == ["done", "later", "skip"]
    assert first["actions"][0]["record"] == {"collection": "meds", "data": {"taken": True}}


def test_plan_endpoint_keeps_the_old_shape_for_other_plans(
    me: Device, session_factory: sessionmaker[Session]
) -> None:
    with session_factory() as db:
        db.add(
            NotificationPlan(
                user_id=me.user_id,
                plan_id="class-x",
                fire_at=utcnow() + timedelta(hours=2),
                title="수업",
                kind="class",
            )
        )
        db.commit()
    item = me.plan()[0]
    assert item["kind"] == "class"
    assert item["agent_id"] is None and item["actions"] is None


def test_disabled_agents_reminders_are_hidden(
    me: Device, plan_id: str, session_factory: sessionmaker[Session]
) -> None:
    assert me.plan()
    with session_factory() as db:
        for agent in db.scalars(select(Agent)):
            agent.enabled = False
        db.commit()
    assert me.plan() == []


def test_other_users_do_not_see_my_reminders(me: Device, other: Device, plan_id: str) -> None:
    assert me.plan()
    assert other.plan() == []


# --- 버튼 처리 -----------------------------------------------------------------


def test_action_saves_the_record(me: Device, plan_id: str) -> None:
    response = post_action(me, plan_id, "done")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "recorded"
    assert body["plan_id"] == plan_id and body["action_id"] == "done"

    records = me.records(me.collection_id())
    assert len(records) == 1
    assert records[0]["id"] == body["record_id"]
    assert records[0]["data"] == {"taken": True}
    assert records[0]["source"] == "manual"


def test_same_button_twice_records_once(
    me: Device, plan_id: str, session_factory: sessionmaker[Session]
) -> None:
    first = post_action(me, plan_id, "done").json()
    second = post_action(me, plan_id, "done")
    assert second.status_code == 200
    assert second.json()["status"] == "duplicate"
    assert second.json()["record_id"] == first["record_id"]
    assert record_count(session_factory) == 1


def test_different_buttons_and_different_plans_are_independent(me: Device, plan_id: str) -> None:
    other_plan = str(me.plan()[1]["plan_id"])
    assert post_action(me, plan_id, "done").json()["status"] == "recorded"
    assert post_action(me, plan_id, "later").json()["status"] == "recorded"
    assert post_action(me, other_plan, "done").json()["status"] == "recorded"
    assert len(me.records(me.collection_id())) == 3


def test_button_without_record_does_nothing(
    me: Device, plan_id: str, session_factory: sessionmaker[Session]
) -> None:
    for _ in range(2):
        response = post_action(me, plan_id, "skip")
        assert response.status_code == 200
        assert response.json() == {
            "plan_id": plan_id,
            "action_id": "skip",
            "status": "noop",
            "record_id": None,
        }
    assert record_count(session_factory) == 0
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(NotificationActionClaim)) == 0


def test_acted_at_sets_the_record_time_and_future_is_clamped(me: Device, plan_id: str) -> None:
    pressed = (utcnow() - timedelta(hours=3)).replace(microsecond=0)
    post_action(me, plan_id, "done", acted_at=pressed.isoformat())
    future = (utcnow() + timedelta(days=2)).isoformat()
    post_action(me, plan_id, "later", acted_at=future)

    by_memo = {r["data"].get("memo"): r for r in me.records(me.collection_id())}
    assert by_memo[None]["occurred_at"].startswith(pressed.strftime("%Y-%m-%dT%H:%M:%S"))
    assert by_memo["미룸"]["occurred_at"] < (utcnow() + timedelta(minutes=1)).isoformat()


# --- 오류 ----------------------------------------------------------------------


def test_unknown_plan_or_action_is_404(me: Device, plan_id: str) -> None:
    assert post_action(me, "reminder:nope", "done").status_code == 404
    assert post_action(me, plan_id, "nope").status_code == 404


def test_plan_without_agent_is_404(me: Device, session_factory: sessionmaker[Session]) -> None:
    with session_factory() as db:
        db.add(
            NotificationPlan(
                user_id=me.user_id,
                plan_id="class-y",
                fire_at=utcnow() + timedelta(hours=1),
                title="수업",
                kind="class",
                actions=[DONE_ACTION],
            )
        )
        db.commit()
    assert post_action(me, "class-y", "done").status_code == 404


def test_users_cannot_press_each_others_buttons(
    me: Device, other: Device, plan_id: str, session_factory: sessionmaker[Session]
) -> None:
    other.create_agent()
    assert post_action(other, plan_id, "done").status_code == 404
    assert record_count(session_factory) == 0
    # 남이 눌러 보려 한 일은 내 버튼 처리에 영향을 주지 않는다.
    assert post_action(me, plan_id, "done").json()["status"] == "recorded"
    assert other.records(other.collection_id()) == []


def test_same_plan_id_text_for_two_users_has_separate_claims(
    me: Device, other: Device, plan_id: str, session_factory: sessionmaker[Session]
) -> None:
    """다른 사용자가 같은 plan_id 문자열의 계획을 가져도 서로의 처리 표식과 섞이지 않는다."""
    other_agent = other.create_agent(reminder_config([schedule(actions=[DONE_ACTION])]))
    with session_factory() as db:
        db.add(
            NotificationPlan(
                user_id=other.user_id,
                plan_id=plan_id,
                fire_at=utcnow() + timedelta(hours=1),
                title="같은 id",
                kind="reminder",
                agent_id=other_agent,
                actions=[DONE_ACTION],
            )
        )
        db.commit()
    assert post_action(me, plan_id, "done").json()["status"] == "recorded"
    assert post_action(other, plan_id, "done").json()["status"] == "recorded"
    assert len(me.records(me.collection_id())) == 1
    assert len(other.records(other.collection_id())) == 1


def test_archived_collection_is_409_and_leaves_no_claim(
    me: Device, plan_id: str, session_factory: sessionmaker[Session]
) -> None:
    with session_factory() as db:
        for collection in db.scalars(select(Collection)):
            collection.archived = True
        db.commit()
    response = post_action(me, plan_id, "done")
    assert response.status_code == 409
    assert "meds" in response.json()["detail"]
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(NotificationActionClaim)) == 0


def test_invalid_record_data_is_422_and_leaves_no_claim(
    me: Device, plan_id: str, session_factory: sessionmaker[Session]
) -> None:
    broken = {**DONE_ACTION, "record": {"collection": "meds", "data": {"taken": "예"}}}
    with session_factory() as db:
        for plan in db.scalars(select(NotificationPlan)):
            plan.actions = [broken]
        db.commit()
    response = post_action(me, plan_id, "done")
    assert response.status_code == 422
    assert "taken" in response.json()["detail"]["errors"]
    assert record_count(session_factory) == 0
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(NotificationActionClaim)) == 0


def test_request_validation(me: Device, plan_id: str) -> None:
    assert me.call("POST", "/notifications/actions", json={"plan_id": plan_id}).status_code == 422
    assert post_action(me, plan_id, "done", acted_at="2026-12-01T10:00:00").status_code == 422
    assert post_action(me, "", "done").status_code == 422


def test_requires_authentication(client: TestClient) -> None:
    response = client.post("/notifications/actions", json={"plan_id": "a", "action_id": "b"})
    assert response.status_code in (401, 403)


def test_simultaneous_duplicate_is_resolved_by_the_unique_claim(
    me: Device,
    plan_id: str,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """확인 시점에는 표식이 없었는데 저장 직전에 다른 요청이 먼저 끝낸 경우."""
    original = notification_actions._claim_of
    with session_factory() as db:
        db.add(NotificationActionClaim(user_id=me.user_id, plan_id=plan_id, action_id="done"))
        db.commit()
    calls = 0

    def blind_first(*args: Any, **kwargs: Any) -> Any:
        nonlocal calls
        calls += 1
        return None if calls == 1 else original(*args, **kwargs)

    monkeypatch.setattr(notification_actions, "_claim_of", blind_first)
    response = post_action(me, plan_id, "done")
    assert response.status_code == 200
    assert response.json()["status"] == "duplicate"
    assert record_count(session_factory) == 0  # 이 요청이 만든 기록은 함께 취소됐다
