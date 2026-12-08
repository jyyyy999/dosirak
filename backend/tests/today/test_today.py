"""'오늘' 통합 타임라인·항목 동작·통합 브리핑·다른 기록 참조(HTTP, 시각 고정).

기준 시각: 2026-12-07(월) 09:00 Asia/Seoul. 실제 LLM·푸시는 호출하지 않는다.
"""

import copy
from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from freezegun.api import FrozenDateTimeFactory
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.blocks.generic.condition import RecordLookup, Rules
from app.engine import runner
from app.engine.block import SEOUL
from app.models import BriefingDelivery, Collection
from app.records.service import load_spec
from app.schemas.data import PushItem
from app.today import briefing
from tests.reminder.helpers import Device

NOW = datetime(2026, 12, 7, 9, 0, tzinfo=SEOUL)


def at(hour: int, minute: int = 0, days: int = 0) -> str:
    return (NOW.replace(hour=hour, minute=minute) + timedelta(days=days)).isoformat()


TASKS: dict[str, Any] = {
    "key": "tasks",
    "name": "할 일",
    "fields": [
        {"key": "title", "label": "제목", "type": "text", "required": True},
        {"key": "due", "label": "마감", "type": "datetime"},
        {"key": "done", "label": "완료", "type": "bool"},
    ],
    "display": {"primary_field": "title"},
    "views": [
        {
            "key": "today",
            "label": "오늘 할 일",
            "filter": [
                {"field": "due", "op": "오늘"},
                {"field": "done", "op": "!=", "value": True},
            ],
        }
    ],
}

NOTES: dict[str, Any] = {
    "key": "notes",
    "name": "메모",
    "fields": [
        {"key": "title", "label": "제목", "type": "text", "required": True},
        {"key": "on", "label": "날짜", "type": "date"},
    ],
    "display": {"primary_field": "title"},
    "views": [{"key": "today", "label": "오늘 메모", "filter": [{"field": "on", "op": "오늘"}]}],
}

WATER: dict[str, Any] = {
    "key": "water",
    "name": "물",
    "fields": [{"key": "cups", "label": "잔", "type": "integer"}],
}

WORKOUT: dict[str, Any] = {
    "key": "workout",
    "name": "운동 기록",
    "fields": [{"key": "exercise", "label": "종목", "type": "text"}],
    "display": {
        "summaries": [{"field": None, "agg": "count", "period": "day", "label": "오늘 운동"}]
    },
}

PLANS: dict[str, Any] = {
    "key": "plans",
    "name": "운동 계획",
    "fields": [
        {"key": "title", "label": "제목", "type": "text", "required": True},
        {"key": "at", "label": "시각", "type": "datetime"},
        {"key": "done", "label": "완료", "type": "bool"},
    ],
    "display": {"primary_field": "title"},
}

SHIFTS: dict[str, Any] = {
    "key": "shifts",
    "name": "알바 근무",
    "fields": [
        {"key": "place", "label": "근무지", "type": "text"},
        {"key": "start", "label": "시작", "type": "datetime"},
    ],
}


def config(name: str, collections: list[dict[str, Any]], **parts: Any) -> dict[str, Any]:
    return {
        "name": name,
        "triggers": parts.pop("triggers", []),
        "steps": parts.pop("steps", []),
        "outputs": parts.pop("outputs", []),
        "collections": copy.deepcopy(collections),
    }


def task_reminder(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "collection": "tasks",
        "when_field": "due",
        "until_field": "done",
        "title_template": "{제목} 마감",
        "before": [10],
    }
    base.update(overrides)
    return {"block": "record_reminder", "config": base}


class Today(Device):
    def box(self, name: str) -> int:
        response = self.call("POST", "/lunchboxes", json={"name": name})
        assert response.status_code == 201, response.text
        box_id: int = response.json()["id"]
        return box_id

    def agent_in(self, box_id: int, agent_config: dict[str, Any]) -> int:
        response = self.call(
            "POST", "/agents", json={"config": agent_config, "lunchbox_id": box_id}
        )
        assert response.status_code == 201, response.text
        agent_id: int = response.json()["id"]
        return agent_id

    def collection(self, agent_id: int, key: str) -> int:
        response = self.call("GET", "/collections", params={"agent_id": agent_id})
        (found,) = [c for c in response.json() if c["key"] == key]
        collection_id: int = found["id"]
        return collection_id

    def add(self, collection_id: int, data: dict[str, Any]) -> int:
        response = self.call("POST", f"/collections/{collection_id}/records", json={"data": data})
        assert response.status_code == 201, response.text
        record_id: int = response.json()["id"]
        return record_id

    def today(self, **params: Any) -> dict[str, Any]:
        response = self.call("GET", "/today", params=params)
        assert response.status_code == 200, response.text
        body: dict[str, Any] = response.json()
        return body

    def act(self, item_id: str, action: str) -> Any:
        return self.call("POST", "/today/actions", json={"item_id": item_id, "action": action})


