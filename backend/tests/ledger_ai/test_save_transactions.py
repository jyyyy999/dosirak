from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.blocks.ledger_ai.common import compute_dedup_hash
from app.blocks.ledger_ai.save_transactions import (
    DEFAULT_REVIEW_REASON,
    SaveTransactionsBlock,
)
from app.engine.block import RunContext, get_block, merge_step_output
from app.models import Transaction, TransactionSource, User
from app.schemas.data import DataKey, TransactionCandidate
from tests.ledger_ai.conftest import NOW


def tx(
    merchant: str = "스타벅스",
    amount: int = 4500,
    *,
    minutes: int = 0,
    **extra: Any,
) -> TransactionCandidate:
    fields: dict[str, Any] = {"category": "카페", "payment_method": "신한카드", **extra}
    return TransactionCandidate(
        occurred_at=NOW + timedelta(minutes=minutes),
        amount=amount,
        merchant=merchant,
        source=TransactionSource.SMS,
        **fields,
    )


async def save(
    ctx: RunContext,
    items: list[TransactionCandidate],
    data: dict[str, Any] | None = None,
    **config: Any,
) -> dict[str, Any]:
    block = get_block("save_transactions")
    full = {DataKey.TRANSACTIONS: items, **(data or {})}
    return await block.run(ctx, full, block.parse_config(config))


def count(db: Session, user_id: int | None = None) -> int:
    query = select(func.count()).select_from(Transaction)
    if user_id is not None:
        query = query.where(Transaction.user_id == user_id)
    return db.scalar(query) or 0


def test_config_defaults() -> None:
    config = SaveTransactionsBlock().parse_config({})
    assert config.confirm_before_save is True
    assert config.min_confidence == 0.7
    # 템플릿(ledger.json)이 쓰는 필드 이름은 그대로 받는다.
    assert SaveTransactionsBlock().parse_config({"min_confidence": 0.7}).min_confidence == 0.7
    for bad in ({"min_confidence": 1.5}, {"min_confidence": -0.1}, {"nope": 1}):
        with pytest.raises(ValueError):
            SaveTransactionsBlock().parse_config(bad)


async def test_default_config_saves_nothing_and_returns_pending(
    db: Session, make_ctx: Callable[..., RunContext]
) -> None:
    out = await save(make_ctx(), [tx("스타벅스"), tx("CU", 1200)])
    assert count(db) == 0
    assert out[DataKey.SAVED_TRANSACTION_IDS] == []
    pending = out[DataKey.PENDING]
    assert [p.merchant for p in pending] == ["스타벅스", "CU"]
    assert all(p.pending_reason == DEFAULT_REVIEW_REASON for p in pending)
    assert all(p.dedup_hash == compute_dedup_hash(p) for p in pending)  # confirm에서 id로 쓴다


async def test_confirm_off_saves_and_returns_ids(
    db: Session, user: User, make_ctx: Callable[..., RunContext]
) -> None:
    out = await save(make_ctx(), [tx("스타벅스"), tx("CU", 1200)], confirm_before_save=False)
    rows = db.scalars(select(Transaction).order_by(Transaction.id)).all()
    assert [r.merchant for r in rows] == ["스타벅스", "CU"]
    assert out[DataKey.SAVED_TRANSACTION_IDS] == [r.id for r in rows]
    assert out[DataKey.PENDING] == []
    saved = rows[0]
    assert saved.user_id == user.id
    assert saved.amount == 4500 and saved.category == "카페" and saved.source == "sms"
    assert saved.occurred_at == NOW
    assert saved.dedup_hash and len(saved.dedup_hash) == 64


async def test_duplicates_in_db_are_skipped(
    db: Session, make_ctx: Callable[..., RunContext]
) -> None:
    ctx = make_ctx()
    await save(ctx, [tx()], confirm_before_save=False)
    out = await save(ctx, [tx(), tx("CU", 1200)], confirm_before_save=False)
    assert count(db) == 2
    assert len(out[DataKey.SAVED_TRANSACTION_IDS]) == 1


