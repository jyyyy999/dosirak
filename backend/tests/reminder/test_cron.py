"""cron 해석: 5칸, 목록·범위·간격, 요일 이름, 일·요일 OR 규칙."""

from datetime import date, time

import pytest

from app.blocks.reminder.cron import matches_day, parse_cron, times_on

MON = date(2026, 11, 30)
TUE = date(2026, 12, 1)
SAT = date(2026, 12, 5)
SUN = date(2026, 12, 6)


def test_weekday_range_by_name() -> None:
    spec = parse_cron("0 21 * * mon-fri")
    assert times_on(spec, MON) == [time(21, 0)]
    assert times_on(spec, SAT) == []
    assert times_on(spec, SUN) == []


def test_weekday_list_and_sunday_is_six() -> None:
    spec = parse_cron("30 8 * * sat,sun")
    assert times_on(spec, SAT) == [time(8, 30)]
    assert times_on(spec, SUN) == [time(8, 30)]
    assert times_on(spec, MON) == []


def test_steps_and_ranges_expand_in_order() -> None:
    spec = parse_cron("*/30 9-10 * * *")
    assert times_on(spec, TUE) == [time(9, 0), time(9, 30), time(10, 0), time(10, 30)]
    assert spec.fires_per_day == 4


def test_start_with_step_runs_to_the_end_of_range() -> None:
    assert times_on(parse_cron("0 20/2 * * *"), TUE) == [
        time(20, 0),
        time(22, 0),
    ]


def test_day_of_month_and_month() -> None:
    spec = parse_cron("0 9 1 12 *")
    assert matches_day(spec, TUE)  # 12월 1일
    assert not matches_day(spec, date(2026, 12, 2))
    assert not matches_day(spec, date(2027, 1, 1))


def test_day_and_weekday_both_restricted_means_either() -> None:
    spec = parse_cron("0 9 1 * mon")  # 매월 1일이거나 월요일
    assert matches_day(spec, MON)  # 월요일
    assert matches_day(spec, TUE)  # 12월 1일
    assert not matches_day(spec, date(2026, 12, 2))


@pytest.mark.parametrize(
    "expression",
    [
        "0 21 * *",  # 4칸
        "0 21 * * * *",  # 6칸
        "60 21 * * *",  # 분 범위
        "0 24 * * *",  # 시 범위
        "0 21 32 * *",  # 일 범위
        "0 21 * 13 *",  # 월 범위
        "0 21 * * 1-5",  # 요일 숫자 금지
        "0 21 * * 0",
        "0 21 * * funday",
        "0 21 * * fri-mon",  # 거꾸로 된 범위
        "*/0 * * * *",
        "a b c d e",
        "0,,5 21 * * *",
    ],
)
def test_invalid_cron_is_rejected_in_korean(expression: str) -> None:
    with pytest.raises(ValueError, match="cron"):
        parse_cron(expression)