def items_of(body: dict[str, Any]) -> list[dict[str, Any]]:
    return [*body["timeline"], *body["anytime"]]


def find(body: dict[str, Any], title: str) -> dict[str, Any]:
    (item,) = [i for i in items_of(body) if i["title"] == title]
    return item


def local_hhmm(value: str) -> str:
    return datetime.fromisoformat(value).astimezone(SEOUL).strftime("%H:%M")


@pytest.fixture(autouse=True)
def nine_am(frozen_clock: FrozenDateTimeFactory) -> Iterator[FrozenDateTimeFactory]:
    frozen_clock.move_to(NOW)
    yield frozen_clock


@pytest.fixture(autouse=True)
def no_push(monkeypatch: pytest.MonkeyPatch) -> list[PushItem]:
    sent: list[PushItem] = []

    async def capture(token: str | None, items: list[PushItem]) -> dict[str, int]:
        sent.extend(items)
        return {"accepted": len(items), "failed": 0, "skipped": 0}

    monkeypatch.setattr(runner, "send_push", capture)
    return sent


@pytest.fixture
def me(client: TestClient) -> Today:
    return Today(client)


@pytest.fixture
def other(client: TestClient) -> Today:
    return Today(client)


@pytest.fixture
def day(me: Today) -> dict[str, Any]:
    """도시락 셋에 반찬 넷: 할 일(계속 알림), 메모(오늘 보기), 물(반복 알림), 운동(결과 보고)."""
    school, life, health = me.box("학교"), me.box("일상"), me.box("건강")
    todo = me.agent_in(school, config("할 일", [TASKS], steps=[task_reminder()]))
    notes = me.agent_in(life, config("메모", [NOTES]))
    water_schedule = {
        "time": "12:00",
        "title": "물 마시기",
        "actions": [{"id": "drank", "label": "마셨어요", "record": {"collection": "water"}}],
    }
    water = me.agent_in(
        health,
        config(
            "물 알림",
            [WATER],
            triggers=[{"type": "manual_input", "accepts": []}],
            steps=[
                {
                    "block": "recurring_reminder",
                    "config": {"schedules": [water_schedule], "days_ahead": 2},
                }
            ],
        ),
    )
    workout = me.agent_in(
        health,
        config(
            "운동",
            [WORKOUT],
            triggers=[{"type": "manual_input", "accepts": []}],
            outputs=[
                {
                    "block": "digest_report",
                    "config": {
                        "collection": "workout",
                        "period": "day",
                        "title": "어제 운동 0회",
                        "use_llm": False,
                    },
                }
            ],
        ),
    )
    tasks = me.collection(todo, "tasks")
    ids = {
        "late": me.add(tasks, {"title": "보고서", "due": at(18)}),
        "soon": me.add(tasks, {"title": "과제 제출", "due": at(11)}),
        "overdue": me.add(tasks, {"title": "어제 숙제", "due": at(20, days=-1)}),
        "tomorrow": me.add(tasks, {"title": "내일 일", "due": at(10, days=1)}),
        "memo": me.add(me.collection(notes, "notes"), {"title": "우유 사기", "on": "2026-12-07"}),
    }
    me.run_agent(water)
    me.run_agent(workout)
    return {"tasks": tasks, "ids": ids, "boxes": (school, life, health), "todo": todo}


