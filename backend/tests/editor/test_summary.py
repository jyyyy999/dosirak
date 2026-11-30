"""diff 요약(코드 생성) 단위 테스트: 라벨 규칙, 값 표시, cron, 트리거, 블록 추가·삭제·순서."""

from typing import Any

import pytest

from app.editor.summary import (
    format_value,
    humanize_cron,
    parse_description,
    summarize_config_diff,
)
from app.engine.block import AgentConfig
from app.templates import load_template


@pytest.mark.parametrize(
    ("cron", "expected"),
    [
        ("0 21 * * *", "매일 21시"),
        ("0 21 * * sun", "일요일 21시"),
        ("30 9 * * mon-fri", "평일 9시 30분"),
        ("0 10 * * sat,sun", "주말 10시"),
        ("0 8 * * mon,wed,fri", "월·수·금요일 8시"),
        ("5 0 * * *", "매일 0시 5분"),
        ("0 9 1 * *", "매월 1일 9시"),
        ("0 9 * * mon-sun", "매일 9시"),
        ("*/30 * * * *", "cron '*/30 * * * *'"),
        ("0 9 * 3 *", "cron '0 9 * 3 *'"),
        ("0 9 * * fri-mon", "cron '0 9 * * fri-mon'"),
    ],
)
def test_humanize_cron(cron: str, expected: str) -> None:
    assert humanize_cron(cron) == expected


@pytest.mark.parametrize(
    ("description", "expected"),
    [
        ("월 예산(원)", ("월 예산", "원")),
        ("알림 기준(%). 예산 대비 사용 비율", ("알림 기준", "%")),
        ("과제 마감 알림(시간 전)", ("과제 마감 알림", "시간 전")),
        ("받는 입력 종류. 앱이 입력 화면을 고를 때 쓴다.", ("받는 입력 종류", "")),
        ("자동 저장 최소 신뢰도(0~1)", ("자동 저장 최소 신뢰도", "")),
        ("말투", ("말투", "")),
        (None, (None, "")),
    ],
)
def test_parse_description(description: str | None, expected: tuple[str | None, str]) -> None:
    assert parse_description(description) == expected


@pytest.mark.parametrize(
    ("value", "unit", "expected"),
    [
        (500000, "원", "500,000원"),
        ([80, 100], "%", "80%, 100%"),
        (True, "", "켜짐"),
        (None, "", "없음"),
        ([], "", "없음"),
        (0.7, "", "0.7"),
        ({"카페": 30000}, "원", "카페 30,000원"),
        ("", "", "(빈 값)"),
        ([{"a": 1}], "", '[{"a": 1}]'),
    ],
)
def test_format_value(value: Any, unit: str, expected: str) -> None:
    assert format_value(value, unit) == expected


def _ledger() -> dict[str, Any]:
    return AgentConfig.model_validate(load_template("ledger")).model_dump(mode="json")


def test_no_change_and_explicit_default_are_empty() -> None:
    config = _ledger()
    assert summarize_config_diff(config, config) == []
    explicit = _ledger()
    explicit["outputs"][0]["config"]["top_merchants"] = 3  # 기본값과 같다
    assert summarize_config_diff(config, explicit) == []


def test_reordered_triggers_are_ignored() -> None:
    old = AgentConfig.model_validate(load_template("class_alarm")).model_dump(mode="json")
    new = {**old, "triggers": list(reversed(old["triggers"]))}
    assert summarize_config_diff(old, new) == []


def test_trigger_add_and_change() -> None:
    old = _ledger()
    new = _ledger()
    new["triggers"].append({"type": "data_changed", "entity": "transactions"})
    new["outputs"][1]["trigger"] = {"type": "schedule", "cron": "0 9 * * *"}
    assert summarize_config_diff(old, new) == [
        "트리거 추가: 거래 변경 시 실행",
        "예산 알림: 실행 직후 → 매일 9시",
    ]


def test_block_removal_addition_and_reorder() -> None:
    old = _ledger()
    new = _ledger()
    new["steps"] = [old["steps"][3], *old["steps"][:3], old["steps"][4]]  # categorize를 맨 앞으로
    new["outputs"].append(
        {"block": "budget_alert", "config": {"monthly_budget": 100000, "thresholds_percent": [50]}}
    )
    lines = summarize_config_diff(old, new)
    assert lines == [
        "실행 순서 변경: "
        "카테고리 분류 → 결제 문자 읽기 → 카드 명세서 읽기 → 영수증 인식 → 거래 저장",
        "추가: 예산 알림 (월 예산 100,000원 · 알림 기준 50%)",
    ]


def test_unregistered_block_uses_raw_names() -> None:
    old = {"name": "x", "steps": [{"block": "mystery", "config": {"level": 1}}]}
    new = {"name": "x", "steps": [{"block": "mystery", "config": {"level": 2}}]}
    assert summarize_config_diff(old, new) == ["mystery · level: 1 → 2"]


def test_dict_field_change_per_key() -> None:
    old = _ledger()
    old["outputs"][1]["config"]["category_budgets"] = {"카페": 30000, "식비": 200000}
    new = _ledger()
    new["outputs"][1]["config"]["category_budgets"] = {"카페": 50000, "교통": 60000}
    assert summarize_config_diff(old, new) == [
        "예산 알림 · 카테고리별 월 한도 · 카페: 30,000원 → 50,000원",
        "예산 알림 · 카테고리별 월 한도 · 식비: 200,000원 → 없음",
        "예산 알림 · 카테고리별 월 한도 · 교통: 없음 → 60,000원",
    ]
