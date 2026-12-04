"""쉬운 반찬 설정 화면용 API: 문장 빈칸, 앞으로 일어날 일 미리보기, 시험 발송."""

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import ValidationError
from sqlalchemy import select

from app.deps import CurrentUser, DbSession
from app.editor.service import shared_specs
from app.engine.block import AgentConfig
from app.friendly.sentence import Sentence, build_sentence
from app.models import Agent, AgentVersion
from app.records.spec import CollectionSpec

router = APIRouter(prefix="/agents", tags=["friendly"])
_NOT_FOUND = "반찬을 찾을 수 없어요."


def owned_agent(db: DbSession, user_id: int, agent_id: int) -> tuple[Agent, dict[str, Any]]:
    """사용자의 반찬과 현재 설정. 남의 반찬이거나 없으면 404."""
    row = db.execute(
        select(Agent, AgentVersion.config_json)
        .join(
            AgentVersion,
            (AgentVersion.agent_id == Agent.id) & (AgentVersion.id == Agent.current_version_id),
        )
        .where(Agent.id == agent_id, Agent.user_id == user_id)
    ).one_or_none()
    if row is None:
        raise HTTPException(404, _NOT_FOUND)
    return row[0], row[1]


def fridge(db: DbSession, agent: Agent, config: AgentConfig) -> dict[str, CollectionSpec]:
    """이 반찬이 쓸 수 있는 냉장고: 다른 반찬의 냉장고 + 이 설정의 냉장고."""
    return {
        **shared_specs(db, user_id=agent.user_id, exclude_agent_id=agent.id),
        **{c.key: c for c in config.collections},
    }


@router.get("/{agent_id}/sentence", response_model=Sentence, response_model_exclude_none=True)
def get_sentence(agent_id: int, user: CurrentUser, db: DbSession) -> Sentence:
    agent, raw = owned_agent(db, user.id, agent_id)
    try:
        config = AgentConfig.model_validate(raw)
    except ValidationError:
        raise HTTPException(
            422, "저장된 설정을 읽을 수 없어요. 재료로 자세히 보기에서 고쳐 주세요."
        ) from None
    return build_sentence(config, fridge(db, agent, config))