def test_today_merges_lunchboxes_in_time_order(me: Today, day: dict[str, Any]) -> None:
    body = me.today()
    assert body["date"] == "2026-12-07"

    timeline = body["timeline"]
    assert [(local_hhmm(i["time"]), i["title"]) for i in timeline] == [
        ("09:00", "어제 운동 0회"),
        ("11:00", "과제 제출"),
        ("12:00", "물 마시기"),
        ("18:00", "보고서"),
    ]
    assert [i["kind"] for i in timeline] == ["result", "follow_up", "reminder", "follow_up"]
    # '오늘 중': 기한이 지난 일이 먼저, 시각 없는 메모가 다음. 내일 일은 없다.
    assert [(i["title"], i["overdue"]) for i in body["anytime"]] == [
        ("어제 숙제", True),
        ("우유 사기", False),
    ]
    assert "내일 일" not in {i["title"] for i in items_of(body)}

    # 출처: 도시락·반찬·냉장고
    report = find(body, "보고서")
    assert report["source"]["lunchbox"]["name"] == "학교"
    assert report["source"]["agent"]["name"] == "할 일"
    assert report["source"]["collection"]["name"] == "할 일"
    assert find(body, "물 마시기")["source"]["lunchbox"]["name"] == "건강"
    assert find(body, "우유 사기")["source"]["lunchbox"]["name"] == "일상"
    assert find(body, "어제 운동 0회")["source"]["agent"]["name"] == "운동"

    assert [a["id"] for a in report["actions"]] == ["done", "snooze"]
    assert local_hhmm(report["reminders"][0]["time"]) == "17:50"
    water = find(body, "물 마시기")
    assert [a["id"] for a in water["actions"]] == ["drank"]
    assert water["reminders"] == []
    assert find(body, "어제 숙제")["past"] is True
    assert body["summary"] == "남은 일 4개 · 다음 11:00 과제 제출"

    # 다른 날짜도 볼 수 있다.
    tomorrow = me.today(date="2026-12-08")
    assert [i["title"] for i in tomorrow["timeline"]] == ["내일 일", "물 마시기"]


def test_schedule_uses_event_times_and_groups_reminders(
    me: Today, other: Today, nine_am: FrozenDateTimeFactory
) -> None:
    nine_am.move_to(NOW - timedelta(days=1))
    course = {
        "name": "수업4",
        "weekday": 0,
        "start_time": "15:00",
        "end_time": "16:30",
        "notify_before_min": 60,
    }
    assert me.call("POST", "/courses", json=course).status_code == 201
    assert (
        me.call(
            "POST",
            "/courses",
            json={**course, "name": "첫 수업", "start_time": "00:30", "end_time": "01:30"},
        ).status_code
        == 201
    )
    assert (
        me.call("POST", "/assignments", json={"title": "실습 제출", "due_at": at(18)}).status_code
        == 201
    )
    assert other.call("POST", "/courses", json=course).status_code == 201

    # 계획을 만들기 전에도 수업과 마감이 일정에 있다.
    monday = "2026-12-07"
    assert [i["title"] for i in me.today(date=monday)["timeline"]] == [
        "첫 수업",
        "수업4",
        "실습 제출",
    ]
    agent = me.agent_in(
        me.box("학교"),
        config(
            "시간표",
            [],
            triggers=[{"type": "manual_input", "accepts": []}],
            steps=[
                {
                    "block": "schedule_plan",
                    "config": {
                        "days_ahead": 9,
                        "assignment_remind_before_hours": [24, 3],
                        "briefing_enabled": False,
                    },
                }
            ],
        ),
    )
    me.run_agent(agent)
    assert me.today()["timeline"] == []
    nine_am.move_to(NOW.replace(hour=15))

    timeline = me.today()["timeline"]
    assert [(i["kind"], i["title"], local_hhmm(i["time"])) for i in timeline] == [
        ("class", "첫 수업", "00:30"),
        ("class", "수업4", "15:00"),
        ("assignment", "실습 제출", "18:00"),
    ]
    early, ongoing, assignment = timeline
    assert early["past"] is True and early["now"] is False
    assert early["reminders"][0]["time"] == "2026-12-06T14:30:00Z"
    assert local_hhmm(ongoing["end_time"]) == "16:30"
    assert ongoing["now"] is True and ongoing["past"] is False
    assert [local_hhmm(r["time"]) for r in ongoing["reminders"]] == ["14:00"]
    assert [r["time"] for r in assignment["reminders"]] == [
        "2026-12-06T09:00:00Z",
        "2026-12-07T06:00:00Z",
    ]
    assert assignment["past"] is False
    assert other.today()["timeline"][0]["reminders"] == []

    nine_am.move_to(NOW.replace(hour=16, minute=30))
    finished = find(me.today(), "수업4")
    assert finished["past"] is True and finished["now"] is False and finished["done"] is False


