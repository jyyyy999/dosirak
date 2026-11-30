from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.blocks import load_blocks
from app.blocks.echo import EchoBlock, EchoConfig
from app.engine.block import (
    BLOCK_REGISTRY,
    AgentConfig,
    AgentConfigError,
    Block,
    BlockOutputError,
    EmptyConfig,
    RunContext,
    ScheduleTrigger,
    build_agent_config_json_schema,
    get_block,
    merge_step_output,
    register_block,
    validate_agent_config,
)
from app.llm import LLMContext, LLMMessage, ModelTier

NOW = datetime(2026, 12, 1, 3, 0, tzinfo=UTC)


def make_ctx(db: Session, **kwargs: Any) -> RunContext:
    return RunContext(user_id=1, db=db, agent_id=None, now=NOW, **kwargs)


def test_echo_is_registered() -> None:
    load_blocks()
    assert BLOCK_REGISTRY["echo"] is EchoBlock
    assert isinstance(get_block("echo"), EchoBlock)


def test_get_unknown_block_raises() -> None:
    with pytest.raises(KeyError):
        get_block("no_such_block")


async def test_echo_run(db: Session) -> None:
    block = get_block("echo")
    config = block.parse_config({"prefix": "> "})
    assert isinstance(config, EchoConfig)
    output = await block.run(make_ctx(db), {"message": "안녕"}, config)
    assert output == {"echo": "> 안녕"}
    assert merge_step_output(block, {"message": "안녕"}, output) == {
        "message": "안녕",
        "echo": "> 안녕",
    }


def test_merge_rejects_undeclared_keys() -> None:
    with pytest.raises(BlockOutputError):
        merge_step_output(EchoBlock(), {}, {"echo": "x", "secret": 1})


def test_register_rejects_duplicate_name() -> None:
    with pytest.raises(ValueError, match="중복"):

        @register_block
        class AnotherEcho(Block[EmptyConfig]):
            name = "echo"
            description = "중복 테스트"
            config_schema = EmptyConfig

            async def run(
                self, ctx: RunContext, data: dict[str, Any], config: EmptyConfig
            ) -> dict[str, Any]:
                return {}


def test_register_rejects_bad_name_and_missing_description() -> None:
    with pytest.raises(ValueError):

        @register_block
        class BadName(Block[EmptyConfig]):
            name = "Bad-Name"
            description = "x"
            config_schema = EmptyConfig

            async def run(
                self, ctx: RunContext, data: dict[str, Any], config: EmptyConfig
            ) -> dict[str, Any]:
                return {}

    with pytest.raises(TypeError):

        @register_block
        class NoDescription(Block[EmptyConfig]):  # type: ignore[misc]
            name = "no_description"
            config_schema = EmptyConfig

            async def run(
                self, ctx: RunContext, data: dict[str, Any], config: EmptyConfig
            ) -> dict[str, Any]:
                return {}

    assert "Bad-Name" not in BLOCK_REGISTRY
    assert "no_description" not in BLOCK_REGISTRY


class _Answer(BaseModel):
    category: str


async def test_ctx_call_llm_is_bound(db: Session) -> None:
    calls: list[tuple[Any, ...]] = []

    async def fake_llm(
        ctx: LLMContext,
        block: str,
        messages: list[LLMMessage],
        model_tier: ModelTier,
        response_schema: type[BaseModel] | None = None,
    ) -> Any:
        calls.append((ctx, block, model_tier, response_schema))
        if response_schema is None:
            return "텍스트"
        return response_schema.model_validate({"category": "식비"})

    ctx = make_ctx(db, llm_fn=fake_llm)
    text = await ctx.call_llm("categorize", [{"role": "user", "content": "x"}], "small")
    parsed = await ctx.call_llm(
        "categorize", [{"role": "user", "content": "x"}], "small", response_schema=_Answer
    )
    assert text == "텍스트"
    assert parsed == _Answer(category="식비")
    assert calls[0][0] is ctx
    assert calls[1][3] is _Answer


def test_ctx_requires_aware_now(db: Session) -> None:
    with pytest.raises(ValueError):
        RunContext(user_id=1, db=db, agent_id=None, now=datetime(2026, 12, 1))


def test_ctx_now_local_is_seoul(db: Session) -> None:
    assert make_ctx(db).now_local.hour == 12


@pytest.mark.parametrize("cron", ["0 21 * * sun", "5 0 * * *", "0 9 * * mon-fri", "*/30 * * * *"])
def test_schedule_cron_valid(cron: str) -> None:
    assert ScheduleTrigger(cron=cron).timezone == "Asia/Seoul"


@pytest.mark.parametrize("cron", ["0 21 * * 0", "0 21 * *", "61 0 * * *", "0 9 * * 1-5"])
def test_schedule_cron_invalid(cron: str) -> None:
    with pytest.raises(ValueError):
        ScheduleTrigger(cron=cron)


def _config(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "name": "테스트",
        "triggers": [{"type": "manual_input", "accepts": ["sms_text"]}],
        "steps": [{"block": "echo", "config": {"prefix": "!"}}],
        "outputs": [],
    }
    base.update(overrides)
    return base


def test_validate_strict_ok() -> None:
    load_blocks()
    config = validate_agent_config(_config())
    assert isinstance(config, AgentConfig)
    assert config.steps[0].block == "echo"


def test_validate_strict_rejects_unknown_block_and_bad_config() -> None:
    load_blocks()
    raw = _config(
        steps=[
            {"block": "nope", "config": {}},
            {"block": "echo", "config": {"unknown_field": 1}},
        ]
    )
    with pytest.raises(AgentConfigError) as info:
        validate_agent_config(raw)
    assert len(info.value.errors) == 2
    assert "nope" in info.value.errors[0]


def test_validate_lenient_allows_unknown_block() -> None:
    config = validate_agent_config(
        _config(steps=[{"block": "nope", "config": {"a": 1}}]), require_registered=False
    )
    assert config.steps[0].block == "nope"


def test_validate_rejects_bad_structure() -> None:
    with pytest.raises(AgentConfigError):
        validate_agent_config({"name": "x", "triggers": [{"type": "webhook"}]})
    with pytest.raises(AgentConfigError):
        validate_agent_config({"name": "x", "extra_field": 1}, require_registered=False)


def test_json_schema_includes_registered_block_configs() -> None:
    load_blocks()
    schema = build_agent_config_json_schema()
    assert "EchoConfig" in schema["$defs"]
    step_items = schema["properties"]["steps"]["items"]
    assert step_items["discriminator"]["propertyName"] == "block"
    assert "echo" in step_items["discriminator"]["mapping"]
    assert "ScheduleTrigger" in schema["$defs"]


def test_json_schema_without_blocks_is_structural() -> None:
    schema = build_agent_config_json_schema(registry={})
    assert schema["title"] == "AgentConfig"
