"""가계부 리포트(W5). 기간 경계는 Asia/Seoul 기준."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.blocks.ledger_report.budget import configured_monthly_budget
from app.blocks.ledger_report.reports import monthly_response, weekly_response
from app.blocks.ledger_report.service import (
    month_period,
    previous_period,
    summarize_spending,
    week_period,
)
from app.db import utcnow
from app.deps import CurrentUser, DbSession
from app.engine.block import SEOUL
from app.models import Agent, AgentRun, RunStatus
from app.schemas.reports import MonthlyReport, WeeklyReport

router = APIRouter(prefix="/reports", tags=["reports"])


def _saved_comment(db: Session, user_id: int, field: str, period: str) -> str | None:
    report = AgentRun.output_summary["report"]
    return db.scalar(
        select(report["comment"].as_string())
        .join(Agent, Agent.id == AgentRun.agent_id)
        .where(
            Agent.user_id == user_id,
            AgentRun.status == RunStatus.SUCCEEDED,
            report[field].as_string() == period,
        )
        .order_by(AgentRun.started_at.desc(), AgentRun.id.desc())
        .limit(1)
    )


@router.get("/weekly", response_model=WeeklyReport)
def weekly_report(
    user: CurrentUser,
    db: DbSession,
    week_start: Annotated[date | None, Query(description="월요일. 없으면 이번 주")] = None,
) -> WeeklyReport:
    if week_start is not None and week_start.weekday() != 0:
        raise HTTPException(422, "week_start는 월요일이어야 합니다.")
    try:
        period = week_period(week_start or utcnow().astimezone(SEOUL).date())
        previous = previous_period(period, monthly=False)
        summary = summarize_spending(db, user_id=user.id, period=period, previous=previous)
    except OverflowError:
        raise HTTPException(422, "조회할 수 없는 주입니다.") from None
    report = weekly_response(period, summary)
    report.comment = _saved_comment(db, user.id, "week_start", report.week_start.isoformat())
    return report


@router.get("/monthly", response_model=MonthlyReport)
def monthly_report(
    user: CurrentUser,
    db: DbSession,
    month: Annotated[
        str | None, Query(pattern=r"^\d{4}-\d{2}$", description="YYYY-MM. 없으면 이번 달")
    ] = None,
) -> MonthlyReport:
    try:
        day = date.fromisoformat(f"{month}-01") if month else utcnow().astimezone(SEOUL).date()
        period = month_period(day)
        summary = summarize_spending(db, user_id=user.id, period=period, previous=None)
    except (ValueError, OverflowError):
        raise HTTPException(422, "조회할 수 없는 달입니다.") from None
    budget = configured_monthly_budget(db, user_id=user.id)
    report = monthly_response(period, summary, budget)
    report.comment = _saved_comment(db, user.id, "month", report.month)
    return report
