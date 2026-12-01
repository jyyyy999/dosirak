"""일반 템플릿(운동·회고·복용·과제 공지)의 구성과 카드 메타데이터."""

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from apscheduler.triggers.cron import CronTrigger
from pydantic import ValidationError

from app.blocks import load_blocks
from app.engine.block import (
    BLOCK_REGISTRY,
    AgentConfig,
    ManualInputTrigger,
    ScheduleTrigger,
    validate_agent_config,
)
from app.templates import (
    CATEGORY_LABELS,
    TemplateMeta,
    list_template_infos,
    list_template_keys,
    load_template,
    load_template_meta,
)

SEOUL = ZoneInfo("Asia/Seoul")
GENERAL = ["workout", "reflection", "supplement", "assignment_notice"]


def config_of(key: str) -> AgentConfig:
    load_blocks()
    return validate_agent_config(load_template(key))  # 블록이 모두 등록되고 config가 통과해야 한다


def blocks(specs: Any) -> list[str]:
    return [s.block for s in specs]


def next_fire(cron: str, after: datetime) -> datetime:
    fire = CronTrigger.from_crontab(cron, timezone=SEOUL).get_next_fire_time(None, after)
    assert fire is not None
    return fire


# --- 메타데이터 ---------------------------------------------------------------


@pytest.mark.parametrize("key", list_template_keys())
def test_every_template_has_card_info(key: str) -> None:
    meta = load_template_meta(key)
    assert meta.description and len(meta.description) <= 60 and meta.icon
    assert meta.category in CATEGORY_LABELS
    assert "meta" not in load_template(key)  # AgentConfig는 모르는 키를 거부하므로 떼어 낸다


def test_template_infos_cover_all_templates_with_names() -> None:
    infos = {i.key: i for i in list_template_infos()}
    assert set(infos) == set(list_template_keys())
    assert infos["workout"].name == "운동 기록" and infos["workout"].category_label == "건강"
    assert infos["ledger"].category == "finance" and infos["class_alarm"].category == "study"
    assert [i.key for i in list_template_infos()] == sorted(infos)


@pytest.mark.parametrize(
    "bad",
    [
        {"description": "", "icon": "pill", "category": "health"},
        {"description": "설명", "icon": "Pill", "category": "health"},
        {"description": "설명", "icon": "pill", "category": "nope"},
        {"description": "설명", "icon": "pill", "category": "health", "emoji": "💊"},
        {"description": "가" * 61, "icon": "pill", "category": "health"},
    ],
)
def test_meta_validation(bad: dict[str, str]) -> None:
    with pytest.raises(ValidationError):
        TemplateMeta.model_validate(bad)


def test_unknown_template_meta() -> None:
    with pytest.raises(KeyError):
        load_template_meta("nope")


# --- 운동 기록 ----------------------------------------------------------------


def test_workout_shape() -> None:
    config = config_of("workout")
    assert blocks(config.steps) == ["text_input", "llm_extract", "save_records"]
    assert config.triggers == [ManualInputTrigger(accepts=["text"])]
    (collection,) = config.collections
    fields = {f.key: f for f in collection.fields}
    assert {k: (f.type, f.required) for k, f in fields.items()} == {
        "date": ("datetime", False),
        "exercise": ("text", True),
        "weight": ("number", True),
        "sets": ("integer", True),
        "reps": ("integer", True),
        "memo": ("text", False),
    }
    assert fields["weight"].unit == "kg" and collection.display.primary_field == "exercise"
    # 볼륨(무게×세트×횟수)은 집계로 계산할 수 없어 세트 합계로 대신한다.
    assert [(s.field, s.agg, s.period) for s in collection.display.summaries] == [
        ("sets", "sum", "week"),
        (None, "count", "week"),
    ]
    (digest,) = config.outputs
    assert digest.block == "digest_report" and digest.config["collection"] == "workout"
    assert digest.trigger is not None
    fire = next_fire(digest.trigger.cron, datetime(2026, 12, 1, 9, tzinfo=SEOUL))
    assert (fire.weekday(), fire.hour, fire.minute) == (6, 21, 0)  # 일요일 21:00
    assert config.steps[1].config["collection"] == "workout"


