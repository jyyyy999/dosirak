"""call_llm: 모델 매핑, 구조화 출력 검증·재시도, LLMUsage 기록, 키 없음·장애 → LLMUnavailable."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.engine.block import RunContext
from app.llm import LLMMessage, LLMUnavailable, call_llm, service
from app.llm.providers import AnthropicProvider, OpenAIProvider, ProviderError, ProviderResult
from app.llm.settings import LLMSettings
from app.llm.usage import DailyLLMLimitReached, restore_usage_after_rollback
from app.models import Agent, LLMUsage, User
from tests.llm.conftest import Ctx, FakeProvider, make_settings

MESSAGES: list[LLMMessage] = [
    {"role": "system", "content": "분류기"},
    {"role": "user", "content": "스타벅스 4,500원"},
]


class Category(BaseModel):
    category: str


def result(text: str, model: str = "claude-opus-5-5", **kwargs: object) -> ProviderResult:
    return ProviderResult(
        text=text,
        model=model,
        input_tokens=kwargs.pop("input_tokens", 10000),  # type: ignore[arg-type]
        output_tokens=kwargs.pop("output_tokens", 2000),  # type: ignore[arg-type]
        **kwargs,  # type: ignore[arg-type]
    )


def usage_rows(db: Session) -> list[LLMUsage]:
    return list(db.scalars(select(LLMUsage).order_by(LLMUsage.id)))


async def test_daily_limit_is_per_user_and_resets_at_seoul_midnight(
    ctx: Ctx, provider: FakeProvider, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.llm import usage

    settings = Settings(_env_file=None, daily_llm_limit_krw=100)
    monkeypatch.setattr(usage, "get_settings", lambda: settings)
    end_of_day = datetime(2026, 12, 7, 14, 59, 59, tzinfo=UTC)
    monkeypatch.setattr(usage, "utcnow", lambda: end_of_day)
    other = User(device_token="other")
    db.add(other)
    db.flush()
    db.add(
        LLMUsage(
            user_id=other.id, block="editor", model="test", cost_krw=500, created_at=end_of_day
        )
    )
    db.flush()
    provider.results.extend([result("첫 응답"), result("다음 날")])

    assert await call_llm(ctx, "editor", MESSAGES, "smart") == "첫 응답"
    row = db.scalar(select(LLMUsage).where(LLMUsage.user_id == ctx.user_id))
    assert row is not None and row.cost_krw == 116
    row.created_at = end_of_day
    db.flush()
    with pytest.raises(DailyLLMLimitReached, match="오늘 AI 사용량을 다 썼어요"):
        await call_llm(ctx, "editor", MESSAGES, "smart")
    assert len(provider.requests) == 1
    monkeypatch.setattr(usage, "utcnow", lambda: end_of_day + timedelta(seconds=1))
    assert await call_llm(ctx, "editor", MESSAGES, "smart") == "다음 날"


async def test_daily_limit_blocks_schema_retry(
    ctx: Ctx, provider: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.llm import usage

    settings = Settings(_env_file=None, daily_llm_limit_krw=116)
    monkeypatch.setattr(usage, "get_settings", lambda: settings)
    provider.results.append(result("invalid json"))
    with pytest.raises(DailyLLMLimitReached):
        await call_llm(ctx, "editor", MESSAGES, "smart", response_schema=Category)
    assert len(provider.requests) == 1


async def test_text_response_records_usage(ctx: Ctx, provider: FakeProvider, db: Session) -> None:
    provider.results.append(result("식비"))

    text = await call_llm(ctx, "categorize", MESSAGES, "smart")

    assert text == "식비"
    request = provider.requests[0]
    assert request.model == "claude-opus-5-5"
    assert request.response_schema is None
    assert request.messages == MESSAGES
    row = usage_rows(db)[0]
    assert (row.user_id, row.agent_id, row.block) == (ctx.user_id, ctx.agent_id, "categorize")
    assert (row.model, row.input_tokens, row.output_tokens) == ("claude-opus-5-5", 10000, 2000)
    # (10000×4 + 2000×20) / 1e6 USD × 1450원 = 116원
    assert row.cost_krw == 116
    assert isinstance(row.cost_krw, int)


async def test_model_tier_mapping(
    ctx: Ctx, provider: FakeProvider, use_settings: Callable[..., LLMSettings]
) -> None:
    use_settings(anthropic_api_key="k", llm_model_small="claude-sonnet-5-5")
    provider.results += [result("a"), result("b")]
    await call_llm(ctx, "categorize", MESSAGES, "small")
    await call_llm(ctx, "receipt_extract", MESSAGES, "vision")
    assert [r.model for r in provider.requests] == ["claude-sonnet-5-5", "claude-opus-5-5"]


def test_default_models_per_provider() -> None:
    anthropic = make_settings()
    openai = make_settings(llm_provider="openai", llm_model_smart="  ")
    assert anthropic.model_for("small") == "claude-haiku-5-5"
    assert anthropic.model_for("smart") == "claude-opus-5-5"
    assert openai.model_for("small") == "gpt-5.4-mini"
    assert openai.model_for("smart") == "gpt-5.5"  # 공백만 있으면 기본값


async def test_structured_output_is_validated(ctx: Ctx, provider: FakeProvider) -> None:
    provider.results.append(result('{"category": "카페"}'))
    parsed = await call_llm(ctx, "categorize", MESSAGES, "small", response_schema=Category)
    assert parsed == Category(category="카페")
    assert provider.requests[0].response_schema is Category


async def test_schema_violation_retries_once_then_succeeds(
    ctx: Ctx, provider: FakeProvider, db: Session
) -> None:
    provider.results += [result('{"cat": 1}'), result('{"category": "식비"}')]

    parsed = await call_llm(ctx, "categorize", MESSAGES, "small", response_schema=Category)

    assert parsed == Category(category="식비")
    assert len(provider.requests) == 2
    retry = provider.requests[1].messages
    assert retry[:2] == MESSAGES
    assert retry[2] == {"role": "assistant", "content": '{"cat": 1}'}
    assert retry[3]["role"] == "user"
    assert "검증 오류" in retry[3]["content"]
    assert "category" in retry[3]["content"]
    assert len(usage_rows(db)) == 2  # 실패한 시도도 비용이 들었으므로 기록한다.


async def test_schema_violation_twice_raises(ctx: Ctx, provider: FakeProvider, db: Session) -> None:
    provider.results += [result("not json"), result('{"category": 3}')]
    with pytest.raises(LLMUnavailable, match="Category"):
        await call_llm(ctx, "categorize", MESSAGES, "small", response_schema=Category)
    assert len(provider.requests) == 2
    assert len(usage_rows(db)) == 2


async def test_refusal_raises_and_records_usage(
    ctx: Ctx, provider: FakeProvider, db: Session
) -> None:
    provider.results.append(result("", finish="refused"))
    with pytest.raises(LLMUnavailable, match="거절"):
        await call_llm(ctx, "categorize", MESSAGES, "small")
    assert len(usage_rows(db)) == 1


async def test_truncated_text_is_returned(ctx: Ctx, provider: FakeProvider) -> None:
    provider.results.append(result("잘린 응", finish="truncated"))
    assert await call_llm(ctx, "weekly_report", MESSAGES, "smart") == "잘린 응"


async def test_provider_error_becomes_llm_unavailable(
    ctx: Ctx, provider: FakeProvider, db: Session
) -> None:
    provider.results.append(ProviderError("APITimeoutError: timed out"))
    with pytest.raises(LLMUnavailable, match="timed out"):
        await call_llm(ctx, "categorize", MESSAGES, "small")
    assert usage_rows(db) == []


@pytest.mark.parametrize(
    ("overrides", "env_name"),
    [
        ({}, "ANTHROPIC_API_KEY"),
        ({"anthropic_api_key": "   "}, "ANTHROPIC_API_KEY"),
        ({"llm_provider": "openai", "anthropic_api_key": "k"}, "OPENAI_API_KEY"),
    ],
)
async def test_missing_key_raises_llm_unavailable(
    ctx: Ctx,
    db: Session,
    use_settings: Callable[..., LLMSettings],
    overrides: dict[str, str],
    env_name: str,
) -> None:
    use_settings(**overrides)
    with pytest.raises(LLMUnavailable, match=env_name):
        await call_llm(ctx, "categorize", MESSAGES, "small")
    assert usage_rows(db) == []


async def test_invalid_provider_setting_raises(ctx: Ctx, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setattr(service, "get_llm_settings", lambda: make_settings())
    with pytest.raises(LLMUnavailable, match="설정"):
        await call_llm(ctx, "categorize", MESSAGES, "small")


def test_get_provider_selects_adapter_without_network() -> None:
    assert isinstance(service.get_provider(make_settings(anthropic_api_key="k")), AnthropicProvider)
    openai = make_settings(llm_provider="openai", openai_api_key="k")
    assert isinstance(service.get_provider(openai), OpenAIProvider)


async def test_unknown_model_records_zero_cost(
    ctx: Ctx, provider: FakeProvider, db: Session, caplog: pytest.LogCaptureFixture
) -> None:
    provider.results.append(result("ok", model="mystery-model"))
    with caplog.at_level(logging.WARNING, logger="app.llm.service"):
        await call_llm(ctx, "categorize", MESSAGES, "small")
    assert usage_rows(db)[0].cost_krw == 0
    assert "mystery-model" in caplog.text


async def test_run_context_call_llm_uses_real_wrapper(
    db: Session, user: User, agent: Agent, provider: FakeProvider
) -> None:
    provider.results.append(result("식비", model="claude-haiku-5-5"))
    run_ctx = RunContext(
        user_id=user.id, db=db, agent_id=agent.id, now=datetime(2026, 12, 1, tzinfo=UTC)
    )
    assert await run_ctx.call_llm("categorize", MESSAGES, "small") == "식비"
    row = usage_rows(db)[0]
    assert (row.agent_id, row.block, row.model) == (agent.id, "categorize", "claude-haiku-5-5")


async def test_usage_survives_rollback_with_restore(
    ctx: Ctx, provider: FakeProvider, db: Session
) -> None:
    provider.results += [result("a"), result("b")]
    await call_llm(ctx, "categorize", MESSAGES, "small")
    db.commit()
    await call_llm(ctx, "budget_alert", MESSAGES, "small")

    db.rollback()  # 실행 실패
    assert [r.block for r in usage_rows(db)] == ["categorize"]
    assert restore_usage_after_rollback(db) == 1  # 커밋된 categorize는 다시 넣지 않는다.
    db.commit()
    assert [r.block for r in usage_rows(db)] == ["categorize", "budget_alert"]
    assert restore_usage_after_rollback(db) == 0
    assert db.scalar(select(func.count(LLMUsage.id))) == 2


async def test_cache_tokens_are_recorded_and_priced(
    ctx: Ctx, provider: FakeProvider, db: Session, use_settings: Callable[..., LLMSettings]
) -> None:
    use_settings(anthropic_api_key="k", llm_model_smart="claude-sonnet-5-5")
    provider.results.append(
        result(
            "ok",
            model="claude-sonnet-5-5",
            input_tokens=20_000,
            output_tokens=1_000,
            cache_read_tokens=18_000,
        )
    )
    await call_llm(ctx, "composer", MESSAGES, "smart")
    row = usage_rows(db)[0]
    assert (row.input_tokens, row.cache_creation_input_tokens, row.cache_read_input_tokens) == (
        20_000,
        0,
        18_000,
    )
    # (2000×2 + 18000×0.1 + 1000×10) / 1e6 USD × 1450 = 22.9 → 23원 (캐시 없이면 72원)
    assert row.cost_krw == 23


def test_sonnet_smart_and_compose_override() -> None:
    sonnet = make_settings(llm_model_smart="claude-sonnet-5-5")
    assert sonnet.model_for("smart") == "claude-sonnet-5-5"
    assert sonnet.model_for("smart", block="composer") == "claude-sonnet-5-5"
    compose_only = make_settings(llm_model_compose=" claude-sonnet-5-5 ")
    assert compose_only.model_for("smart", block="composer") == "claude-sonnet-5-5"
    assert compose_only.model_for("smart", block="editor") == "claude-opus-5-5"
    assert compose_only.model_for("smart") == "claude-opus-5-5"
    assert make_settings(llm_model_compose="  ").model_for("smart", block="composer") == (
        "claude-opus-5-5"
    )


async def test_compose_model_env_is_used_by_call_llm(
    ctx: Ctx, provider: FakeProvider, use_settings: Callable[..., LLMSettings]
) -> None:
    use_settings(anthropic_api_key="k", llm_model_compose="claude-sonnet-5-5")
    provider.results += [result("a"), result("b")]
    await call_llm(ctx, "composer", MESSAGES, "smart")
    await call_llm(ctx, "editor", MESSAGES, "smart")
    assert [r.model for r in provider.requests] == ["claude-sonnet-5-5", "claude-opus-5-5"]
