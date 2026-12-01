from datetime import UTC, datetime
from unittest.mock import AsyncMock, Mock

import pytest
from sqlalchemy.orm import Session

from app.blocks import load_blocks
from app.engine.block import BLOCK_REGISTRY, RunContext
from app.llm import LLMUnavailable


@pytest.fixture
def ctx() -> RunContext:
    load_blocks()
    return RunContext(1, Mock(spec=Session), 2, datetime(2026, 12, 1, tzinfo=UTC))


async def test_text(ctx: RunContext) -> None:
    block = BLOCK_REGISTRY["text_input"]()
    config = block.parse_config({})
    data = {"text": "  운동\t  기록\r\n\r\n \r\n 끝 "}
    assert await block.run(ctx, data, config) == {"text": "운동 기록\n\n끝"}
    assert await block.run(ctx, {}, config) == {}
    for value in (" \r\n\t", None, 1):
        with pytest.raises(ValueError, match="텍스트"):
            await block.run(ctx, {"text": value}, config)


@pytest.mark.parametrize("fmt", ["개조식", "서술형", "표"])
async def test_summary_options(ctx: RunContext, fmt: str) -> None:
    block = BLOCK_REGISTRY["llm_summarize"]()
    config = block.parse_config(
        dict(
            format=fmt,
            length="두 줄",
            tone="존댓말",
            instructions="변화 위주",
            style_examples=["차근차근 쌓았다."],
        )
    )
    llm = AsyncMock(return_value="이번 주 회고")
    ctx.llm_fn = llm
    result = await block.run(ctx, {"text": "산책했다"}, config)
    assert result == {"summary": "이번 주 회고"}
    messages = llm.await_args.args[2]
    assert all(
        s in messages[0]["content"]
        for s in [fmt, "두 줄", "존댓말", "변화 위주", "차근차근 쌓았다."]
    )
    assert "산책했다" in messages[1]["content"]


async def test_summary_unavailable(ctx: RunContext) -> None:
    block = BLOCK_REGISTRY["llm_summarize"]()
    config = block.parse_config({})
    ctx.llm_fn = AsyncMock(side_effect=LLMUnavailable())
    assert await block.run(ctx, {"text": "회고"}, config) == {
        "summary": "현재 요약을 생성할 수 없습니다."
    }


async def test_text_limit_and_preserved_spacing(
    ctx: RunContext, caplog: pytest.LogCaptureFixture
) -> None:
    block = BLOCK_REGISTRY["text_input"]()
    result = await block.run(
        ctx, {"text": " 가  나"}, block.parse_config({"strip": False, "max_chars": 2})
    )
    assert result == {"text": " 가"}
    assert "2자로 잘랐습니다" in caplog.text