# --- 하루 회고 ----------------------------------------------------------------


def test_reflection_shape() -> None:
    config = config_of("reflection")
    assert blocks(config.steps) == [
        "text_input", "llm_extract", "save_records", "recurring_reminder",
    ]  # fmt: skip
    (collection,) = config.collections
    fields = {f.key: f for f in collection.fields}
    assert fields["date"].type == "date"
    assert fields["mood"].type == "select" and fields["mood"].options == ["좋음", "보통", "별로"]
    assert [f.label for f in collection.fields] == [
        "날짜", "기분", "잘한 점", "아쉬운 점", "내일 할 것",
    ]  # fmt: skip
    (schedule,) = config.steps[3].config["schedules"]
    assert (schedule["time"], schedule["title"]) == ("22:30", "오늘 하루 어땠어?")
    # TODO: 컬렉션 id를 템플릿이 알 수 없어 빠른 입력(/new) 대신 컬렉션 목록으로 연결한다.
    assert schedule["deeplink"] == "dosirak://collections"
    (digest,) = config.outputs
    assert digest.trigger is not None
    fire = next_fire(digest.trigger.cron, datetime(2026, 12, 1, 9, tzinfo=SEOUL))
    assert (fire.weekday(), fire.hour, fire.minute) == (6, 22, 0)  # 일요일 22:00
    # 매일 00:05 예약 실행이 반복 알림 계획을 새로 만든다.
    assert [t.cron for t in config.triggers if isinstance(t, ScheduleTrigger)] == ["5 0 * * *"]


# --- 복용 알림 ----------------------------------------------------------------


def test_supplement_shape() -> None:
    config = config_of("supplement")
    assert blocks(config.steps) == ["recurring_reminder"]
    (schedule,) = config.steps[0].config["schedules"]
    assert (schedule["time"], schedule["title"]) == ("08:00", "아침 영양제")
    (action,) = schedule["actions"]
    assert action["label"] == "먹었어요"
    assert action["record"] == {
        "collection": "intake",
        "data": {"name": "아침 영양제", "taken": True},
    }
    (collection,) = config.collections
    assert {f.key: f.type for f in collection.fields} == {
        "taken_at": "datetime",
        "name": "text",
        "taken": "bool",
    }
    # 알림 버튼이 값을 채울 수 없는 시각(taken_at)은 필수가 아니어야 버튼 기록이 통과한다.
    assert [f.key for f in collection.fields if f.required] == ["name", "taken"]
    assert blocks(config.outputs) == ["digest_report"]


# --- 과제 공지 정리 -------------------------------------------------------------


def test_assignment_notice_shape() -> None:
    config = config_of("assignment_notice")
    assert blocks(config.steps) == ["text_input", "llm_extract", "save_assignments"]
    assert config.triggers == [ManualInputTrigger(accepts=["text"])]
    (collection,) = config.collections
    assert {f.key: (f.type, f.required) for f in collection.fields} == {
        "course": ("text", False),
        "title": ("text", True),
        "due_at": ("datetime", True),
    }
    save = config.steps[2].config
    assert save["collection"] == collection.key == config.steps[1].config["collection"]
    assert save["confirm_before_save"] is True
    # 과제를 저장하는 에이전트가 data_changed(assignments)를 구독하면 자기 저장으로 다시 실행된다.
    assert not any(t.type == "data_changed" for t in config.triggers)


def test_new_blocks_are_registered() -> None:
    load_blocks()
    assert "save_assignments" in BLOCK_REGISTRY
    used = {b for key in GENERAL for b in blocks(config_of(key).steps + config_of(key).outputs)}
    assert used <= set(BLOCK_REGISTRY)
