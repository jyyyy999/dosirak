"""AgentConfig.collections 스키마와 타입 변경 호환 규칙.

템플릿 예:
    "collections": [{
      "key": "workout", "name": "운동 기록",
      "fields": [
        {"key": "exercise", "label": "종목", "type": "text", "required": true},
        {"key": "weight", "label": "무게", "type": "number", "unit": "kg"},
        {"key": "minutes", "label": "운동 시간", "type": "duration_min"}
      ],
      "display": {
        "primary_field": "exercise",
        "summaries": [{"field": "minutes", "agg": "sum", "period": "week", "label": "이번 주 운동"}]
      }
    }]

규칙
- key는 snake_case이고 한 번 쓰면 바꾸지 않는다(이름·라벨은 바꿔도 된다).
- 필드를 설정에서 빼도 기록 데이터는 지우지 않는다. 저장된 스키마에 hidden으로 남는다.
- 기존 값이 그대로 유효한 타입 변경만 허용한다(COMPATIBLE_TYPE_CHANGES). 나머지는 거부한다.
- 금액(단위 '원')은 integer 타입만 쓴다(AGENTS.md: 금액은 원 단위 정수).

이 모듈은 app.engine.block이 import하므로 app 안의 다른 모듈을 import하지 않는다.
"""

import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

FieldType = Literal[
    "text", "number", "integer", "bool", "date", "datetime", "select", "tags", "duration_min"
]
AggFn = Literal["sum", "avg", "count", "max", "min"]
SummaryPeriod = Literal["day", "week", "month"]

TYPE_LABELS: dict[str, str] = {
    "text": "텍스트",
    "number": "숫자",
    "integer": "정수",
    "bool": "예/아니오",
    "date": "날짜",
    "datetime": "날짜·시간",
    "select": "선택",
    "tags": "태그",
    "duration_min": "시간(분)",
}
AGG_LABELS: dict[str, str] = {
    "sum": "합계",
    "avg": "평균",
    "count": "개수",
    "max": "최대",
    "min": "최소",
}
PERIOD_LABELS: dict[str, str] = {"day": "일간", "week": "주간", "month": "월간"}

NUMERIC_TYPES = frozenset({"number", "integer", "duration_min"})
OPTION_TYPES = frozenset({"select", "tags"})
MONEY_UNITS = frozenset({"원", "krw", "₩"})
# 기록 행의 컬럼·API 필드와 헷갈리지 않도록 data 필드 key로 쓰지 않는다.
RESERVED_FIELD_KEYS = frozenset({"id", "occurred_at", "source", "created_at", "updated_at"})

# (이전 타입, 새 타입): 이미 저장된 값을 바꾸지 않아도 새 타입으로 유효한 경우만.
COMPATIBLE_TYPE_CHANGES: frozenset[tuple[str, str]] = frozenset(
    {
        ("integer", "number"),
        ("integer", "duration_min"),
        ("duration_min", "integer"),
        ("duration_min", "number"),
        ("select", "text"),
    }
)

_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,49}$")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _check_key(value: str, what: str) -> str:
    if not _KEY_RE.match(value):
        raise ValueError(
            f"{what} key '{value}'는 영어 소문자로 시작하는 snake_case(최대 50자)여야 합니다."
        )
    return value


class CollectionField(_Strict):
    """기록 필드 하나."""

    key: str = Field(description="필드 키(snake_case). 한 번 정하면 바꾸지 않는다")
    label: str = Field(min_length=1, max_length=50, description="화면에 보일 한국어 이름")
    type: FieldType = Field(description="값 타입")
    unit: str | None = Field(
        default=None, max_length=12, description="단위. 예: kg, 원, 회. 금액(원)은 integer만"
    )
    options: list[str] | None = Field(
        default=None,
        description="선택지. select는 필수, tags는 선택(null이면 자유 태그), 다른 타입은 null",
    )
    required: bool = Field(default=False, description="기록마다 꼭 있어야 하는지")
    hidden: bool = Field(
        default=False, description="숨김. 화면·새 입력에서 빠지지만 기존 데이터는 유지"
    )

    @field_validator("key")
    @classmethod
    def _key(cls, value: str) -> str:
        _check_key(value, "필드")
        if value in RESERVED_FIELD_KEYS:
            raise ValueError(f"필드 key '{value}'는 예약어라 쓸 수 없습니다.")
        return value

    @model_validator(mode="after")
    def _options(self) -> "CollectionField":
        if self.type == "select" and not self.options:
            raise ValueError(f"필드 '{self.label}'(select)에는 options가 필요합니다.")
        if self.type in OPTION_TYPES and self.options is not None:
            if not self.options:
                raise ValueError(f"필드 '{self.label}'의 options가 비어 있습니다. 없으면 null.")
            if len(self.options) > 50:
                raise ValueError(f"필드 '{self.label}'의 options는 50개까지입니다.")
            if any(not option.strip() or len(option) > 50 for option in self.options):
                raise ValueError(f"필드 '{self.label}'의 options는 1~50자 문자열이어야 합니다.")
            if len(set(self.options)) != len(self.options):
                raise ValueError(f"필드 '{self.label}'의 options에 중복이 있습니다.")
        elif self.options is not None:
            raise ValueError(f"필드 '{self.label}': options는 select·tags 타입에만 씁니다.")
        if (
            self.unit is not None
            and self.unit.strip().lower() in MONEY_UNITS
            and self.type != "integer"
        ):
            raise ValueError(
                f"필드 '{self.label}': 금액(단위 '{self.unit}')은 integer 타입만 쓸 수 있습니다"
                "(원 단위 정수)."
            )
        return self


