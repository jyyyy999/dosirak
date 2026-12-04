"""말로 반찬 만들기: POST /agents/compose/propose, /validate, /confirm."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app import llm
from app.compose import service
from app.compose.schemas import (
    ComposeConfirmRequest,
    ComposeProposal,
    ComposeRequest,
    ComposeValidateRequest,
)
from app.compose.store import ComposeStore, get_compose_store
from app.deps import CurrentUser, DbSession
from app.editor.direct import Preview
from app.editor.service import EditorError
from app.llm.usage import DailyLLMLimitReached
from app.routers.agent_edit import LLMFn
from app.schemas.agents import AgentDetail

router = APIRouter(prefix="/agents/compose", tags=["compose"])

_ERRORS = {
    404: {"description": "도시락·제안이 없음"},
    409: {"description": "이미 확정된 제안"},
    410: {"description": "제안 만료(30분)"},
    422: {"description": "요청을 반찬 설정으로 만들지 못함·검증 실패"},
    503: {"description": "LLM을 쓸 수 없음(키 없음, 장애, 오늘 사용량 초과)"},
}

Store = Annotated[ComposeStore, Depends(get_compose_store)]


def _http(exc: EditorError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.detail)


@router.post("/propose", response_model=ComposeProposal, responses=_ERRORS)
async def propose(
    body: ComposeRequest, user: CurrentUser, db: DbSession, llm_fn: LLMFn, store: Store
) -> ComposeProposal:
    """자연어 요청으로 새 반찬 제안(설정·재료 카드)을 만든다. 아직 저장하지 않는다."""
    try:
        return await service.propose(db, user_id=user.id, body=body, llm_fn=llm_fn, store=store)
    except EditorError as exc:
        raise _http(exc) from None
    except DailyLLMLimitReached as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from None
    except llm.LLMUnavailable as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, f"AI 도우미를 지금 쓸 수 없습니다: {exc}"
        ) from None


@router.post("/validate", response_model=Preview, responses=_ERRORS)
def validate(
    body: ComposeValidateRequest, user: CurrentUser, db: DbSession, store: Store
) -> Preview:
    """확정 전 초안(조립 화면에서 고친 설정)을 검사한다. diff는 제안 설정 기준."""
    try:
        return service.validate_draft(
            db, user_id=user.id, proposal_id=body.proposal_id, raw=body.config, store=store
        )
    except EditorError as exc:
        raise _http(exc) from None


@router.post(
    "/confirm",
    response_model=AgentDetail,
    status_code=status.HTTP_201_CREATED,
    responses=_ERRORS,
)
async def confirm(
    body: ComposeConfirmRequest, user: CurrentUser, db: DbSession, store: Store
) -> AgentDetail:
    """제안을 새 반찬 v1로 저장한다. 필요한 새 기록을 만들고 예약 실행을 등록한다."""
    try:
        return await service.confirm(db, user_id=user.id, body=body, store=store)
    except EditorError as exc:
        raise _http(exc) from None
