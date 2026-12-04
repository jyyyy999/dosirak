"""call_llm 구현. 시그니처와 문서는 app/llm/__init__.py(W0 계약)에 있다.

흐름: 설정 읽기 → 키 확인 → 프로바이더 호출 → LLMUsage 기록 → (스키마가 있으면) Pydantic 검증.
검증 실패는 오류 내용을 붙여 1회 재요청하고, 그래도 실패하면 LLMUnavailable.
"""

import json
import logging

from pydantic import BaseModel, ValidationError

from app.config import get_settings
from app.llm import LLMContext, LLMMessage, LLMUnavailable, ModelTier
from app.llm.pricing import load_price_table
from app.llm.providers import (
    AnthropicProvider,
    LLMProvider,
    OpenAIProvider,
    ProviderError,
    ProviderRequest,
    ProviderResult,
)
from app.llm.settings import LLMSettings, get_llm_settings
from app.llm.usage import check_daily_limit, record_usage

logger = logging.getLogger(__name__)

# 스키마 검증 실패 시 추가로 요청하는 횟수.
SCHEMA_RETRIES = 1
_MAX_ERROR_CHARS = 2000

RETRY_INSTRUCTION = (
    "직전 응답이 요구한 JSON 스키마에 맞지 않았습니다.\n"
    "검증 오류:\n{errors}\n\n"
    "같은 요청에 대해 스키마에 맞는 JSON만 다시 출력하세요."
)


def load_settings() -> LLMSettings:
    try:
        return get_llm_settings()
    except ValidationError as exc:
        raise LLMUnavailable(f"LLM 설정이 잘못되었습니다: {exc}") from exc


def get_provider(settings: LLMSettings) -> LLMProvider:
    """설정의 프로바이더 어댑터. 키가 없으면 LLMUnavailable."""
    api_key = settings.api_key()
    if api_key is None:
        env_name = "ANTHROPIC_API_KEY" if settings.llm_provider == "anthropic" else "OPENAI_API_KEY"
        raise LLMUnavailable(f"{env_name}가 설정되지 않았습니다.")
    if settings.llm_provider == "anthropic":
        return AnthropicProvider(api_key=api_key, timeout=settings.llm_timeout_seconds)
    return OpenAIProvider(api_key=api_key, timeout=settings.llm_timeout_seconds)


def _cost_krw(model: str, result: ProviderResult) -> int:
    cost = load_price_table().cost_krw(
        model,
        result.input_tokens,
        result.output_tokens,
        cache_creation_tokens=result.cache_creation_tokens,
        cache_read_tokens=result.cache_read_tokens,
    )
    if cost is None:
        logger.warning("pricing.toml에 단가가 없는 모델입니다(비용 0으로 기록): %s", model)
        return 0
    return cost


def _record(
    ctx: LLMContext, block: str, result: ProviderResult, *, priced_model: str | None
) -> None:
    model = result.model
    if priced_model is not None and load_price_table().find(model) is None:
        model = priced_model
    cost = _cost_krw(model, result)
    if priced_model is not None and (result.input_tokens or result.output_tokens):
        cost = max(1, cost)
    record_usage(
        ctx.db,
        user_id=ctx.user_id,
        agent_id=ctx.agent_id,
        block=block,
        model=result.model,
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
        cost_krw=cost,
        cache_creation_input_tokens=result.cache_creation_tokens,
        cache_read_input_tokens=result.cache_read_tokens,
    )


def _format_errors(exc: ValidationError) -> str:
    lines = [
        f"- {'.'.join(str(loc) for loc in error['loc']) or '(전체)'}: {error['msg']}"
        for error in exc.errors(include_url=False)
    ]
    return "\n".join(lines)[:_MAX_ERROR_CHARS]


async def call_llm_impl(
    ctx: LLMContext,
    block: str,
    messages: list[LLMMessage],
    model_tier: ModelTier,
    response_schema: type[BaseModel] | None = None,
) -> str | BaseModel:
    settings = load_settings()
    model = settings.model_for(model_tier, block=block)
    production = get_settings().app_env == "production"
    if production and load_price_table().find(model) is None:
        raise LLMUnavailable("AI 모델의 비용 설정을 확인해 주세요.")
    provider = get_provider(settings)

    attempt_messages = list(messages)
    last_error: ValidationError | None = None
    for _attempt in range(1 + (SCHEMA_RETRIES if response_schema is not None else 0)):
        request = ProviderRequest(
            model=model,
            messages=attempt_messages,
            response_schema=response_schema,
            max_output_tokens=settings.llm_max_output_tokens,
        )
        check_daily_limit(ctx.db, ctx.user_id)
        try:
            result = await provider.complete(request)
        except ProviderError as exc:
            raise LLMUnavailable(f"LLM 호출에 실패했습니다({provider.name}): {exc}") from exc
        _record(ctx, block, result, priced_model=model if production else None)
        if result.finish == "refused":
            raise LLMUnavailable("LLM이 요청을 거절했습니다.")
        if result.finish == "truncated":
            logger.warning("LLM 응답이 최대 토큰에서 잘렸습니다(block=%s, model=%s)", block, model)

        if response_schema is None:
            return result.text
        try:
            return response_schema.model_validate_json(result.text)
        except ValidationError as exc:
            last_error = exc
            logger.info("LLM 응답 스키마 검증 실패(block=%s): %s", block, exc)
            attempt_messages = [
                *messages,
                {"role": "assistant", "content": result.text or "(빈 응답)"},
                {"role": "user", "content": RETRY_INSTRUCTION.format(errors=_format_errors(exc))},
            ]

    assert response_schema is not None and last_error is not None
    raise LLMUnavailable(
        f"LLM 응답이 {response_schema.__name__} 스키마에 맞지 않습니다: "
        + json.dumps(last_error.errors(include_url=False), ensure_ascii=False, default=str)[
            :_MAX_ERROR_CHARS
        ]
    ) from last_error
