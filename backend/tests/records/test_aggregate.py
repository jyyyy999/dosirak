"""summary 집계: Asia/Seoul 기간 경계와 sum·avg·count·max·min."""

from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from app.records.aggregate import aggregate, period_window, summarize_collection
from app.records.spec import CollectionSpec, CollectionSummary
from tests.records.helpers import WORKOUT_COLLECTION

SPEC = CollectionSpec.model_validate(WORKOUT_COLLECTION)


def kst(day: int, hour: int, minute: int = 0) -> datetime:
    """2026-12-{day} {hour}:{minute} KST → UTC aware."""
    return datetime(2026, 12, day, hour, minute, tzinfo=ZoneInfo("Asia/Seoul")).astimezone(UTC)


def test_period_windows_use_seoul_boundaries() -> None:
    on = date(2026, 12, 2)  # 수요일
    assert period_window("day", on) == (
        datetime(2026, 12, 1, 15, tzinfo=UTC),
        datetime(2026, 12, 2, 15, tzinfo=UTC),
    )
    # 주는 월요일(11/30) 0시 KST부터
    assert period_window("week", on) == (
        datetime(2026, 11, 29, 15, tzinfo=UTC),
        datetime(2026, 12, 6, 15, tzinfo=UTC),
    )
    assert period_window("month", on) == (
        datetime(2026, 11, 30, 15, tzinfo=UTC),
        datetime(2026, 12, 31, 15, tzinfo=UTC),
    )
    assert period_window("month", date(2026, 12, 31))[1] == datetime(2026, 12, 31, 15, tzinfo=UTC)


def _summary(agg: str, field: str | None = "weight") -> CollectionSummary:
    return CollectionSummary.model_validate(
        {"field": field, "agg": agg, "period": "day", "label": "x"}
    )


ROWS: list[tuple[datetime, dict[str, Any]]] = [
    (kst(2, 0, 0), {"exercise": "a", "weight": 60, "minutes": 30}),  # 하루 시작(포함)
    (kst(2, 12), {"exercise": "b", "weight": 82.5}),
    (kst(2, 23, 59), {"exercise": "c", "minutes": 15}),
    (kst(3, 0, 0), {"exercise": "d", "weight": 100, "minutes": 60}),  # 다음 날(제외)
    (kst(1, 23, 59), {"exercise": "e", "weight": 1}),  # 전날(제외)
]


@pytest.mark.parametrize(
    ("agg", "field", "expected"),
    [
        ("sum", "weight", (142.5, 2)),
        ("avg", "weight", (71.25, 2)),
        ("max", "weight", (82.5, 2)),
        ("min", "weight", (60, 2)),
        ("count", "weight", (2, 2)),
        ("count", None, (3, 3)),
        ("sum", "minutes", (45, 2)),
    ],
)
def test_aggregate_day(agg: str, field: str | None, expected: tuple[Any, int]) -> None:
    start, end = period_window("day", date(2026, 12, 2))
    assert aggregate(_summary(agg, field), ROWS, start, end) == expected


def test_aggregate_empty_values() -> None:
    start, end = period_window("day", date(2026, 12, 10))
    assert aggregate(_summary("sum"), ROWS, start, end) == (0, 0)
    assert aggregate(_summary("count"), ROWS, start, end) == (0, 0)
    for agg in ("avg", "max", "min"):
        assert aggregate(_summary(agg), ROWS, start, end) == (None, 0)


def test_integer_sum_stays_int() -> None:
    start, end = period_window("week", date(2026, 12, 2))
    value, _ = aggregate(_summary("sum", "minutes"), ROWS, start, end)
    assert value == 105
    assert isinstance(value, int)


def test_summarize_collection_by_period_filter() -> None:
    results = summarize_collection(SPEC, ROWS, date(2026, 12, 2))
    assert [(r.summary.label, r.value, r.unit) for r in results] == [
        ("이번 주 운동", 105, None),
        ("오늘 기록", 3, None),
        ("이번 달 최고 무게", 100, "kg"),
    ]
    weekly = summarize_collection(SPEC, ROWS, date(2026, 12, 2), period="week")
    assert [r.summary.label for r in weekly] == ["이번 주 운동"]
