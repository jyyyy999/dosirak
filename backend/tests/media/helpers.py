"""media·integrations 블록 테스트 도우미: 템플릿 컬렉션이 동기화된 RunContext, 가짜 LLM."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.blocks import load_blocks
from app.engine.block import RunContext, validate_agent_config
from app.llm import LLMContext, LLMMessage, LLMUnavailable, ModelTier
from app.models import Agent, User
from app.records.service import sync_collections
from app.templates import load_template

# 2026-12-02(수) 10:05 서울 = 01:05 UTC
NOW = datetime(2026, 12, 2, 1, 5, tzinfo=UTC)


@dataclass
class ScriptedLLM:
    """프롬프트를 보고 답을 고르는 가짜 call_llm. reply(system, user)가 문자열을 돌려준다."""

    reply: Callable[[str, str], str | Exception]
    calls: list[dict[str, Any]] = field(default_factory=list)

    async def __call__(
        self,
        ctx: LLMContext,
        block: str,
        messages: list[LLMMessage],
        model_tier: ModelTier,
        response_schema: type[BaseModel] | None = None,
    ) -> Any:
        system = str(messages[0]["content"])
        user = str(messages[-1]["content"])
        self.calls.append({"block": block, "system": system, "user": user, "tier": model_tier})
        answer = self.reply(system, user)
        if isinstance(answer, Exception):
            raise answer
        return answer


def unavailable(_system: str, _user: str) -> Exception:
    return LLMUnavailable("키 없음")


def template_ctx(
    db: Session, template: str, *, now: datetime = NOW, llm: Any = None, **edits: Any
) -> RunContext:
    """템플릿 설정(필요하면 collections 수정)으로 에이전트를 만들고 컬렉션을 동기화한 ctx."""
    load_blocks()
    raw = load_template(template)
    raw.update(edits)
    config = validate_agent_config(raw)
    user = User(device_token=f"{template}-{len(db.info)}-{id(raw)}"[:64])
    db.add(user)
    db.flush()
    agent = Agent(user_id=user.id, name=config.name, template_key=template)
    db.add(agent)
    db.flush()
    sync_collections(db, user_id=user.id, agent_id=agent.id, collections=config.collections)
    db.commit()
    if llm is None:
        return RunContext(user.id, db, agent.id, now)
    return RunContext(user.id, db, agent.id, now, llm_fn=llm)
