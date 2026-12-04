"""재료 메타데이터: 모든 설정 항목의 한국어 이름·문장 틀·값이 보이는 카드 요약."""

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.blocks import load_blocks
from app.catalog import SENTENCES
from app.compose.cards import CollectionLabels, card_summary
from app.engine.block import BLOCK_REGISTRY
from app.friendly.sentence import schema_at
from app.routers.blocks import block_metadata

load_blocks()
SNAPSHOTS = json.loads(
    (Path(__file__).parents[1] / "compose" / "card_summaries.json").read_text(encoding="utf-8")
)
COLLECTIONS = [CollectionLabels.model_validate(c) for c in SNAPSHOTS["collections"]]
SLOT_KINDS = {
    "collection",
    "field",
    "values",
    "time",
    "times",
    "weekdays",
    "duration",
    "number",
    "text_template",
    "text",
    "rules",
    "schedules",
}

# 재료마다 값을 정한 설정과, 카드 요약에 보여야 하는 그 값의 표시 문구.
SAMPLES: dict[str, tuple[dict[str, Any], str]] = {
    "active_period": ({"active_from": "2026-12-10", "active_until": "2026-12-24"}, "2026-12-10"),
    "budget_alert": ({"monthly_budget": 500000}, "500,000원"),
    "categorize": ({"categories": ["식비", "카페"]}, "카페"),
    "chunk_text": ({"minutes": 15}, "15분"),
    "condition": ({"rules": [{"field": "cups", "op": ">", "value": 3}]}, "3"),
    "csv_parse": ({"card_company": "신한카드"}, "신한카드"),
    "detect_subscriptions": ({"lookback_days": 120}, "120일"),
    "device_export": (
        {"collection": "water", "title_field": "cups", "start_field": "at"},
        "물 마시기",
    ),
    "digest_report": ({"collection": "water", "period": "day"}, "물 마시기"),
    "echo": ({"prefix": "확인"}, "확인"),
    "llm_extract": ({"collection": "water"}, "물 마시기"),
    "llm_summarize": ({"collection": "water", "tone": "다정하게"}, "다정하게"),
    "monthly_report": ({"top_merchants": 3}, "3곳"),
    "notion_export": ({"enabled": True, "path_template": "수업정리/{과목}"}, "수업정리"),
    "receipt_extract": ({"default_payment_method": "신한카드"}, "신한카드"),
    "record_reminder": (
        {"collection": "diet", "when_field": "at", "until_field": "done"},
        "식단",
    ),
    "recurring_reminder": ({"schedules": [{"time": "08:00", "title": "물 마시기"}]}, "08:00"),
    "save_assignments": ({"collection": "water", "confirm_before_save": False}, "바로 저장"),
    "save_records": ({"confirm_before_save": False}, "바로 저장"),
    "save_transactions": ({"confirm_before_save": False}, "바로 저장"),
    "schedule_plan": ({"days_ahead": 7, "assignment_remind_before_hours": [24, 1]}, "24시간"),
    "sms_parse": ({"ignore_keywords": ["광고"]}, "광고"),
    "subscription_reminder": ({"time": "20:00"}, "20:00"),
    "summary_record": ({"collection": "water", "summary_field": "cups"}, "잔 수"),
    "text_input": ({"max_chars": 400}, "400자"),
    "threshold_alert": (
        {"collection": "water", "threshold": 3, "comparison": "above", "period": "day"},
        "3",
    ),
    "voice_input": ({"max_minutes": 60}, "60분"),
    "weekly_report": ({"top_merchants": 3}, "3곳"),
}


def _korean_only(text: Any) -> bool:
    return (
        isinstance(text, str)
        and any("가" <= c <= "힣" for c in text)
        and not any(c.isascii() and c.isalpha() for c in text)
    )


def _untitled(schema: dict[str, Any]) -> list[str]:
    """모든 객체(재료 설정과 $defs 안 모델)의 필드 중 한국어 title이 없는 것."""
    objects = [("", schema), *((f"$defs.{k}", v) for k, v in schema.get("$defs", {}).items())]
    return [
        f"{where}.{key}"
        for where, obj in objects
        for key, prop in obj.get("properties", {}).items()
        if not _korean_only(prop.get("title"))
    ]


@pytest.mark.parametrize("name", sorted(BLOCK_REGISTRY))
def test_every_config_field_has_korean_title(name: str) -> None:
    schema = BLOCK_REGISTRY[name].config_schema.model_json_schema()
    assert _untitled(schema) == []


def test_units_are_in_schema() -> None:
    schema = BLOCK_REGISTRY["schedule_plan"].config_schema.model_json_schema()["properties"]
    assert schema["days_ahead"]["unit"] == "일"
    assert schema["assignment_remind_before_hours"]["unit"] == "시간"
    assert schema["notify_before_min"]["unit"] == "분"
    assert schema["days_ahead"]["title"] == "계획 기간"


@pytest.mark.parametrize("name", sorted(BLOCK_REGISTRY))
def test_every_block_has_sentence_template(name: str) -> None:
    template = SENTENCES.get(name)
    assert template, f"{name}에 문장 틀이 없습니다."
    slots = [part for part in template if "slot" in part]
    assert slots, f"{name} 문장에 빈칸이 없습니다."
    for part in template:
        assert ("text" in part) != ("slot" in part), part
        if "slot" not in part:
            continue
        assert part["kind"] in SLOT_KINDS
        path = [p for p in part["slot"].split(".") if p]
        if path:
            assert schema_at(name, path), f"{name}: 없는 설정 경로 {part['slot']}"


def test_blocks_api_returns_sentence(client: TestClient, auth_headers: dict[str, str]) -> None:
    response = client.get("/blocks", headers=auth_headers)
    assert response.status_code == 200
    blocks = {b["name"]: b for b in response.json()}
    assert set(blocks) == set(BLOCK_REGISTRY)
    assert all(b["sentence"] for b in blocks.values())
    plan = blocks["schedule_plan"]
    assert plan["config_schema"]["properties"]["days_ahead"]["title"] == "계획 기간"
    assert {"slot": "briefing_time", "kind": "time"} in plan["sentence"]


def test_samples_cover_every_block() -> None:
    assert set(SAMPLES) == set(BLOCK_REGISTRY)


@pytest.mark.parametrize("name", sorted(BLOCK_REGISTRY))
def test_card_summary_shows_config_value(name: str) -> None:
    config, shown = SAMPLES[name]
    summary = card_summary(config, block_metadata(name), COLLECTIONS, block=name)
    assert shown in summary, summary
    assert summary != block_metadata(name).description


def test_schedule_plan_summary_shows_values() -> None:
    config = {"days_ahead": 7, "assignment_remind_before_hours": [24, 1], "briefing_time": "07:30"}
    summary = card_summary(config, block_metadata("schedule_plan"), block="schedule_plan")
    assert summary == (
        "앞으로 7일 동안 수업 시작 과목마다 정한 시간 전, 과제 마감 24시간 · 1시간 전에 알리고, "
        "07:30에 오늘 브리핑을 보내요. 주말 브리핑은 쉬어요."
    )
