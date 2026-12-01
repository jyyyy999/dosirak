"""거래 CRUD·후보 확정(W4)."""

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, status
from pydantic import AwareDatetime
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.blocks.ledger_ai.common import compute_dedup_hash
from app.blocks.ledger_ai.service import InvalidCandidate, confirm_pending, learn_category_rule
from app.deps import CurrentUser, DbSession
from app.engine import emit_data_changed
from app.models import Transaction, TransactionSource
from app.schemas.data import TransactionCandidate
from app.schemas.transactions import (
    TransactionConfirmRequest,
    TransactionConfirmResponse,
    TransactionCreate,
    TransactionOut,
    TransactionUpdate,
)

router = APIRouter(prefix="/transactions", tags=["transactions"])


def _owned_transaction(db: Session, user_id: int, transaction_id: int) -> Transaction:
    transaction = db.scalar(
        select(Transaction).where(Transaction.user_id == user_id, Transaction.id == transaction_id)
    )
    if transaction is None:
        raise HTTPException(404, "거래를 찾을 수 없습니다.")
    return transaction


def _validate_amount(amount: int) -> None:
    if not -(2**63) <= amount < 2**63:
        raise HTTPException(422, "금액이 저장할 수 있는 범위를 벗어났습니다.")


@router.get("", response_model=list[TransactionOut])
def list_transactions(
    user: CurrentUser,
    db: DbSession,
    from_: Annotated[AwareDatetime | None, Query(alias="from")] = None,
    to: Annotated[AwareDatetime | None, Query()] = None,
    category: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[TransactionOut]:
    """occurred_at 내림차순. from 이상, to 미만."""
    query = select(Transaction).where(Transaction.user_id == user.id)
    if from_ is not None:
        query = query.where(Transaction.occurred_at >= from_)
    if to is not None:
        query = query.where(Transaction.occurred_at < to)
    if category is not None:
        query = query.where(Transaction.category == category)
    query = query.order_by(Transaction.occurred_at.desc(), Transaction.id.desc())
    return [
        TransactionOut.model_validate(row) for row in db.scalars(query.limit(limit).offset(offset))
    ]


@router.post("", response_model=TransactionOut, status_code=status.HTTP_201_CREATED)
def create_transaction(
    body: TransactionCreate, user: CurrentUser, db: DbSession, tasks: BackgroundTasks
) -> TransactionOut:
    """수동 입력(source=manual). data_changed(transactions) 트리거를 발생시킨다."""
    _validate_amount(body.amount)
    user_id = user.id
    transaction = Transaction(user_id=user_id, source=TransactionSource.MANUAL, **body.model_dump())
    db.add(transaction)
    db.flush()
    response = TransactionOut.model_validate(transaction)
    db.commit()
    tasks.add_task(emit_data_changed, user_id, "transactions")
    return response


@router.post("/confirm", response_model=TransactionConfirmResponse)
def confirm_transactions(
    body: TransactionConfirmRequest, user: CurrentUser, db: DbSession, tasks: BackgroundTasks
) -> TransactionConfirmResponse:
    """pending 후보를 확정 저장한다. dedup_hash 중복은 건너뛴다."""
    user_id = user.id
    overrides: dict[str, TransactionCandidate] = {}
    for candidate in body.candidates:
        _validate_amount(candidate.amount)
        candidate_id = candidate.dedup_hash or compute_dedup_hash(candidate)
        overrides.setdefault(candidate_id, candidate)
    try:
        result = confirm_pending(db, user_id, list(overrides), overrides=overrides)
        if result.not_found:
            db.rollback()
            raise HTTPException(404, "확인 대기 중인 거래를 찾을 수 없습니다.")
        response = TransactionConfirmResponse(
            saved=[TransactionOut.model_validate(row) for row in result.saved],
            skipped_duplicates=result.skipped_duplicates + len(body.candidates) - len(overrides),
        )
        db.commit()
    except InvalidCandidate as exc:
        raise HTTPException(422, str(exc)) from exc
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "거래가 이미 처리되었습니다. 다시 시도해 주세요.") from exc
    if response.saved:
        tasks.add_task(emit_data_changed, user_id, "transactions")
    return response


@router.get("/{transaction_id}", response_model=TransactionOut)
def get_transaction(transaction_id: int, user: CurrentUser, db: DbSession) -> TransactionOut:
    return TransactionOut.model_validate(_owned_transaction(db, user.id, transaction_id))


@router.patch("/{transaction_id}", response_model=TransactionOut)
def update_transaction(
    transaction_id: int,
    body: TransactionUpdate,
    user: CurrentUser,
    db: DbSession,
    tasks: BackgroundTasks,
) -> TransactionOut:
    transaction = _owned_transaction(db, user.id, transaction_id)
    changes = body.model_dump(exclude_unset=True)
    for field in ("occurred_at", "amount", "merchant"):
        if field in changes and changes[field] is None:
            raise HTTPException(422, "거래 일시, 금액, 가맹점은 비워 둘 수 없습니다.")
    if body.amount is not None:
        _validate_amount(body.amount)

    previous_category = transaction.category
    for field, value in changes.items():
        setattr(transaction, field, value)
    try:
        if transaction.category is not None and transaction.category != previous_category:
            learn_category_rule(db, user.id, transaction.merchant, transaction.category)
        response = TransactionOut.model_validate(transaction)
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from exc
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "거래 수정이 충돌했습니다. 다시 시도해 주세요.") from exc
    if changes:
        tasks.add_task(emit_data_changed, user.id, "transactions")
    return response


@router.delete("/{transaction_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_transaction(
    transaction_id: int, user: CurrentUser, db: DbSession, tasks: BackgroundTasks
) -> None:
    db.delete(_owned_transaction(db, user.id, transaction_id))
    db.commit()
    tasks.add_task(emit_data_changed, user.id, "transactions")
