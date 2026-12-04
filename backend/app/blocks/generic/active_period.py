from typing import Any

from app.engine.block import Block, RunContext, register_block
from app.engine.periods import ActivePeriodConfig


@register_block
class ActivePeriod(Block[ActivePeriodConfig]):
    name = "active_period"
    description = "시작일에서 종료일까지만 반찬을 실행합니다. 매년 같은 기간도 정할 수 있습니다."
    config_schema = ActivePeriodConfig
    input_keys = ()
    output_keys = ()

    async def run(
        self, ctx: RunContext, data: dict[str, Any], config: ActivePeriodConfig
    ) -> dict[str, Any]:
        # 엔진이 개별 재료 실행 전 전체 반찬의 기간을 확인한다.
        return {}
