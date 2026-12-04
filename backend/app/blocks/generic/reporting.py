from datetime import datetime

from pydantic import Field

from app.engine.block import EmptyConfig, RunContext
from app.models import Record
from app.records.aggregate import period_window, summarize_collection
from app.records.service import MAX_QUERY_LIMIT, CollectionView, record_out, record_query
from app.records.spec import NUMERIC_TYPES, CollectionSpec, SummaryPeriod
from app.schemas.collections import RecordOut


def all_records(
    ctx: RunContext,
    view: CollectionView,
    start: datetime | None = None,
    end: datetime | None = None,
) -> list[RecordOut]:
    rows = ctx.query_records(view.key, start=start, end=end, limit=MAX_QUERY_LIMIT)
    if len(rows) == MAX_QUERY_LIMIT:
        # G0 헬퍼의 한도를 넘는 경우 같은 시각의 기록도 id 순서로 이어 읽는다.
        query = record_query(user_id=ctx.user_id, collection_id=view.id, start=start, end=end)
        tail = query.order_by(Record.occurred_at.desc(), Record.id.desc()).offset(MAX_QUERY_LIMIT)
        rows.extend(record_out(view.spec, row) for row in ctx.db.scalars(tail))
    return rows


class PeriodConfig(EmptyConfig):
    period: SummaryPeriod = Field(
        title="집계 기간", default="week", description="기록을 조회하고 집계할 기간"
    )


def period_data(
    ctx: RunContext, collection: str, period: SummaryPeriod
) -> tuple[CollectionView, list[RecordOut], str]:
    view = ctx.get_collection(collection)
    if view is None:
        raise ValueError(f"컬렉션 '{collection}'을 찾을 수 없습니다.")
    on = ctx.now_local.date()
    rows = all_records(ctx, view, *period_window(period, on))
    totals = summarize_collection(view.spec, [(r.occurred_at, r.data) for r in rows], on, period)
    parts = []
    for item in totals:
        unit = "건" if item.summary.agg == "count" else item.unit or ""
        amount = "기록 없음" if item.value is None else f"{item.value}{unit}"
        parts.append(f"{item.summary.label} {amount}")
    return view, rows, " · ".join(parts) or f"기록 {len(rows)}건"


def numeric_total(
    view: CollectionView, rows: list[RecordOut], key: str | None
) -> tuple[int | float, str]:
    if key is None:
        return len(rows), "회"
    check_sum_field(view.spec, key)
    field = view.spec.field_map()[key]
    values = (row.data.get(key) for row in rows)
    total = sum(v for v in values if isinstance(v, int | float) and not isinstance(v, bool))
    return total, field.unit or ""


def check_sum_field(spec: CollectionSpec, key: str | None) -> None:
    if key is None:
        return
    field = spec.field_map().get(key)
    if field is None or field.hidden or field.type not in NUMERIC_TYPES:
        raise ValueError("합계에는 숫자 필드를 선택해 주세요.")
