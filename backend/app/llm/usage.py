"""LLMUsage 기록과 월별 사용량 요약.

기록 규칙
- call_llm은 프로바이더 응답을 받을 때마다(스키마 재시도 포함) 한 행을 ctx.db에 add + flush한다.
  commit은 호출한 쪽 책임이다(실행 엔진은 실행 단위, 편집기는 요청 단위로 commit).
- 실행이 실패해 rollback하면 그 트랜잭션에서 기록한 LLMUsage도 함께 사라진다. 이미 쓴 비용이므로
  엔진은 rollback 직후 restore_usage_after_rollback(db)를 불러 다시 남긴다.
"""

from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import event, func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import utcnow
from app.llm import LLMUnavailable
from app.models import Agent, LLMUsage
from app.schemas.reports import UsageByKey, UsageSummary

SEOUL = ZoneInfo("Asia/Seoul")
_PENDING_KEY = "dosirak.llm_usage_pending"
NO_AGENT_LABEL = "(에이전트 없음)"


class DailyLLMLimitReached(LLMUnavailable):
    def __init__(self) -> None:
        super().__init__("오늘 AI 사용량을 다 썼어요")


def check_daily_limit(db: Session, user_id: int) -> None:
    limit = get_settings().daily_llm_limit_krw
    if limit == 0:
        raise DailyLLMLimitReached
    if db.get_bind().dialect.name == "postgresql":
        # 같은 사용자의 다른 트랜잭션은 기존 사용량 기록이 커밋될 때까지 호출할 수 없다.
        # 동기 DB 호출이 이벤트 루프를 막지 않도록 잠금 경합 시 대기하지 않는다.
        if not db.scalar(select(func.pg_try_advisory_xact_lock(0x444F5349, user_id))):
            raise LLMUnavailable("AI가 다른 요청을 처리 중이에요. 잠시 후 다시 시도해 주세요.")
    today = utcnow().astimezone(SEOUL).date()
    start = datetime.combine(today, time.min, SEOUL)
    end = start + timedelta(days=1)
    spent = db.scalar(
        select(func.coalesce(func.sum(LLMUsage.cost_krw), 0)).where(
            LLMUsage.user_id == user_id,
            LLMUsage.created_at >= start,
            LLMUsage.created_at < end,
        )
    )
    if spent >= limit:
        raise DailyLLMLimitReached


def record_usage(
    db: Session,
    *,
    user_id: int,
    agent_id: int | None,
    block: str,
    model: str,
    input_tokens: int,
    output_tokens: int,
    cost_krw: int,
    cache_creation_input_tokens: int = 0,
    cache_read_input_tokens: int = 0,
) -> LLMUsage:
    values: dict[str, Any] = {
        "user_id": user_id,
        "agent_id": agent_id,
        "block": block[:50],
        "model": model[:100],
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cache_creation_input_tokens": cache_creation_input_tokens,
        "cache_read_input_tokens": cache_read_input_tokens,
        "cost_krw": cost_krw,
    }
    row = LLMUsage(**values)
    db.add(row)
    db.flush()
    values["created_at"] = row.created_at
    db.info.setdefault(_PENDING_KEY, []).append(values)
    return row


@event.listens_for(Session, "after_commit")
def _forget_committed_usage(session: Session) -> None:
    session.info.pop(_PENDING_KEY, None)


def restore_usage_after_rollback(db: Session) -> int:
    """마지막 commit 이후 기록했다가 rollback으로 사라진 LLMUsage를 다시 add한다.

    db.rollback() 직후에 부른다. commit은 하지 않는다. 다시 넣은 행 수를 돌려준다.
    """
    pending: list[dict[str, Any]] = db.info.pop(_PENDING_KEY, [])
    for values in pending:
        db.add(LLMUsage(**values))
    if pending:
        db.flush()
        db.info[_PENDING_KEY] = list(pending)
    return len(pending)


# ---------------------------------------------------------------------------
# 월별 요약
# ---------------------------------------------------------------------------


