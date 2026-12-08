"""조용한 시간: 경계(자정 넘는 22:00–07:00 포함), 설정 API, 알림 계획 미루기, 서버 푸시 보관·발송.

기준 시각: 2026-12-07(월) Asia/Seoul. 실제 푸시는 보내지 않는다.
"""

import copy
from datetime import UTC, datetime, time, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from freezegun.api import FrozenDateTimeFactory
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engine import push, runner
from app.engine.block import SEOUL
from app.engine.quiet import QuietWindow, flush_deferred, shift_fire_at, window_of
from app.models import DeferredPush
from app.routers import friendly
from app.schemas.data import PushItem
from app.today import briefing
from tests.reminder.helpers import DONE_ACTION, MEDS_COLLECTION, Device


def seoul(hour: int, minute: int = 0, days: int = 0) -> datetime:
    return datetime(2026, 12, 7, hour, minute, tzinfo=SEOUL) + timedelta(days=days)


NIGHT = QuietWindow(time(22), time(7))
LUNCH = QuietWindow(time(12), time(13))


@pytest.mark.parametrize(
    ("at", "release"),
    [
        (seoul(21, 59), None),
        (seoul(22, 0), seoul(7, days=1)),
        (seoul(23, 30), seoul(7, days=1)),
        (seoul(0, 0), seoul(7)),
        (seoul(0, 30), seoul(7)),
        (seoul(6, 59), seoul(7)),
        (seoul(7, 0), None),
        (seoul(12, 0), None),
    ],
)
def test_overnight_window_boundaries(at: datetime, release: datetime | None) -> None:
    assert NIGHT.release_at(at) == release
    # UTC로 들어와도 서울 벽시계로 판단한다.
    assert NIGHT.release_at(at.astimezone(UTC)) == release


@pytest.mark.parametrize(
    ("at", "release"),
    [
        (seoul(11, 59), None),
        (seoul(12, 0), seoul(13)),
        (seoul(12, 59), seoul(13)),
        (seoul(13), None),
    ],
)
def test_daytime_window_boundaries(at: datetime, release: datetime | None) -> None:
    assert LUNCH.release_at(at) == release


def test_window_off_and_record_reminders_keep_their_own_quiet_hours() -> None:
    assert window_of(None, None) is None
    assert window_of("22:00", None) is None
    assert window_of("07:00", "07:00") is None
    late = seoul(23).astimezone(UTC)
    assert shift_fire_at(None, "reminder:1:x", late) == late
    assert shift_fire_at(NIGHT, "reminder:1:x", late) == seoul(7, days=1)
    # 계속 알림(record_reminder)은 설정의 quiet_hours가 우선이라 옮기지 않는다.
    assert shift_fire_at(NIGHT, "record:1:2:abc:def:1", late) == late


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------


@pytest.fixture
def me(client: TestClient) -> Device:
    return Device(client)


@pytest.fixture
def other(client: TestClient) -> Device:
    return Device(client)


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str | None, PushItem]]:
    calls: list[tuple[str | None, PushItem]] = []

    async def capture(token: str | None, items: list[PushItem]) -> dict[str, int]:
        calls.extend((token, item) for item in items)
        return {"accepted": len(items), "failed": 0, "skipped": 0}

    monkeypatch.setattr(runner, "send_push", capture)
    monkeypatch.setattr(push, "send_push", capture)
    monkeypatch.setattr(briefing, "send_push", capture)
    return calls


def quiet(device: Device, start: str | None, end: str | None) -> Any:
    return device.call(
        "PUT", "/settings/quiet-hours", json={"quiet_start": start, "quiet_end": end}
    )


def test_quiet_hours_api_validation_and_user_scope(me: Device, other: Device) -> None:
    assert me.call("GET", "/settings/quiet-hours").json() == {
        "quiet_start": None,
        "quiet_end": None,
    }
    assert quiet(me, "22:00", None).status_code == 422
    assert quiet(me, "07:00", "07:00").status_code == 422
    assert quiet(me, "24:00", "07:00").status_code == 422
    response = quiet(me, "22:00", "07:00")
    assert response.status_code == 200
    assert response.json() == {"quiet_start": "22:00", "quiet_end": "07:00"}
    # 조용한 시간만 정해도 브리핑 기본값은 그대로다.
    assert me.call("GET", "/today/settings").json() == {
        "morning_briefing": "08:00",
        "evening_briefing": "21:00",
        "merge_briefings": True,
    }
    # 브리핑 설정을 바꿔도 조용한 시간은 남는다.
    me.call("PUT", "/today/settings", json={"morning_briefing": "06:30"})
    assert me.call("GET", "/settings/quiet-hours").json()["quiet_start"] == "22:00"
    assert other.call("GET", "/settings/quiet-hours").json()["quiet_start"] is None
    assert quiet(me, None, None).json() == {"quiet_start": None, "quiet_end": None}


def reminder_agent(times: list[str], collection: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "name": "영양제",
        "triggers": [{"type": "manual_input", "accepts": []}],
        "steps": [
            {
                "block": "recurring_reminder",
                "config": {
                    "schedules": [
                        {"time": t, "title": f"{t} 영양제", "actions": [copy.deepcopy(DONE_ACTION)]}
                        for t in times
                    ],
                    "days_ahead": 1,
                },
            }
        ],
        "outputs": [],
        "collections": [copy.deepcopy(collection or MEDS_COLLECTION)],
    }