class CollectionSummary(_Strict):
    """화면에 보일 집계 하나. 기간 경계는 Asia/Seoul(주는 월요일 시작)."""

    field: str | None = Field(
        default=None, description="집계할 필드 key. count는 null이면 기록 수를 센다"
    )
    agg: AggFn = Field(description="sum·avg·max·min은 숫자형 필드만, count는 아무 필드나")
    period: SummaryPeriod = Field(description="day=오늘, week=이번 주, month=이번 달")
    label: str = Field(min_length=1, max_length=50, description="화면에 보일 이름")


class CollectionDisplay(_Strict):
    primary_field: str | None = Field(default=None, description="목록에서 제목처럼 보일 필드 key")
    summaries: list[CollectionSummary] = Field(default_factory=list, max_length=20)


class CollectionSpec(_Strict):
    """기록 모음 하나(예: 운동 기록). 에이전트 안에서 key가 유일하다."""

    key: str = Field(description="컬렉션 키(snake_case). 한 번 정하면 바꾸지 않는다")
    name: str = Field(min_length=1, max_length=100, description="화면에 보일 이름")
    fields: list[CollectionField] = Field(min_length=1, max_length=50)
    display: CollectionDisplay = Field(default_factory=CollectionDisplay)

    @field_validator("key")
    @classmethod
    def _key(cls, value: str) -> str:
        return _check_key(value, "컬렉션")

    @model_validator(mode="after")
    def _references(self) -> "CollectionSpec":
        by_key: dict[str, CollectionField] = {}
        for item in self.fields:
            if item.key in by_key:
                raise ValueError(f"컬렉션 '{self.name}': 필드 key '{item.key}'가 중복됩니다.")
            by_key[item.key] = item
        primary = self.display.primary_field
        if primary is not None and primary not in by_key:
            raise ValueError(f"컬렉션 '{self.name}': primary_field '{primary}' 필드가 없습니다.")
        for summary in self.display.summaries:
            if summary.field is None:
                if summary.agg != "count":
                    raise ValueError(
                        f"컬렉션 '{self.name}': 요약 '{summary.label}'({summary.agg})에는 "
                        "field가 필요합니다."
                    )
                continue
            target = by_key.get(summary.field)
            if target is None:
                raise ValueError(
                    f"컬렉션 '{self.name}': 요약 '{summary.label}'의 필드 "
                    f"'{summary.field}'가 없습니다."
                )
            if summary.agg != "count" and target.type not in NUMERIC_TYPES:
                raise ValueError(
                    f"컬렉션 '{self.name}': 요약 '{summary.label}'의 {summary.agg}는 숫자형 "
                    f"필드(number·integer·duration_min)만 됩니다. '{target.label}'은 "
                    f"{TYPE_LABELS[target.type]}입니다."
                )
        return self

    def field_map(self) -> dict[str, CollectionField]:
        return {item.key: item for item in self.fields}


def check_unique_collection_keys(collections: Sequence[CollectionSpec]) -> None:
    seen: set[str] = set()
    for collection in collections:
        if collection.key in seen:
            raise ValueError(f"컬렉션 key '{collection.key}'가 중복됩니다.")
        seen.add(collection.key)


def _as_specs(items: Iterable[CollectionSpec | Mapping[str, Any]]) -> list[CollectionSpec]:
    return [
        item if isinstance(item, CollectionSpec) else CollectionSpec.model_validate(dict(item))
        for item in items
    ]


def type_change_allowed(old: str, new: str) -> bool:
    return old == new or (old, new) in COMPATIBLE_TYPE_CHANGES


def check_collection_transition(
    previous: Iterable[CollectionSpec | Mapping[str, Any]],
    new: Iterable[CollectionSpec | Mapping[str, Any]],
) -> list[str]:
    """이전 컬렉션(저장된 스키마 포함, 숨긴 필드도) → 새 컬렉션 변경에서 거부할 이유 목록.

    같은 key의 필드가 기존 값과 호환되지 않는 타입으로 바뀌면 거부한다. 숨긴 필드를 같은 key로
    다시 넣을 때도 같은 규칙이다. 메시지는 편집기 재요청 루프가 LLM에 그대로 전달한다.
    """
    old_by_key = {spec.key: spec for spec in _as_specs(previous)}
    errors: list[str] = []
    for spec in _as_specs(new):
        old_spec = old_by_key.get(spec.key)
        if old_spec is None:
            continue
        old_fields = old_spec.field_map()
        for item in spec.fields:
            before = old_fields.get(item.key)
            if before is None or type_change_allowed(before.type, item.type):
                continue
            hidden_note = "(숨긴 필드) " if before.hidden else ""
            errors.append(
                f"컬렉션 '{spec.name}'의 필드 '{item.label}'({item.key}) {hidden_note}타입을 "
                f"{TYPE_LABELS[before.type]}에서 {TYPE_LABELS[item.type]}(으)로 바꿀 수 없습니다. "
                "기존 기록과 맞지 않습니다. 타입은 그대로 두거나, 새 key로 필드를 추가하고 "
                "기존 필드는 삭제(숨김)하세요."
            )
    return errors
