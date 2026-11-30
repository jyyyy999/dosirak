"""에이전트 CRUD·실행(W1)."""

from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile, status

from app.deps import CurrentUser, DbSession
from app.editor import service as editor_service
from app.routers._common import NOT_IMPLEMENTED_RESPONSE, not_implemented
from app.schemas.agents import (
    AgentCreate,
    AgentDetail,
    AgentOut,
    AgentUpdate,
    RunOut,
    RunRequest,
    UploadKind,
)

router = APIRouter(prefix="/agents", tags=["agents"], responses=NOT_IMPLEMENTED_RESPONSE)


@router.get("", response_model=list[AgentOut])
def list_agents(user: CurrentUser, db: DbSession) -> list[AgentOut]:
    not_implemented("W1")


@router.post("", response_model=AgentDetail, status_code=status.HTTP_201_CREATED)
async def create_agent(body: AgentCreate, user: CurrentUser, db: DbSession) -> AgentDetail:
    """템플릿 또는 설정으로 에이전트를 만들고 버전 1을 저장한다(strict 검증)."""
    # W2가 구현(버전 관리와 같은 코드 경로). 본문은 app.editor.service.create_agent.
    try:
        return await editor_service.create_agent(db, user_id=user.id, body=body)
    except editor_service.EditorError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None


@router.get("/{agent_id}", response_model=AgentDetail)
def get_agent(agent_id: int, user: CurrentUser, db: DbSession) -> AgentDetail:
    not_implemented("W1")


@router.patch("/{agent_id}", response_model=AgentOut)
def update_agent(agent_id: int, body: AgentUpdate, user: CurrentUser, db: DbSession) -> AgentOut:
    not_implemented("W1")


@router.delete("/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_agent(agent_id: int, user: CurrentUser, db: DbSession) -> None:
    not_implemented("W1")


@router.post("/{agent_id}/run", response_model=RunOut)
async def run_agent(agent_id: int, body: RunRequest, user: CurrentUser, db: DbSession) -> RunOut:
    """manual_input 트리거로 현재 버전을 실행한다. 끝날 때까지 기다린 뒤 결과를 돌려준다."""
    not_implemented("W1")


@router.post("/{agent_id}/run/upload", response_model=RunOut)
async def run_agent_with_file(
    agent_id: int,
    user: CurrentUser,
    db: DbSession,
    kind: Annotated[UploadKind, Form(description="statement_file(CSV·엑셀) | receipt_image")],
    file: Annotated[UploadFile, File(description="최대 MAX_UPLOAD_BYTES")],
) -> RunOut:
    """파일 입력으로 실행한다. 크기(MAX_UPLOAD_BYTES)·형식을 검증한 뒤 data[kind]=InputFile.

    허용 형식: statement_file = text/csv, .xlsx, .xls / receipt_image = image/jpeg, image/png,
    image/heic, image/webp.
    """
    not_implemented("W1")


@router.get("/{agent_id}/runs", response_model=list[RunOut])
def list_runs(
    agent_id: int,
    user: CurrentUser,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[RunOut]:
    """최근 실행 목록(started_at 내림차순)."""
    not_implemented("W1")
