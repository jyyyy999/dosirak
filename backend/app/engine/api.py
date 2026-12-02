from io import BytesIO
from typing import Annotated, Any
from zipfile import BadZipFile, ZipFile

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from sqlalchemy import select
from starlette.datastructures import UploadFile as StarletteUploadFile

from app.blocks.ledger_ai.receipt_image import sniff_format
from app.config import get_settings
from app.deps import CurrentUser, DbSession
from app.engine.runner import AgentUnavailable, run_agent
from app.models import Agent, AgentRun, RunTrigger
from app.schemas.agents import RunOut, RunRequest, UploadKind
from app.schemas.data import DataKey, InputFile

router = APIRouter(prefix="/agents", tags=["agents"])


def _valid_file(kind: str, mime: str, content: bytes) -> bool:
    if not content:
        return False
    if kind == "receipt_image":
        fmt = sniff_format(content)
        return fmt is not None and mime == f"image/{fmt}"
    if kind != "statement_file":
        return False
    if mime == "text/csv":
        return b"\0" not in content
    if mime == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet":
        try:
            with ZipFile(BytesIO(content)) as archive:
                return "xl/workbook.xml" in archive.namelist()
        except BadZipFile:
            return False
    return False


async def _upload(kind: str, file: StarletteUploadFile) -> dict[str, InputFile]:
    limit = get_settings().max_upload_bytes
    content = await file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(413, "파일 크기 제한을 초과했습니다.")
    mime = (file.content_type or "").partition(";")[0].strip().lower()
    if mime == "text/comma-separated-values":
        mime = "text/csv"
    if not _valid_file(kind, mime, content):
        raise HTTPException(422, "지원하지 않는 파일 형식입니다.")
    return {kind: InputFile(filename=file.filename or "", content_type=mime, content=content)}


async def _input(request: Request) -> dict[str, Any]:
    mime = request.headers.get("content-type", "").partition(";")[0].lower()
    if mime == "multipart/form-data":
        async with request.form(max_files=1, max_fields=1) as form:
            kind, file = form.get("kind"), form.get("file")
            if not isinstance(kind, str) or not isinstance(file, StarletteUploadFile):
                raise HTTPException(422, "kind와 file이 필요합니다.")
            return await _upload(kind, file)
    if mime != "application/json":
        raise HTTPException(415, "JSON 또는 multipart 파일을 보내 주세요.")
    try:
        data = RunRequest.model_validate(await request.json()).input
    except ValueError as exc:
        raise HTTPException(422, "입력 JSON이 올바르지 않습니다.") from exc
    if {
        DataKey.STATEMENT_FILE,
        DataKey.RECEIPT_IMAGE,
        DataKey.TRANSACTIONS,
        DataKey.PENDING,
        DataKey.SAVED_TRANSACTION_IDS,
        DataKey.RECORDS,
        DataKey.SAVED_RECORD_IDS,
        DataKey.REPORT,
        DataKey.PARSE_FAILURES,
        DataKey.PUSH,
        DataKey.NOTIFICATIONS,
    } & data.keys():
        raise HTTPException(422, "파일은 multipart로 보내고 출력 키는 생략해 주세요.")
    return data


@router.post(
    "/{agent_id}/run",
    response_model=RunOut,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": RunRequest.model_json_schema()}},
        }
    },
)
async def manual_run(agent_id: int, request: Request, user: CurrentUser, db: DbSession) -> AgentRun:
    return await _run(agent_id, await _input(request), user.id, db)


@router.post("/{agent_id}/run/upload", response_model=RunOut)
async def upload_run(
    agent_id: int,
    user: CurrentUser,
    db: DbSession,
    kind: Annotated[UploadKind, Form()],
    file: Annotated[UploadFile, File()],
) -> AgentRun:
    return await _run(agent_id, await _upload(kind, file), user.id, db)


async def _run(agent_id: int, data: dict[str, Any], owner: int, db: DbSession) -> AgentRun:
    try:
        return await run_agent(agent_id, RunTrigger.MANUAL_INPUT, data, user_id=owner, db=db)
    except AgentUnavailable as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/{agent_id}/runs", response_model=list[RunOut])
def list_runs(
    agent_id: int, user: CurrentUser, db: DbSession, limit: Annotated[int, Query(ge=1, le=100)] = 20
) -> list[AgentRun]:
    owned = select(Agent.id).where(Agent.user_id == user.id, Agent.id == agent_id)
    if db.scalar(owned) is None:
        raise HTTPException(404, "에이전트를 찾을 수 없습니다.")
    return list(
        db.scalars(
            select(AgentRun)
            .where(AgentRun.agent_id.in_(owned))
            .order_by(AgentRun.started_at.desc(), AgentRun.id.desc())
            .limit(limit)
        )
    )
