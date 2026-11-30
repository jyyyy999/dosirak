"""거래 CRUD·후보 확정(W4)."""

from typing import Annotated

from fastapi import APIRouter, Query, status
from pydantic import AwareDatetime

from app.deps import CurrentUser, DbSession
from app.routers._common import NOT_IMPLEMENTED_RESPONSE, not_implemented
from app.schemas.transactions import (
    TransactionConfirmRequest,
    TransactionConfirmResponse,
    TransactionCreate,
    TransactionOut,
    TransactionUpdate,
)

router = APIRouter(
    prefix="/transactions", tags=["transactions"], responses=NOT_IMPLEMENTED_RESPONSE
)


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
    not_implemented("W4")


@router.post("", response_model=TransactionOut, status_code=status.HTTP_201_CREATED)
def create_transaction(body: TransactionCreate, user: CurrentUser, db: DbSession) -> TransactionOut:
    """수동 입력(source=manual). data_changed(transactions) 트리거를 발생시킨다."""
    not_implemented("W4")


@router.post("/confirm", response_model=TransactionConfirmResponse)
def confirm_transactions(
    body: TransactionConfirmRequest, user: CurrentUser, db: DbSession
) -> TransactionConfirmResponse:
    """pending 후보를 확정 저장한다. dedup_hash 중복은 건너뛴다."""
    not_implemented("W4")


@router.get("/{transaction_id}", response_model=TransactionOut)
def get_transaction(transaction_id: int, user: CurrentUser, db: DbSession) -> TransactionOut:
    not_implemented("W4")


@router.patch("/{transaction_id}", response_model=TransactionOut)
def update_transaction(
    transaction_id: int, body: TransactionUpdate, user: CurrentUser, db: DbSession
) -> TransactionOut:
    not_implemented("W4")


@router.delete("/{transaction_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_transaction(transaction_id: int, user: CurrentUser, db: DbSession) -> None:
    not_implemented("W4")
