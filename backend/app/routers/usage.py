"""LLM 사용량 요약(W2)."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from app.db import utcnow
from app.deps import CurrentUser, DbSession
from app.llm.usage import current_month, summarize_usage
from app.schemas.reports import UsageSummary

router = APIRouter(prefix="/usage", tags=["usage"])


@router.get("/summary", response_model=UsageSummary)
def usage_summary(
    user: CurrentUser,
    db: DbSession,
    month: Annotated[
        str | None, Query(pattern=r"^\d{4}-\d{2}$", description="YYYY-MM. 없으면 이번 달")
    ] = None,
) -> UsageSummary:
    """그 달(Asia/Seoul) LLM 비용(원)·토큰·호출 수. 총합과 에이전트별·모델별·블록별."""
    try:
        return summarize_usage(db, user_id=user.id, month=month or current_month(utcnow()))
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
