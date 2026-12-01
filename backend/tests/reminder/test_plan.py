"""반복 알림 계획 계산(순수 함수)과 설정 검증: 반복, 자정·주말, 시간대, plan_id."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from pydantic import ValidationError

from app.blocks.reminder.config import RecurringReminderConfig, ReminderSchedule
from app.blocks.reminder.plan import MAX_ITEMS_PER_AGENT, build_reminder_items
from app.models import NotificationKind

from .helpers import DONE_ACTION, NOW, schedule, seoul


def rule(**overrides: Any) -> ReminderSchedule:
    return ReminderSchedule.model_validate(schedule(**overrides))


def build(
    schedules: list[ReminderSchedule], now: datetime = NOW, days: int = 7, agent_id: int = 5
) -> list[Any]:
    return build_reminder_items(schedules, agent_id, now, days)


def local(item: Any) -> str:
    return item.fire_at.astimezone(seoul(1, 1).tzinfo).strftime("%m-%d %H:%M")


# --- 반복 계산 ----------------------------------------------------------------


def test_daily_time_fills_the_window() -> None:
    items = build([rule(time="21:00")], days=3)
    # NOW = 월 12:00. 월·화·수 21:00은 3일 안, 목 21:00은 밖.
    assert [local(i) for i in items] == ["11-30 21:00", "12-01 21:00", "12-02 21:00"]
    assert all(i.kind == NotificationKind.REMINDER and i.agent_id == 5 for i in items)
    assert all(
        i.fire_at.tzinfo is not None and i.fire_at.utcoffset() == timedelta(0) for i in items
    )


def test_selected_weekdays_only() -> None:
    items = build([rule(time="21:00", weekdays=["mon", "wed"])], days=7)
    # 다음 월요일 21:00은 NOW+7일(월 12:00)보다 뒤라서 빠진다.
    assert [local(i) for i in items] == ["11-30 21:00", "12-02 21:00"]


def test_cron_rule_with_multiple_times_per_day() -> None:
    items = build([rule(time=None, cron="0 8,20 * * tue")], days=7)
    assert [local(i) for i in items] == ["12-01 08:00", "12-01 20:00"]


def test_past_times_and_the_exact_now_are_excluded_and_end_is_inclusive() -> None:
    at_noon = rule(time="12:00")
    assert [local(i) for i in build([at_noon], now=seoul(11, 30, 12, 0), days=1)] == ["12-01 12:00"]
    # 위 단언: 12:00 정각(now)은 빠지고 정확히 days_ahead 뒤(12/1 12:00)는 들어간다.
    # 아래: 오늘 11:59는 이미 지났으니 내일 11:59가 첫 알림이다.
    assert build([rule(time="11:59")], now=seoul(11, 30, 12, 0), days=1)[0].fire_at == seoul(
        12, 1, 11, 59
    )


def test_two_schedules_are_merged_in_time_order() -> None:
    items = build([rule(time="22:00", title="B"), rule(time="09:00", title="A")], days=2)
    assert [(local(i), i.title) for i in items] == [
        ("11-30 22:00", "B"),
        ("12-01 09:00", "A"),
        ("12-01 22:00", "B"),
        ("12-02 09:00", "A"),
    ]


# --- 자정·주말·시간대 -----------------------------------------------------------


def test_midnight_reminder_uses_the_seoul_date() -> None:
    now = seoul(11, 30, 23, 59)
    first = build([rule(time="00:00")], now=now, days=2)[0]
    assert first.fire_at == datetime(2026, 11, 30, 15, 0, tzinfo=UTC)  # 12/1 00:00 KST
    assert ":2026-12-01T00:00:" in first.plan_id


def test_midnight_boundary_between_two_days() -> None:
    items = build([rule(time="23:59"), rule(time="00:00")], now=seoul(11, 30, 23, 0), days=2)
    assert [local(i) for i in items] == ["11-30 23:59", "12-01 00:00", "12-01 23:59", "12-02 00:00"]


def test_weekend_is_decided_in_seoul_not_utc() -> None:
    # 금요일 16:00 UTC는 서울 토요일 01:00이다. 토요일 09:00 알림이 오늘 안에 들어와야 한다.
    now = datetime(2026, 12, 4, 16, 0, tzinfo=UTC)
    items = build([rule(time="09:00", weekdays=["sat", "sun"])], now=now, days=3)
    assert [local(i) for i in items] == ["12-05 09:00", "12-06 09:00"]


def test_weekday_reminder_skips_the_weekend() -> None:
    now = seoul(12, 4, 12, 0)  # 금
    items = build([rule(time="21:00", weekdays=["mon", "tue", "wed", "thu", "fri"])], now, 4)
    assert [local(i) for i in items] == ["12-04 21:00", "12-07 21:00"]


def test_sunday_midnight_cron() -> None:
    items = build([rule(time=None, cron="0 0 * * sun")], now=seoul(12, 4, 12, 0), days=7)
    assert [local(i) for i in items] == ["12-06 00:00"]


# --- plan_id ------------------------------------------------------------------


def test_plan_id_is_stable_and_readable() -> None:
    first = build([rule(time="21:00")], days=1)[0]
    again = build([rule(time="21:00")], days=1)[0]
    assert first.plan_id == again.plan_id
    assert first.plan_id.startswith("reminder:5:2026-11-30T21:00:")
    assert len(first.plan_id) <= 100


@pytest.mark.parametrize(
    "change",
    [
        {"title": "다른 제목"},
        {"body": "다른 본문"},
        {"deeplink": "dosirak://collections/1/new"},
        {"actions": [DONE_ACTION]},
    ],
)
def test_plan_id_changes_when_content_changes(change: dict[str, Any]) -> None:
    before = build([rule(time="21:00")], days=1)[0].plan_id
    after = build([rule(time="21:00", **change)], days=1)[0].plan_id
    assert before != after


def test_plan_id_differs_by_agent() -> None:
    assert (
        build([rule()], agent_id=1, days=1)[0].plan_id
        != build([rule()], agent_id=2, days=1)[0].plan_id
    )


def test_identical_rules_are_deduplicated_but_different_content_is_kept() -> None:
    assert len(build([rule(), rule()], days=1)) == 1
    assert len(build([rule(title="A"), rule(title="B")], days=1)) == 2


def test_actions_and_deeplink_are_carried() -> None:
    item = build([rule(deeplink="dosirak://collections/3/new", actions=[DONE_ACTION])], days=1)[0]
    assert item.deeplink == "dosirak://collections/3/new"
    assert item.actions is not None and item.actions[0].id == "done"
    assert build([rule()], days=1)[0].actions is None


def test_item_count_is_capped_to_the_nearest() -> None:
    assert len(build([rule(time="09:00")], days=30)) == 30
    many = [rule(time=f"{hour:02d}:00", title=f"t{hour}") for hour in range(10)]
    capped = build(many, days=30)
    assert len(capped) == MAX_ITEMS_PER_AGENT
    assert capped == sorted(capped, key=lambda i: (i.fire_at, i.plan_id))


def test_naive_now_is_rejected() -> None:
    with pytest.raises(ValueError, match="tz"):
        build_reminder_items([rule()], 1, datetime(2026, 11, 30, 12, 0), 1)


# --- 설정 검증 ----------------------------------------------------------------


def parse(**overrides: Any) -> ReminderSchedule:
    return ReminderSchedule.model_validate(schedule(**overrides))


def test_exactly_one_of_cron_or_time() -> None:
    with pytest.raises(ValidationError, match="하나만"):
        parse(cron="0 9 * * *")  # time도 있음
    with pytest.raises(ValidationError, match="하나만"):
        parse(time=None)


def test_weekdays_only_with_time() -> None:
    with pytest.raises(ValidationError, match="weekdays"):
        parse(time=None, cron="0 9 * * *", weekdays=["mon"])


def test_cron_is_validated_and_limited_per_day() -> None:
    parse(time=None, cron="0 9 * * mon-fri")
    with pytest.raises(ValidationError, match="cron"):
        parse(time=None, cron="0 9 * * 1-5")
    with pytest.raises(ValidationError, match="하루에"):
        parse(time=None, cron="* * * * *")


def test_time_format_and_weekday_names() -> None:
    for bad in ("9:00", "24:00", "12:60"):
        with pytest.raises(ValidationError):
            parse(time=bad)
    with pytest.raises(ValidationError):
        parse(weekdays=["monday"])


def test_deeplink_must_stay_inside_the_app() -> None:
    parse(deeplink="dosirak://collections/1/new")
    parse(deeplink="/collections/1/new")
    for bad in ("https://example.com", "//evil.example", "http://x"):
        with pytest.raises(ValidationError, match="앱 내부"):
            parse(deeplink=bad)


def test_action_limits() -> None:
    four = [{"id": f"a{n}", "label": "버튼"} for n in range(4)]
    with pytest.raises(ValidationError):
        parse(actions=four)
    with pytest.raises(ValidationError, match="겹칩니다"):
        parse(actions=[{"id": "a", "label": "하나"}, {"id": "a", "label": "둘"}])
    with pytest.raises(ValidationError):
        parse(actions=[{"id": "Done", "label": "대문자 id"}])
    with pytest.raises(ValidationError):
        parse(actions=[{"id": "a", "label": "x" * 21}])


def test_config_needs_at_least_one_schedule_and_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        RecurringReminderConfig.model_validate({"schedules": []})
    with pytest.raises(ValidationError):
        RecurringReminderConfig.model_validate({"schedules": [schedule()], "typo": 1})
    assert RecurringReminderConfig.model_validate({"schedules": [schedule()]}).days_ahead == 7
