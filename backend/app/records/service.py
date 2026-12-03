"""Collection 동기화와 기록 추가·조회. 모든 조회·수정은 user_id로 범위를 제한한다.

- 동기화(sync_collections): 편집기가 에이전트 생성·버전 확정·롤백 때 부른다(commit 전).
- 블록은 이 모듈을 직접 부르지 말고 RunContext.get_collection/add_records/query_records를 쓴다.
- flush까지만 한다. commit은 호출하는 쪽(엔진·API·편집기) 책임.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import Agent, Collection, Record, RecordSource
from app.records.spec import CollectionSpec
from app.records.validation import RecordValidationError, project_record, validate_record
from app.schemas.collections import RecordOut
from app.schemas.data import RecordCandidate

# ctx.add_records 항목: 필드 값 dict(occurred_at = 실행 시각) 또는 RecordCandidate.
RecordDraft = RecordCandidate | Mapping[str, Any]
MAX_QUERY_LIMIT = 1000


class CollectionNotFound(LookupError):
    """해당 key(또는 id)의 컬렉션이 없음. 메시지는 한국어."""


@dataclass(frozen=True)
class CollectionView:
    """블록에 주는 컬렉션 정보. spec은 저장된 스키마(숨긴 필드 포함)."""

    id: int
    key: str
    name: str
    spec: CollectionSpec
    archived: bool


def load_spec(collection: Collection) -> CollectionSpec:
    return CollectionSpec.model_validate(collection.schema_json)


# ---------------------------------------------------------------------------
# 동기화
# ---------------------------------------------------------------------------


def _agent_collections(db: Session, *, user_id: int, agent_id: int) -> list[Collection]:
    return list(
        db.scalars(
            select(Collection)
            .where(Collection.user_id == user_id, Collection.agent_id == agent_id)
            .order_by(Collection.id)
        )
    )


def stored_specs(
    db: Session,
    *,
    user_id: int,
    agent_id: int,
    fallback: Iterable[CollectionSpec] = (),
) -> list[CollectionSpec]:
    """에이전트의 저장된 컬렉션 스키마(보관된 것·숨긴 필드 포함). 타입 변경 검사 기준이다.

    fallback(보통 현재 버전 설정의 collections) 중 DB에 아직 없는 key도 함께 돌려준다.
    """
    rows = _agent_collections(db, user_id=user_id, agent_id=agent_id)
    specs = {row.key: load_spec(row) for row in rows}
    for spec in fallback:
        specs.setdefault(spec.key, spec)
    return list(specs.values())


def merge_schema(stored: CollectionSpec | None, new: CollectionSpec) -> CollectionSpec:
    """설정의 새 스키마에 저장된 스키마에만 있던 필드를 hidden으로 덧붙인다(데이터 보존)."""
    if stored is None:
        return new
    new_keys = {item.key for item in new.fields}
    kept = [
        item.model_copy(update={"hidden": True})
        for item in stored.fields
        if item.key not in new_keys
    ]
    if not kept:
        return new
    return new.model_copy(update={"fields": [*new.fields, *kept]})


def sync_collections(
    db: Session, *, user_id: int, agent_id: int, collections: Sequence[CollectionSpec]
) -> list[Collection]:
    """config.collections → Collection 행 생성·갱신. 설정에서 빠진 컬렉션은 archived.

    호환되지 않는 타입 변경은 미리 validate_agent_config(previous_collections=...)로 걸러야 한다.
    """
    existing = {row.key: row for row in _agent_collections(db, user_id=user_id, agent_id=agent_id)}
    result: list[Collection] = []
    for spec in collections:
        row = existing.pop(spec.key, None)
        if row is None:
            row = Collection(
                user_id=user_id,
                agent_id=agent_id,
                key=spec.key,
                name=spec.name,
                schema_json=spec.model_dump(mode="json"),
                archived=False,
            )
            db.add(row)
        else:
            merged = merge_schema(load_spec(row), spec)
            row.name = spec.name
            row.schema_json = merged.model_dump(mode="json")
            row.archived = False
        result.append(row)
    for row in existing.values():
        row.archived = True
    db.flush()
    return result


# ---------------------------------------------------------------------------
# 조회·추가
# ---------------------------------------------------------------------------


def owned_collection(db: Session, *, user_id: int, collection_id: int) -> Collection | None:
    return db.scalar(
        select(Collection).where(Collection.id == collection_id, Collection.user_id == user_id)
    )


def _agent_collection(
    db: Session, *, user_id: int, agent_id: int | None, key: str, include_archived: bool
) -> Collection:
    if agent_id is None:
        raise CollectionNotFound("에이전트 밖에서 실행하면 컬렉션을 쓸 수 없습니다.")
    query = select(Collection).where(
        Collection.user_id == user_id, Collection.agent_id == agent_id, Collection.key == key
    )
    if not include_archived:
        query = query.where(Collection.archived.is_(False))
    row = db.scalar(query)
    owner = db.scalar(select(Agent.id).where(Agent.id == agent_id, Agent.user_id == user_id))
    if row is None and owner is not None:
        row = shared_collections(db, user_id=user_id, exclude_agent_id=agent_id).get(key)
    if row is None:
        raise CollectionNotFound(f"컬렉션 '{key}'를 찾을 수 없습니다.")
    return row


def shared_collections(
    db: Session, *, user_id: int, exclude_agent_id: int | None = None
) -> dict[str, Collection]:
    """냉장고(사용자의 다른 반찬 컬렉션) key → 보관되지 않은 컬렉션. 같은 key는 먼저 만든 것.

    반찬은 자기 컬렉션에 없는 key를 쓰면 여기서 찾은 냉장고 기록을 함께 쓴다(재사용).
    """
    query = select(Collection).where(
        Collection.user_id == user_id,
        Collection.archived.is_(False),
        Collection.agent_id.is_not(None),
    )
    if exclude_agent_id is not None:
        query = query.where(Collection.agent_id != exclude_agent_id)
    result: dict[str, Collection] = {}
    for row in db.scalars(query.order_by(Collection.id)):
        result.setdefault(row.key, row)
    return result


def get_collection_view(
    db: Session, *, user_id: int, agent_id: int | None, key: str
) -> CollectionView | None:
    try:
        row = _agent_collection(
            db, user_id=user_id, agent_id=agent_id, key=key, include_archived=False
        )
    except CollectionNotFound:
        return None
    return CollectionView(
        id=row.id, key=row.key, name=row.name, spec=load_spec(row), archived=row.archived
    )


def add_records(
    db: Session,
    *,
    user_id: int,
    agent_id: int | None,
    key: str,
    items: Sequence[RecordDraft],
    source: str = RecordSource.AGENT,
    now: datetime,
) -> list[int]:
    """기록을 모두 검증한 뒤 저장(flush). 하나라도 틀리면 아무것도 저장하지 않는다."""
    collection = _agent_collection(
        db, user_id=user_id, agent_id=agent_id, key=key, include_archived=False
    )
    source = RecordSource(source)
    spec = load_spec(collection)
    errors: dict[str, str] = {}
    rows: list[Record] = []
    for index, item in enumerate(items):
        if isinstance(item, RecordCandidate):
            if item.collection != key:
                errors[f"{index}"] = f"다른 컬렉션('{item.collection}')의 후보입니다."
                continue
            occurred_at, raw = item.occurred_at or now, item.data
        else:
            occurred_at, raw = now, item
        try:
            data = validate_record(spec, raw)
        except RecordValidationError as exc:
            errors.update({f"{index}.{field}": reason for field, reason in exc.errors.items()})
            continue
        rows.append(
            Record(
                user_id=user_id,
                collection_id=collection.id,
                occurred_at=occurred_at.astimezone(UTC),
                data_json=data,
                source=source,
            )
        )
    if errors:
        raise RecordValidationError(errors)
    db.add_all(rows)
    db.flush()
    from app.blocks.reminder.record_reminder import (
        refresh_linked_reminders,
        reminder_configs,
        sync_record,
    )

    configs = reminder_configs(db, collection)
    if configs:
        for row in rows:
            sync_record(db, collection, row, now, configs)
    if rows:
        refresh_linked_reminders(db, user_id, collection.key, now)
    return [row.id for row in rows]


def lock_record(db: Session, user_id: int, collection_id: int, record_id: int) -> None:
    # SQLite는 SELECT FOR UPDATE를 무시한다. 두 DB 모두에서 PATCH·버튼 요청을 직렬화한다.
    db.execute(
        update(Record)
        .where(
            Record.user_id == user_id, Record.collection_id == collection_id, Record.id == record_id
        )
        .values(id=Record.id, updated_at=Record.updated_at)
    )


def record_query(
    *,
    user_id: int,
    collection_id: int,
    start: datetime | None = None,
    end: datetime | None = None,
) -> Any:
    query = select(Record).where(Record.user_id == user_id, Record.collection_id == collection_id)
    if start is not None:
        query = query.where(Record.occurred_at >= start)
    if end is not None:
        query = query.where(Record.occurred_at < end)
    return query


def query_records(
    db: Session,
    *,
    user_id: int,
    agent_id: int | None,
    key: str,
    start: datetime | None = None,
    end: datetime | None = None,
    limit: int = 100,
    newest_first: bool = True,
) -> list[RecordOut]:
    collection = _agent_collection(
        db, user_id=user_id, agent_id=agent_id, key=key, include_archived=True
    )
    query = record_query(user_id=user_id, collection_id=collection.id, start=start, end=end)
    if newest_first:
        query = query.order_by(Record.occurred_at.desc(), Record.id.desc())
    else:
        query = query.order_by(Record.occurred_at, Record.id)
    limit = max(1, min(limit, MAX_QUERY_LIMIT))
    spec = load_spec(collection)
    return [record_out(spec, row) for row in db.scalars(query.limit(limit))]


def record_out(spec: CollectionSpec, row: Record) -> RecordOut:
    return RecordOut.model_validate(row).model_copy(
        update={"data": project_record(spec, row.data_json)}
    )
