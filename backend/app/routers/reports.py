"""가계부 리포트(W5). 기간 경계는 Asia/Seoul 기준."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query

from app.deps import CurrentUser, DbSession
from app.routers._common import NOT_IMPLEMENTED_RESPONSE, not_implemented
from app.schemas.reports import MonthlyReport, WeeklyReport

router = APIRouter(prefix="/reports", tags=["reports"], responses=NOT_IMPLEMENTED_RESPONSE)


@router.get("/weekly", response_model=WeeklyReport)
def weekly_report(
    user: CurrentUser,
    db: DbSession,
    week_start: Annotated[date | None, Query(description="월요일. 없으면 이번 주")] = None,
) -> WeeklyReport:
    not_implemented("W5")


@router.get("/monthly", response_model=MonthlyReport)
def monthly_report(
    user: CurrentUser,
    db: DbSession,
    month: Annotated[
        str | None, Query(pattern=r"^\d{4}-\d{2}$", description="YYYY-MM. 없으면 이번 달")
    ] = None,
) -> MonthlyReport:
    not_implemented("W5")
