"""POST /assignments/import: 학교 화면에서 가져온 과제 저장(X1)."""

from datetime import timedelta
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.db import utcnow
from app.engine import runner, triggers
from app.engine.block import SEOUL
from tests.schedule.test_api import COURSE, Device, due_in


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


def item(
    title: str = "가짜 과제 보고서", course: str | None = "가상경영론", **extra: object
) -> dict:
    return {"title": title, "course_name": course, "due_at": due_in(days=3), **extra}


def test_import_matches_course_and_creates(me: Device, emit: AsyncMock) -> None:
    course = me.call("POST", "/courses", json={**COURSE, "name": "가상경영론"}).json()
    emit.reset_mock()
    due = due_in(days=3)
    response = me.call(
        "POST",
        "/assignments/import",
        json={
            "items": [
                {
                    "title": "중간 보고서",
                    "course_name": "가상경영론",
                    "section": "101-01",
                    "due_at": due,
                },
                {"title": "퀴즈", "course_name": "가 상 경영론", "due_at": due, "done": True},
            ]
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["skipped"] == 0
    assert [(a["title"], a["course_id"], a["done"]) for a in body["created"]] == [
        ("중간 보고서", course["id"], False),
        ("퀴즈", course["id"], True),
    ]
    assert len(me.call("GET", "/assignments").json()) == 2
    emit.assert_awaited_once_with(me.user_id, "assignments")


def test_import_without_matching_course_keeps_name_in_title(me: Device, emit: AsyncMock) -> None:
    response = me.call(
        "POST",
        "/assignments/import",
        json={"items": [item(course="없는과목"), item(title="학기말 휴강", course=None)]},
    )
    assert response.status_code == 200, response.text
    created = response.json()["created"]
    assert [(a["title"], a["course_id"]) for a in created] == [
        ("[없는과목] 가짜 과제 보고서", None),
        ("학기말 휴강", None),
    ]


def test_import_skips_duplicates_across_and_within_requests(me: Device, emit: AsyncMock) -> None:
    me.call("POST", "/courses", json={**COURSE, "name": "가상경영론"})
    due = (utcnow() + timedelta(days=2)).astimezone(SEOUL).replace(microsecond=0)
    first = {"title": "발표자료", "course_name": "가상경영론", "due_at": due.isoformat()}
    # 같은 시각을 UTC로 보내도 같은 마감이다.
    same_in_utc = {**first, "due_at": due.astimezone(tz=None).isoformat()}
    response = me.call("POST", "/assignments/import", json={"items": [first, same_in_utc]})
    assert response.json()["skipped"] == 1
    assert len(response.json()["created"]) == 1

    emit.reset_mock()
    again = me.call("POST", "/assignments/import", json={"items": [first]}).json()
    assert again == {"created": [], "skipped": 1}
    emit.assert_not_awaited()  # 바뀐 게 없으면 알림 계획을 다시 만들지 않는다.

    # 마감이나 제목이 다르면 다른 과제다.
    later = {**first, "due_at": (due + timedelta(hours=1)).isoformat()}
    renamed = {**first, "title": "발표자료 2"}
    response = me.call("POST", "/assignments/import", json={"items": [later, renamed]})
    assert response.json()["skipped"] == 0
    assert len(me.call("GET", "/assignments").json()) == 3


def test_import_is_scoped_to_user(me: Device, other: Device, emit: AsyncMock) -> None:
    # 다른 사용자의 같은 이름 수업에 붙지 않고, 다른 사용자의 같은 과제 때문에 건너뛰지도 않는다.
    other.call("POST", "/courses", json={**COURSE, "name": "가상경영론"})
    payload = {"items": [item()]}
    other.call("POST", "/assignments/import", json=payload)

    created = me.call("POST", "/assignments/import", json=payload).json()
    assert created["skipped"] == 0
    assert created["created"][0]["course_id"] is None
    assert len(me.call("GET", "/assignments").json()) == 1
    assert len(other.call("GET", "/assignments").json()) == 1
    assert other.call("GET", "/assignments").json()[0]["course_id"] is not None


def test_import_validates_input(me: Device, emit: AsyncMock) -> None:
    assert me.call("POST", "/assignments/import", json={"items": []}).status_code == 422
    naive = {"title": "과제", "due_at": "2026-12-06T23:59:00"}
    assert me.call("POST", "/assignments/import", json={"items": [naive]}).status_code == 422
    blank = item(title="   ")
    assert me.call("POST", "/assignments/import", json={"items": [blank]}).status_code == 422
    too_many = {"items": [item(title=f"과제 {i}") for i in range(201)]}
    assert me.call("POST", "/assignments/import", json=too_many).status_code == 422
    assert me.call("GET", "/assignments").json() == []
    emit.assert_not_awaited()


def test_import_requires_auth(client: TestClient) -> None:
    assert client.post("/assignments/import", json={"items": [item()]}).status_code == 401


# --- 엔진 연동: 가져오기 → class_alarm 에이전트 → 과제 알림 계획 -----------------------


@pytest.fixture
def alarm_agent(
    me: Device,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runner, "SessionLocal", session_factory)
    response = me.call("POST", "/agents", json={"template_key": "class_alarm"})
    assert response.status_code == 201, response.text


@pytest.mark.usefixtures("alarm_agent")
def test_import_rebuilds_assignment_plan(me: Device) -> None:
    due = (utcnow().astimezone(SEOUL) + timedelta(days=4)).replace(hour=12, minute=0)
    payload = {
        "items": [{"title": "가짜 발표", "course_name": "가상경영론", "due_at": due.isoformat()}]
    }
    assert me.call("POST", "/assignments/import", json=payload).status_code == 200
    plan = me.call("GET", "/notifications/plan", params={"to": due_in(days=10)}).json()["items"]
    reminders = [i for i in plan if i["kind"] == "assignment"]
    assert reminders
    assert all("[가상경영론] 가짜 발표" in i["body"] for i in reminders)
