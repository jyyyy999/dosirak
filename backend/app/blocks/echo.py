"""예시 블록: 블록 작성 방법과 등록 확인용. 실제 템플릿에는 쓰지 않는다."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.engine.block import Block, RunContext, register_block


class EchoConfig(BaseModel):
    """에코"""

    model_config = ConfigDict(extra="forbid")

    prefix: str = Field(title="앞에 붙일 말", default="", description="메시지 앞에 붙일 문자열")


@register_block
class EchoBlock(Block[EchoConfig]):
    name = "echo"
    description = (
        "입력 키 'message'(문자열)를 그대로 'echo' 키로 돌려준다. config.prefix를 앞에 붙인다. "
        "블록 동작 확인용이며 실제 에이전트에는 쓰지 않는다."
    )
    config_schema = EchoConfig
    input_keys = ("message",)
    output_keys = ("echo",)

    async def run(
        self, ctx: RunContext, data: dict[str, Any], config: EchoConfig
    ) -> dict[str, Any]:
        message = str(data.get("message", ""))
        return {"echo": f"{config.prefix}{message}"}
