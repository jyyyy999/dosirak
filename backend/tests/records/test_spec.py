"""컬렉션 스키마 검증, 타입 변경 호환 규칙, 기존 템플릿 호환."""

import copy
from typing import Any

import pytest

from app.blocks import load_blocks
from app.engine.block import (
    AgentConfig,
    AgentConfigError,
    build_agent_config_json_schema,
    validate_agent_config,
)
from app.records.spec import CollectionSpec, check_collection_transition, type_change_allowed
from app.templates import load_template
from tests.records.helpers import WORKOUT_COLLECTION, workout_config


def _collection(**changes: Any) -> dict[str, Any]:
    item = copy.deepcopy(WORKOUT_COLLECTION)
    item.update(changes)
    return item


def _with_field(field: dict[str, Any]) -> dict[str, Any]:
    item = copy.deepcopy(WORKOUT_COLLECTION)
    item["fields"].append(field)
    return item


# --- 기존 템플릿 호환 ---------------------------------------------------------


# 컬렉션 도입(G0) 전에 있던 템플릿. 이후 추가된 템플릿(workout 등)은 컬렉션을 가진다.
LEGACY_TEMPLATE_KEYS = ["class_alarm", "ledger"]


@pytest.mark.parametrize("key", LEGACY_TEMPLATE_KEYS)
def test_existing_templates_get_empty_collections(key: str) -> None:
    raw = load_template(key)
    assert "collections" not in raw
    config = validate_agent_config(raw, require_registered=False)
    assert config.collections == []
    assert config.model_dump(mode="json")["collections"] == []


def test_config_without_collections_key_round_trips() -> None:
    old = {"name": "옛 설정", "triggers": [], "steps": [], "outputs": []}
    dumped = AgentConfig.model_validate(old).model_dump(mode="json")
    assert AgentConfig.model_validate(dumped).collections == []


def test_json_schema_for_editor_includes_collections() -> None:
    load_blocks()
    schema = build_agent_config_json_schema()
    assert "collections" in schema["properties"]
    assert "CollectionSpec" in schema["$defs"]


# --- CollectionSpec 검증 ------------------------------------------------------


def test_workout_collection_is_valid() -> None:
    config = validate_agent_config(workout_config())
    spec = config.collections[0]
    assert spec.key == "workout"
    assert [f.key for f in spec.fields] == ["exercise", "weight", "reps", "minutes", "memo"]


@pytest.mark.parametrize(
    ("collection", "message"),
    [
        (_with_field({"key": "Bad-Key", "label": "x", "type": "text"}), "snake_case"),
        (_with_field({"key": "occurred_at", "label": "시각", "type": "datetime"}), "예약어"),
        (_with_field({"key": "memo", "label": "메모2", "type": "text"}), "중복"),
        (_with_field({"key": "mood", "label": "기분", "type": "select"}), "options가 필요"),
        (
            _with_field({"key": "note", "label": "노트", "type": "text", "options": ["a"]}),
            "select·tags 타입에만",
        ),
        (
            _with_field({"key": "tag", "label": "태그", "type": "tags", "options": ["a", "a"]}),
            "중복",
        ),
        (
            _with_field({"key": "price", "label": "가격", "type": "number", "unit": "원"}),
            "integer 타입만",
        ),
        (_with_field({"key": "x", "label": "x", "type": "decimal"}), "type"),
        (
            _collection(display={"primary_field": "nope", "summaries": []}),
            "primary_field 'nope'",
        ),
        (
            _collection(
                display={
                    "summaries": [{"field": "memo", "agg": "sum", "period": "day", "label": "s"}]
                }
            ),
            "숫자형",
        ),
        (
            _collection(
                display={
                    "summaries": [{"field": None, "agg": "avg", "period": "day", "label": "s"}]
                }
            ),
            "field가 필요",
        ),
        (
            _collection(
                display={
                    "summaries": [{"field": "zzz", "agg": "count", "period": "day", "label": "s"}]
                }
            ),
            "'zzz'가 없습니다",
        ),
        (_collection(fields=[]), "fields"),
    ],
)
def test_invalid_collection_rejected_with_reason(collection: dict[str, Any], message: str) -> None:
    with pytest.raises(AgentConfigError) as info:
        validate_agent_config(workout_config(collections=[collection]))
    assert message in str(info.value)


def test_money_field_as_integer_is_allowed() -> None:
    field = {"key": "price", "label": "가격", "type": "integer", "unit": "원"}
    validate_agent_config(workout_config(collections=[_with_field(field)]))


def test_duplicate_collection_keys_rejected() -> None:
    with pytest.raises(AgentConfigError) as info:
        validate_agent_config(workout_config(collections=[_collection(), _collection()]))
    assert "컬렉션 key 'workout'가 중복" in str(info.value)


# --- 타입 변경 ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("old", "new", "allowed"),
    [
        ("text", "text", True),
        ("integer", "number", True),
        ("integer", "duration_min", True),
        ("duration_min", "integer", True),
        ("select", "text", True),
        ("text", "number", False),
        ("number", "integer", False),
        ("text", "select", False),
        ("bool", "integer", False),
        ("date", "datetime", False),
        ("tags", "text", False),
    ],
)
def test_type_change_rules(old: str, new: str, allowed: bool) -> None:
    assert type_change_allowed(old, new) is allowed


def _retyped(field_key: str, new_type: str, **extra: Any) -> dict[str, Any]:
    item = copy.deepcopy(WORKOUT_COLLECTION)
    for field in item["fields"]:
        if field["key"] == field_key:
            field["type"] = new_type
            field.update(extra)
    return item


def test_incompatible_type_change_rejected_in_korean() -> None:
    previous = [CollectionSpec.model_validate(WORKOUT_COLLECTION)]
    with pytest.raises(AgentConfigError) as info:
        validate_agent_config(
            workout_config(collections=[_retyped("memo", "number")]),
            previous_collections=previous,
        )
    (error,) = info.value.errors
    assert "필드 '메모'(memo)" in error
    assert "텍스트에서 숫자(으)로 바꿀 수 없습니다" in error


def test_compatible_type_change_accepted() -> None:
    previous = [CollectionSpec.model_validate(WORKOUT_COLLECTION)]
    validate_agent_config(
        workout_config(collections=[_retyped("reps", "number")]), previous_collections=previous
    )


def test_readding_hidden_field_with_other_type_rejected() -> None:
    stored = copy.deepcopy(WORKOUT_COLLECTION)
    for field in stored["fields"]:
        if field["key"] == "memo":
            field["hidden"] = True
    new = copy.deepcopy(WORKOUT_COLLECTION)
    new["fields"] = [f for f in new["fields"] if f["key"] != "memo"]
    new["fields"].append({"key": "memo", "label": "메모 점수", "type": "integer"})
    errors = check_collection_transition([stored], [new])
    assert len(errors) == 1
    assert "(숨긴 필드)" in errors[0]


def test_new_collection_or_new_field_has_no_transition_errors() -> None:
    other = _collection(key="sleep", name="수면")
    assert check_collection_transition([WORKOUT_COLLECTION], [other]) == []
    added = _with_field({"key": "rpe", "label": "RPE", "type": "number"})
    assert check_collection_transition([WORKOUT_COLLECTION], [added]) == []
