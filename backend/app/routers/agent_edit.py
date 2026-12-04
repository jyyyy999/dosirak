"""설정 편집·버전·롤백(W2). 수정안 → diff 미리보기 → 사용자 확인 → 새 버전 저장.

요청/응답 스키마는 app.editor.schemas(proposal_id 기반)를 쓴다. W0의 app.schemas.agents에 있는
무상태 confirm 스키마와 다르다(PR "인터페이스 변경 요청" 참고).
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from app import llm
from app.deps import CurrentUser, DbSession
from app.editor import direct, service
from app.editor.proposals import ProposalStore, get_proposal_store
from app.editor.schemas import EditConfirmRequest, EditProposal, RollbackRequest
from app.engine.block import CallLLMFn
from app.friendly.normalize import FriendlyConfigError, expand_friendly
from app.llm.usage import DailyLLMLimitReached
from app.schemas.agents import AgentVersionOut, EditProposeRequest

router = APIRouter(prefix="/agents", tags=["agent-edit"])

_ERRORS = {
    400: {"description": "이미 현재 버전"},
    404: {"description": "에이전트·버전·수정안이 없음"},
    409: {"description": "수정안 기준 버전이 현재 버전과 다름"},
    410: {"description": "수정안 만료(30분)"},
    422: {"description": "수정안·설정 검증 실패"},
    503: {"description": "LLM을 쓸 수 없음(키 없음, 장애)"},
}


def get_llm_fn() -> CallLLMFn:
    """FastAPI 의존성. 테스트에서 가짜 LLM으로 교체한다."""
    return llm.call_llm


LLMFn = Annotated[CallLLMFn, Depends(get_llm_fn)]
Store = Annotated[ProposalStore, Depends(get_proposal_store)]


def _http(exc: service.EditorError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.detail)


@router.post("/{agent_id}/edit/propose", response_model=EditProposal, responses=_ERRORS)
async def propose_edit(
    agent_id: int,
    body: EditProposeRequest,
    user: CurrentUser,
    db: DbSession,
    llm_fn: LLMFn,
    store: Store,
) -> EditProposal:
    """자연어 요청으로 설정 수정안과 diff 요약을 만든다. 버전은 아직 저장하지 않는다."""
    try:
        return await service.propose_edit(
            db, user_id=user.id, agent_id=agent_id, message=body.message, llm_fn=llm_fn, store=store
        )
    except service.EditorError as exc:
        raise _http(exc) from None
    except DailyLLMLimitReached as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from None
    except llm.LLMUnavailable as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, f"AI 편집기를 지금 쓸 수 없습니다: {exc}"
        ) from None


@router.post("/{agent_id}/edit/confirm", response_model=AgentVersionOut, responses=_ERRORS)
async def confirm_edit(
    agent_id: int, body: EditConfirmRequest, user: CurrentUser, db: DbSession, store: Store
) -> AgentVersionOut:
    """수정안을 새 버전으로 저장하고 현재 버전으로 지정한다."""
    try:
        version = await service.confirm_edit(
            db, user_id=user.id, agent_id=agent_id, proposal_id=body.proposal_id, store=store
        )
    except service.EditorError as exc:
        raise _http(exc) from None
    return AgentVersionOut.model_validate(version)


@router.get("/{agent_id}/versions", response_model=list[AgentVersionOut], responses=_ERRORS)
def list_versions(agent_id: int, user: CurrentUser, db: DbSession) -> list[AgentVersionOut]:
    """버전 목록(version 내림차순)."""
    try:
        versions = service.list_versions(db, user_id=user.id, agent_id=agent_id)
    except service.EditorError as exc:
        raise _http(exc) from None
    return [AgentVersionOut.model_validate(version) for version in versions]


@router.post("/{agent_id}/rollback", response_model=AgentVersionOut, responses=_ERRORS)
async def rollback(
    agent_id: int, body: RollbackRequest, user: CurrentUser, db: DbSession
) -> AgentVersionOut:
    """대상 버전 설정을 복사한 새 버전을 만들고 현재 버전으로 지정한다."""
    try:
        version = await service.rollback_to(
            db, user_id=user.id, agent_id=agent_id, version=body.version
        )
    except service.EditorError as exc:
        raise _http(exc) from None
    return AgentVersionOut.model_validate(version)


class DirectConfig(BaseModel):
    config: dict[str, Any]


class DirectSave(DirectConfig):
    base_version: int


@router.post("/{agent_id}/config/validate")
def validate_config(
    agent_id: int, body: DirectConfig, user: CurrentUser, db: DbSession
) -> direct.Preview:
    try:
        agent = service._get_agent(db, user_id=user.id, agent_id=agent_id)
        current = service._current_version(db, agent)
        try:
            # 문장 화면은 cron 대신 요일·시각 빈칸에 값을 써서 보낸다(app.friendly).
            config = expand_friendly(body.config)
        except FriendlyConfigError as exc:
            issue = direct.Issue(step_index=None, path=exc.path, message=exc.message)
            return direct.Preview(ok=False, errors=[issue], diff_summary=[])
        return direct.inspect_config(db, agent, current, config)
    except service.EditorError as exc:
        raise _http(exc) from None


@router.put("/{agent_id}/config", response_model=AgentVersionOut)
async def save_config(
    agent_id: int, body: DirectSave, user: CurrentUser, db: DbSession
) -> AgentVersionOut:
    try:
        agent = service._get_agent(db, user_id=user.id, agent_id=agent_id)
        try:
            config = expand_friendly(body.config)
        except FriendlyConfigError as exc:
            issue = direct.Issue(step_index=None, path=exc.path, message=exc.message)
            preview = direct.Preview(ok=False, errors=[issue], diff_summary=[])
            raise service.EditorError(422, preview.model_dump()) from None
        version = await direct.save(
            db, agent, service._current_version(db, agent), config, body.base_version
        )
    except service.EditorError as exc:
        raise _http(exc) from None
    return AgentVersionOut.model_validate(version)
