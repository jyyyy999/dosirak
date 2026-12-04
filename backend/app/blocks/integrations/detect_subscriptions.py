"""detect_subscriptions 블록: 저장된 거래에서 매월 반복 결제를 찾아 구독 컬렉션을 갱신한다.

- 구독 한 건 = 기록 한 건. 서비스명(정규화)이 같은 기록이 있으면 값을 고치고, 없으면 새로 만든다.
- 기록의 occurred_at은 '이번 달(서울) 결제일'이다. 그래서 display.summaries의 이번 달 합계와
  매월 1일 digest_report가 이번 달 구독 합계가 된다(해지돼 감지되지 않는 구독은 지난달에 남는다).
- 사용자가 기록에 덧붙인 다른 필드(메모 등)는 유지한다.

TODO(g0): RunContext에 기록 수정 헬퍼(ctx.update_record)가 생기면 _update를 그것으로 바꾼다.
지금은 user_id·컬렉션 id로 범위를 제한해 Record를 직접 고친다(PR "인터페이스 변경 요청").
"""

from datetime import datetime, time, timedelta
from typing import Any

from pydantic import Field
from sqlalchemy import select

from app.engine.block import SEOUL, Block, EmptyConfig, RunContext, register_block
from app.models import Record, Transaction
from app.records.service import MAX_QUERY_LIMIT, CollectionView
from app.records.validation import validate_record
from app.schemas.collections import RecordOut
from app.schemas.data import DataKey, RecordCandidate

from ..media.keys import SUBSCRIPTIONS
from .subscription_detect import (
    Charge,
    DetectedSubscription,
    billing_date,
    detect_subscriptions,
    normalize_merchant,
)


class DetectSubscriptionsConfig(EmptyConfig):
    collection: str = Field(
        title="구독 기록", default="subscriptions", min_length=1, description="구독 컬렉션 키"
    )
    lookback_days: int = Field(
        title="살펴볼 기간",
        json_schema_extra={"unit": "일"},
        default=200,
        ge=60,
        le=400,
        description="며칠 전 거래까지 볼지(3번 반복을 보려면 90일 이상)",
    )
    min_occurrences: int = Field(
        title="최소 반복 횟수",
        json_schema_extra={"unit": "회"},
        default=3,
        ge=2,
        le=12,
        description="구독으로 볼 최소 반복 횟수(매월)",
    )
    amount_tolerance_percent: int = Field(
        title="금액 허용 범위",
        json_schema_extra={"unit": "%"},
        default=10,
        ge=0,
        le=50,
        description="같은 구독으로 볼 금액 변동 폭(%)",
    )
    active_within_days: int = Field(
        title="해지로 볼 기간",
        json_schema_extra={"unit": "일"},
        default=45,
        ge=31,
        le=120,
        description="마지막 결제가 이보다 오래되면 해지로 본다(일)",
    )
    service_field: str = Field(
        title="서비스 이름 항목", default="service", description="서비스명 필드 키(text)"
    )
    amount_field: str = Field(
        title="금액 항목", default="amount", description="금액 필드 키(integer, 원)"
    )
    billing_day_field: str | None = Field(
        title="결제일 항목",
        default="billing_day",
        description="결제일(1~31) 필드 키. null이면 안 넣음",
    )
    next_payment_field: str | None = Field(
        title="다음 결제일 항목",
        default="next_payment_date",
        description="다음 결제 예정일(date) 필드 키. null이면 안 넣음",
    )


def month_occurrence(sub: DetectedSubscription, now: datetime) -> datetime:
    """기록 occurred_at: 이번 달(서울) 결제일 0시."""
    local = now.astimezone(SEOUL).date()
    day = billing_date(local.year, local.month, sub.billing_day)
    return datetime.combine(day, time(), SEOUL)


def _values(sub: DetectedSubscription, config: DetectSubscriptionsConfig) -> dict[str, Any]:
    values: dict[str, Any] = {config.service_field: sub.service, config.amount_field: sub.amount}
    if config.billing_day_field:
        values[config.billing_day_field] = sub.billing_day
    if config.next_payment_field:
        values[config.next_payment_field] = sub.next_payment_on.isoformat()
    return values


