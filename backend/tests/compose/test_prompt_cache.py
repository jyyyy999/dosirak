"""말로 반찬 만들기 프롬프트: 캐시할 고정 부분과 카탈로그 압축. LLM은 호출하지 않는다."""

import json
from datetime import UTC, datetime

from app.catalog import CATALOG
from app.compose.prompt import (
    SYSTEM_RULES,
    build_compose_messages,
    compact_catalog,
    compact_schema,
    fixed_system_prompt,
)
from app.editor.service import editor_registry
from app.records.spec import CollectionSpec
from tests.compose.conftest import DIET, SHIFTS

NAMES = [n for n in editor_registry() if n in CATALOG]


def build(
    message: str, fridge: dict[str, CollectionSpec], now: datetime
) -> list[dict[str, object]]:
    return build_compose_messages(  # type: ignore[return-value]
        message=message,
        block_names=reversed(NAMES),  # 순서가 달라도 고정 부분은 같아야 한다.
        fridge=fridge,
        lunchboxes=[(1, "기본 도시락")],
        fixed_lunchbox=None,
        now=now,
    )


def test_fixed_part_is_identical_across_requests_and_excludes_variable_content() -> None:
    first = build(
        "약 알려줘",
        {"diet": CollectionSpec.model_validate(DIET)},
        datetime(2026, 12, 7, 0, 0, tzinfo=UTC),
    )
    second = build(
        "알바 알려줘",
        {"shifts": CollectionSpec.model_validate(SHIFTS)},
        datetime(2026, 12, 8, 3, 21, tzinfo=UTC),
    )
    prefixes = []
    for messages in (first, second):
        system = messages[0]
        assert system["role"] == "system"
        cut = system["cache_prefix"]
        assert isinstance(cut, int) and isinstance(system["content"], str)
        prefix, rest = system["content"][:cut], system["content"][cut:]
        assert prefix.startswith(SYSTEM_RULES)
        assert "## 재료 카탈로그" in prefix and "AgentConfig JSON Schema" in prefix
        # 요청마다 다른 냉장고·도시락·현재 시각은 캐시 경계 뒤에만 있다.
        assert rest.startswith("## 냉장고 기록")
        assert "## 현재 시각" in rest and "## 현재 시각" not in prefix
        assert "알려줘" not in system["content"]  # 사용자 요청은 user 메시지에만
        assert "cache_prefix" not in messages[1]
        prefixes.append(prefix)
    assert prefixes[0] == prefixes[1] == fixed_system_prompt(tuple(sorted(NAMES)))


def test_compact_schema_drops_noise_but_keeps_meaning() -> None:
    schema = {
        "title": "ReminderConfig",
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "title": {"title": "Title", "type": "string", "maxLength": 100, "default": ""},
            "start": {"title": "시작일", "type": "string", "pattern": "^\\d{4}$"},
            "limit": {
                "anyOf": [{"type": "integer", "minimum": 1}, {"type": "null"}],
                "default": None,
                "description": "최대 개수",
                "title": "Limit",
            },
            "tags": {"type": "object", "additionalProperties": {"type": "integer"}},
            "on": {"type": "boolean", "default": False},
        },
        "required": ["title"],
    }
    assert compact_schema(schema) == {
        "type": "object",
        "properties": {
            # 필드 이름 'title'은 그대로, 자동 title·길이 제약·빈 기본값만 빠진다.
            "title": {"type": "string"},
            "start": {"type": "string", "pattern": "^\\d{4}$", "description": "시작일"},
            "limit": {"description": "최대 개수", "type": ["integer", "null"], "minimum": 1},
            "tags": {"type": "object", "additionalProperties": {"type": "integer"}},
            "on": {"type": "boolean", "default": False},
        },
        "required": ["title"],
    }


def test_compact_catalog_is_smaller_and_shares_defs_once() -> None:
    from app.compose.prompt import catalog

    full = json.dumps(catalog(NAMES), ensure_ascii=False)
    compact = compact_catalog(NAMES)
    text = json.dumps(compact, ensure_ascii=False)
    assert len(text) < len(full) * 0.8
    assert [b["name"] for b in compact["blocks"]] == sorted(NAMES)
    # 여러 재료가 같이 쓰는 정의는 공통 $defs에 한 번만 있다.
    assert text.count('"RecordRef": {') == 1
    assert "RecordRef" in compact["$defs"]
    for block in compact["blocks"]:
        assert 'additionalProperties": false' not in json.dumps(block, ensure_ascii=False)
        refs = [r for r in json.dumps(block).split('"#/$defs/')[1:]]
        local = block["config_schema"].get("$defs", {})
        for ref in refs:
            name = ref.split('"', 1)[0]
            assert name in local or name in compact["$defs"], (block["name"], name)
        # 조립 화면이 쓰는 정보는 그대로 남는다.
        assert block["display_name"] and block["description"] and block["category"]
