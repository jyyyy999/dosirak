import logging
import re
from typing import Any

from pydantic import Field

from app.engine.block import Block, EmptyConfig, RunContext, register_block
from app.schemas.data import DataKey


class TextConfig(EmptyConfig):
    max_chars: int = Field(
        title="최대 글자 수",
        json_schema_extra={"unit": "자"},
        default=2000,
        gt=0,
        description="정리한 입력의 최대 글자 수",
    )
    strip: bool = Field(title="공백 정리", default=True, description="공백과 빈 줄 정리")


@register_block
class TextInput(Block[TextConfig]):
    name = "text_input"
    description = "입력 텍스트의 공백과 줄바꿈을 정리합니다."
    config_schema = TextConfig
    input_keys = ()
    output_keys = (DataKey.TEXT,)

    async def run(
        self, ctx: RunContext, data: dict[str, Any], config: TextConfig
    ) -> dict[str, Any]:
        if DataKey.TEXT not in data:
            return {}
        value = data[DataKey.TEXT]
        if not isinstance(value, str) or not value.strip():
            raise ValueError("텍스트를 입력해 주세요.")
        if config.strip:
            lines = [" ".join(line.split()) for line in value.splitlines()]
            value = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
        if len(value) > config.max_chars:
            logging.getLogger(__name__).warning("입력을 %d자로 잘랐습니다.", config.max_chars)
            value = value[: config.max_chars]
        if not value.strip():
            raise ValueError("텍스트를 입력해 주세요.")
        return {DataKey.TEXT: value}
