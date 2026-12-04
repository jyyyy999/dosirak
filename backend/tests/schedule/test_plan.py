"""build_plan 순수 로직: 요일 반복, 자정 넘김, 마감·완료 처리, 브리핑 문구, plan_id."""

from datetime import time, timedelta

import pytest
from pydantic import ValidationError

from app.blocks.schedule.config import SchedulePlanConfig
from app.blocks.schedule.plan import briefing_body, build_plan
from app.models import NotificationKind

from .helpers import NOW, assignment, course, seoul


def config(**kwargs: object) -> SchedulePlanConfig:
    base = {"briefing_enabled": False}
    return SchedulePlanConfig.model_validate({**base, **kwargs})


def of_kind(items: list, kind: NotificationKind) -> list:
    return [item for item in items if item.kind == kind]


# --- 설정 ---------------------------------------------------------------------


def test_config_defaults_follow_contract() -> None:
    c = SchedulePlanConfig()
    assert c.days_ahead == 7
    assert c.assignment_remind_before_hours == [72, 24, 3]
    assert c.briefing_enabled is True
    assert c.briefing_time == "08:00"
    assert c.briefing_on_weekends is False


def test_config_sorts_and_dedupes_hours() -> None:
    c = SchedulePlanConfig(assignment_remind_before_hours=[3, 24, 24, 72])
    assert c.assignment_remind_before_hours == [72, 24, 3]


@pytest.mark.parametrize("hours", [[0], [-1], [24 * 30 + 1]])
def test_config_rejects_bad_hours(hours: list[int]) -> None:
    with pytest.raises(ValidationError):
        SchedulePlanConfig(assignment_remind_before_hours=hours)


@pytest.mark.parametrize("value", ["8:00", "24:00", "08:60", "아침"])
def test_config_rejects_bad_briefing_time(value: str) -> None:
    with pytest.raises(ValidationError):
        SchedulePlanConfig(briefing_time=value)


def test_config_forbids_unknown_field() -> None:
    with pytest.raises(ValidationError):
        SchedulePlanConfig.model_validate({"days": 3})


# --- 수업: 요일 반복 -----------------------------------------------------------


def test_class_repeats_weekly_within_days_ahead() -> None:
    items = build_plan([course(weekday=0)], [], config(days_ahead=15), NOW)
    assert [i.fire_at for i in items] == [
        seoul(11, 30, 8, 50),
        seoul(12, 7, 8, 50),
        seoul(12, 14, 8, 50),
    ]
    assert all(i.kind == NotificationKind.CLASS for i in items)


def test_class_only_on_its_weekday() -> None:
    courses = [course(1, "월", weekday=0), course(2, "수", weekday=2), course(3, "일", weekday=6)]
    items = build_plan(courses, [], config(days_ahead=7), NOW)
    assert [i.title.split()[0] for i in items] == ["월", "수", "일"]
    assert [i.fire_at for i in items] == [
        seoul(11, 30, 8, 50),
        seoul(12, 2, 8, 50),
        seoul(12, 6, 8, 50),
    ]


def test_class_window_end_is_exclusive_of_later_alarms() -> None:
    # 7일 뒤 같은 요일 알림(12/7 08:50)은 days_ahead=7 범위(12/7 00:00까지) 밖이다.
    items = build_plan([course(weekday=0)], [], config(days_ahead=7), NOW)
    assert [i.fire_at for i in items] == [seoul(11, 30, 8, 50)]


def test_class_today_already_past_is_skipped_until_next_week() -> None:
    now = seoul(11, 30, 8, 55)  # 알림 시각(08:50)이 이미 지났다
    items = build_plan([course(weekday=0)], [], config(days_ahead=8), now)
    assert [i.fire_at for i in items] == [seoul(12, 7, 8, 50)]


def test_class_alarm_at_exactly_now_is_skipped() -> None:
    items = build_plan([course(weekday=0)], [], config(days_ahead=1), seoul(11, 30, 8, 50))
    assert items == []