async def test_duplicates_within_batch_are_skipped(
    db: Session, make_ctx: Callable[..., RunContext]
) -> None:
    out = await save(make_ctx(), [tx(), tx()], confirm_before_save=False)
    assert count(db) == 1 and len(out[DataKey.SAVED_TRANSACTION_IDS]) == 1


async def test_duplicates_are_not_added_to_pending(
    db: Session, make_ctx: Callable[..., RunContext]
) -> None:
    ctx = make_ctx()
    await save(ctx, [tx()], confirm_before_save=False)
    out = await save(ctx, [tx(), tx("CU", 1200)])  # 확인 모드
    assert [p.merchant for p in out[DataKey.PENDING]] == ["CU"]


async def test_dedup_ignores_source_and_merchant_spacing(
    db: Session, make_ctx: Callable[..., RunContext]
) -> None:
    ctx = make_ctx()
    await save(ctx, [tx("스타벅스")], confirm_before_save=False)
    other_source = TransactionCandidate(
        occurred_at=NOW + timedelta(seconds=20),
        amount=4500,
        merchant="스타 벅스",
        source=TransactionSource.RECEIPT,
    )
    out = await save(ctx, [other_source], confirm_before_save=False)
    assert out[DataKey.SAVED_TRANSACTION_IDS] == [] and count(db) == 1


async def test_same_merchant_different_amount_or_time_is_not_duplicate(
    db: Session, make_ctx: Callable[..., RunContext]
) -> None:
    await save(
        make_ctx(),
        [tx(amount=4500), tx(amount=5000), tx(amount=4500, minutes=5)],
        confirm_before_save=False,
    )
    assert count(db) == 3


async def test_precomputed_dedup_hash_is_respected(
    db: Session, make_ctx: Callable[..., RunContext]
) -> None:
    ctx = make_ctx()
    await save(ctx, [tx(dedup_hash="csv:row-1")], confirm_before_save=False)
    out = await save(ctx, [tx("다른곳", 1, dedup_hash="csv:row-1")], confirm_before_save=False)
    assert out[DataKey.SAVED_TRANSACTION_IDS] == [] and count(db) == 1


async def test_low_confidence_goes_to_pending_even_when_confirm_off(
    db: Session, make_ctx: Callable[..., RunContext]
) -> None:
    out = await save(
        make_ctx(),
        [
            tx("확실", confidence=0.95),
            tx("흐림", 2000, confidence=0.4),
            tx("경계", 3000, confidence=0.7),
        ],
        confirm_before_save=False,
    )
    assert [r.merchant for r in db.scalars(select(Transaction).order_by(Transaction.id))] == [
        "확실",
        "경계",
    ]
    (pending,) = out[DataKey.PENDING]
    assert pending.merchant == "흐림" and "0.40" in pending.pending_reason


async def test_candidates_without_confidence_are_trusted(
    db: Session, make_ctx: Callable[..., RunContext]
) -> None:
    await save(make_ctx(), [tx(confidence=None)], confirm_before_save=False)
    assert count(db) == 1


async def test_min_confidence_is_configurable(
    db: Session, make_ctx: Callable[..., RunContext]
) -> None:
    out = await save(
        make_ctx(), [tx(confidence=0.8)], confirm_before_save=False, min_confidence=0.9
    )
    assert count(db) == 0 and len(out[DataKey.PENDING]) == 1


async def test_missing_required_values_go_to_pending(
    db: Session, make_ctx: Callable[..., RunContext]
) -> None:
    out = await save(
        make_ctx(), [tx(merchant="  "), tx(amount=0), tx("정상")], confirm_before_save=False
    )
    assert count(db) == 1
    reasons = [p.pending_reason for p in out[DataKey.PENDING]]
    assert reasons == ["가맹점을 확인해 주세요", "금액을 확인해 주세요"]


async def test_upstream_pending_reason_is_kept_and_forces_pending(
    db: Session, make_ctx: Callable[..., RunContext]
) -> None:
    out = await save(
        make_ctx(), [tx(pending_reason="금액을 읽지 못했어요")], confirm_before_save=False
    )
    assert count(db) == 0
    assert out[DataKey.PENDING][0].pending_reason == "금액을 읽지 못했어요"


