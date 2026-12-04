"""카테고리별 월 예산과 알림."""

from datetime import date
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.blocks.ledger_report.service import Period, category_name, month_period
from app.blocks.ledger_report.storage import claim_budget_thresholds
from app.engine.block import Block, RunContext, register_block
from app.models import Agent, AgentVersion, Transaction
from app.schemas.data import DataKey, PushItem

PositiveAmount = Annotated[int, Field(strict=True, gt=0)]
Threshold = Annotated[int, Field(strict=True, ge=1, le=100)]
Category = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]


class BudgetAlertConfig(BaseModel):
    """예산 알림"""

    model_config = ConfigDict(extra="forbid")

    monthly_budget: PositiveAmount | None = Field(
        None, title="월 예산", json_schema_extra={"unit": "원"}, description="전체 월 예산(원)"
    )
    category_budgets: dict[Category, PositiveAmount] = Field(
        title="항목별 월 예산",
        json_schema_extra={"unit": "원"},
        default_factory=dict,
        description="카테고리별 월 예산(원)",
    )
    thresholds_percent: list[Threshold] = Field(
        title="알림 기준",
        json_schema_extra={"unit": "%"},
        default_factory=lambda: [80, 100],
        description="푸시 알림을 보낼 사용률 단계(%)",
    )


def month_key(day: date) -> str:
    return day.isoformat()[:7]


def configured_monthly_budget(
    db: Session, *, user_id: int, agent_id: int | None = None
) -> int | None:
    query = (
        select(AgentVersion.config_json)
        .join(
            Agent,
            (Agent.id == AgentVersion.agent_id) & (Agent.current_version_id == AgentVersion.id),
        )
        .where(Agent.user_id == user_id, Agent.enabled.is_(True))
        .order_by(Agent.id.desc())
    )
    if agent_id is not None:
        query = query.where(Agent.id == agent_id)
    for snapshot in db.scalars(query):
        for step in [*snapshot.get("outputs", []), *snapshot.get("steps", [])]:
            if step.get("block") != BudgetAlertBlock.name:
                continue
            try:
                config = BudgetAlertConfig.model_validate(step.get("config", {}))
            except ValidationError:
                continue
            if config.monthly_budget is not None:
                return config.monthly_budget
    return None


def _monthly_amounts(db: Session, user_id: int, period: Period) -> dict[str, int]:
    start, end = period.utc_bounds()
    query = (
        select(Transaction.category, func.sum(Transaction.amount))
        .where(
            Transaction.user_id == user_id,
            Transaction.occurred_at >= start,
            Transaction.occurred_at < end,
        )
        .group_by(Transaction.category)
    )
    amounts: dict[str, int] = {}
    for raw_category, amount in db.execute(query):
        category = category_name(raw_category)
        amounts[category] = amounts.get(category, 0) + int(amount)
    return amounts


@register_block
class BudgetAlertBlock(Block[BudgetAlertConfig]):
    name = "budget_alert"
    description = "월간 지출이 전체 또는 카테고리별 예산의 사용률 단계에 도달하면 푸시한다."
    config_schema = BudgetAlertConfig
    input_keys = (DataKey.SAVED_TRANSACTION_IDS, DataKey.PUSH)
    output_keys = (DataKey.PUSH,)

    async def run(
        self, ctx: RunContext, data: dict[str, Any], config: BudgetAlertConfig
    ) -> dict[str, Any]:
        push = list(data.get(DataKey.PUSH, []))
        limits = dict(config.category_budgets)
        if config.monthly_budget is not None:
            limits[""] = config.monthly_budget
        if not limits or not config.thresholds_percent:
            return {DataKey.PUSH: push}

        ctx.db.flush()
        period = month_period(ctx.now_local.date())
        amounts = _monthly_amounts(ctx.db, ctx.user_id, period)
        amounts[""] = sum(amounts.values())
        thresholds = sorted(set(config.thresholds_percent))
        reached = [
            (category, threshold)
            for category, limit in sorted(limits.items())
            for threshold in thresholds
            if amounts.get(category, 0) * 100 >= limit * threshold
        ]
        if not reached:
            return {DataKey.PUSH: push}

        claimed = claim_budget_thresholds(
            ctx.db, user_id=ctx.user_id, month=month_key(period.start), thresholds=reached
        )
        for category, threshold in claimed:
            label = category or "전체"
            push.append(
                PushItem(
                    title=f"{label} 예산 {threshold}% 도달",
                    body=f"이번 달 {label} 지출은 {amounts[category]:,}원이에요. "
                    f"월 예산은 {limits[category]:,}원이에요.",
                )
            )
        return {DataKey.PUSH: push}
