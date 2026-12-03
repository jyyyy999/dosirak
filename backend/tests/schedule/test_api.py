"""수업·과제 CRUD와 GET /notifications/plan, data_changed 호출, 엔진 연동."""

from datetime import timedelta
from typing import Any
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.db import utcnow
from app.engine import runner, triggers
from app.engine.block import SEOUL
from app.models import Course, NotificationPlan

COURSE = {"name": "자료구조", "weekday": 0, "start_time": "09:00", "end_time": "10:15"}


def due_in(**delta: float) -> str:
    return (utcnow() + timedelta(**delta)).isoformat()


class Device:
    def __init__(self, client: TestClient) -> None:
        body = client.post("/auth/device").json()
        self.user_id: int = body["user_id"]
        self.headers = {"Authorization": f"Bearer {body['token']}"}
        self.client = client

    def call(self, method: str, path: str, **kwargs: Any) -> Any:
        return self.client.request(method, path, headers=self.headers, **kwargs)


@pytest.fixture
def me(client: TestClient) -> Device:
    return Device(client)


@pytest.fixture
def other(client: TestClient) -> Device:
    return Device(client)


@pytest.fixture
def emit(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    mock = AsyncMock(return_value=[])
    monkeypatch.setattr(triggers, "emit_data_changed", mock)
    return mock


# --- 수업 CRUD --------------------------------------------------------------


def test_course_crud(me: Device, emit: AsyncMock) -> None:
    created = me.call("POST", "/courses", json={**COURSE, "room": "공학관 101"})
    assert created.status_code == 201
    course = created.json()
    assert course["notify_before_min"] == 10
    assert course["start_time"] == "09:00:00"

    assert me.call("GET", f"/courses/{course['id']}").json() == course
    patched = me.call("PATCH", f"/courses/{course['id']}", json={"room": None, "weekday": 2})
    assert patched.status_code == 200
    assert patched.json()["room"] is None
    assert patched.json()["weekday"] == 2
    assert patched.json()["name"] == "자료구조"

    assert me.call("DELETE", f"/courses/{course['id']}").status_code == 204
    assert me.call("GET", f"/courses/{course['id']}").status_code == 404
    assert me.call("GET", "/courses").json() == []


def test_course_list_ordered_by_weekday_then_time(me: Device, emit: AsyncMock) -> None:
    for name, weekday, start, end in [
        ("수", 2, "09:00", "10:00"),
        ("월오후", 0, "13:00", "14:00"),
        ("월오전", 0, "09:00", "10:00"),
    ]:
        me.call(
            "POST",
            "/courses",
            json={"name": name, "weekday": weekday, "start_time": start, "end_time": end},
        )
    assert [c["name"] for c in me.call("GET", "/courses").json()] == ["월오전", "월오후", "수"]


def test_course_patch_validates_time_order_against_stored_values(
    me: Device, emit: AsyncMock
) -> None:
    course_id = me.call("POST", "/courses", json=COURSE).json()["id"]
    emit.reset_mock()
    response = me.call("PATCH", f"/courses/{course_id}", json={"end_time": "08:00"})
    assert response.status_code == 422
    assert me.call("GET", f"/courses/{course_id}").json()["end_time"] == "10:15:00"
    emit.assert_not_called()


@pytest.mark.parametrize(
    "field", ["name", "weekday", "start_time", "end_time", "notify_before_min"]
)
def test_course_patch_rejects_null_for_required_fields(
    me: Device, emit: AsyncMock, field: str
) -> None:
    course_id = me.call("POST", "/courses", json=COURSE).json()["id"]
    assert me.call("PATCH", f"/courses/{course_id}", json={field: None}).status_code == 422


def test_course_create_rejects_bad_input(me: Device, emit: AsyncMock) -> None:
    assert me.call("POST", "/courses", json={**COURSE, "weekday": 7}).status_code == 422
    assert me.call("POST", "/courses", json={**COURSE, "end_time": "08:00"}).status_code == 422
    emit.assert_not_called()


def test_courses_are_scoped_to_user(me: Device, other: Device, emit: AsyncMock) -> None:
    course_id = me.call("POST", "/courses", json=COURSE).json()["id"]
    assert other.call("GET", "/courses").json() == []
    assert other.call("GET", f"/courses/{course_id}").status_code == 404
    assert other.call("PATCH", f"/courses/{course_id}", json={"name": "x"}).status_code == 404
    assert other.call("DELETE", f"/courses/{course_id}").status_code == 404
    assert me.call("GET", f"/courses/{course_id}").json()["name"] == "자료구조"


def test_course_delete_detaches_assignments(me: Device, emit: AsyncMock) -> None:
    course_id = me.call("POST", "/courses", json=COURSE).json()["id"]
    assignment = me.call(
        "POST",
        "/assignments",
        json={"title": "과제", "due_at": due_in(days=3), "course_id": course_id},
    ).json()
    me.call("DELETE", f"/courses/{course_id}")
    assert me.call("GET", f"/assignments/{assignment['id']}").json()["course_id"] is None


# --- 과제 CRUD --------------------------------------------------------------


def test_assignment_crud_and_done_toggle(me: Device, emit: AsyncMock) -> None:
    created = me.call("POST", "/assignments", json={"title": "과제 1", "due_at": due_in(days=2)})
    assert created.status_code == 201
    assignment = created.json()
    assert assignment["done"] is False

    done = me.call("PATCH", f"/assignments/{assignment['id']}", json={"done": True})
    assert done.json()["done"] is True
    undone = me.call("PATCH", f"/assignments/{assignment['id']}", json={"done": False})
    assert undone.json()["done"] is False

    renamed = me.call("PATCH", f"/assignments/{assignment['id']}", json={"title": "과제 1 수정"})
    assert renamed.json()["title"] == "과제 1 수정"

    assert me.call("DELETE", f"/assignments/{assignment['id']}").status_code == 204
    assert me.call("GET", f"/assignments/{assignment['id']}").status_code == 404


def test_assignment_list_filters_and_order(me: Device, emit: AsyncMock) -> None:
    course_id = me.call("POST", "/courses", json=COURSE).json()["id"]
    late = me.call("POST", "/assignments", json={"title": "늦은", "due_at": due_in(days=5)}).json()
    early = me.call(
        "POST",
        "/assignments",
        json={"title": "이른", "due_at": due_in(days=1), "course_id": course_id},
    ).json()
    me.call("PATCH", f"/assignments/{late['id']}", json={"done": True})

    assert [a["title"] for a in me.call("GET", "/assignments").json()] == ["이른", "늦은"]
    assert [a["id"] for a in me.call("GET", "/assignments?done=false").json()] == [early["id"]]
    assert [a["id"] for a in me.call("GET", "/assignments?done=true").json()] == [late["id"]]
    by_course = me.call("GET", f"/assignments?course_id={course_id}").json()
    assert [a["id"] for a in by_course] == [early["id"]]


def test_assignment_requires_aware_due_at(me: Device, emit: AsyncMock) -> None:
    response = me.call(
        "POST", "/assignments", json={"title": "과제", "due_at": "2026-12-03T23:59:00"}
    )
    assert response.status_code == 422


def test_assignment_rejects_unknown_or_foreign_course(
    me: Device, other: Device, emit: AsyncMock
) -> None:
    foreign = other.call("POST", "/courses", json=COURSE).json()["id"]
    body = {"title": "과제", "due_at": due_in(days=1)}
    assert me.call("POST", "/assignments", json={**body, "course_id": foreign}).status_code == 422
    assert me.call("POST", "/assignments", json={**body, "course_id": 9999}).status_code == 422
    mine = me.call("POST", "/assignments", json=body).json()["id"]
    patch = me.call("PATCH", f"/assignments/{mine}", json={"course_id": foreign})
    assert patch.status_code == 422


@pytest.mark.parametrize("field", ["title", "due_at", "done"])
def test_assignment_patch_rejects_null_for_required_fields(
    me: Device, emit: AsyncMock, field: str
) -> None:
    mine = me.call("POST", "/assignments", json={"title": "x", "due_at": due_in(days=1)}).json()
    assert me.call("PATCH", f"/assignments/{mine['id']}", json={field: None}).status_code == 422


def test_assignments_are_scoped_to_user(me: Device, other: Device, emit: AsyncMock) -> None:
    mine = me.call("POST", "/assignments", json={"title": "x", "due_at": due_in(days=1)}).json()
    assert other.call("GET", "/assignments").json() == []
    assert other.call("GET", f"/assignments/{mine['id']}").status_code == 404
    assert other.call("PATCH", f"/assignments/{mine['id']}", json={"done": True}).status_code == 404
    assert other.call("DELETE", f"/assignments/{mine['id']}").status_code == 404
    assert me.call("GET", f"/assignments/{mine['id']}").json()["done"] is False


# --- data_changed -----------------------------------------------------------


def test_every_course_change_emits_courses_after_commit(
    me: Device, session_factory: sessionmaker[Session], emit: AsyncMock
) -> None:
    seen: list[int] = []

    async def spy(user_id: int, entity: str) -> list[Any]:
        # 호출 시점에 변경이 이미 커밋돼 다른 세션에서 보여야 한다.
        with session_factory() as db:
            seen.append(len(db.scalars(select(Course)).all()))
        return []

    emit.side_effect = spy
    course_id = me.call("POST", "/courses", json=COURSE).json()["id"]
    me.call("PATCH", f"/courses/{course_id}", json={"room": "101"})
    me.call("DELETE", f"/courses/{course_id}")
    assert seen == [1, 1, 0]
    assert [c.args for c in emit.call_args_list] == [(me.user_id, "courses")] * 3


def test_every_assignment_change_emits_assignments(me: Device, emit: AsyncMock) -> None:
    assignment_id = me.call(
        "POST", "/assignments", json={"title": "x", "due_at": due_in(days=1)}
    ).json()["id"]
    me.call("PATCH", f"/assignments/{assignment_id}", json={"done": True})
    me.call("DELETE", f"/assignments/{assignment_id}")
    assert [c.args for c in emit.call_args_list] == [(me.user_id, "assignments")] * 3


def test_reads_and_failed_requests_do_not_emit(me: Device, other: Device, emit: AsyncMock) -> None:
    course_id = me.call("POST", "/courses", json=COURSE).json()["id"]
    emit.reset_mock()
    me.call("GET", "/courses")
    me.call("GET", f"/courses/{course_id}")
    me.call("GET", "/assignments")
    me.call("GET", "/notifications/plan")
    other.call("PATCH", f"/courses/{course_id}", json={"name": "x"})
    other.call("DELETE", f"/courses/{course_id}")
    me.call("DELETE", "/courses/9999")
    me.call("POST", "/assignments", json={"title": "x", "due_at": due_in(days=1), "course_id": 99})
    emit.assert_not_called()


def test_emit_failure_does_not_fail_request(me: Device, emit: AsyncMock) -> None:
    emit.side_effect = RuntimeError("agent exploded")
    response = me.call("POST", "/courses", json=COURSE)
    assert response.status_code == 201
    assert me.call("GET", "/courses").json()[0]["name"] == "자료구조"


# --- GET /notifications/plan -------------------------------------------------


def seed_plan(db: Session, user_id: int, plan_id: str, fire_at: Any, **kwargs: Any) -> None:
    db.add(
        NotificationPlan(
            user_id=user_id,
            plan_id=plan_id,
            fire_at=fire_at,
            title=kwargs.get("title", plan_id),
            body="",
            deeplink=None,
            kind="class",
        )
    )
    db.commit()


def test_plan_defaults_to_next_seven_days(me: Device, other: Device, db: Session) -> None:
    now = utcnow()
    seed_plan(db, me.user_id, "past", now - timedelta(hours=1))
    seed_plan(db, me.user_id, "soon", now + timedelta(hours=1))
    seed_plan(db, me.user_id, "later", now + timedelta(days=6))
    seed_plan(db, me.user_id, "too-far", now + timedelta(days=8))
    seed_plan(db, other.user_id, "not-mine", now + timedelta(hours=2))

    body = me.call("GET", "/notifications/plan").json()
    assert [i["plan_id"] for i in body["items"]] == ["soon", "later"]
    assert body["generated_at"]
    assert body["items"][0]["kind"] == "class"
    assert [i["plan_id"] for i in other.call("GET", "/notifications/plan").json()["items"]] == [
        "not-mine"
    ]


def test_plan_from_to_range_is_half_open(me: Device, db: Session) -> None:
    base = utcnow() + timedelta(days=1)
    for hours in (0, 1, 2):
        seed_plan(db, me.user_id, f"h{hours}", base + timedelta(hours=hours))
    response = me.call(
        "GET",
        "/notifications/plan",
        params={"from": base.isoformat(), "to": (base + timedelta(hours=2)).isoformat()},
    )
    assert [i["plan_id"] for i in response.json()["items"]] == ["h0", "h1"]


def test_plan_longer_range_with_to_only(me: Device, db: Session) -> None:
    seed_plan(db, me.user_id, "day10", utcnow() + timedelta(days=10))
    response = me.call(
        "GET", "/notifications/plan", params={"to": (utcnow() + timedelta(days=14)).isoformat()}
    )
    assert [i["plan_id"] for i in response.json()["items"]] == ["day10"]


def test_plan_rejects_bad_range(me: Device) -> None:
    now = utcnow()
    inverted = {"from": now.isoformat(), "to": (now - timedelta(days=1)).isoformat()}
    assert me.call("GET", "/notifications/plan", params=inverted).status_code == 422
    naive = {"from": "2026-12-01T00:00:00"}
    assert me.call("GET", "/notifications/plan", params=naive).status_code == 422


def test_plan_is_empty_without_data(me: Device) -> None:
    assert me.call("GET", "/notifications/plan").json()["items"] == []


# --- 엔진 연동: 라우터 변경 → class_alarm 에이전트 실행 → 계획 저장 -----------------


@pytest.fixture
def alarm_agent(
    me: Device, session_factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "SessionLocal", session_factory)
    response = me.call("POST", "/agents", json={"template_key": "class_alarm"})
    assert response.status_code == 201, response.text


@pytest.mark.usefixtures("alarm_agent")
def test_assignment_change_rebuilds_plan_through_engine(me: Device, other: Device) -> None:
    # 금요일 정오 마감이라 아침 브리핑과 24시간·1시간 전 알림이 모두 생긴다.
    due = (utcnow().astimezone(SEOUL) + timedelta(days=4)).replace(hour=12, minute=0)
    response = me.call("POST", "/assignments", json={"title": "보고서", "due_at": due.isoformat()})
    assert response.status_code == 201, response.text
    created = response.json()
    plan = me.call("GET", "/notifications/plan", params={"to": due_in(days=10)}).json()["items"]
    assignments = [i for i in plan if i["kind"] == "assignment"]
    assert [i["title"] for i in assignments] == ["과제 마감 1일 전", "과제 마감 1시간 전"]
    assert "보고서" in assignments[0]["body"]
    # 통합 브리핑(기본 켜짐)이 반찬별 브리핑을 대신한다. 끄면 반찬별 브리핑이 다시 내려온다.
    assert not [i for i in plan if i["kind"] == "briefing"]
    me.call("PUT", "/today/settings", json={"merge_briefings": False})
    plan = me.call("GET", "/notifications/plan", params={"to": due_in(days=10)}).json()["items"]
    (briefing,) = [i for i in plan if i["kind"] == "briefing"]
    assert "보고서" in briefing["body"]

    me.call("PATCH", f"/assignments/{created['id']}", json={"done": True})
    assert (
        me.call("GET", "/notifications/plan", params={"to": due_in(days=10)}).json()["items"] == []
    )
    assert other.call("GET", "/notifications/plan").json()["items"] == []


@pytest.mark.usefixtures("alarm_agent")
def test_course_change_rebuilds_plan_through_engine(me: Device) -> None:
    # 어느 요일이든 7일 안에 한 번은 수업 알림이 생긴다(10분 전 알림이 지난 오늘 수업은 다음 주로).
    for weekday in range(7):
        me.call("POST", "/courses", json={**COURSE, "weekday": weekday, "name": f"수업{weekday}"})
    plan = me.call("GET", "/notifications/plan", params={"to": due_in(days=8)}).json()["items"]
    classes = [i for i in plan if i["kind"] == "class"]
    assert len(classes) == 7  # 요일마다 7일 안에 정확히 한 번
    assert all(i["deeplink"].startswith("dosirak://timetable?course=") for i in classes)
    assert not any(i["kind"] == "briefing" for i in plan)  # 통합 브리핑이 대신한다
    me.call("PUT", "/today/settings", json={"merge_briefings": False})
    plan = me.call("GET", "/notifications/plan", params={"to": due_in(days=8)}).json()["items"]
    assert any(i["kind"] == "briefing" for i in plan)  # 템플릿 기본값: 브리핑 켜짐

    for course in me.call("GET", "/courses").json():
        me.call("DELETE", f"/courses/{course['id']}")
    assert (
        me.call("GET", "/notifications/plan", params={"to": due_in(days=8)}).json()["items"] == []
    )
