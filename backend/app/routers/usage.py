"""LLM 사용량 요약(W2)."""

from typing import Annotated

from fastapi import APIRouter, Query

from app.deps import CurrentUser, DbSession
from app.routers._common import NOT_IMPLEMENTED_RESPONSE, not_implemented
from app.schemas.reports import UsageSummary

router = APIRouter(prefix="/usage", tags=["usage"], responses=NOT_IMPLEMENTED_RESPONSE)


@router.get("/summary", response_model=UsageSummary)
def usage_summary(
    user: CurrentUser,
    db: DbSession,
    month: Annotated[
        str | None, Query(pattern=r"^\d{4}-\d{2}$", description="YYYY-MM. 없으면 이번 달")
    ] = None,
) -> UsageSummary:
    not_implemented("W2")
