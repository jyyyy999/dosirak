"""ledger_ai 테스트 공용 픽스처. 실제 LLM·네트워크는 쓰지 않고 가짜 llm_fn을 넣는다."""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.engine.block import RunContext
from app.llm import LLMContext, LLMMessage, LLMUnavailable, ModelTier
from app.models import User

NOW = datetime(2026, 12, 1, 3, 0, tzinfo=UTC)  # 한국 시간 2026-12-01 12:00


class FakeLLM:
    """call_llm 대역. responder가 응답(스키마 인스턴스)을 만들고 호출은 calls에 쌓인다."""

    def __init__(self, responder: Callable[[list[LLMMessage]], BaseModel] | None = None) -> None:
        self.responder = responder
        self.calls: list[dict[str, Any]] = []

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
                "block": block,
                "messages": messages,
                "tier": model_tier,
                "schema": response_schema,
                "user_id": ctx.user_id,
            }
        )
        if self.responder is None:
            raise LLMUnavailable("테스트: LLM 없음")
        return self.responder(messages)


@pytest.fixture
def user(db: Session) -> User:
    row = User(device_token="a" * 64)
    db.add(row)
    db.flush()
    return row


@pytest.fixture
def other_user(db: Session) -> User:
    row = User(device_token="b" * 64)
    db.add(row)
    db.flush()
    return row


@pytest.fixture
def make_ctx(db: Session, user: User) -> Callable[..., RunContext]:
    def build(llm: FakeLLM | None = None, *, user_id: int | None = None) -> RunContext:
        ctx = RunContext(user_id=user_id or user.id, db=db, agent_id=None, now=NOW)
        ctx.llm_fn = llm or FakeLLM()  # 기본은 LLM 없음(LLMUnavailable). 실제 호출 방지.
        return ctx

    return build