def test_passed_deadlines_and_recurring_reminders_keep_completion_state(
    me: Today, day: dict[str, Any], nine_am: FrozenDateTimeFactory
) -> None:
    response = me.call("POST", "/assignments", json={"title": "실습 제출", "due_at": at(12)})
    assert response.status_code == 201
    nine_am.move_to(NOW.replace(hour=13))

    body = me.today()
    for title in ("과제 제출", "물 마시기", "실습 제출"):
        item = find(body, title)
        assert item["past"] is True and item["done"] is False
    assert local_hhmm(find(body, "과제 제출")["time"]) == "11:00"
    assert find(body, "물 마시기")["reminders"] == []

    assignment_id = response.json()["id"]
    assert me.call("PATCH", f"/assignments/{assignment_id}", json={"done": True}).status_code == 200
    assert find(me.today(), "실습 제출")["done"] is True


def test_actions_are_reflected(me: Today, day: dict[str, Any]) -> None:
    body = me.today()
    report = find(body, "보고서")

    assert me.act(report["id"], "done").json()["status"] == "done"
    body = me.today()
    report = find(body, "보고서")
    assert report["done"] is True
    assert [a["id"] for a in report["actions"]] == ["undo"]
    # 완료하면 계속 알림 계획이 사라진다.
    plan = me.plan()
    assert not [
        p
        for p in plan
        if p["plan_id"].startswith(f"record:{day['tasks']}:") and p["title"] == "보고서 마감"
    ]

    # 미루기: 계속 알림 버튼의 분(기본 10분)만큼 뒤로.
    soon = find(body, "과제 제출")
    assert me.act(soon["id"], "snooze").json()["status"] == "snoozed"
    assert local_hhmm(find(me.today(), "과제 제출")["time"]) == "11:10"

    # 반복 알림의 기록 버튼은 알림 버튼과 같은 처리(기록 저장 + 완료 표시).
    water = find(body, "물 마시기")
    assert me.act(water["id"], "drank").json()["status"] == "recorded"
    assert me.act(water["id"], "drank").json()["status"] == "duplicate"
    assert find(me.today(), "물 마시기")["done"] is True

    # 완료 취소
    assert me.act(report["id"], "undo").json()["status"] == "undone"
    assert find(me.today(), "보고서")["done"] is False

    # 보기 기록의 미루기는 하루 뒤로
    memo = find(body, "우유 사기")
    assert me.act(memo["id"], "snooze").json()["status"] == "snoozed"
    assert "우유 사기" not in {i["title"] for i in items_of(me.today())}
    assert me.act(memo["id"], "done").status_code == 422  # 완료 필드가 없는 보기

    assert me.act(f"run:{1}:0", "done").status_code == 422


async def test_briefing_once_per_slot_and_skips_empty_day(
    me: Today, other: Today, day: dict[str, Any], db: Session, nine_am: FrozenDateTimeFactory
) -> None:
    me.call("PUT", "/auth/push-token", json={"expo_push_token": "ExponentPushToken[me]"})
    other.call("PUT", "/auth/push-token", json={"expo_push_token": "ExponentPushToken[other]"})
    assert other.call("GET", "/today/settings").json()["morning_briefing"] == "08:00"
    other.call("PUT", "/today/settings", json={"morning_briefing": "09:00"})
    response = me.call(
        "PUT", "/today/settings", json={"morning_briefing": "09:00", "evening_briefing": "21:00"}
    )
    assert response.json() == {
        "morning_briefing": "09:00",
        "evening_briefing": "21:00",
        "merge_briefings": True,
    }

    preview = me.call("GET", "/today/briefing", params={"slot": "morning"}).json()
    assert preview["title"] == "오늘의 도시락 · 12월 7일(월)"

    sent: list[tuple[str | None, PushItem]] = []

    async def capture(token: str | None, items: list[PushItem]) -> dict[str, int]:
        sent.extend((token, item) for item in items)
        return {"accepted": len(items), "failed": 0, "skipped": 0}

    now = NOW.replace(minute=1)
    await briefing.send_due_briefings(db, now, capture)
    await briefing.send_due_briefings(db, now + timedelta(minutes=5), capture)
    assert len(sent) == 1
    token, push = sent[0]
    assert token == "ExponentPushToken[me]"
    assert push.title == preview["title"]
    assert push.body == preview["body"]
    assert "일정 3개: 11:00 과제 제출, 12:00 물 마시기, 18:00 보고서" in push.body
    assert "오늘 중 2개" in push.body
    assert push.deeplink == "dosirak://briefing"

    # 다른 사용자는 항목이 없다: 보내지 않고 생략으로 남긴다.
    rows = db.scalars(select(BriefingDelivery).order_by(BriefingDelivery.id)).all()
    assert [(r.user_id, r.slot, r.status) for r in rows] == [
        (me.user_id, "morning", "sent"),
        (other.user_id, "morning", "empty"),
    ]

    # 저녁: 남은 일을 모두 끝내면 보내지 않는다.
    for item in items_of(me.today()):
        if any(a["id"] == "done" for a in item["actions"]):
            assert me.act(item["id"], "done").status_code == 200
    item = find(me.today(), "물 마시기")
    me.act(item["id"], "drank")
    assert me.call("GET", "/today/briefing", params={"slot": "evening"}).json()["title"] is None
    await briefing.send_due_briefings(db, NOW.replace(hour=21, minute=0), capture)
    assert len(sent) == 1


