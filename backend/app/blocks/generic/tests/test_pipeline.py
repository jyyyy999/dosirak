from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock

import pytest
from pydantic import BaseModel
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.blocks import load_blocks
from app.db import Base
from app.engine.block import BLOCK_REGISTRY, AgentConfig, RunContext, merge_step_output
from app.llm import LLMUnavailable
from app.models import Agent, User
from app.records.service import sync_collections
from app.schemas.data import RecordCandidate
from tests.records.helpers import WORKOUT_COLLECTION

MEDICATION = {
    "key": "medication",
    "name": "복용 기록",
    "fields": [
        {"key": "name", "type": "select", "label": "약", "required": True, "options": ["가", "나"]}
    ],
}
RETROSPECTIVE = {
    "key": "retro",
    "name": "회고",
    "fields": [{"key": "note", "label": "노트", "type": "text", "required": True}],
}


@pytest.fixture
def ctx() -> Iterator[RunContext]:
    load_blocks()
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        user = User(device_token="g1")
        db.add(user)
        db.flush()
        agent = Agent(name="기록", user_id=user.id)
        db.add(agent)
        db.flush()
        cfg = AgentConfig.model_validate(
            {
                "name": agent.name,
                "steps": [],
                "triggers": [],
                "outputs": [],
                "collections": [WORKOUT_COLLECTION, MEDICATION, RETROSPECTIVE],
            }
        )
        sync_collections(db, user_id=user.id, agent_id=agent.id, collections=cfg.collections)
        yield RunContext(user.id, db, agent.id, datetime(2026, 11, 30, 15, tzinfo=UTC))
    engine.dispose()


async def run(ctx: RunContext, name: str, data: dict[str, Any], **config: Any) -> dict[str, Any]:
    block = BLOCK_REGISTRY[name]()
    return merge_step_output(block, data, await block.run(ctx, data, block.parse_config(config)))


async def test_extract_and_save(ctx: RunContext) -> None:
    def extract(_: Any, name: str, messages: list, tier: str, schema: type[BaseModel]) -> BaseModel:
        assert name == "llm_extract" and tier == "small"
        assert all(s in messages[0]["content"] for s in ["12-01T00:00", "세트", "예시 운동"])
        schema_data = schema.model_json_schema()["$defs"]["ExtractedRecord"]["properties"]["data"]
        assert schema_data["required"] == ["exercise"]
        assert schema_data["properties"]["weight"]["anyOf"][0]["type"] == "number"
        return schema.model_validate(
            {
                "records": [
                    {
                        "date_expression": "어제",
                        "confidence": 0.99,
                        "data": {"exercise": "벤치", "weight": 80},
                    },
                    {
                        "date_expression": None,
                        "confidence": 0.9,
                        "data": {"exercise": "스쿼트", "weight": 100},
                    },
                    {"date_expression": "월요일", "confidence": 0.9, "data": {"weight": 55}},
                ]
            }
        )

    ctx.llm_fn = AsyncMock(side_effect=extract)
    data = await run(
        ctx,
        "llm_extract",
        {"text": "어제 벤치 80 5x5, 스쿼트 100 3x5"},
        collection="workout",
        instructions="세트 포함",
        few_shot=[{"text": "예시 운동"}],
    )
    assert [r["data"]["exercise"] for r in data["records"]] == ["벤치", "스쿼트"]
    assert data["records"][0]["occurred_at"] == "2026-11-29T15:00:00Z"
    assert data["records"][1]["occurred_at"] == "2026-11-30T15:00:00Z"
    assert [r["occurred_at_estimated"] for r in data["records"]] == [False, True]
    assert "exercise" in data["failures"][0]["reason"]
    pending = await run(ctx, "save_records", data)
    assert len(pending["records"]) == 2 and not ctx.query_records("workout")
    assert all(r["pending_reason"] for r in pending["records"])
    duplicates = {"records": [*data["records"], data["records"][0]]}
    options = {"confirm_before_save": False, "dedup_fields": ["exercise", "weight"]}
    saved = await run(ctx, "save_records", duplicates, **options)
    assert len(saved["saved_record_ids"]) == 2 and not saved["records"]
    assert not (await run(ctx, "save_records", duplicates, **options))["saved_record_ids"]


async def test_extract_fills_reminder_hints_only_when_said(ctx: RunContext) -> None:
    def extract(_: Any, name: str, messages: list, tier: str, schema: type[BaseModel]) -> BaseModel:
        assert "reminder_offset_min" in messages[0]["content"]
        text = messages[1]["content"]
        said = "알려" in text
        return schema.model_validate(
            {
                "records": [
                    {
                        "date_expression": None,
                        "confidence": 0.9,
                        "data": {"note": text},
                        # 원문에 말이 없을 때 LLM이 지어낸 값은 버려야 한다.
                        "reminder_offset_min": None if said else 15,
                        "repeat": None if said else "daily",
                    }
                ]
            }
        )

    ctx.llm_fn = AsyncMock(side_effect=extract)
    said = await run(ctx, "llm_extract", {"text": "매주 회의 30분 전 알려줘"}, collection="retro")
    assert said["records"][0]["reminder_offset_min"] == 30
    assert said["records"][0]["repeat"] == "weekly"
    plain = await run(ctx, "llm_extract", {"text": "오늘 회고"}, collection="retro")
    assert plain["records"][0]["reminder_offset_min"] is None
    assert plain["records"][0]["repeat"] is None


