"""device_export: 설정 전용 출력 블록 등록·검증·실행(아무것도 하지 않음)·diff 요약."""

import copy
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.blocks import load_blocks
from app.blocks.device.device_export import DeviceExportBlock, DeviceExportConfig
from app.editor.service import editor_registry
from app.editor.summary import summarize_config_diff
from app.engine.block import (
    BLOCK_REGISTRY,
    AgentConfigError,
    RunContext,
    validate_agent_config,
)

TASKS: dict[str, Any] = {
    "key": "tasks",
    "name": "할 일",
    "fields": [
        {"key": "title", "label": "제목", "type": "text", "required": True},
        {"key": "due", "label": "마감", "type": "datetime"},
        {"key": "done", "label": "완료", "type": "bool"},
        {"key": "memo", "label": "메모", "type": "text"},
    ],
    "display": {"primary_field": "title", "summaries": []},
}

MAPPING: dict[str, Any] = {
    "collection": "tasks",
    "target": "reminders",
    "title_field": "title",
    "start_field": "due",
    "done_field": "done",
    "notes_field": "memo",
}


def config(outputs: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {
        "name": "할 일",
        "triggers": [{"type": "manual_input", "accepts": ["text"]}],
        "steps": [],
        "outputs": outputs
        if outputs is not None
        else [{"block": "device_export", "config": copy.deepcopy(MAPPING)}],
        "collections": [copy.deepcopy(TASKS)],
    }


def test_registered_and_available_to_editor() -> None:
    load_blocks()
    assert BLOCK_REGISTRY["device_export"] is DeviceExportBlock
    assert "device_export" in editor_registry()
    assert DeviceExportBlock.input_keys == ()
    assert DeviceExportBlock.output_keys == ()


def test_config_defaults_and_validation() -> None:
    load_blocks()
    parsed = DeviceExportConfig.model_validate(
        {"collection": "tasks", "title_field": "title", "start_field": "due"}
    )
    assert parsed.target == "calendar"
    assert parsed.end_field is None and parsed.done_field is None and parsed.notes_field is None
    validate_agent_config(config())

    with pytest.raises(AgentConfigError):
        validate_agent_config(
            config([{"block": "device_export", "config": {**MAPPING, "target": "email"}}])
        )
    with pytest.raises(AgentConfigError):
        validate_agent_config(
            config([{"block": "device_export", "config": {**MAPPING, "unknown": 1}}])
        )
    with pytest.raises(AgentConfigError):
        validate_agent_config(
            config([{"block": "device_export", "config": {**MAPPING, "title_field": "Bad Key"}}])
        )


async def test_run_is_noop(db: Session) -> None:
    block = DeviceExportBlock()
    ctx = RunContext(user_id=1, db=db, agent_id=None, now=datetime(2026, 12, 1, tzinfo=UTC))
    assert await block.run(ctx, {"text": "x"}, block.parse_config(MAPPING)) == {}


def test_agent_with_mapping_runs(client: TestClient, auth_headers: dict[str, str]) -> None:
    created = client.post("/agents", json={"config": config()}, headers=auth_headers)
    assert created.status_code == 201, created.text
    agent_id = created.json()["id"]
    detail = client.get(f"/agents/{agent_id}", headers=auth_headers).json()
    assert detail["config"]["outputs"][0]["config"]["target"] == "reminders"

    run = client.post(f"/agents/{agent_id}/run", json={"input": {}}, headers=auth_headers)
    assert run.status_code == 200, run.text
    assert run.json()["status"] == "succeeded"


def test_diff_summary_mentions_mapping_change() -> None:
    load_blocks()
    before = config()
    after = config([{"block": "device_export", "config": {**MAPPING, "target": "calendar"}}])
    lines = summarize_config_diff(before, after)
    assert lines, "매핑 변경이 diff 요약에 보여야 한다"
    assert any("기기 내보내기" in line for line in lines), lines