def test_briefing_settings_validation(me: Today) -> None:
    assert me.call("PUT", "/today/settings", json={"morning_briefing": "25:00"}).status_code == 422
    body = me.call(
        "PUT", "/today/settings", json={"morning_briefing": None, "evening_briefing": "22:30"}
    ).json()
    assert body["morning_briefing"] is None
    assert briefing.due_slots(briefing.TodaySettingsOut(**body), NOW) == []
    late = NOW.replace(hour=22, minute=40)
    assert briefing.due_slots(briefing.TodaySettingsOut(**body), late) == ["evening"]
    assert briefing.due_slots(briefing.TodaySettingsOut(**body), late + timedelta(hours=1)) == []


def shifted_plan(me: Today, collection_id: int) -> list[str]:
    return [
        local_hhmm(p["fire_at"])
        for p in me.plan()
        if p["plan_id"].startswith(f"record:{collection_id}:")
    ]


def test_exists_in_shifts_reminder_to_evening(me: Today, other: Today) -> None:
    box = me.box("건강")
    exercise = me.agent_in(
        box,
        config(
            "운동 알림",
            [PLANS],
            steps=[
                {
                    "block": "record_reminder",
                    "config": {
                        "collection": "plans",
                        "when_field": "at",
                        "until_field": "done",
                        "title_template": "{제목}",
                        "escalation": [],
                        "shift_if": [
                            {
                                "when": {"rules": [{"op": "exists_in", "collection": "shifts"}]},
                                "to": "20:00",
                            }
                        ],
                    },
                }
            ],
        ),
    )
    job = me.agent_in(me.box("알바"), config("알바", [SHIFTS]))
    plans = me.collection(exercise, "plans")
    shifts = me.collection(job, "shifts")
    me.add(plans, {"title": "헬스", "at": at(18)})
    assert shifted_plan(me, plans) == ["18:00"]

    # 다른 사용자의 같은 key 냉장고는 보지 않는다.
    other_job = other.agent_in(other.box("알바"), config("알바", [SHIFTS]))
    other.add(other.collection(other_job, "shifts"), {"place": "카페"})
    assert shifted_plan(me, plans) == ["18:00"]

    # 같은 날 알바 근무 기록이 생기면 운동 알림이 저녁으로 옮겨진다.
    shift_id = me.add(shifts, {"place": "편의점"})
    assert shifted_plan(me, plans) == ["20:00"]
    item = find(me.today(), "헬스")
    assert local_hhmm(item["time"]) == "18:00"
    assert [local_hhmm(r["time"]) for r in item["reminders"]] == ["20:00"]

    # 근무 기록을 지우면 원래 시각으로 돌아온다.
    assert me.call("DELETE", f"/collections/{shifts}/records/{shift_id}").status_code == 204
    assert shifted_plan(me, plans) == ["18:00"]


