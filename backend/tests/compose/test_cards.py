"""카드 요약 규칙. 모바일 `src/features/lunchbox/__tests__/catalog.test.ts`의 같은 표와 맞춘다."""

from dataclasses import dataclass, field
from typing import Any

import pytest

from app.compose.cards import CollectionLabels, FieldLabel, card_summary


@dataclass
class Meta:
    category: str
    display_name: str = "재료"
    description: str = "설명"
    text_templates: list[str] = field(default_factory=list)


COLLECTIONS = [
    CollectionLabels(
        key="diet",
        name="식단",
        fields=[FieldLabel(key="kind", label="종류"), FieldLabel(key="memo", label="메모")],
    ),
    CollectionLabels(key="shifts", name="알바 근무", fields=[]),
]

# (config, meta, 기대 문장) — 모바일 테스트와 같은 표
CASES: list[tuple[dict[str, Any], Meta | None, str]] = [
    ({"collection": "diet"}, Meta("언제", text_templates=["title_template"]), "식단의 시간이 되면"),
    (
        {"title_template": "{name} 먹기"},
        Meta("출력", text_templates=["title_template"]),
        "{name} 먹기",
    ),
    (
        {"schedules": [{"time": "08:00", "title": "약"}, {"time": "21:00", "title": "약"}]},
        Meta("언제"),
        "08:00, 21:00에 약",
    ),
    ({"collection": "meds"}, Meta("언제"), "meds의 시간이 되면"),
    ({"rules": [{"field": "kind", "op": "=", "value": "약"}]}, Meta("조건"), "종류가 약일 때"),
    ({"rules": [{"field": "memo", "op": "=", "value": True}]}, Meta("조건"), "메모가 true일 때"),
    (
        {"rules": [{"op": "exists_in", "collection": "shifts"}]},
        Meta("조건"),
        "알바 근무 기록이 있으면",
    ),
    ({"rules": [{"op": "not_exists_in", "collection": "x"}]}, Meta("조건"), "x 기록이 없으면"),
    ({"title": "주간 요약"}, Meta("출력"), "주간 요약"),
    ({}, Meta("동작", description=""), "재료"),
    ({}, None, "알 수 없는 재료"),
]


@pytest.mark.parametrize(("config", "meta", "expected"), CASES)
def test_card_summary_matches_mobile(
    config: dict[str, Any], meta: Meta | None, expected: str
) -> None:
    assert card_summary(config, meta, COLLECTIONS) == expected