def test_class_notify_zero_fires_at_start() -> None:
    (item,) = build_plan([course(weekday=0, notify=0)], [], config(days_ahead=1), NOW)
    assert item.fire_at == seoul(11, 30, 9, 0)
    assert item.title == "자료구조 수업 시작"


def test_agent_notify_before_overrides_each_course() -> None:
    (item,) = build_plan(
        [course(weekday=0, notify=10)], [], config(days_ahead=1, notify_before_min=30), NOW
    )
    assert item.fire_at == seoul(11, 30, 8, 30)
    assert item.title == "자료구조 수업 30분 전"


def test_class_notify_is_capped_at_180_minutes() -> None:
    (item,) = build_plan([course(weekday=0, notify=600)], [], config(days_ahead=1), NOW)
    assert item.fire_at == seoul(11, 30, 6, 0)
    assert item.title == "자료구조 수업 3시간 전"


def test_class_texts_and_deeplink() -> None:
    (item,) = build_plan(
        [course(7, "알고리즘", weekday=0, start=time(13, 30), room="공학관 101", notify=30)],
        [],
        config(days_ahead=1),
        NOW,
    )
    assert item.title == "알고리즘 수업 30분 전"
    assert item.body == "13:30 시작 · 공학관 101"
    assert item.deeplink == "dosirak://timetable?course=7"


# --- 수업: 자정 넘김 -------------------------------------------------------------


def test_class_alarm_crosses_midnight_to_previous_day() -> None:
    # 화요일 00:30 수업, 60분 전 알림은 월요일 23:30에 울린다.
    c = course(weekday=1, start=time(0, 30), notify=60)
    (item,) = build_plan([c], [], config(days_ahead=1), NOW)
    assert item.fire_at == seoul(11, 30, 23, 30)
    assert item.body == "00:30 시작"


def test_class_alarm_crossing_midnight_is_kept_even_when_class_day_is_after_window() -> None:
    # 윈도 끝이 12/1 00:00인데 알림(11/30 23:30)은 윈도 안, 수업 날짜(12/1)는 윈도 밖.
    c = course(weekday=1, start=time(0, 30), notify=60)
    assert len(build_plan([c], [], config(days_ahead=1), NOW)) == 1


def test_class_crossing_midnight_alarm_past_is_skipped() -> None:
    c = course(weekday=1, start=time(0, 30), notify=60)
    now = seoul(11, 30, 23, 45)
    items = build_plan([c], [], config(days_ahead=2), now)
    assert [i.fire_at for i in items] == []  # 다음 수업(12/8)의 알림은 12/7 23:30이라 범위 밖


def test_class_sunday_to_monday_midnight() -> None:
    # 월요일 00:10 수업, 30분 전 알림은 일요일 23:40.
    c = course(weekday=0, start=time(0, 10), notify=30)
    now = seoul(12, 6, 12, 0)  # 일요일
    (item,) = build_plan([c], [], config(days_ahead=1), now)
    assert item.fire_at == seoul(12, 6, 23, 40)


# --- 과제 ----------------------------------------------------------------------


def test_assignment_reminders_exclude_past_times() -> None:
    # 마감 12/3 23:59. 72시간 전(11/30 23:59)은 아직 미래, 24h·3h 전도 미래.
    items = build_plan([], [assignment()], config(days_ahead=7), NOW)
    assert [i.fire_at for i in items] == [
        seoul(11, 30, 23, 59),
        seoul(12, 2, 23, 59),
        seoul(12, 3, 20, 59),
    ]
    assert [i.title for i in items] == [
        "과제 마감 3일 전",
        "과제 마감 1일 전",
        "과제 마감 3시간 전",
    ]
    assert items[0].body == "과제 1 · 12월 3일(목) 23:59 마감"
    assert all(i.kind == NotificationKind.ASSIGNMENT for i in items)
    assert items[0].deeplink == "dosirak://timetable?assignment=1"


