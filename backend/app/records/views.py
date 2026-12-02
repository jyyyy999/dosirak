"""저장된 보기의 조건(AND), 정렬, 개수 제한을 순서대로 적용한다."""

import operator
from datetime import date, datetime
from typing import Any

from app.records.aggregate import SEOUL
from app.records.spec import CollectionSpec, CollectionViewSpec, ViewFilter
from app.schemas.collections import RecordOut, RecordPage

COMPARISONS = {"=": operator.eq, "!=": operator.ne, "<": operator.lt, ">": operator.gt}


def matches(condition: ViewFilter, value: Any, kind: str, now: datetime) -> bool:
    op = condition.op
    if op == "비어있음":
        return value in (None, "", [])
    if op in COMPARISONS:
        other = condition.value
        if kind == "datetime" and isinstance(other, str):
            other = datetime.fromisoformat(other)
            value = datetime.fromisoformat(value) if value else None
        if op in ("<", ">") and (value is None or other is None):
            return False
        try:
            return COMPARISONS[op](value, other)
        except TypeError:
            return False
    if value is None:
        return False
    today = now.astimezone(SEOUL).date()
    if kind == "datetime":
        instant = datetime.fromisoformat(value)
        if op == "지남":
            return instant < now
        day = instant.astimezone(SEOUL).date()
    else:
        day = date.fromisoformat(value)
    if op == "지남":
        return day < today
    return day == today if op == "오늘" else day.isocalendar()[:2] == today.isocalendar()[:2]


def view_page(
    spec: CollectionSpec, view: CollectionViewSpec, rows: list[RecordOut], now: datetime
) -> RecordPage:
    fields = spec.field_map()
    items = [
        row
        for row in rows
        if all(
            matches(cond, row.data.get(cond.field), fields[cond.field].type, now)
            for cond in view.filter
        )
    ]
    for order in reversed(view.sort):
        present = [r for r in items if r.data.get(order.field) is not None]
        missing = [r for r in items if r.data.get(order.field) is None]
        try:
            present.sort(key=lambda r: r.data[order.field], reverse=order.direction == "desc")
        except TypeError as exc:
            raise ValueError("서로 다른 타입의 계산 결과를 정렬할 수 없습니다.") from exc
        items = present + missing
    return RecordPage(items=items[: view.limit], total=len(items), limit=view.limit, offset=0)
