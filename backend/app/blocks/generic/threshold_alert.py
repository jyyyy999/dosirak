import hashlib
from typing import Any, Literal

from pydantic import Field, FiniteFloat
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.engine.block import SEOUL, Block, RunContext, register_block
from app.records.aggregate import period_window
from app.records.spec import PERIOD_LABELS
from app.records.threshold_claims import claims
from app.schemas.data import DataKey, PushItem

from .reporting import PeriodConfig, numeric_total, period_data


class ThresholdConfig(PeriodConfig):
    collection: str = Field(title="냉장고 기록")
    sum_field: str | None = Field(default=None, title="합산할 항목", description="비우면 기록 횟수")
    comparison: Literal["above", "below"] = Field(title="비교 방식")
    threshold: int | FiniteFloat = Field(title="기준 값")


@register_block
class ThresholdAlert(Block[ThresholdConfig]):
    name = "threshold_alert"
    description = "하루·주·월 기록의 합계나 횟수가 기준 초과 또는 미만이면 기간마다 한 번 알립니다."
    config_schema = ThresholdConfig
    input_keys = (DataKey.PUSH,)
    output_keys = (DataKey.PUSH,)

    async def run(
        self, ctx: RunContext, data: dict[str, Any], config: ThresholdConfig
    ) -> dict[str, Any]:
        view, rows, _ = period_data(ctx, config.collection, config.period)
        total, unit = numeric_total(view, rows, config.sum_field)
        above = config.comparison == "above"
        if (above and total <= config.threshold) or (not above and total >= config.threshold):
            return {}
        start, _ = period_window(config.period, ctx.now_local.date())
        key = hashlib.sha256(config.model_dump_json().encode()).hexdigest()
        insert = (
            postgres_insert if ctx.db.get_bind().dialect.name == "postgresql" else sqlite_insert
        )
        claimed = ctx.db.scalar(
            insert(claims)
            .values(
                user_id=ctx.user_id,
                agent_id=ctx.agent_id,
                rule=key,
                period_start=start.astimezone(SEOUL).date(),
            )
            .on_conflict_do_nothing()
            .returning(claims.c.rule)
        )
        if claimed is None:
            return {}
        relation = "초과" if above else "미만"
        item = PushItem(
            title=f"{view.name} 합계 기준 알림",
            body=(
                f"{PERIOD_LABELS[config.period]} {total}{unit} "
                f"(기준 {config.threshold}{unit} {relation})"
            ),
            deeplink=f"dosirak://collections/{view.id}",
        )
        return {DataKey.PUSH: [*data.get(DataKey.PUSH, []), item.model_dump()]}
