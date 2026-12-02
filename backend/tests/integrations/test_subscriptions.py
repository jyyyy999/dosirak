"""구독 감지(순수 함수)와 detect_subscriptions·subscription_reminder 블록."""

from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.blocks.integrations.detect_subscriptions import DetectSubscriptions
from app.blocks.integrations.subscription_detect import (
    Charge,
    add_month,
    detect_subscriptions,
    next_payment,
    normalize_merchant,
)
from app.blocks.integrations.subscription_reminder import SubscriptionReminder
from app.engine.block import SEOUL, RunContext
from app.models import NotificationKind, NotificationPlan, Record, Transaction
from app.schemas.data import DataKey
from app.templates import load_template
from tests.media.helpers import template_ctx

TODAY = date(2026, 12, 2)
NOW = datetime(2026, 12, 2, 3, 0, tzinfo=UTC)  # 12:00 서울


def on(month: int, day: int, year: int = 2026, hour: int = 12) -> datetime:
    return datetime(year, month, day, hour, tzinfo=SEOUL).astimezone(UTC)


_ids = iter(range(1, 10_000))


def charge(merchant: str, amount: int, month: int, day: int, year: int = 2026) -> Charge:
    return Charge(next(_ids), on(month, day, year), amount, merchant)


def detect(charges: list[Charge], **kwargs: Any) -> dict[str, Any]:
    return {s.service: s for s in detect_subscriptions(charges, today=TODAY, **kwargs)}


# --- 순수 감지 ----------------------------------------------------------------------


def test_three_monthly_charges_with_small_changes_are_a_subscription() -> None:
    found = detect(
        [
            charge("NETFLIX.COM", 17_000, 9, 15),
            charge("NETFLIX.COM", 17_500, 10, 15),  # 환율로 소폭 변동
            charge("netflix.com", 16_900, 11, 16),  # 주말이라 하루 밀림
        ]
    )
    (netflix,) = found.values()
    assert (netflix.service, netflix.amount, netflix.occurrences) == ("netflix.com", 16_900, 3)
    assert netflix.billing_day == 15  # 가장 많이 나온 결제일
    assert netflix.last_charged_on == date(2026, 11, 16)
    assert netflix.next_payment_on == date(2026, 12, 15)


def test_one_off_and_two_time_charges_are_excluded() -> None:
    found = detect(
        [
            charge("교보문고", 32_000, 11, 3),
            charge("유튜브 프리미엄", 14_900, 10, 20),
            charge("유튜브 프리미엄", 14_900, 11, 20),
        ]
    )
    assert found == {}
    assert set(detect([charge("A", 1000, 10, 20), charge("A", 1000, 11, 20)], min_occurrences=2))


def test_big_amount_change_breaks_the_chain() -> None:
    charges = [
        charge("헬스장", 50_000, 9, 1),
        charge("헬스장", 50_000, 10, 1),
        charge("헬스장", 80_000, 11, 1),  # 10% 넘게 오름: 같은 구독으로 보지 않는다
    ]
    assert detect(charges) == {}
    assert detect(charges, tolerance_percent=60)["헬스장"].amount == 80_000


def test_frequent_shop_is_not_a_subscription() -> None:
    weekly: list[Charge] = []
    start = date(2026, 9, 1)
    for week in range(13):
        day = start + timedelta(days=7 * week)
        weekly.append(charge("스타벅스", 4_500, day.month, day.day))
    assert detect(weekly) == {}


def test_stopped_subscription_is_excluded() -> None:
    charges = [charge("왓챠", 7_900, month, 5) for month in (6, 7, 8, 9)]
    assert detect(charges) == {}  # 마지막 결제 9/5 → 88일 전
    assert set(detect(charges, active_within_days=100)) == {"왓챠"}


def test_refund_cancels_the_matching_charge() -> None:
    charges = [
        charge("멜론", 10_900, 9, 28),
        charge("멜론", 10_900, 10, 28),
        charge("멜론", 10_900, 11, 28),
        Charge(next(_ids), on(11, 29), -10_900, "멜론"),
    ]
    assert detect(charges) == {}  # 11월 결제가 취소되면 두 번만 남는다


def test_two_subscriptions_at_the_same_merchant() -> None:
    charges = []
    for month in (9, 10, 11):
        charges.append(charge("APPLE.COM/BILL", 1_100, month, 3))
        charges.append(charge("APPLE.COM/BILL", 10_900, month, 20))
    found = detect_subscriptions(charges, today=TODAY)
    assert [(s.amount, s.billing_day) for s in found] == [(10_900, 20), (1_100, 3)]
    assert {s.key for s in found} == {normalize_merchant("apple.com bill")}


def test_month_end_billing_dates() -> None:
    assert add_month(date(2026, 1, 31), 31) == date(2026, 2, 28)
    assert add_month(date(2026, 2, 28), 31) == date(2026, 3, 31)
    assert add_month(date(2026, 12, 31), 31) == date(2027, 1, 31)
    # 지난달 결제가 빠졌으면 다음 예정일은 오늘 이후로 민다
    assert next_payment(date(2026, 10, 10), 10, TODAY) == date(2026, 12, 10)
    assert next_payment(date(2026, 11, 2), 2, TODAY) == date(2026, 12, 2)  # 오늘 결제 예정


# --- 블록 ---------------------------------------------------------------------------


def add_tx(db: Session, ctx: RunContext, merchant: str, amount: int, when: datetime) -> None:
    db.add(
        Transaction(
            user_id=ctx.user_id, occurred_at=when, amount=amount, merchant=merchant, source="manual"
        )
    )
    db.flush()


