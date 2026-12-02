from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from app.engine.block import Block, EmptyConfig, RunContext, register_block
from app.records.spec import CollectionSpec, ViewFilter
from app.records.views import matches
from app.schemas.data import RecordCandidate


class Rules(EmptyConfig):
    rules: list[ViewFilter] = Field(max_length=50)
    match: Literal["all", "any"] = "all"

    def accepts(self, values: dict[str, Any], spec: CollectionSpec, now: datetime) -> bool:
        fields = spec.field_map()
        choose = all if self.match == "all" else any
        return choose(
            rule.field in fields
            and matches(rule, values.get(rule.field), fields[rule.field].type, now)
            for rule in self.rules
        )


@register_block
class Condition(Block[Rules]):
    name = "condition"
    description = "조건에 맞는 기록만 다음 단계로 보냅니다."
    config_schema = Rules
    input_keys = ("records",)
    output_keys = ("records",)

    async def run(self, ctx: RunContext, data: dict[str, Any], config: Rules) -> dict[str, Any]:
        kept = []
        for raw in data.get("records", []):
            item = RecordCandidate.model_validate(raw)
            view = ctx.get_collection(item.collection)
            if view and config.accepts(item.data, view.spec, ctx.now):
                kept.append(raw)
        return {"records": kept}
