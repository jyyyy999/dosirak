"""반찬 목록(GET /agents)의 한 줄 문장과 조건 요약. 목록 전체를 쿼리 두 번으로 계산한다."""

import logging
from collections.abc import Iterable
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine.block import AgentConfig
from app.friendly.sentence import build_sentence, condition_text, plain_text
from app.models import Agent, AgentVersion, Collection
from app.records.service import load_spec
from app.records.spec import CollectionSpec

logger = logging.getLogger(__name__)

type Summary = tuple[str | None, str | None]


def agent_summaries(db: Session, user_id: int, agents: Iterable[Agent]) -> dict[int, Summary]:
    """반찬 id → (문장, 조건 요약). 설정을 읽지 못한 반찬은 (None, None).

    문장은 GET /agents/{id}/sentence의 문장을 글로 바꾼 것과 같다(냉장고 = 다른 반찬의 컬렉션 +
    자기 설정의 컬렉션).
    """
    ids = [agent.id for agent in agents]
    if not ids:
        return {}
    configs: dict[int, dict[str, Any]] = {
        aid: raw
        for aid, raw in db.execute(
            select(AgentVersion.agent_id, AgentVersion.config_json)
            .join(Agent, Agent.current_version_id == AgentVersion.id)
            .where(Agent.user_id == user_id, Agent.id.in_(ids), AgentVersion.agent_id == Agent.id)
        )
    }
    shared_rows: list[tuple[int, str, CollectionSpec]] = []
    for row in db.scalars(
        select(Collection)
        .where(
            Collection.user_id == user_id,
            Collection.archived.is_(False),
            Collection.agent_id.is_not(None),
        )
        .order_by(Collection.id)
    ):
        try:
            shared_rows.append((row.agent_id or 0, row.key, load_spec(row)))
        except Exception:
            logger.warning("컬렉션 스키마를 읽지 못했습니다. (collection=%s)", row.id)
    result: dict[int, Summary] = {}
    for aid in ids:
        raw = configs.get(aid)
        if raw is None:
            result[aid] = (None, None)
            continue
        fridge: dict[str, CollectionSpec] = {}
        for owner, key, spec in shared_rows:
            if owner != aid:
                fridge.setdefault(key, spec)
        try:
            config = AgentConfig.model_validate(raw)
            fridge.update({c.key: c for c in config.collections})
            sentence = plain_text(build_sentence(config, fridge).parts, fridge)
            result[aid] = (sentence or None, condition_text(config, fridge))
        except Exception:
            logger.warning("반찬 문장을 만들지 못했습니다. (agent=%s)", aid, exc_info=True)
            result[aid] = (None, None)
    return result