def seed(db: Session, ctx: RunContext) -> None:
    for month, amount in ((9, 17_000), (10, 17_500), (11, 16_900)):
        add_tx(db, ctx, "NETFLIX.COM", amount, on(month, 15))
    for month in (9, 10, 11):
        add_tx(db, ctx, "멜론", 10_900, on(month, 28))
    add_tx(db, ctx, "교보문고", 32_000, on(11, 3))


async def run_block(block: Any, ctx: RunContext, data: dict[str, Any] | None = None) -> Any:
    config = block.parse_config({})
    return await block.run(ctx, data or {}, config)


def records(ctx: RunContext) -> dict[str, Any]:
    return {r.data["service"]: r for r in ctx.query_records("subscriptions")}


def with_memo_field() -> list[dict[str, Any]]:
    collections = load_template("subscription")["collections"]
    collections[0]["fields"].append({"key": "memo", "label": "메모", "type": "text"})
    return collections


async def test_detect_block_creates_then_updates_subscription_records(db: Session) -> None:
    ctx = template_ctx(db, "subscription", now=NOW, collections=with_memo_field())
    seed(db, ctx)
    out = await run_block(DetectSubscriptions(), ctx)
    assert [s["service"] for s in out["subscriptions"]] == ["NETFLIX.COM", "멜론"]
    assert len(out[DataKey.SAVED_RECORD_IDS]) == 2
    rows = records(ctx)
    assert rows["NETFLIX.COM"].data == {
        "service": "NETFLIX.COM",
        "amount": 16_900,
        "billing_day": 15,
        "next_payment_date": "2026-12-15",
    }
    # occurred_at = 이번 달(서울) 결제일 → 이번 달 합계에 들어간다
    assert rows["멜론"].occurred_at == datetime(2026, 12, 28, tzinfo=SEOUL)

    # 12월 결제가 들어오고 사용자가 메모를 남긴 뒤 다시 실행하면 같은 기록을 고친다
    record_id = rows["NETFLIX.COM"].id
    add_tx(db, ctx, "NETFLIX.COM", 17_000, on(12, 15))
    ctx.now = on(12, 16)
    row = db.scalar(select(Record).where(Record.id == record_id))
    assert row is not None
    row.data_json = {**row.data_json, "memo": "가족 요금제"}
    db.flush()
    out = await run_block(DetectSubscriptions(), ctx)
    assert out[DataKey.SAVED_RECORD_IDS] == []  # 새 기록 없음
    updated = records(ctx)["NETFLIX.COM"]
    assert updated.id == record_id
    assert updated.data["amount"] == 17_000 and updated.data["next_payment_date"] == "2027-01-15"
    assert updated.data["memo"] == "가족 요금제"


async def test_detect_block_reads_only_own_transactions(db: Session) -> None:
    mine = template_ctx(db, "subscription", now=NOW)
    other = template_ctx(db, "subscription", now=NOW)
    seed(db, other)
    out = await run_block(DetectSubscriptions(), mine)
    assert out["subscriptions"] == [] and records(mine) == {}


async def test_reminder_plans_alarm_the_day_before_payment(db: Session) -> None:
    ctx = template_ctx(db, "subscription", now=NOW)
    seed(db, ctx)
    await run_block(DetectSubscriptions(), ctx)
    out = await run_block(SubscriptionReminder(), ctx)
    items = out[DataKey.NOTIFICATIONS]
    view = ctx.get_collection("subscriptions")
    assert view is not None
    assert [(i.title, i.body, i.fire_at.astimezone(SEOUL)) for i in items] == [
        (
            "내일 NETFLIX.COM 결제일이에요",
            "16,900원이 12월 15일에 결제될 예정이에요.",
            datetime(2026, 12, 14, 21, 0, tzinfo=SEOUL),
        ),
        (
            "내일 멜론 결제일이에요",
            "10,900원이 12월 28일에 결제될 예정이에요.",
            datetime(2026, 12, 27, 21, 0, tzinfo=SEOUL),
        ),
    ]
    assert all(i.kind == NotificationKind.REMINDER and i.agent_id == ctx.agent_id for i in items)
    assert all(i.deeplink == f"dosirak://collections/{view.id}" for i in items)
    assert all(i.plan_id.startswith(f"reminder:{ctx.agent_id}:2026-12-") for i in items)
    stored = db.scalars(select(NotificationPlan).where(NotificationPlan.user_id == ctx.user_id))
    assert sorted(p.plan_id for p in stored) == sorted(i.plan_id for i in items)


async def test_reminder_skips_past_and_stale_subscriptions(db: Session) -> None:
    ctx = template_ctx(db, "subscription", now=on(12, 14, hour=22))  # 넷플릭스 알림 시각 지남
    seed(db, ctx)
    ctx.now = NOW
    await run_block(DetectSubscriptions(), ctx)
    ctx.now = on(12, 14, hour=22)
    out = await run_block(SubscriptionReminder(), ctx)
    assert [i.title for i in out[DataKey.NOTIFICATIONS]] == ["내일 멜론 결제일이에요"]

    # 해지돼 감지되지 않은 구독(지난달 결제일에 남은 기록)은 다음 달에 알리지 않는다
    ctx.now = on(1, 20, year=2027)
    out = await run_block(SubscriptionReminder(), ctx)
    assert out[DataKey.NOTIFICATIONS] == []


@pytest.mark.parametrize("bad", [{"time": "25:00"}, {"days_before": 8}, {"title": ""}])
def test_reminder_config_validation(bad: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        SubscriptionReminder().parse_config(bad)
