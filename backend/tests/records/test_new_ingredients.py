from datetime import datetime

import pytest

from app.engine import runner, triggers
from app.engine.block import SEOUL
from tests.records.helpers import add_record, create_workout_agent, only_collection, workout_config


def step(block, **config):
    return {"block": block, "config": config}


def run(client, headers, aid):
    return client.post(f"/agents/{aid}/run", json={"input": {}}, headers=headers)


@pytest.fixture
def sent(monkeypatch):
    bodies = []

    async def capture(token, items):
        bodies.extend(item.body for item in items)
        return {"accepted": len(items), "failed": 0, "skipped": 0}

    monkeypatch.setattr(runner, "send_push", capture)
    return bodies


def messages(client, headers, aid, sent):
    sent.clear()
    res = run(client, headers, aid)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["status"] == "succeeded", body
    return sent.copy()


@pytest.mark.parametrize("yearly", [False, True])
def test_active_period(client, auth_headers, frozen_clock, yearly, scheduler):
    year = 2020 if yearly else 2026
    config = workout_config(
        steps=[
            step(
                "active_period",
                active_from=f"{year}-12-31",
                active_until=f"{year + 1}-01-01",
                yearly=yearly,
            ),
            step("recurring_reminder", schedules=[{"time": "12:00", "title": "기록"}]),
        ],
        triggers=[{"type": "schedule", "cron": "0 9 * * *"}],
    )
    aid = create_workout_agent(client, auth_headers, config)["id"]
    triggers.reschedule_agent(aid)
    job = scheduler.get_job(f"agent:{aid}:trigger-0")
    assert job.next_run_time == datetime(2026, 12, 31, 9, tzinfo=SEOUL)
    after = datetime(2027, 1, 2, tzinfo=SEOUL)
    assert job.trigger.get_next_fire_time(None, after) == (
        datetime(2027, 12, 31, 9, tzinfo=SEOUL) if yearly else None
    )
    # 이후에는 수동 HTTP 실행과 알림 계획만 독립적으로 확인한다.
    job.remove()
    for now, active in [
        ("2026-12-30 14:59:59", False),
        ("2026-12-30 15:00:00", True),
        ("2027-01-01 14:59:59", True),
        ("2027-01-01 15:00:00", False),
    ]:
        frozen_clock.move_to(now)
        response = run(client, auth_headers, aid)
        assert response.status_code == (200 if active else 404), response.text
        if now == "2026-12-30 15:00:00":
            items = client.get("/notifications/plan", headers=auth_headers).json()["items"]
            assert [i["fire_at"] for i in items] == ["2026-12-31T03:00:00Z", "2027-01-01T03:00:00Z"]


def test_threshold_and_goal(client, auth_headers, frozen_clock, sent):
    frozen_clock.move_to("2026-12-12 00:00:00")
    common = {"collection": "workout", "sum_field": "reps"}
    config = workout_config(
        outputs=[
            step("threshold_alert", **common, period="day", comparison="above", threshold=180),
            step(
                "digest_report", **common, period="month", summary_type="goal_remaining", target=300
            ),
        ]
    )
    aid = create_workout_agent(client, auth_headers, config)["id"]
    cid = only_collection(client, auth_headers)["id"]
    add_record(client, auth_headers, cid, {"exercise": "기록", "reps": 180})
    assert messages(client, auth_headers, aid, sent) == ["월간 300회 중 120회 남음, 하루 6회"]
    add_record(client, auth_headers, cid, {"exercise": "기록", "reps": 121})
    fired = messages(client, auth_headers, aid, sent)
    assert len(fired) == 2 and "301회" in fired[0]
    assert fired[1] == "월간 300회 중 0회 남음, 하루 0회"
    assert messages(client, auth_headers, aid, sent) == [fired[1]]
    frozen_clock.move_to("2026-12-12 15:00:00")
    add_record(client, auth_headers, cid, {"exercise": "기록", "reps": 181})
    assert "181회" in messages(client, auth_headers, aid, sent)[0]


def test_below_week_reset(client, auth_headers, frozen_clock, sent, scheduler):
    config = workout_config(
        outputs=[
            step(
                "threshold_alert",
                collection="workout",
                period="week",
                comparison="below",
                threshold=2,
            )
        ]
    )
    config["outputs"][0]["trigger"] = {"type": "schedule", "cron": "0 9 * * fri"}
    aid = create_workout_agent(client, auth_headers, config)["id"]
    triggers.reschedule_agent(aid)
    job = scheduler.get_job(f"agent:{aid}:output-0")
    assert job.next_run_time == datetime(2026, 12, 11, 9, tzinfo=SEOUL)
    job.remove()
    assert not messages(client, auth_headers, aid, sent)
    for date in ("2026-12-11", "2026-12-18"):
        frozen_clock.move_to(date)
        sent.clear()
        for _ in range(2):
            client.portal.call(job.func, *job.args)
        assert sent == ["주간 0회 (기준 2회 미만)"]


def test_yearly_leap_and_replenish(client, auth_headers, frozen_clock):
    frozen_clock.move_to("2027-02-26")
    config = workout_config(
        outputs=[
            step(
                "record_reminder",
                collection="workout",
                when_field="birthday",
                repeat="yearly",
                before=[1440],
            )
        ]
    )
    config["collections"][0]["fields"].append(
        {"key": "birthday", "label": "기념일", "type": "date"}
    )
    create_workout_agent(client, auth_headers, config)
    cid = only_collection(client, auth_headers)["id"]
    add_record(client, auth_headers, cid, {"exercise": "생일", "birthday": "2000-02-29"})
    for year, day in [(2027, 28), (2028, 29)]:
        frozen_clock.move_to(f"{year}-02-26")
        items = client.get("/notifications/plan", headers=auth_headers).json()["items"]
        assert [i["fire_at"] for i in items] == [f"{year}-02-{d}T00:00:00Z" for d in (day - 1, day)]


def test_record_plan_opens_with_period(client, auth_headers, frozen_clock):
    config = workout_config(
        steps=[step("active_period", active_from="2026-12-10", active_until="2026-12-10")],
        outputs=[
            step(
                "record_reminder",
                collection="workout",
                repeat="yearly",
                when_field="day",
                before=[1440],
            )
        ],
    )
    config["collections"][0]["fields"].append({"key": "day", "label": "날짜", "type": "date"})
    create_workout_agent(client, auth_headers, config)
    cid = only_collection(client, auth_headers)["id"]
    add_record(client, auth_headers, cid, {"exercise": "기록", "day": "2000-12-11"})
    assert not client.get("/notifications/plan", headers=auth_headers).json()["items"]
    frozen_clock.move_to("2026-12-09 15:00:00")
    items = client.get("/notifications/plan", headers=auth_headers).json()["items"]
    assert [i["fire_at"] for i in items] == ["2026-12-10T00:00:00Z"]
