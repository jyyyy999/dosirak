"""프로바이더 어댑터: SDK 요청 형식과 응답 해석. 가짜 SDK 클라이언트라 네트워크를 타지 않는다."""

from types import SimpleNamespace
from typing import Any

import anthropic
import httpx2
import openai
import pytest
from pydantic import BaseModel

from app.llm import LLMMessage
from app.llm.providers import (
    ANTHROPIC_FALLBACK_BETA,
    AnthropicProvider,
    OpenAIProvider,
    ProviderError,
    ProviderRequest,
)

MESSAGES: list[LLMMessage] = [
    {"role": "system", "content": "규칙 1"},
    {"role": "system", "content": [{"type": "text", "text": "규칙 2"}]},
    {
        "role": "user",
        "content": [
            {"type": "text", "text": "이 영수증 읽어줘"},
            {"type": "image", "media_type": "image/png", "data": "QUJD"},
        ],
    },
    {"role": "assistant", "content": "직전 답"},
    {"role": "user", "content": "다시"},
]


class Receipt(BaseModel):
    merchant: str
    amount: int


def request(schema: type[BaseModel] | None = Receipt) -> ProviderRequest:
    return ProviderRequest(
        model="model-x", messages=MESSAGES, response_schema=schema, max_output_tokens=16000
    )


class FakeClient:
    """`async with` + `client.<path>.create(**kwargs)` 모양만 흉내 낸다."""

    def __init__(self, path: str, response: Any = None, error: Exception | None = None) -> None:
        self.kwargs: dict[str, Any] = {}
        self._response = response
        self._error = error
        head, tail = path.split(".", 1)
        node: Any = SimpleNamespace(create=self._create)
        for part in reversed(tail.split(".")):
            node = SimpleNamespace(**{part: node})
        setattr(self, head, node)

    async def __aenter__(self) -> "FakeClient":
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def _create(self, **kwargs: Any) -> Any:
        self.kwargs = kwargs
        if self._error is not None:
            raise self._error
        return self._response


# --- Anthropic ---------------------------------------------------------------


def anthropic_response(stop_reason: str = "end_turn", model: str = "model-x") -> Any:
    return SimpleNamespace(
        content=[
            SimpleNamespace(type="thinking", thinking=""),
            SimpleNamespace(type="text", text='{"merchant": "스타벅스", '),
            SimpleNamespace(type="text", text='"amount": 4500}'),
        ],
        usage=SimpleNamespace(
            input_tokens=100,
            output_tokens=20,
            cache_creation_input_tokens=None,
            cache_read_input_tokens=5,
        ),
        stop_reason=stop_reason,
        model=model,
    )


async def test_anthropic_request_format_and_result() -> None:
    client = FakeClient("beta.messages", anthropic_response(model="claude-opus-4-8"))
    provider = AnthropicProvider(api_key="k", timeout=10, client_factory=lambda: client)

    result = await provider.complete(request())

    kwargs = client.kwargs
    assert kwargs["model"] == "model-x"
    assert kwargs["max_tokens"] == 16000
    assert kwargs["system"] == "규칙 1\n\n규칙 2"
    assert kwargs["betas"] == [ANTHROPIC_FALLBACK_BETA]
    assert kwargs["fallbacks"] == "default"
    assert "tool_choice" not in kwargs and "temperature" not in kwargs
    assert kwargs["messages"] == [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "이 영수증 읽어줘"},
                {
                    "type": "image",
                    "source": {"type": "base64", "media_type": "image/png", "data": "QUJD"},
                },
            ],
        },
        {"role": "assistant", "content": "직전 답"},
        {"role": "user", "content": "다시"},
    ]
    output_format = kwargs["output_config"]["format"]
    assert output_format["type"] == "json_schema"
    assert output_format["schema"]["additionalProperties"] is False
    assert set(output_format["schema"]["properties"]) == {"merchant", "amount"}

    assert result.text == '{"merchant": "스타벅스", "amount": 4500}'
    assert result.model == "claude-opus-4-8"  # 대체 모델이 답하면 그 모델로 단가를 찾는다.
    assert (result.input_tokens, result.output_tokens, result.finish) == (105, 20, "ok")


