from typing import Any

from pydantic import Field
from sqlalchemy import update

from app.engine.block import Block, EmptyConfig, RunContext, register_block
from app.models import Collection
from app.records.validation import validate_record
from app.schemas.data import DataKey, RecordCandidate

from .reporting import all_records


class SaveConfig(EmptyConfig):
    min_confidence: float = Field(
        title="최소 확신도", default=0.7, ge=0, le=1, description="자동 저장할 최소 추출 신뢰도"
    )
    confirm_before_save: bool = Field(
        title="저장 전 확인", default=True, description="저장 전 사용자 확인"
    )
    dedup_fields: list[str] = Field(
        title="중복을 확인할 항목",
        default_factory=list,
        description="중복 판단에 사용할 기록 필드 키 목록",
    )


def _key(values: dict[str, Any], fields: list[str]) -> tuple[Any, ...] | None:
    if not fields or any(values.get(field) is None for field in fields):
        return None
    return tuple(tuple(values[f]) if isinstance(values[f], list) else values[f] for f in fields)


@register_block
class SaveRecords(Block[SaveConfig]):
    name = "save_records"
    description = "검증한 기록을 저장하고 확인이 필요한 후보는 사유와 함께 남깁니다."
    config_schema = SaveConfig
    input_keys = ()
    output_keys = (DataKey.SAVED_RECORD_IDS, DataKey.RECORDS)

    async def run(
        self, ctx: RunContext, data: dict[str, Any], config: SaveConfig
    ) -> dict[str, Any]:
        saved = list(data.get(DataKey.SAVED_RECORD_IDS, []))
        pending = []
        seen: dict[str, set[tuple[Any, ...] | None]] = {}
        for raw in data.get(DataKey.RECORDS, []):
            payload = raw.model_dump(mode="json") if isinstance(raw, RecordCandidate) else raw
            try:
                item = RecordCandidate.model_validate(payload)
                view = ctx.get_collection(item.collection)
                if view is None:
                    raise ValueError(f"컬렉션 '{item.collection}'을 찾을 수 없습니다.")
                item.data = validate_record(view.spec, item.data)
                if set(config.dedup_fields) - view.spec.field_map().keys():
                    raise ValueError("컬렉션에 없는 중복 판단 필드가 있습니다.")
                key = _key(item.data, config.dedup_fields)
                if key is not None:
                    if view.key not in seen:
                        if not config.confirm_before_save:
                            # 동일 컬렉션의 동시 저장을 SQLite와 PostgreSQL 모두에서 직렬화한다.
                            ctx.db.execute(
                                update(Collection)
                                .where(Collection.user_id == ctx.user_id, Collection.id == view.id)
                                .values(updated_at=Collection.updated_at)
                            )
                        seen[view.key] = {
                            _key(row.data, config.dedup_fields) for row in all_records(ctx, view)
                        }
                    if key in seen[view.key]:
                        continue
                if item.confidence is not None and item.confidence < config.min_confidence:
                    raise ValueError("추출 신뢰도가 낮아 확인이 필요합니다.")
                if item.pending_reason or config.confirm_before_save:
                    if key is not None:
                        seen[view.key].add(key)
                    raise ValueError(item.pending_reason or "저장 전 확인이 필요합니다.")
                saved.extend(ctx.add_records(view.key, [item]))
                if key is not None:
                    seen[view.key].add(key)
            except ValueError as exc:
                pending.append(
                    {
                        **(payload if isinstance(payload, dict) else {"data": payload}),
                        "pending_reason": str(exc),
                    }
                )
        return {DataKey.SAVED_RECORD_IDS: saved, DataKey.RECORDS: pending}
