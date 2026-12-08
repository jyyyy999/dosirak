"""POST /assignments/import: 학교 화면에서 가져온 과제 저장(X1)."""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from freezegun.api import FrozenDateTimeFactory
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
    assert again == {"created": [], "skipped": 1, "updated": 0}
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


DETAIL = {
    "kind": "report",
    "description": "가짜 보고서 안내\n\n분량: A4 2쪽",
    "details_json": {
        "fields": [{"label": "배점", "value": "10"}, {"label": "제출방식", "value": "파일 제출"}],
        "attachments": ["가짜_양식.hwp"],
    },
    "submitted_at": "2026-12-05T15:20:00+09:00",
    "source": "syu-eclass",
}


def test_import_saves_details_and_returns_them(me: Device, emit: AsyncMock) -> None:
    response = me.call("POST", "/assignments/import", json={"items": [item(**DETAIL)]})
    assert response.status_code == 200, response.text
    created = response.json()["created"][0]
    assert created["kind"] == "report"
    assert created["description"] == "가짜 보고서 안내\n\n분량: A4 2쪽"  # 줄바꿈 유지
    assert created["details_json"] == {
        "fields": [{"label": "배점", "value": "10"}, {"label": "제출방식", "value": "파일 제출"}],
        "attachments": ["가짜_양식.hwp"],
    }
    submitted = datetime.fromisoformat(created["submitted_at"])
    assert submitted == datetime(2026, 12, 5, 6, 20, tzinfo=UTC)
    assert created["source"] == "syu-eclass"

    listed = me.call("GET", "/assignments").json()[0]
    assert listed["details_json"] == created["details_json"]
    one = me.call("GET", f"/assignments/{created['id']}").json()
    assert one["description"] == created["description"]
    # DB를 거친 값도 같은 시각(UTC 저장)
    assert datetime.fromisoformat(one["submitted_at"]) == submitted


def test_import_without_details_keeps_them_empty(me: Device, emit: AsyncMock) -> None:
    created = me.call("POST", "/assignments/import", json={"items": [item()]}).json()["created"][0]
    assert {
        k: created[k] for k in ("kind", "description", "details_json", "submitted_at", "source")
    } == {
        "kind": None,
        "description": None,
        "details_json": None,
        "submitted_at": None,
        "source": None,
    }


def test_duplicate_import_fills_only_empty_details(me: Device, emit: AsyncMock) -> None:
    base = item()
    first = me.call(
        "POST",
        "/assignments/import",
        json={"items": [{**base, "description": "처음 읽은 설명", "source": "syu-eclass"}]},
    ).json()["created"][0]
    emit.reset_mock()

    again = me.call(
        "POST",
        "/assignments/import",
        json={"items": [{**base, **DETAIL, "description": "새 설명"}]},
    ).json()
    assert again == {"created": [], "skipped": 1, "updated": 1}
    emit.assert_awaited_once_with(me.user_id, "assignments")

    row = me.call("GET", f"/assignments/{first['id']}").json()
    assert row["description"] == "처음 읽은 설명"  # 이미 있는 값은 덮지 않는다
    assert row["kind"] == "report"
    assert row["details_json"]["fields"][0] == {"label": "배점", "value": "10"}
    assert row["details_json"]["attachments"] == ["가짜_양식.hwp"]
    assert row["submitted_at"] is not None

    # 다 채워진 뒤에는 다른 항목이 와도 바꾸지 않는다.
    emit.reset_mock()
    other_fields = {
        **base,
        "details_json": {"fields": [{"label": "배점", "value": "99"}], "attachments": ["b.pdf"]},
    }
    third = me.call("POST", "/assignments/import", json={"items": [other_fields]}).json()
    assert third == {"created": [], "skipped": 1, "updated": 0}
    emit.assert_not_awaited()
    assert (
        me.call("GET", f"/assignments/{first['id']}").json()["details_json"] == row["details_json"]
    )


