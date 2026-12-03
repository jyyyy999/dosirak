"""범용 기록 저장소 API(G0). 모두 현재 사용자 범위.

컬렉션은 에이전트 설정(collections)에서 만들어지므로 여기서는 만들거나 스키마를 바꾸지 않는다.
스키마 변경은 편집기(edit/propose → edit/confirm)로만 한다.
"""

from datetime import UTC, datetime
from datetime import date as Date
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import AwareDatetime
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.blocks.reminder.record_reminder import refresh_linked_reminders, sync_record
from app.db import utcnow
from app.deps import CurrentUser, DbSession
from app.models import Collection, Record, RecordSource
from app.records.aggregate import SEOUL, needed_window, summarize_collection
from app.records.service import load_spec, lock_record, owned_collection, record_out, record_query
from app.records.spec import SummaryPeriod
from app.records.validation import RecordValidationError, project_record, validate_record
from app.records.views import view_page
from app.schemas.collections import (
    CollectionOut,
    CollectionSummaryOut,
    RecordCreate,
    RecordOut,
    RecordPage,
    RecordUpdate,
    SummaryItemOut,
)

router = APIRouter(prefix="/collections", tags=["collections"])

_ERRORS: dict[int | str, dict[str, Any]] = {
    404: {"description": "컬렉션·기록이 없음"},
    409: {"description": "보관된 컬렉션에는 쓸 수 없음"},
    422: {"description": "기록 검증 실패. detail.errors = {필드 key: 사유}"},
}


def _collection(db: Session, user_id: int, collection_id: int) -> Collection:
    collection = owned_collection(db, user_id=user_id, collection_id=collection_id)
    if collection is None:
        raise HTTPException(404, "컬렉션을 찾을 수 없습니다.")
    return collection


def _writable(collection: Collection) -> None:
    if collection.archived:
        raise HTTPException(
            409, "보관된 컬렉션이라 기록을 추가·수정할 수 없습니다. 에이전트 설정을 확인하세요."
        )


def _record(db: Session, user_id: int, collection_id: int, record_id: int) -> Record:
    record = db.scalar(
        select(Record).where(
            Record.id == record_id,
            Record.collection_id == collection_id,
            Record.user_id == user_id,
        )
    )
    if record is None:
        raise HTTPException(404, "기록을 찾을 수 없습니다.")
    return record


def _invalid(exc: RecordValidationError) -> HTTPException:
    return HTTPException(422, {"message": "기록 값이 올바르지 않습니다.", "errors": exc.errors})


@router.get("", response_model=list[CollectionOut])
def list_collections(
    user: CurrentUser,
    db: DbSession,
    agent_id: Annotated[int | None, Query()] = None,
    include_archived: Annotated[bool, Query()] = False,
) -> list[CollectionOut]:
    query = select(Collection).where(Collection.user_id == user.id)
    if agent_id is not None:
        query = query.where(Collection.agent_id == agent_id)
    if not include_archived:
        query = query.where(Collection.archived.is_(False))
    rows = db.scalars(query.order_by(Collection.id))
    return [CollectionOut.model_validate(row) for row in rows]


@router.get("/{collection_id}", response_model=CollectionOut, responses=_ERRORS)
def get_collection(collection_id: int, user: CurrentUser, db: DbSession) -> CollectionOut:
    return CollectionOut.model_validate(_collection(db, user.id, collection_id))


