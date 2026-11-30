"""설정 편집·버전·롤백(W2). 수정안 → diff 미리보기 → 사용자 확인 → 새 버전 저장."""

from fastapi import APIRouter

from app.deps import CurrentUser, DbSession
from app.routers._common import NOT_IMPLEMENTED_RESPONSE, not_implemented
from app.schemas.agents import (
    AgentVersionOut,
    EditConfirmRequest,
    EditProposal,
    EditProposeRequest,
    RollbackRequest,
)

router = APIRouter(prefix="/agents", tags=["agent-edit"], responses=NOT_IMPLEMENTED_RESPONSE)


@router.post("/{agent_id}/edit/propose", response_model=EditProposal)
async def propose_edit(
    agent_id: int, body: EditProposeRequest, user: CurrentUser, db: DbSession
) -> EditProposal:
    """자연어 요청으로 설정 수정안과 diff를 만든다. 저장하지 않는다."""
    not_implemented("W2")


@router.post("/{agent_id}/edit/confirm", response_model=AgentVersionOut)
def confirm_edit(
    agent_id: int, body: EditConfirmRequest, user: CurrentUser, db: DbSession
) -> AgentVersionOut:
    """수정안을 strict 검증 후 새 버전으로 저장한다. 기준 버전이 현재와 다르면 409."""
    not_implemented("W2")


@router.get("/{agent_id}/versions", response_model=list[AgentVersionOut])
def list_versions(agent_id: int, user: CurrentUser, db: DbSession) -> list[AgentVersionOut]:
    """버전 목록(version 내림차순)."""
    not_implemented("W2")


@router.post("/{agent_id}/rollback", response_model=AgentVersionOut)
def rollback(
    agent_id: int, body: RollbackRequest, user: CurrentUser, db: DbSession
) -> AgentVersionOut:
    """대상 버전 설정을 복사한 새 버전을 만들고 현재 버전으로 지정한다."""
    not_implemented("W2")
