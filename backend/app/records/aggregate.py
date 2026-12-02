"""display.summaries 집계. 순수 함수라 DB 없이 테스트한다.

기간 경계는 Asia/Seoul 벽시계 기준: day=그날 0시, week=월요일 0시, month=1일 0시.
반환하는 경계 시각은 UTC aware datetime이다(DB 조회용).
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.records.spec import CollectionSpec, CollectionSummary, SummaryPeriod

SEOUL = ZoneInfo("Asia/Seoul")
AVG_DIGITS = 2


def period_window(period: SummaryPeriod, on: date) -> tuple[datetime, datetime]:
    """Asia/Seoul 날짜 on이 속한 기간의 [시작, 끝) — UTC aware."""
    if period == "day":
        start_day, end_day = on, on + timedelta(days=1)
    elif period == "week":
        start_day = on - timedelta(days=on.weekday())
        end_day = start_day + timedelta(days=7)
    else:
        start_day = on.replace(day=1)
        end_day = (start_day + timedelta(days=32)).replace(day=1)
    start = datetime.combine(start_day, time(), tzinfo=SEOUL).astimezone(UTC)
    end = datetime.combine(end_day, time(), tzinfo=SEOUL).astimezone(UTC)
    return start, end


@dataclass(frozen=True)
class SummaryResult:
    summary: CollectionSummary
    start: datetime
    end: datetime
    value: int | float | None
    count: int  # 집계에 들어간 값(또는 기록)의 수
    unit: str | None


def _numeric(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def aggregate(
    summary: CollectionSummary,
    rows: Iterable[tuple[datetime, Mapping[str, Any]]],
    start: datetime,
    end: datetime,
) -> tuple[int | float | None, int]:
    """(occurred_at, data) 목록 중 [start, end)인 것을 집계한다. → (값, 개수).

    값이 없으면 sum·count는 0, avg·max·min은 None. 숫자가 아닌 값은 sum·avg·max·min에서 뺀다.
    """
    in_range = [data for at, data in rows if start <= at < end]
    if summary.field is None:
        return len(in_range), len(in_range)
    values = [data.get(summary.field) for data in in_range]
    present = [value for value in values if value is not None]
    if summary.agg == "count":
        return len(present), len(present)
    numbers: list[int | float] = [value for value in present if _numeric(value)]
    if summary.agg == "weighted_avg":
        pairs = [
            (row[summary.field], row[summary.weight_field])
            for row in in_range
            if _numeric(row.get(summary.field)) and _numeric(row.get(summary.weight_field))
        ]
        weights = sum(w for _, w in pairs)
        return (
            round(sum(v * w for v, w in pairs) / weights, AVG_DIGITS) if weights else None
        ), len(pairs)
    if summary.agg == "goal_seek":
        remaining = summary.total_count - len(numbers)
        if remaining <= 0:
            return None, len(numbers)
        required_avg = (summary.target * summary.total_count - sum(numbers)) / remaining
        if summary.max_value is not None and required_avg > summary.max_value:
            return None, len(numbers)
        return round(required_avg, AVG_DIGITS), len(numbers)
    if summary.agg == "sum":
        return sum(numbers), len(numbers)
    if not numbers:
        return None, 0
    if summary.agg == "avg":
        return round(sum(numbers) / len(numbers), AVG_DIGITS), len(numbers)
    if summary.agg == "max":
        return max(numbers), len(numbers)
    return min(numbers), len(numbers)


def summarize_collection(
    spec: CollectionSpec,
    rows: list[tuple[datetime, Mapping[str, Any]]],
    on: date,
    period: SummaryPeriod | None = None,
) -> list[SummaryResult]:
    """spec.display.summaries를 on(Asia/Seoul 날짜)이 속한 각 기간으로 집계한다.

    period를 주면 그 기간의 요약만 계산한다.
    """
    fields = spec.field_map()
    results: list[SummaryResult] = []
    for summary in spec.display.summaries:
        if period is not None and summary.period != period:
            continue
        start, end = period_window(summary.period, on)
        value, count = aggregate(summary, rows, start, end)
        field = fields.get(summary.field) if summary.field else None
        results.append(
            SummaryResult(
                summary=summary,
                start=start,
                end=end,
                value=value,
                count=count,
                unit=field.unit if field else None,
            )
        )
    return results


def needed_window(
    spec: CollectionSpec, on: date, period: SummaryPeriod | None = None
) -> tuple[datetime, datetime] | None:
    """집계에 필요한 기록 범위(가장 이른 시작 ~ 가장 늦은 끝). 요약이 없으면 None."""
    windows = [
        period_window(summary.period, on)
        for summary in spec.display.summaries
        if period is None or summary.period == period
    ]
    if not windows:
        return None
    return min(start for start, _ in windows), max(end for _, end in windows)