def test_assignment_skips_reminders_already_past() -> None:
    now = seoul(12, 3, 0, 0)  # 마감 24시간 전은 지났고 3시간 전은 남았다
    items = build_plan([], [assignment()], config(days_ahead=2), now)
    assert [i.title for i in items] == ["과제 마감 3시간 전"]


def test_assignment_past_due_is_excluded() -> None:
    overdue = assignment(due_at=seoul(11, 29, 23, 59))
    assert build_plan([], [overdue], config(), NOW) == []


def test_assignment_due_exactly_now_is_excluded() -> None:
    assert build_plan([], [assignment(due_at=NOW)], config(), NOW) == []


def test_done_assignment_is_excluded() -> None:
    assert build_plan([], [assignment(done=True)], config(), NOW) == []


def test_assignment_beyond_days_ahead_is_excluded() -> None:
    far = assignment(due_at=seoul(12, 20, 12, 0))
    assert build_plan([], [far], config(days_ahead=7), NOW) == []


def test_assignment_uses_custom_hours() -> None:
    items = build_plan(
        [],
        [assignment(due_at=seoul(12, 2, 12, 0))],
        config(assignment_remind_before_hours=[1, 36]),
        NOW,
    )
    assert [i.title for i in items] == ["과제 마감 36시간 전", "과제 마감 1시간 전"]


def test_assignment_body_includes_course_name() -> None:
    items = build_plan(
        [course(5, "운영체제", weekday=3)],
        [assignment(course_id=5, due_at=seoul(12, 1, 12, 0))],
        config(assignment_remind_before_hours=[3], days_ahead=3),
        NOW,
    )
    (item,) = of_kind(items, NotificationKind.ASSIGNMENT)
    assert item.body == "[운영체제] 과제 1 · 12월 1일(화) 12:00 마감"


# --- 브리핑 --------------------------------------------------------------------


def briefing_config(**kwargs: object) -> SchedulePlanConfig:
    return SchedulePlanConfig.model_validate(
        {"briefing_enabled": True, "assignment_remind_before_hours": [], **kwargs}
    )


def test_briefing_text_lists_classes_and_due_assignments() -> None:
    items = build_plan(
        [
            course(1, "자료구조", weekday=0, start=time(9, 0)),
            course(2, "알고리즘", weekday=0, start=time(13, 0)),
        ],
        [assignment(due_at=seoul(11, 30, 23, 59), title="알고리즘 과제")],
        briefing_config(days_ahead=1),
        NOW,
    )
    briefs = of_kind(items, NotificationKind.BRIEFING)
    brief = next(i for i in briefs if i.plan_id.startswith("briefing-"))
    assert brief.fire_at == seoul(11, 30, 8, 0)
    assert brief.title == "오늘의 브리핑 · 11월 30일(월)"
    assert brief.body == "수업 2개: 09:00 자료구조, 13:00 알고리즘\n마감 1개: 23:59 알고리즘 과제"
    assert brief.deeplink == "dosirak://timetable"


def test_briefing_body_truncates_long_lists() -> None:
    classes = [course(i, f"과목{i}", start=time(8 + i, 0)) for i in range(1, 6)]
    body = briefing_body(classes, [])
    assert body == "수업 5개: 09:00 과목1, 10:00 과목2, 11:00 과목3 외 2개"


def test_briefing_body_only_assignments() -> None:
    body = briefing_body([], [assignment(due_at=seoul(12, 3, 9, 0), title="보고서")])
    assert body == "마감 1개: 09:00 보고서"


def test_briefing_body_empty() -> None:
    assert briefing_body([], []) == ""


def test_briefing_skipped_on_empty_day() -> None:
    items = build_plan([course(weekday=2)], [], briefing_config(days_ahead=2), NOW)
    # 월·화는 수업도 마감도 없어 브리핑이 없고, 수요일 브리핑은 윈도(12/2 00:00) 밖이다.
    assert [i for i in items if i.plan_id.startswith("briefing-")] == []


