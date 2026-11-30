"""편집기 테스트 도우미: 가짜 LLM·시계, 패치 연산 만들기, API 호출 도우미."""

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.editor.schemas import LLMEditResponse, LLMPatchOperation
from app.llm import LLMContext, LLMMessage, ModelTier

_NO_VALUE: Any = object()


class FakeClock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 1, 3, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: float) -> None:
        self.now += timedelta(**kwargs)


@dataclass
class FakeLLM:
    """편집기용 가짜 call_llm. 넣어 둔 응답을 순서대로 돌려주고 호출을 기록한다."""

    responses: list[Any] = field(default_factory=list)
    calls: list[dict[str, Any]] = field(default_factory=list)

    def queue(self, *responses: Any) -> None:
        self.responses.extend(responses)

    async def __call__(
        self,
        ctx: LLMContext,
        block: str,
        messages: list[LLMMessage],
        model_tier: ModelTier,
        response_schema: type[BaseModel] | None = None,
    ) -> Any:
        self.calls.append(
            {
                "ctx": ctx,
                "block": block,
                "messages": messages,
                "model_tier": model_tier,
                "response_schema": response_schema,
            }
        )
        if not self.responses:
            raise AssertionError("예상하지 못한 LLM 호출")
        item = self.responses.pop(0)
        if callable(item):
            item = item(ctx)
        if isinstance(item, Exception):
            raise item
        return item


def op(
    kind: str, path: str, value: Any = _NO_VALUE, from_path: str | None = None
) -> LLMPatchOperation:
    return LLMPatchOperation(
        op=kind,  # type: ignore[arg-type]
        path=path,
        from_path=from_path,
        value_json=None if value is _NO_VALUE else json.dumps(value, ensure_ascii=False),
    )


def llm_response(*ops: LLMPatchOperation, unsupported: tuple[str, ...] = ()) -> LLMEditResponse:
    return LLMEditResponse(patch=list(ops), unsupported=list(unsupported))


def create_agent(
    client: TestClient, headers: dict[str, str], template: str = "ledger"
) -> dict[str, Any]:
    response = client.post("/agents", json={"template_key": template}, headers=headers)
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def new_user_headers(client: TestClient) -> dict[str, str]:
    response = client.post("/auth/device")
    assert response.status_code == 201
    return {"Authorization": f"Bearer {response.json()['token']}"}