def test_plan_moves_into_quiet_end(
    me: Device, other: Device, frozen_clock: FrozenDateTimeFactory
) -> None:
    frozen_clock.move_to(seoul(9))
    for device in (me, other):
        device.run_agent(device.create_agent(reminder_agent(["06:30", "12:00", "23:00"])))
    quiet(me, "22:00", "07:00")

    def local(items: list[dict[str, Any]]) -> list[tuple[str, str]]:
        return [
            (
                datetime.fromisoformat(i["fire_at"]).astimezone(SEOUL).strftime("%d %H:%M"),
                i["title"],
            )
            for i in items
        ]

    assert local(me.plan()) == [
        ("07 12:00", "12:00 영양제"),
        ("08 07:00", "23:00 영양제"),  # 자정을 넘는 조용한 시간: 다음 날 07:00
        ("08 07:00", "06:30 영양제"),  # 조용한 시간 끝 이전: 같은 날 07:00
    ]
    # 다른 사용자는 조용한 시간이 없다.
    assert ("07 23:00", "23:00 영양제") in local(other.plan())


async def test_run_push_is_deferred_and_flushed(
    me: Device,
    other: Device,
    sent: list[tuple[str | None, PushItem]],
    db: Session,
    frozen_clock: FrozenDateTimeFactory,
) -> None:
    workout = {
        "name": "운동",
        "triggers": [{"type": "manual_input", "accepts": []}],
        "steps": [],
        "outputs": [
            {
                "block": "digest_report",
                "config": {"collection": "workout", "period": "day", "title": "운동 요약"},
            }
        ],
        "collections": [
            {
                "key": "workout",
                "name": "운동 기록",
                "fields": [{"key": "exercise", "label": "종목", "type": "text"}],
                "display": {
                    "summaries": [{"field": None, "agg": "count", "period": "day", "label": "운동"}]
                },
            }
        ],
    }
    for device, token in ((me, "ExponentPushToken[me]"), (other, "ExponentPushToken[other]")):
        device.call("PUT", "/auth/push-token", json={"expo_push_token": token})
    quiet(me, "22:00", "07:00")
    frozen_clock.move_to(seoul(23, 30))
    body = me.run_agent(me.create_agent(workout))
    other.run_agent(other.create_agent(workout))
    assert body["output_summary"]["push"]["deferred"] == 1
    assert [token for token, _ in sent] == ["ExponentPushToken[other]"]
    assert db.scalar(select(func.count()).select_from(DeferredPush)) == 1

    assert await flush_deferred(db, seoul(6, 59, days=1), sent_to(sent)) == 0
    assert await flush_deferred(db, seoul(7, days=1), sent_to(sent)) == 1
    assert [(token, item.title) for token, item in sent] == [
        ("ExponentPushToken[other]", "운동 요약"),
        ("ExponentPushToken[me]", "운동 요약"),
    ]
    assert db.scalar(select(func.count()).select_from(DeferredPush)) == 0
    assert await flush_deferred(db, seoul(8, days=1), sent_to(sent)) == 0


def sent_to(calls: list[tuple[str | None, PushItem]]) -> Any:
    async def capture(token: str | None, items: list[PushItem]) -> dict[str, int]:
        calls.extend((token, item) for item in items)
        return {"accepted": len(items), "failed": 0, "skipped": 0}

    return capture


async def test_briefing_inside_quiet_hours_waits_for_end(
    me: Device, sent: list[tuple[str | None, PushItem]], db: Session
) -> None:
    me.call("PUT", "/auth/push-token", json={"expo_push_token": "ExponentPushToken[me]"})
    me.call("PUT", "/today/settings", json={"morning_briefing": "06:30"})
    quiet(me, "22:00", "07:00")
    meds = me.create_agent(reminder_agent(["12:00"]))
    me.run_agent(meds)

    handled = await briefing.send_due_briefings(db, seoul(6, 31), sent_to(sent))
    assert [h.status for h in handled] == ["sent"]
    assert sent == []
    await flush_deferred(db, seoul(7), sent_to(sent))
    assert [item.title for _, item in sent] == ["오늘의 도시락 · 12월 7일(월)"]


def test_test_fire_reports_deferred_time(
    me: Device,
    sent: list[tuple[str | None, PushItem]],
    monkeypatch: pytest.MonkeyPatch,
    db: Session,
) -> None:
    monkeypatch.setattr(friendly, "now_utc", lambda: seoul(23).astimezone(UTC))
    friendly.test_fires.clear()
    agent_id = me.create_agent(reminder_agent(["12:00"]))
    config = me.call("GET", f"/agents/{agent_id}").json()["config"]
    me.call("PUT", "/auth/push-token", json={"expo_push_token": "ExponentPushToken[me]"})
    quiet(me, "22:00", "07:00")
    response = me.call("POST", f"/agents/{agent_id}/test-fire", json={"config": config})
    friendly.test_fires.clear()
    assert response.status_code == 200, response.text
    assert datetime.fromisoformat(response.json()["deferred_until"]) == seoul(7, days=1)
    assert sent == []
    assert db.scalar(select(func.count()).select_from(DeferredPush)) == 1