def match_existing(
    subs: list[DetectedSubscription],
    rows: list[RecordOut],
    config: DetectSubscriptionsConfig,
) -> dict[int, RecordOut]:
    """감지한 구독(순번) → 기존 기록. 서비스명이 같은 것 중 금액이 가장 가까운 기록."""
    by_name: dict[str, list[RecordOut]] = {}
    for row in rows:  # 최신순
        name = row.data.get(config.service_field)
        if isinstance(name, str) and normalize_merchant(name):
            by_name.setdefault(normalize_merchant(name), []).append(row)
    matched: dict[int, RecordOut] = {}
    for index, sub in enumerate(subs):
        taken = {row.id for row in matched.values()}
        candidates = [r for r in by_name.get(sub.key, []) if r.id not in taken]
        if not candidates:
            continue

        def distance(row: RecordOut, amount: int = sub.amount) -> int:
            value = row.data.get(config.amount_field)
            return abs(value - amount) if isinstance(value, int) else 1 << 62

        matched[index] = min(candidates, key=distance)
    return matched


@register_block
class DetectSubscriptions(Block[DetectSubscriptionsConfig]):
    name = "detect_subscriptions"
    description = (
        "저장된 거래에서 같은 가맹점·비슷한 금액(±amount_tolerance_percent%)이 매월 "
        "min_occurrences번 이상 반복되는 결제를 구독으로 찾아 구독 컬렉션(서비스명·금액·결제일·"
        "다음 결제 예정일)을 갱신하고 'subscriptions' 목록을 돌려준다. 한 번만 결제한 것과 "
        "한 달에 여러 번 가는 가게는 제외한다. subscription_reminder 앞에 쓴다. 입력 키는 없다."
    )
    config_schema = DetectSubscriptionsConfig
    input_keys = ()
    output_keys = (SUBSCRIPTIONS, DataKey.SAVED_RECORD_IDS)

    async def run(
        self, ctx: RunContext, data: dict[str, Any], config: DetectSubscriptionsConfig
    ) -> dict[str, Any]:
        view = ctx.get_collection(config.collection)
        if view is None:
            raise ValueError(f"컬렉션 '{config.collection}'을 찾을 수 없습니다.")
        since = ctx.now - timedelta(days=config.lookback_days)
        rows = ctx.db.execute(
            select(
                Transaction.id, Transaction.occurred_at, Transaction.amount, Transaction.merchant
            )
            .where(Transaction.user_id == ctx.user_id, Transaction.occurred_at >= since)
            .order_by(Transaction.occurred_at)
        ).all()
        subs = detect_subscriptions(
            (Charge(*row) for row in rows),
            today=ctx.now_local.date(),
            min_occurrences=config.min_occurrences,
            tolerance_percent=config.amount_tolerance_percent,
            active_within_days=config.active_within_days,
        )
        existing = ctx.query_records(view.key, limit=MAX_QUERY_LIMIT)
        matched = match_existing(subs, existing, config)
        new: list[RecordCandidate] = []
        for index, sub in enumerate(subs):
            values = _values(sub, config)
            occurred_at = month_occurrence(sub, ctx.now)
            if index in matched:
                self._update(ctx, view, matched[index], values, occurred_at)
            else:
                new.append(
                    RecordCandidate(collection=view.key, occurred_at=occurred_at, data=values)
                )
        saved = ctx.add_records(view.key, new) if new else []
        return {
            SUBSCRIPTIONS: [
                {
                    "service": s.service,
                    "amount": s.amount,
                    "billing_day": s.billing_day,
                    "last_charged_on": s.last_charged_on.isoformat(),
                    "next_payment_date": s.next_payment_on.isoformat(),
                    "occurrences": s.occurrences,
                }
                for s in subs
            ],
            DataKey.SAVED_RECORD_IDS: [*data.get(DataKey.SAVED_RECORD_IDS, []), *saved],
        }

    @staticmethod
    def _update(
        ctx: RunContext,
        view: CollectionView,
        current: RecordOut,
        values: dict[str, Any],
        occurred_at: datetime,
    ) -> None:
        merged = validate_record(view.spec, {**current.data, **values})
        if merged == current.data and current.occurred_at == occurred_at:
            return
        row = ctx.db.scalar(
            select(Record).where(
                Record.id == current.id,
                Record.user_id == ctx.user_id,
                Record.collection_id == view.id,
            )
        )
        if row is None:
            return
        row.data_json = merged
        row.occurred_at = occurred_at
        ctx.db.flush()
