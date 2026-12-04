"""프로바이더 어댑터. 공식 SDK(anthropic, openai)는 이 파일에서만 호출한다.

블록·편집기는 이 파일을 직접 쓰지 않고 app.llm.call_llm()을 거친다(AGENTS.md).

- 프로바이더 중립 LLMMessage → 각 SDK 메시지 형식으로 변환
- response_schema가 있으면 구조화 출력으로 JSON을 강제한다
  - Anthropic: output_config.format(json_schema). 스키마는 SDK의 transform_schema로 변환.
    최신 모델(Opus 5.5·Sonnet 5.5)은 강제 tool_choice를 거부하므로 도구 호출 대신 이것을 쓴다.
  - OpenAI: response_format(json_schema, strict). 스키마는 SDK의 strict 변환을 쓴다.
- 메시지의 cache_prefix(캐시 지시)는 Anthropic에서 그 경계에 cache_control(5분)을 둔다.
  OpenAI는 긴 접두사를 자동 캐시하므로 따로 보내지 않는다.
- 결과 검증(Pydantic)과 재시도, 사용량 기록은 service.py가 한다.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal, Protocol

import anthropic
import openai
from pydantic import BaseModel

from app.llm import ImagePart, LLMMessage, TextPart

logger = logging.getLogger(__name__)

# 거절(stop_reason=refusal) 시 서버가 같은 요청을 대체 모델로 다시 돌린다.
# "default"는 모델별 서버 기본 구성이고, 지원하지 않는 모델에서는 요청 모델만 쓴다.
ANTHROPIC_FALLBACK_BETA = "server-side-fallback-2026-07-01"

FinishReason = Literal["ok", "refused", "truncated"]


class ProviderError(Exception):
    """프로바이더 호출 실패(네트워크, 인증, 429·5xx 재시도 소진, 잘못된 요청 등)."""


@dataclass(frozen=True)
class ProviderRequest:
    model: str
    messages: list[LLMMessage]
    response_schema: type[BaseModel] | None
    max_output_tokens: int


@dataclass(frozen=True)
class ProviderResult:
    text: str  # 응답 텍스트. 구조화 출력이면 JSON 문자열
    model: str  # 실제로 응답한 모델(단가 조회용). 대체 모델이 답했으면 그 이름
    input_tokens: int  # 전체 입력(캐시 쓰기·읽기 포함)
    output_tokens: int
    finish: FinishReason = "ok"
    cache_creation_tokens: int = 0  # input_tokens 중 캐시에 쓴 토큰
    cache_read_tokens: int = 0  # input_tokens 중 캐시에서 읽은 토큰


class LLMProvider(Protocol):
    name: str

    async def complete(self, request: ProviderRequest) -> ProviderResult: ...


def _text_of(content: str | list[TextPart | ImagePart]) -> str:
    if isinstance(content, str):
        return content
    return "\n".join(part["text"] for part in content if part["type"] == "text")


# ---------------------------------------------------------------------------
# Anthropic
# ---------------------------------------------------------------------------


CACHE_CONTROL: dict[str, str] = {"type": "ephemeral"}  # 5분 TTL


def _cache_split(message: LLMMessage) -> tuple[str, str] | None:
    """캐시 지시가 있는 문자열 메시지를 (캐시할 앞부분, 나머지)로 나눈다. 없으면 None."""
    content = message["content"]
    prefix = message.get("cache_prefix") or 0
    if prefix <= 0 or not isinstance(content, str):
        return None
    return content[:prefix], content[prefix:]


def _text_blocks(head: str, tail: str) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    if head:
        blocks.append({"type": "text", "text": head, "cache_control": dict(CACHE_CONTROL)})
    if tail:
        blocks.append({"type": "text", "text": tail})
    return blocks


def to_anthropic_messages(
    messages: list[LLMMessage],
) -> tuple[str | list[dict[str, Any]] | None, list[dict[str, Any]]]:
    """system 메시지는 최상위 system으로 모으고 나머지는 Messages API 형식으로 바꾼다.

    캐시 지시가 없으면 system은 문자열(이전과 같음), 있으면 cache_control을 단 text 블록 목록이다.
    """
    system_messages: list[LLMMessage] = []
    converted: list[dict[str, Any]] = []
    for message in messages:
        if message["role"] == "system":
            system_messages.append(message)
            continue
        split = _cache_split(message)
        if split is not None:
            converted.append({"role": message["role"], "content": _text_blocks(*split)})
            continue
        content = message["content"]
        if isinstance(content, str):
            converted.append({"role": message["role"], "content": content})
            continue
        blocks: list[dict[str, Any]] = []
        for part in content:
            if part["type"] == "text":
                blocks.append({"type": "text", "text": part["text"]})
            else:
                blocks.append(
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": part["media_type"],
                            "data": part["data"],
                        },
                    }
                )
        converted.append({"role": message["role"], "content": blocks})

    if not any(_cache_split(message) for message in system_messages):
        texts = [_text_of(message["content"]) for message in system_messages]
        return "\n\n".join(text for text in texts if text) or None, converted
    system_blocks: list[dict[str, Any]] = []
    for i, message in enumerate(system_messages):
        sep = "\n\n" if i < len(system_messages) - 1 else ""
        split = _cache_split(message)
        if split is not None:
            system_blocks.extend(_text_blocks(split[0], split[1] + sep))
        elif text := _text_of(message["content"]):
            system_blocks.append({"type": "text", "text": text + sep})
    return system_blocks or None, converted


class AnthropicProvider:
    name = "anthropic"

    def __init__(
        self,
        api_key: str,
        timeout: float,
        client_factory: Callable[[], Any] | None = None,
    ) -> None:
        self._client_factory = client_factory or (
            lambda: anthropic.AsyncAnthropic(api_key=api_key, timeout=timeout)
        )

    async def complete(self, request: ProviderRequest) -> ProviderResult:
        system, messages = to_anthropic_messages(request.messages)
        params: dict[str, Any] = {
            "model": request.model,
            "max_tokens": request.max_output_tokens,
            "messages": messages,
            "betas": [ANTHROPIC_FALLBACK_BETA],
            "fallbacks": "default",
        }
        if system:
            params["system"] = system
        if request.response_schema is not None:
            params["output_config"] = {
                "format": {
                    "type": "json_schema",
                    "schema": anthropic.transform_schema(request.response_schema),
                }
            }
        try:
            async with self._client_factory() as client:
                response = await client.beta.messages.create(**params)
        except anthropic.APIError as exc:
            raise ProviderError(f"{type(exc).__name__}: {exc}") from exc

        # 생각(thinking) 블록은 건너뛰고 text 블록만 모은다.
        text = "".join(block.text for block in response.content if block.type == "text")
        usage = response.usage
        cache_creation = getattr(usage, "cache_creation_input_tokens", None) or 0
        cache_read = getattr(usage, "cache_read_input_tokens", None) or 0
        input_tokens = usage.input_tokens + cache_creation + cache_read
        finish: FinishReason = "ok"
        if response.stop_reason == "refusal":
            finish = "refused"
        elif response.stop_reason == "max_tokens":
            finish = "truncated"
        return ProviderResult(
            text=text,
            model=response.model or request.model,
            input_tokens=input_tokens,
            output_tokens=usage.output_tokens,
            finish=finish,
            cache_creation_tokens=cache_creation,
            cache_read_tokens=cache_read,
        )


# ---------------------------------------------------------------------------
# OpenAI
# ---------------------------------------------------------------------------


def to_openai_messages(messages: list[LLMMessage]) -> list[dict[str, Any]]:
    converted: list[dict[str, Any]] = []
    for message in messages:
        content = message["content"]
        if isinstance(content, str) or message["role"] != "user":
            # system·assistant는 텍스트만 받는다.
            converted.append({"role": message["role"], "content": _text_of(content)})
            continue
        parts: list[dict[str, Any]] = []
        for part in content:
            if part["type"] == "text":
                parts.append({"type": "text", "text": part["text"]})
            else:
                url = f"data:{part['media_type']};base64,{part['data']}"
                parts.append({"type": "image_url", "image_url": {"url": url}})
        converted.append({"role": "user", "content": parts})
    return converted


def openai_strict_schema(schema: type[BaseModel]) -> dict[str, Any]:
    """OpenAI strict 구조화 출력용 JSON Schema(SDK 공개 헬퍼로 변환)."""
    parameters: dict[str, Any] = openai.pydantic_function_tool(schema)["function"]["parameters"]  # type: ignore[assignment]
    return parameters


class OpenAIProvider:
    name = "openai"

    def __init__(
        self,
        api_key: str,
        timeout: float,
        client_factory: Callable[[], Any] | None = None,
    ) -> None:
        self._client_factory = client_factory or (
            lambda: openai.AsyncOpenAI(api_key=api_key, timeout=timeout)
        )

    async def complete(self, request: ProviderRequest) -> ProviderResult:
        params: dict[str, Any] = {
            "model": request.model,
            "messages": to_openai_messages(request.messages),
            "max_completion_tokens": request.max_output_tokens,
        }
        if request.response_schema is not None:
            params["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": request.response_schema.__name__[:64],
                    "schema": openai_strict_schema(request.response_schema),
                    "strict": True,
                },
            }
        try:
            async with self._client_factory() as client:
                response = await client.chat.completions.create(**params)
        except openai.APIError as exc:
            raise ProviderError(f"{type(exc).__name__}: {exc}") from exc

        usage = response.usage
        input_tokens = usage.prompt_tokens if usage else 0
        output_tokens = usage.completion_tokens if usage else 0
        if not response.choices:
            raise ProviderError("응답에 choices가 없습니다.")
        choice = response.choices[0]
        finish: FinishReason = "ok"
        if getattr(choice.message, "refusal", None) or choice.finish_reason == "content_filter":
            finish = "refused"
        elif choice.finish_reason == "length":
            finish = "truncated"
        return ProviderResult(
            text=choice.message.content or "",
            model=response.model or request.model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            finish=finish,
        )