def test_briefing_excludes_done_and_other_day_assignments() -> None:
    items = build_plan(
        [],
        [
            assignment(1, "끝낸 과제", due_at=seoul(11, 30, 20, 0), done=True),
            assignment(2, "내일 과제", due_at=seoul(12, 1, 20, 0)),
        ],
        briefing_config(days_ahead=1),
        NOW,
    )
    assert items == []


def test_briefing_excludes_assignment_due_before_briefing_time() -> None:
    items = build_plan(
        [], [assignment(due_at=seoul(11, 30, 7, 0))], briefing_config(days_ahead=1), NOW
    )
    assert items == []


def test_briefing_today_skipped_after_briefing_time() -> None:
    now = seoul(11, 30, 8, 1)
    items = build_plan([course(weekday=0)], [], briefing_config(days_ahead=1), now)
    assert [i for i in items if i.plan_id.startswith("briefing-")] == []


def test_briefing_custom_time() -> None:
    items = build_plan(
        [course(weekday=0)], [], briefing_config(days_ahead=1, briefing_time="07:30"), NOW
    )
    (brief,) = [i for i in items if i.plan_id.startswith("briefing-")]
    assert brief.fire_at == seoul(11, 30, 7, 30)


def test_briefing_disabled() -> None:
    items = build_plan(
        [course(weekday=0)], [], briefing_config(days_ahead=1, briefing_enabled=False), NOW
    )
    assert [i for i in items if i.plan_id.startswith("briefing-")] == []


def test_briefing_weekend_off_by_default_and_on_by_option() -> None:
    sat_course = course(weekday=5)
    now = seoul(12, 4, 12, 0)  # 금요일
    off = build_plan([sat_course], [], briefing_config(days_ahead=3), now)
    on = build_plan([sat_course], [], briefing_config(days_ahead=3, briefing_on_weekends=True), now)
    assert [i for i in off if i.plan_id.startswith("briefing-")] == []
    (brief,) = [i for i in on if i.plan_id.startswith("briefing-")]
    assert brief.fire_at == seoul(12, 5, 8, 0)
    assert brief.title == "오늘의 브리핑 · 12월 5일(토)"


# --- plan_id -------------------------------------------------------------------


def test_plan_ids_are_deterministic_and_unique() -> None:
    args = ([course(weekday=0), course(2, "알고리즘", weekday=0)], [assignment()])
    first = build_plan(*args, SchedulePlanConfig(days_ahead=10), NOW)
    second = build_plan(*args, SchedulePlanConfig(days_ahead=10), NOW + timedelta(minutes=5))
    assert [i.plan_id for i in first] == [i.plan_id for i in second]
    assert len({i.plan_id for i in first}) == len(first)
    assert all(len(i.plan_id) <= 100 for i in first)


def test_plan_id_changes_when_content_changes() -> None:
    before = build_plan([course(name="자료구조", weekday=0)], [], config(days_ahead=1), NOW)
    renamed = build_plan([course(name="알고리즘", weekday=0)], [], config(days_ahead=1), NOW)
    moved = build_plan([course(weekday=0, room="101")], [], config(days_ahead=1), NOW)
    assert before[0].plan_id != renamed[0].plan_id
    assert before[0].plan_id != moved[0].plan_id


def test_items_sorted_by_fire_at_and_utc() -> None:
    items = build_plan(
        [course(weekday=2)], [assignment(due_at=seoul(12, 1, 12, 0))], SchedulePlanConfig(), NOW
    )
    assert [i.fire_at for i in items] == sorted(i.fire_at for i in items)
    assert all(i.fire_at.utcoffset() == timedelta(0) for i in items)


def test_naive_now_rejected() -> None:
    with pytest.raises(ValueError):
        build_plan([], [], config(), NOW.replace(tzinfo=None))