def parse_month(month: str) -> tuple[int, int]:
    """'YYYY-MM' → (year, month). 잘못된 값이면 ValueError."""
    try:
        year_s, month_s = month.split("-")
        year, mon = int(year_s), int(month_s)
    except ValueError:
        raise ValueError(f"월 형식은 YYYY-MM입니다: {month!r}") from None
    if not (1 <= mon <= 12) or year < 1:
        raise ValueError(f"없는 달입니다: {month!r}")
    return year, mon


def month_range_utc(year: int, month: int) -> tuple[datetime, datetime]:
    """Asia/Seoul 기준 그 달의 [시작, 다음 달 시작)을 UTC로."""
    start = datetime(year, month, 1, tzinfo=SEOUL)
    end = datetime(year + month // 12, month % 12 + 1, 1, tzinfo=SEOUL)
    return start.astimezone(UTC), end.astimezone(UTC)


def current_month(now: datetime) -> str:
    return now.astimezone(SEOUL).strftime("%Y-%m")


def _sort(items: list[UsageByKey]) -> list[UsageByKey]:
    return sorted(items, key=lambda item: (-item.cost_krw, -item.calls, item.key))


def summarize_usage(db: Session, *, user_id: int, month: str) -> UsageSummary:
    """그 달(Asia/Seoul) 사용량: 총합, 에이전트별, 모델별, 블록별. user_id 범위만 본다."""
    start, end = month_range_utc(*parse_month(month))
    in_range = (
        LLMUsage.user_id == user_id,
        LLMUsage.created_at >= start,
        LLMUsage.created_at < end,
    )
    measures = (
        func.coalesce(func.sum(LLMUsage.cost_krw), 0),
        func.coalesce(func.sum(LLMUsage.input_tokens), 0),
        func.coalesce(func.sum(LLMUsage.output_tokens), 0),
        func.count(LLMUsage.id),
    )

    def grouped(column: Any) -> list[tuple[Any, int, int, int, int]]:
        rows = db.execute(select(column, *measures).where(*in_range).group_by(column)).all()
        return [(row[0], int(row[1]), int(row[2]), int(row[3]), int(row[4])) for row in rows]

    total = db.execute(select(*measures).where(*in_range)).one()

    by_agent_rows = grouped(LLMUsage.agent_id)
    agent_ids = [agent_id for agent_id, *_ in by_agent_rows if agent_id is not None]
    names: dict[int, str] = {}
    if agent_ids:
        agent_rows = db.execute(
            select(Agent.id, Agent.name).where(Agent.user_id == user_id, Agent.id.in_(agent_ids))
        ).all()
        names = {agent_id: name for agent_id, name in agent_rows}
    name_counts: dict[str, int] = {}
    for agent_id, *_ in by_agent_rows:
        if agent_id is not None:
            label = names.get(agent_id, f"삭제된 에이전트 #{agent_id}")
            name_counts[label] = name_counts.get(label, 0) + 1

    def agent_key(agent_id: int | None) -> str:
        if agent_id is None:
            return NO_AGENT_LABEL
        label = names.get(agent_id, f"삭제된 에이전트 #{agent_id}")
        # 이름이 같은 에이전트가 여럿이면 id를 붙여 구분한다.
        return f"{label} #{agent_id}" if name_counts.get(label, 0) > 1 else label

    def to_items(rows: list[tuple[Any, int, int, int, int]], key: Any) -> list[UsageByKey]:
        return _sort(
            [
                UsageByKey(
                    key=key(group),
                    cost_krw=cost,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    calls=calls,
                )
                for group, cost, input_tokens, output_tokens, calls in rows
            ]
        )

    return UsageSummary(
        month=month,
        total_cost_krw=int(total[0]),
        total_input_tokens=int(total[1]),
        total_output_tokens=int(total[2]),
        calls=int(total[3]),
        by_agent=to_items(by_agent_rows, agent_key),
        by_model=to_items(grouped(LLMUsage.model), str),
        by_block=to_items(grouped(LLMUsage.block), str),
    )