@router.get("/{collection_id}/records", response_model=RecordPage, responses=_ERRORS)
def list_records(
    collection_id: int,
    user: CurrentUser,
    db: DbSession,
    from_: Annotated[AwareDatetime | None, Query(alias="from")] = None,
    to: Annotated[AwareDatetime | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> RecordPage:
    """occurred_at 내림차순. from 이상, to 미만."""
    collection = _collection(db, user.id, collection_id)
    query = record_query(user_id=user.id, collection_id=collection.id, start=from_, end=to)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(Record.occurred_at.desc(), Record.id.desc()).limit(limit).offset(offset)
    )
    spec = load_spec(collection)
    return RecordPage(
        items=[record_out(spec, row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/{collection_id}/records",
    response_model=RecordOut,
    status_code=status.HTTP_201_CREATED,
    responses=_ERRORS,
)
def create_record(
    collection_id: int, body: RecordCreate, user: CurrentUser, db: DbSession
) -> RecordOut:
    collection = _collection(db, user.id, collection_id)
    _writable(collection)
    try:
        data = validate_record(load_spec(collection), body.data)
    except RecordValidationError as exc:
        raise _invalid(exc) from None
    record = Record(
        user_id=user.id,
        collection_id=collection.id,
        occurred_at=(body.occurred_at or utcnow()).astimezone(UTC),
        data_json=data,
        source=RecordSource.MANUAL,
    )
    db.add(record)
    db.flush()
    sync_record(db, collection, record, utcnow())
    refresh_linked_reminders(db, user.id, collection.key, utcnow())
    response = record_out(load_spec(collection), record)
    db.commit()
    return response


@router.get("/{collection_id}/records/{record_id}", response_model=RecordOut, responses=_ERRORS)
def get_record(collection_id: int, record_id: int, user: CurrentUser, db: DbSession) -> RecordOut:
    collection = _collection(db, user.id, collection_id)
    return record_out(load_spec(collection), _record(db, user.id, collection.id, record_id))


@router.patch("/{collection_id}/records/{record_id}", response_model=RecordOut, responses=_ERRORS)
def update_record(
    collection_id: int, record_id: int, body: RecordUpdate, user: CurrentUser, db: DbSession
) -> RecordOut:
    collection = _collection(db, user.id, collection_id)
    _writable(collection)
    lock_record(db, user.id, collection.id, record_id)
    record = _record(db, user.id, collection.id, record_id)
    changes = body.model_dump(exclude_unset=True)
    if "occurred_at" in changes:
        if body.occurred_at is None:
            raise HTTPException(422, "기록 시각은 비워 둘 수 없습니다.")
        record.occurred_at = body.occurred_at.astimezone(UTC)
    if body.data:
        try:
            patch = validate_record(load_spec(collection), body.data, partial=True)
        except RecordValidationError as exc:
            raise _invalid(exc) from None
        merged = {**record.data_json, **patch}
        record.data_json = {key: value for key, value in merged.items() if value is not None}
    db.flush()
    sync_record(db, collection, record, utcnow())
    refresh_linked_reminders(db, user.id, collection.key, utcnow())
    response = record_out(load_spec(collection), record)
    db.commit()
    return response


@router.delete(
    "/{collection_id}/records/{record_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=_ERRORS,
)
def delete_record(collection_id: int, record_id: int, user: CurrentUser, db: DbSession) -> None:
    collection = _collection(db, user.id, collection_id)
    lock_record(db, user.id, collection.id, record_id)
    row = _record(db, user.id, collection.id, record_id)
    sync_record(db, collection, row, utcnow(), [])
    db.delete(row)
    db.flush()
    refresh_linked_reminders(db, user.id, collection.key, utcnow())
    db.commit()


@router.get("/{collection_id}/summary", response_model=CollectionSummaryOut, responses=_ERRORS)
def get_summary(
    collection_id: int,
    user: CurrentUser,
    db: DbSession,
    period: Annotated[SummaryPeriod | None, Query()] = None,
    date: Annotated[Date | None, Query(description="기준 날짜(Asia/Seoul). 없으면 오늘")] = None,
) -> CollectionSummaryOut:
    """display.summaries를 기준 날짜가 속한 기간(Asia/Seoul)으로 집계한다."""
    collection = _collection(db, user.id, collection_id)
    spec = load_spec(collection)
    on = date or utcnow().astimezone(SEOUL).date()
    rows: list[tuple[datetime, dict[str, Any]]] = []
    window = needed_window(spec, on, period)
    if window is not None:
        query = record_query(
            user_id=user.id, collection_id=collection.id, start=window[0], end=window[1]
        )
        rows = [(row.occurred_at, project_record(spec, row.data_json)) for row in db.scalars(query)]
    items = [
        SummaryItemOut(
            label=result.summary.label,
            field=result.summary.field,
            agg=result.summary.agg,
            period=result.summary.period,
            start=result.start,
            end=result.end,
            value=result.value,
            count=result.count,
            unit=result.unit,
        )
        for result in summarize_collection(spec, rows, on, period)
    ]
    return CollectionSummaryOut(
        collection_id=collection.id, date=on.isoformat(), period=period, items=items
    )


@router.get("/{collection_id}/views/{key}", response_model=RecordPage, responses=_ERRORS)
def get_view(collection_id: int, key: str, user: CurrentUser, db: DbSession) -> RecordPage:
    collection = _collection(db, user.id, collection_id)
    spec = load_spec(collection)
    view = next((v for v in spec.views if v.key == key), None)
    if view is None:
        raise HTTPException(404, "보기를 찾을 수 없습니다.")
    query = record_query(user_id=user.id, collection_id=collection.id)
    rows = db.scalars(query.order_by(Record.occurred_at.desc(), Record.id.desc()))
    try:
        return view_page(spec, view, [record_out(spec, row) for row in rows], utcnow())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