async def test_pending_and_saved_ids_accumulate_across_steps(
    db: Session, make_ctx: Callable[..., RunContext]
) -> None:
    earlier = tx("이전", 100, dedup_hash="earlier")
    out = await save(
        make_ctx(),
        [tx("새것")],
        data={DataKey.PENDING: [earlier], DataKey.SAVED_TRANSACTION_IDS: [42]},
    )
    assert [p.merchant for p in out[DataKey.PENDING]] == ["이전", "새것"]
    out = await save(
        make_ctx(),
        [tx("저장", 700)],
        data={DataKey.SAVED_TRANSACTION_IDS: [42]},
        confirm_before_save=False,
    )
    assert (
        out[DataKey.SAVED_TRANSACTION_IDS][0] == 42 and len(out[DataKey.SAVED_TRANSACTION_IDS]) == 2
    )


async def test_already_pending_candidate_is_not_added_twice(
    make_ctx: Callable[..., RunContext],
) -> None:
    ctx = make_ctx()
    first = await save(ctx, [tx()])
    second = await save(ctx, [tx()], data={DataKey.PENDING: first[DataKey.PENDING]})
    assert len(second[DataKey.PENDING]) == 1


async def test_accepts_dict_candidates_from_json(
    db: Session, make_ctx: Callable[..., RunContext]
) -> None:
    raw = tx().model_dump(mode="json")
    block = get_block("save_transactions")
    out = await block.run(
        make_ctx(),
        {DataKey.TRANSACTIONS: [raw]},
        block.parse_config({"confirm_before_save": False}),
    )
    assert len(out[DataKey.SAVED_TRANSACTION_IDS]) == 1 and count(db) == 1


async def test_users_are_isolated(
    db: Session, user: User, other_user: User, make_ctx: Callable[..., RunContext]
) -> None:
    await save(make_ctx(user_id=user.id), [tx()], confirm_before_save=False)
    out = await save(make_ctx(user_id=other_user.id), [tx()], confirm_before_save=False)
    assert len(out[DataKey.SAVED_TRANSACTION_IDS]) == 1
    assert count(db, user.id) == 1 and count(db, other_user.id) == 1


async def test_empty_input(make_ctx: Callable[..., RunContext]) -> None:
    out = await save(make_ctx(), [])
    assert out == {DataKey.SAVED_TRANSACTION_IDS: [], DataKey.PENDING: []}


async def test_output_keys_are_declared(make_ctx: Callable[..., RunContext]) -> None:
    block = get_block("save_transactions")
    out = await save(make_ctx(), [tx()])
    merged = merge_step_output(block, {DataKey.TRANSACTIONS: []}, out)  # 선언 안 한 키면 예외
    assert DataKey.PENDING in merged


async def test_long_text_is_truncated_to_column_size(
    db: Session, make_ctx: Callable[..., RunContext]
) -> None:
    await save(
        make_ctx(),
        [tx(merchant="가" * 300, category="나" * 80, payment_method="다" * 150)],
        confirm_before_save=False,
    )
    row = db.scalars(select(Transaction)).one()
    assert (len(row.merchant), len(row.category or ""), len(row.payment_method or "")) == (
        200,
        50,
        100,
    )


def test_dedup_hash_is_stable_and_utc_based() -> None:
    a = tx(minutes=0)
    assert compute_dedup_hash(a) == compute_dedup_hash(a)
    assert len(compute_dedup_hash(a)) == 64
    # 같은 순간을 다른 시간대로 표현해도 같은 해시
    seoul_time = a.model_copy(update={"occurred_at": NOW.astimezone(ZoneInfo("Asia/Seoul"))})
    assert compute_dedup_hash(seoul_time) == compute_dedup_hash(a)
    # 다른 순간(12시간 뒤)이면 다른 해시
    later = a.model_copy(update={"occurred_at": datetime(2026, 12, 1, 15, 0, tzinfo=UTC)})
    assert compute_dedup_hash(later) != compute_dedup_hash(a)