def test_duplicate_without_details_only_fills_source(me: Device, emit: AsyncMock) -> None:
    first = me.call("POST", "/assignments/import", json={"items": [item()]}).json()["created"][0]
    emit.reset_mock()
    again = me.call(
        "POST", "/assignments/import", json={"items": [item(source="syu-eclass")]}
    ).json()
    assert again == {"created": [], "skipped": 1, "updated": 0}  # 내용을 채운 것은 아니다
    assert me.call("GET", f"/assignments/{first['id']}").json()["source"] == "syu-eclass"


def test_import_detail_length_limits(me: Device, emit: AsyncMock) -> None:
    def status(**extra: object) -> int:
        payload = {"items": [item(**extra)]}
        return me.call("POST", "/assignments/import", json=payload).status_code

    field = {"label": "배점", "value": "10"}
    assert status(description="가" * 4001) == 422
    assert status(details_json={"fields": [field] * 13}) == 422
    assert status(details_json={"fields": [{"label": "배점", "value": "가" * 201}]}) == 422
    assert status(details_json={"fields": [{"label": "", "value": "10"}]}) == 422
    assert status(details_json={"attachments": ["a.pdf"] * 11}) == 422
    assert status(details_json={"attachments": ["가" * 201]}) == 422
    assert status(details_json={"attachments": ["  "]}) == 422
    assert status(kind="quiz") == 422
    assert status(source="Bad Source!") == 422
    assert status(submitted_at="2026-12-05T15:20:00") == 422  # 시간대 없음
    assert me.call("GET", "/assignments").json() == []

    ok = status(
        description="가" * 4000,
        details_json={
            "fields": [{"label": "배점", "value": "가" * 200}] * 12,
            "attachments": ["가" * 200] * 10,
        },
    )
    assert ok == 200


def test_import_details_are_scoped_to_user(me: Device, other: Device, emit: AsyncMock) -> None:
    # 다른 사용자의 같은 과제에 상세가 채워지지 않는다.
    other_row = other.call("POST", "/assignments/import", json={"items": [item()]}).json()
    result = me.call("POST", "/assignments/import", json={"items": [item(**DETAIL)]}).json()
    assert result["skipped"] == 0 and result["updated"] == 0
    theirs = other.call("GET", f"/assignments/{other_row['created'][0]['id']}").json()
    assert theirs["description"] is None and theirs["details_json"] is None
    mine = result["created"][0]["id"]
    assert other.call("GET", f"/assignments/{mine}").status_code == 404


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


def test_imported_at_set_on_create_and_detail_fill_only(
    me: Device, other: Device, emit: AsyncMock, frozen_clock: FrozenDateTimeFactory
) -> None:
    """가져오기로 만든 과제와 상세를 채운 과제만 imported_at이 그 시각이 된다."""
    manual = me.call(
        "POST", "/assignments", json={"title": "직접 넣은 과제", "due_at": due_in(days=2)}
    )
    assert manual.json()["imported_at"] is None

    first_at = utcnow()
    plain = item("빈 상세 과제")
    created = me.call("POST", "/assignments/import", json={"items": [plain]}).json()["created"]
    assert datetime.fromisoformat(created[0]["imported_at"]) == first_at

    # 같은 과제를 다시 가져와도 채울 상세가 없으면 시각은 그대로다.
    frozen_clock.tick(timedelta(hours=1))
    me.call("POST", "/assignments/import", json={"items": [plain]})
    (row,) = [a for a in me.call("GET", "/assignments").json() if a["title"] != "직접 넣은 과제"]
    assert datetime.fromisoformat(row["imported_at"]) == first_at

    # 비어 있던 설명이 채워지면 그때로 바뀐다.
    frozen_clock.tick(timedelta(hours=1))
    filled_at = utcnow()
    body = me.call(
        "POST", "/assignments/import", json={"items": [{**plain, "description": "3쪽 이내"}]}
    ).json()
    assert body["updated"] == 1
    row = me.call("GET", f"/assignments/{row['id']}").json()
    assert datetime.fromisoformat(row["imported_at"]) == filled_at
    assert other.call("GET", f"/assignments/{row['id']}").status_code == 404
