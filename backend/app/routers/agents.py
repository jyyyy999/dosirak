"""사용자별 에이전트 관리."""

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.deps import CurrentUser, DbSession
from app.editor import service as editor_service
from app.engine import reschedule_agent
from app.friendly.summary import agent_summaries
from app.models import Agent, AgentVersion
from app.schemas.agents import AgentCreate, AgentDetail, AgentListItem, AgentOut, AgentUpdate

router = APIRouter(prefix="/agents", tags=["agents"])


def _owned_agent(db: DbSession, user_id: int, agent_id: int) -> Agent:
    agent = db.scalar(select(Agent).where(Agent.user_id == user_id, Agent.id == agent_id))
    if agent is None:
        raise HTTPException(404, "에이전트를 찾을 수 없습니다.")
    return agent


@router.get("", response_model=list[AgentListItem])
def list_agents(user: CurrentUser, db: DbSession) -> list[AgentListItem]:
    agents = list(
        db.scalars(select(Agent).where(Agent.user_id == user.id).order_by(Agent.id.desc()))
    )
    summaries = agent_summaries(db, user.id, agents)
    return [
        AgentListItem(
            **AgentOut.model_validate(agent).model_dump(),
            summary=summaries.get(agent.id, (None, None))[0],
            condition_summary=summaries.get(agent.id, (None, None))[1],
        )
        for agent in agents
    ]


@router.post("", response_model=AgentDetail, status_code=status.HTTP_201_CREATED)
async def create_agent(body: AgentCreate, user: CurrentUser, db: DbSession) -> AgentDetail:
    try:
        return await editor_service.create_agent(db, user_id=user.id, body=body)
    except editor_service.EditorError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None


@router.get("/{agent_id}", response_model=AgentDetail)
def get_agent(agent_id: int, user: CurrentUser, db: DbSession) -> AgentDetail:
    row = db.execute(
        select(Agent, AgentVersion)
        .outerjoin(
            AgentVersion,
            (AgentVersion.agent_id == Agent.id) & (AgentVersion.id == Agent.current_version_id),
        )
        .where(Agent.id == agent_id, Agent.user_id == user.id)
    ).one_or_none()
    if row is None:
        raise HTTPException(404, "에이전트를 찾을 수 없습니다.")
    agent, version = row
    return AgentDetail(
        **AgentOut.model_validate(agent).model_dump(),
        current_version=version.version if version else None,
        config=version.config_json if version else None,
    )


@router.patch("/{agent_id}", response_model=AgentOut)
async def update_agent(agent_id: int, body: AgentUpdate, user: CurrentUser, db: DbSession) -> Agent:
    agent = _owned_agent(db, user.id, agent_id)
    changed = body.enabled is not None and body.enabled != agent.enabled
    for key, value in body.model_dump(exclude_unset=True).items():
        if value is None:
            raise HTTPException(422, "이름과 활성 상태는 비워 둘 수 없습니다.")
        setattr(agent, key, value)
    db.commit()
    if changed:
        reschedule_agent(agent_id)
    return agent


@router.delete("/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_agent(agent_id: int, user: CurrentUser, db: DbSession) -> None:
    db.delete(_owned_agent(db, user.id, agent_id))
    db.commit()
    reschedule_agent(agent_id)