def test_exists_in_rules_and_user_scope(me: Today, other: Today, db: Session) -> None:
    job = me.agent_in(me.box("알바"), config("알바", [SHIFTS]))
    shifts = me.collection(job, "shifts")
    me.add(shifts, {"place": "편의점", "start": at(18, days=1)})
    other_job = other.agent_in(other.box("알바"), config("알바", [SHIFTS]))
    other.add(other.collection(other_job, "shifts"), {"place": "카페", "start": at(18)})

    spec = load_spec(db.scalars(select(Collection).where(Collection.id == shifts)).one())
    now = NOW

    def check(user_id: int, rule: dict[str, Any], anchor: datetime | None = None) -> bool:
        rules = Rules.model_validate({"rules": [rule]})
        lookup = RecordLookup(db, user_id, None)
        return rules.accepts({}, spec, now, lookup, anchor=anchor)

    by_start = {"collection": "shifts", "other_date_field": "start"}
    # 내 근무는 내일이라 오늘 기준으로는 없다. 다른 사용자의 오늘 근무는 보지 않는다.
    assert check(me.user_id, {"op": "exists_in", **by_start}) is False
    assert check(me.user_id, {"op": "not_exists_in", **by_start}) is True
    tomorrow = NOW + timedelta(days=1)
    assert check(me.user_id, {"op": "exists_in", **by_start}, anchor=tomorrow) is True
    assert check(other.user_id, {"op": "exists_in", **by_start}) is True
    # 같은 날이 아니어도 되면 언제든 있으면 참. 상대 조건도 적용한다.
    anyday = {"op": "exists_in", "collection": "shifts", "same_day": False}
    assert check(me.user_id, anyday) is True
    assert (
        check(
            me.user_id,
            {**anyday, "rules": [{"field": "place", "op": "=", "value": "카페"}]},
        )
        is False
    )
    # 기록 시각(occurred_at) 기준: 오늘 추가했으므로 오늘이다.
    assert check(me.user_id, {"op": "exists_in", "collection": "shifts"}) is True
    assert check(me.user_id, {"op": "exists_in", "collection": "없는것"}) is False

    with pytest.raises(ValueError):
        Rules.model_validate({"rules": [{"op": "exists_in"}]})


def test_condition_block_exists_in_through_engine(me: Today) -> None:
    job = me.agent_in(me.box("알바"), config("알바", [SHIFTS]))
    me.add(me.collection(job, "shifts"), {"place": "편의점"})
    rules = Rules.model_validate(
        {
            "rules": [
                {"op": "not_exists_in", "collection": "shifts"},
                {"field": "x", "op": "비어있음"},
            ]
        }
    )
    assert [type(r).__name__ for r in rules.rules] == ["RecordRef", "ViewFilter"]
    blocks = me.call("GET", "/blocks").json()
    (condition,) = [b for b in blocks if b["name"] == "condition"]
    assert "다른 냉장고" in condition["description"]
    assert "rules[].date_field" in condition["field_refs"]
    (reminder,) = [b for b in blocks if b["name"] == "record_reminder"]
    assert "shift_if" in reminder["config_schema"]["properties"]


def test_today_is_scoped_to_user(me: Today, other: Today, day: dict[str, Any]) -> None:
    assert other.today() == {"date": "2026-12-07", "summary": "", "timeline": [], "anytime": []}
    item = find(me.today(), "보고서")
    assert other.act(item["id"], "done").status_code == 404
    water = find(me.today(), "물 마시기")
    assert other.act(water["id"], "drank").status_code == 404
    assert find(me.today(), "보고서")["done"] is False
    assert me.act("record:abc", "done").status_code == 404


def test_disabled_agent_is_hidden(me: Today, day: dict[str, Any]) -> None:
    response = me.call("PATCH", f"/agents/{day['todo']}", json={"enabled": False})
    assert response.status_code == 200, response.text
    titles = {i["title"] for i in items_of(me.today())}
    assert "보고서" not in titles
    assert "물 마시기" in titles


# ---------------------------------------------------------------------------
# 아침 브리핑 화면 섹션(GET /today/briefing의 sections)
# ---------------------------------------------------------------------------

MOOD: dict[str, Any] = {
    "key": "mood",
    "name": "기분",
    "fields": [{"key": "feel", "label": "기분", "type": "text"}],
}


def briefing_sections(device: Today) -> dict[str, Any]:
    response = device.call("GET", "/today/briefing", params={"slot": "morning"})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    assert body["date"] == "2026-12-07"
    sections: dict[str, Any] = body["sections"]
    return sections


def test_briefing_sections_empty_day(me: Today) -> None:
    assert briefing_sections(me) == {
        "first_event": None,
        "due_today": [],
        "checklist": [],
        "yesterday": None,
        "evening_question": None,
    }