async def test_invalid_and_uncertain(ctx: RunContext) -> None:
    values = [{"name": "기타"}, {"name": "가"}, {"name": "나"}]
    data = {
        "records": [
            {"collection": "medication", "data": v, "confidence": score}
            for v, score in zip(values, [1, 0.3, 0.95], strict=True)
        ]
    }
    result = await run(ctx, "save_records", data, confirm_before_save=False)
    assert len(result["saved_record_ids"]) == 1
    assert len(result["records"]) == 2
    assert "선택지" in result["records"][0]["pending_reason"]
    assert "신뢰도" in result["records"][1]["pending_reason"]


async def test_period_summary_and_digest(ctx: RunContext) -> None:
    ctx.add_records(
        "workout",
        [
            {"exercise": "벤치", "minutes": 20},
            {"exercise": "스쿼트", "minutes": 30},
            RecordCandidate(
                collection="workout",
                occurred_at=ctx.now - timedelta(days=7),
                data={"exercise": "런지", "minutes": 9},
            ),
        ],
    )
    ctx.add_records("retro", [{"note": "산책했다"}])
    llm = AsyncMock(return_value="산책을 꾸준히 했다.")
    ctx.llm_fn = llm
    result = await run(ctx, "llm_summarize", {}, collection="retro", max_chars=6)
    assert "산책했다" in llm.await_args.args[2][1]["content"]
    assert result["summary"] == "산책을 꾸준"
    ctx.llm_fn = AsyncMock(side_effect=LLMUnavailable())
    fallback = await run(ctx, "llm_summarize", {}, collection="workout")
    assert fallback["summary"] == "이번 주 운동 50"
    result = await run(
        ctx, "digest_report", {"push": [{"title": "앞 알림"}]}, collection="workout", use_llm=True
    )
    assert result["push"] == [
        {"title": "앞 알림"},
        {
            "body": fallback["summary"],
            "title": "운동 기록 주간 요약",
            "deeplink": f"dosirak://collections/{ctx.get_collection('workout').id}",
        },
    ]
    result = await run(ctx, "digest_report", {"summary": "꾸준히 운동했다."}, collection="workout")
    assert result["push"][0]["body"].endswith("\n꾸준히 운동했다.")
    failed = await run(ctx, "llm_extract", {"text": "복용"}, collection="medication")
    assert not failed["records"] and failed["failures"]


async def test_query_limit_and_timestamp_ties(ctx: RunContext) -> None:
    ctx.add_records("retro", [{"note": "첫 기록"}, *[{"note": "후속"} for _ in range(1000)]])
    result = await run(ctx, "digest_report", {}, collection="retro")
    assert result["push"][0]["body"] == "기록 1001건"
    result = await run(
        ctx,
        "save_records",
        {"records": [{"collection": "retro", "data": {"note": "첫 기록"}}]},
        confirm_before_save=False,
        dedup_fields=["note"],
    )
    assert result["saved_record_ids"] == []


async def test_engine_manual_pipeline_and_scheduled_digest(
    ctx: RunContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.engine import runner
    from app.models import AgentVersion, RunStatus, RunTrigger

    agent = ctx.db.get(Agent, ctx.agent_id)
    version = AgentVersion(
        agent_id=agent.id,
        version=1,
        config_json={
            "name": "운동 일지",
            "collections": [WORKOUT_COLLECTION],
            "triggers": [{"type": "manual_input", "accepts": ["text"]}],
            "steps": [
                {"block": "text_input"},
                {"block": "llm_extract", "config": {"collection": "workout"}},
                {"block": "save_records", "config": {"confirm_before_save": False}},
            ],
            "outputs": [
                {
                    "block": "digest_report",
                    "config": {"collection": "workout"},
                    "trigger": {"type": "schedule", "cron": "0 9 * * *"},
                }
            ],
        },
    )
    ctx.db.add(version)
    ctx.db.flush()
    agent.current_version_id = version.id
    ctx.db.commit()

    async def extract(
        self: RunContext, block: str, messages: list, tier: str, response_schema: type[BaseModel]
    ) -> BaseModel:
        assert messages[-1]["content"] == "벤치 80"
        return response_schema.model_validate(
            {
                "records": [
                    {
                        "data": {"exercise": "벤치", "weight": 80},
                        "date_expression": None,
                        "confidence": 1,
                    }
                ]
            }
        )

    monkeypatch.setattr(RunContext, "call_llm", extract)
    push = AsyncMock(return_value=0)
    monkeypatch.setattr(runner, "send_push", push)
    result = await runner.run_agent(
        agent.id, RunTrigger.MANUAL_INPUT, {"text": "  벤치   80 "}, db=ctx.db
    )
    assert result.status == RunStatus.SUCCEEDED, result.error
    assert [r.data["weight"] for r in ctx.query_records("workout")] == [80]
    result = await runner.run_agent(agent.id, RunTrigger.SCHEDULE, {}, db=ctx.db, output_index=0)
    assert result.status == RunStatus.SUCCEEDED, result.error
    assert push.await_args.args[1][0].title == "운동 기록 주간 요약"
