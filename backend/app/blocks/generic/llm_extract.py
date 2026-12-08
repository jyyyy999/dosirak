import json
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, WithJsonSchema, create_model

from app.engine.block import Block, EmptyConfig, RunContext, register_block
from app.llm import LLMUnavailable
from app.llm.usage import DailyLLMLimitReached
from app.records.spec import CollectionField, CollectionSpec
from app.records.validation import validate_record
from app.schemas.data import DataKey, RecordCandidate

from .dates import resolve_occurred_at
from .reminder_hints import MAX_OFFSET_MIN, ReminderHints, Repeat, parse_hints


class ExtractConfig(EmptyConfig):
    collection: str = Field(
        title="기록할 냉장고", min_length=1, description="기록을 추출할 컬렉션 키"
    )
    instructions: str = Field(
        title="추가 지시", default="", description="기록 추출에 반영할 추가 지시문"
    )
    model_tier: Literal["small", "smart"] = Field(
        title="분석 방식", default="small", description="추출에 사용할 모델 등급"
    )
    few_shot: list[dict[str, Any]] = Field(
        title="예시", default_factory=list, description="입력과 추출 결과 예시 목록"
    )


def _field_schema(field: CollectionField) -> dict[str, Any]:
    if field.type == "tags":
        items = {"type": "string"}
        if field.options:
            items["enum"] = field.options
        schema = {"type": "array", "items": items}
    elif field.type in ("select", "date", "datetime", "text"):
        schema = {"type": "string"}
        if field.options:
            schema["enum"] = field.options
        if field.type in ("date", "datetime"):
            schema["format"] = "date" if field.type == "date" else "date-time"
    else:
        schema = {
            "type": {"bool": "boolean", "duration_min": "integer"}.get(field.type, field.type)
        }
    if not field.required:
        schema = {"anyOf": [schema, {"type": "null"}]}
    schema["description"] = f"{field.label} ({field.unit})" if field.unit else field.label
    return schema


def extraction_schema(spec: CollectionSpec) -> type[BaseModel]:
    fields = [f for f in spec.fields if not f.hidden and f.type != "computed"]
    schema = {
        "type": "object",
        "properties": {f.key: _field_schema(f) for f in fields},
        "required": [f.key for f in fields if f.required],
        "additionalProperties": False,
    }
    # 공급자에 스키마를 전달하고 실제 값은 validate_record로 한 건씩 검증한다.
    row = create_model(
        "ExtractedRecord",
        __base__=EmptyConfig,
        data=(Annotated[dict[str, Any], WithJsonSchema(schema)], ...),
        date_expression=(str | None, ...),
        confidence=(float, ...),
        reminder_offset_min=(int | None, None),
        repeat=(Repeat | None, None),
    )
    return create_model("ExtractedRecords", __base__=EmptyConfig, records=(list[row], ...))


@register_block
class LLMExtract(Block[ExtractConfig]):
    name = "llm_extract"
    description = "텍스트에서 컬렉션 스키마에 맞는 기록 후보를 추출합니다."
    config_schema = ExtractConfig
    input_keys = ()
    output_keys = (DataKey.RECORDS, "failures")

    async def run(
        self, ctx: RunContext, data: dict[str, Any], config: ExtractConfig
    ) -> dict[str, Any]:
        if DataKey.TEXT not in data:
            return {}
        view = ctx.get_collection(config.collection)
        if view is None:
            raise ValueError(f"컬렉션 '{config.collection}'을 찾을 수 없습니다.")
        records = list(data.get(DataKey.RECORDS, []))
        failures = list(data.get("failures", []))
        prompt = (
            f"{view.name} 기록을 항목별로 분리하세요. 신뢰도 confidence는 0~1입니다. "
            f"서울 기준 시각은 {ctx.now_local.isoformat()}입니다. 각 항목의 date_expression은 "
            "오늘·어제·그제·요일이면 해당 표현, 그 밖의 날짜나 시간은 ISO 8601로, 없으면 null로 "
            "주세요. 원문에 '30분 전 알려줘'처럼 알림 시점이 있을 때만 reminder_offset_min(분), "
            "'매일·매주·매달·매년' 같은 반복이 있을 때만 repeat(daily·weekly·monthly·yearly)를 "
            "채우고, 없으면 null로 주세요. 없는 값을 지어내지 마세요.\n"
            f"추가 지시문: {config.instructions}\n"
            f"예시: {json.dumps(config.few_shot, ensure_ascii=False)}"
        )
        try:
            response = await ctx.call_llm(
                self.name,
                [
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": data[DataKey.TEXT]},
                ],
                config.model_tier,
                response_schema=extraction_schema(view.spec),
            )
        except DailyLLMLimitReached:
            raise
        except LLMUnavailable:
            failures.append({"collection": view.key, "reason": "현재 기록을 추출할 수 없습니다."})
        else:
            hints = parse_hints(data[DataKey.TEXT])
            for index, row in enumerate(response.model_dump()["records"]):
                try:
                    values = validate_record(view.spec, row["data"])
                    at, estimated = resolve_occurred_at(row["date_expression"], ctx.now)
                    candidate = RecordCandidate(
                        collection=view.key,
                        occurred_at=at,
                        data=values,
                        confidence=row["confidence"],
                        **reminder_fields(row, hints),
                    )
                except ValueError as exc:
                    failures.append(
                        {
                            "collection": view.key,
                            "index": index,
                            "data": row["data"],
                            "reason": str(exc),
                        }
                    )
                    continue
                records.append(
                    {**candidate.model_dump(mode="json"), "occurred_at_estimated": estimated}
                )
        return {DataKey.RECORDS: records, "failures": failures}


def reminder_fields(row: dict[str, Any], hints: ReminderHints) -> dict[str, Any]:
    """알림 시점·반복. 원문에 그런 말이 있을 때(hints)만 받고, LLM 값이 있으면 그것을 쓴다."""
    result: dict[str, Any] = {}
    if hints.reminder_offset_min is not None:
        offset = row.get("reminder_offset_min")
        valid = isinstance(offset, int) and 0 < offset <= MAX_OFFSET_MIN
        result["reminder_offset_min"] = offset if valid else hints.reminder_offset_min
    if hints.repeat is not None:
        result["repeat"] = row.get("repeat") or hints.repeat
    return result