def test_briefing_sections(me: Today, other: Today, day: dict[str, Any]) -> None:
    course = me.call(
        "POST",
        "/courses",
        json={
            "name": "자료구조",
            "weekday": 0,
            "start_time": "10:00",
            "end_time": "11:15",
            "room": "공학관 301",
        },
    ).json()
    early = me.call(
        "POST",
        "/courses",
        json={"name": "아침 수업", "weekday": 0, "start_time": "08:00", "end_time": "08:50"},
    )
    assert early.status_code == 201
    me.call(
        "POST",
        "/assignments",
        json={"title": "3장 문제", "course_id": course["id"], "due_at": at(23, 59)},
    )
    mood_question = {
        "time": "21:00",
        "title": "오늘 기분 어땠어요?",
        "actions": [
            {"id": "good", "label": "좋았어요", "record": {"collection": "mood"}},
            {"id": "meh", "label": "그저 그래요", "record": {"collection": "mood"}},
        ],
    }
    mood = me.agent_in(
        day["boxes"][2],
        config(
            "기분",
            [MOOD],
            triggers=[{"type": "manual_input", "accepts": []}],
            steps=[
                {
                    "block": "recurring_reminder",
                    "config": {"schedules": [mood_question], "days_ahead": 1},
                }
            ],
        ),
    )
    me.run_agent(mood)
    for amount in (12500, 4500, -2000):
        me.call(
            "POST",
            "/transactions",
            json={"occurred_at": at(13, days=-1), "amount": amount, "merchant": "학식"},
        )
    me.call(  # 오늘 지출은 어제 합계에 들어가지 않는다.
        "POST", "/transactions", json={"occurred_at": at(8), "amount": 3000, "merchant": "카페"}
    )
    workout = me.collection(me.agent_in(day["boxes"][2], config("운동 둘", [WORKOUT])), "workout")
    for name in ("벤치프레스", "스쿼트"):
        response = me.call(
            "POST",
            f"/collections/{workout}/records",
            json={"occurred_at": at(19, days=-1), "data": {"exercise": name}},
        )
        assert response.status_code == 201, response.text

    sections = briefing_sections(me)
    first = sections["first_event"]
    # 08:00 수업은 이미 끝났다. 다음 수업이 첫 일정이다.
    assert (first["title"], first["subtitle"], local_hhmm(first["time"])) == (
        "자료구조",
        "공학관 301",
        "10:00",
    )
    assert first["leave_at"] is None and first["commute_min"] is None
    assert first["now"] is False and local_hhmm(first["end_time"]) == "11:15"
    assert [(d["title"], d["subtitle"], local_hhmm(d["time"])) for d in sections["due_today"]] == [
        ("과제 제출", "", "11:00"),
        ("보고서", "", "18:00"),
        ("3장 문제", "자료구조", "23:59"),
    ]
    checklist = {c["title"]: c for c in sections["checklist"]}
    assert set(checklist) == {"물 마시기", "어제 숙제"}
    assert [a["id"] for a in checklist["물 마시기"]["actions"]] == ["drank"]
    assert checklist["물 마시기"]["done"] is False
    assert sections["yesterday"] == {
        "spent_krw": 15000,
        "spent_count": 3,
        "workout": {
            "collection_id": workout,
            "name": "운동 기록",
            "count": 2,
            "text": "벤치프레스 외 1개",
        },
    }
    question = sections["evening_question"]
    assert question["text"] == "오늘 기분 어땠어요?"
    assert local_hhmm(question["time"]) == "21:00"
    assert [o["label"] for o in question["options"]] == ["좋았어요", "그저 그래요"]

    # 챙길 것·저녁 질문은 오늘 화면과 같은 동작을 탄다.
    assert me.act(checklist["물 마시기"]["id"], "drank").json()["status"] == "recorded"
    assert me.act(question["item_id"], "good").json()["status"] == "recorded"
    after = briefing_sections(me)
    assert {c["title"]: c["done"] for c in after["checklist"]}["물 마시기"] is True
    assert after["evening_question"] is None

    # 다른 사용자에게는 아무것도 없다.
    assert briefing_sections(other)["due_today"] == []
    assert briefing_sections(other)["yesterday"] is None


def test_leave_at_uses_commute_minutes() -> None:
    from app.today.sections import leave_at

    start = NOW.replace(hour=10)
    assert leave_at(start, None) is None
    assert leave_at(start, 0) is None
    assert leave_at(start, 60) == NOW.replace(hour=9)