async def test_anthropic_text_request_has_no_output_config() -> None:
    client = FakeClient("beta.messages", anthropic_response())
    provider = AnthropicProvider(api_key="k", timeout=10, client_factory=lambda: client)
    await provider.complete(request(schema=None))
    assert "output_config" not in client.kwargs


@pytest.mark.parametrize(
    ("stop_reason", "finish"), [("refusal", "refused"), ("max_tokens", "truncated")]
)
async def test_anthropic_stop_reasons(stop_reason: str, finish: str) -> None:
    client = FakeClient("beta.messages", anthropic_response(stop_reason=stop_reason))
    provider = AnthropicProvider(api_key="k", timeout=10, client_factory=lambda: client)
    assert (await provider.complete(request())).finish == finish


async def test_anthropic_sdk_error_becomes_provider_error() -> None:
    error = anthropic.APIConnectionError(
        request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    )
    client = FakeClient("beta.messages", error=error)
    provider = AnthropicProvider(api_key="k", timeout=10, client_factory=lambda: client)
    with pytest.raises(ProviderError, match="APIConnectionError"):
        await provider.complete(request())


# --- OpenAI ------------------------------------------------------------------


def openai_response(
    content: str | None = '{"merchant": "스타벅스", "amount": 4500}',
    finish_reason: str = "stop",
    refusal: str | None = None,
) -> Any:
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=content, refusal=refusal),
                finish_reason=finish_reason,
            )
        ],
        usage=SimpleNamespace(prompt_tokens=300, completion_tokens=40),
        model="gpt-5.5-2026-08-01",
    )


async def test_openai_request_format_and_result() -> None:
    client = FakeClient("chat.completions", openai_response())
    provider = OpenAIProvider(api_key="k", timeout=10, client_factory=lambda: client)

    result = await provider.complete(request())

    kwargs = client.kwargs
    assert kwargs["model"] == "model-x"
    assert kwargs["max_completion_tokens"] == 16000
    assert kwargs["messages"] == [
        {"role": "system", "content": "규칙 1"},
        {"role": "system", "content": "규칙 2"},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "이 영수증 읽어줘"},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64,QUJD"}},
            ],
        },
        {"role": "assistant", "content": "직전 답"},
        {"role": "user", "content": "다시"},
    ]
    response_format = kwargs["response_format"]
    assert response_format["type"] == "json_schema"
    json_schema = response_format["json_schema"]
    assert json_schema["name"] == "Receipt"
    assert json_schema["strict"] is True
    assert json_schema["schema"]["additionalProperties"] is False
    assert sorted(json_schema["schema"]["required"]) == ["amount", "merchant"]

    assert result.text == '{"merchant": "스타벅스", "amount": 4500}'
    assert (result.model, result.input_tokens, result.output_tokens) == (
        "gpt-5.5-2026-08-01",
        300,
        40,
    )
    assert result.finish == "ok"


@pytest.mark.parametrize(
    ("response", "finish"),
    [
        (openai_response(finish_reason="length"), "truncated"),
        (openai_response(content=None, refusal="거절합니다"), "refused"),
        (openai_response(finish_reason="content_filter"), "refused"),
    ],
)
async def test_openai_finish_reasons(response: Any, finish: str) -> None:
    client = FakeClient("chat.completions", response)
    provider = OpenAIProvider(api_key="k", timeout=10, client_factory=lambda: client)
    assert (await provider.complete(request(schema=None))).finish == finish
    assert "response_format" not in client.kwargs


async def test_openai_sdk_error_becomes_provider_error() -> None:
    error = openai.APIConnectionError(
        request=httpx2.Request("POST", "https://api.openai.com/v1/chat/completions")
    )
    client = FakeClient("chat.completions", error=error)
    provider = OpenAIProvider(api_key="k", timeout=10, client_factory=lambda: client)
    with pytest.raises(ProviderError, match="APIConnectionError"):
        await provider.complete(request())


# --- 프롬프트 캐시 지시 ----------------------------------------------------------


async def test_anthropic_cache_prefix_marks_fixed_system_part() -> None:
    usage = SimpleNamespace(
        input_tokens=300,
        output_tokens=20,
        cache_creation_input_tokens=0,
        cache_read_input_tokens=9000,
    )
    client = FakeClient(
        "beta.messages", SimpleNamespace(**{**vars(anthropic_response()), "usage": usage})
    )
    provider = AnthropicProvider(api_key="k", timeout=10, client_factory=lambda: client)
    messages: list[LLMMessage] = [
        {"role": "system", "content": "고정 규칙\n가변 냉장고", "cache_prefix": len("고정 규칙\n")},
        {"role": "system", "content": "추가"},
        {"role": "user", "content": "요청"},
    ]
    result = await provider.complete(
        ProviderRequest(
            model="model-x", messages=messages, response_schema=None, max_output_tokens=100
        )
    )
    assert client.kwargs["system"] == [
        {"type": "text", "text": "고정 규칙\n", "cache_control": {"type": "ephemeral"}},
        {"type": "text", "text": "가변 냉장고\n\n"},
        {"type": "text", "text": "추가"},
    ]
    assert client.kwargs["messages"] == [{"role": "user", "content": "요청"}]
    # input_tokens는 전체 입력, 캐시 쓰기·읽기는 따로 남는다.
    assert (result.input_tokens, result.cache_creation_tokens, result.cache_read_tokens) == (
        9300,
        0,
        9000,
    )


async def test_anthropic_cache_prefix_on_user_message_and_whole_message() -> None:
    client = FakeClient("beta.messages", anthropic_response())
    provider = AnthropicProvider(api_key="k", timeout=10, client_factory=lambda: client)
    messages: list[LLMMessage] = [
        {"role": "system", "content": "규칙", "cache_prefix": len("규칙")},
        {"role": "user", "content": "긴 문서", "cache_prefix": 100},
    ]
    await provider.complete(
        ProviderRequest(
            model="model-x", messages=messages, response_schema=None, max_output_tokens=100
        )
    )
    # 경계가 메시지 끝이거나 넘으면 메시지 전체를 캐시하고, 빈 text 블록은 만들지 않는다.
    assert client.kwargs["system"] == [
        {"type": "text", "text": "규칙", "cache_control": {"type": "ephemeral"}}
    ]
    assert client.kwargs["messages"] == [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "긴 문서", "cache_control": {"type": "ephemeral"}}
            ],
        }
    ]


async def test_anthropic_without_cache_prefix_keeps_string_system() -> None:
    client = FakeClient("beta.messages", anthropic_response())
    provider = AnthropicProvider(api_key="k", timeout=10, client_factory=lambda: client)
    messages: list[LLMMessage] = [
        {"role": "system", "content": "규칙", "cache_prefix": 0},
        {"role": "user", "content": "요청"},
    ]
    await provider.complete(
        ProviderRequest(
            model="model-x", messages=messages, response_schema=None, max_output_tokens=100
        )
    )
    assert client.kwargs["system"] == "규칙"
    assert "cache_control" not in str(client.kwargs["messages"])


async def test_openai_ignores_cache_prefix() -> None:
    client = FakeClient("chat.completions", openai_response())
    provider = OpenAIProvider(api_key="k", timeout=10, client_factory=lambda: client)
    messages: list[LLMMessage] = [
        {"role": "system", "content": "규칙", "cache_prefix": 2},
        {"role": "user", "content": "요청"},
    ]
    await provider.complete(
        ProviderRequest(
            model="gpt-5.5", messages=messages, response_schema=None, max_output_tokens=100
        )
    )
    assert client.kwargs["messages"] == [
        {"role": "system", "content": "규칙"},
        {"role": "user", "content": "요청"},
    ]
