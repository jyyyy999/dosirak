"""validate_record: 타입별 정규화와 필드별 오류."""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest

from app.records.spec import CollectionSpec
from app.records.validation import RecordValidationError, validate_record

SPEC = CollectionSpec.model_validate(
    {
        "key": "all_types",
        "name": "모든 타입",
        "fields": [
            {"key": "title", "label": "제목", "type": "text", "required": True},
            {"key": "score", "label": "점수", "type": "number"},
            {"key": "count", "label": "개수", "type": "integer"},
            {"key": "price", "label": "가격", "type": "integer", "unit": "원"},
            {"key": "done", "label": "완료", "type": "bool"},
            {"key": "day", "label": "날짜", "type": "date"},
            {"key": "at", "label": "시각", "type": "datetime"},
            {"key": "mood", "label": "기분", "type": "select", "options": ["좋음", "보통", "나쁨"]},
            {"key": "tags", "label": "태그", "type": "tags"},
            {"key": "kinds", "label": "종류", "type": "tags", "options": ["유산소", "근력"]},
            {"key": "minutes", "label": "시간", "type": "duration_min"},
            {"key": "old", "label": "옛 필드", "type": "text", "hidden": True},
        ],
    }
)


def _ok(data: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
    return validate_record(SPEC, {"title": "t", **data}, **kwargs)


def _error(data: dict[str, Any], **kwargs: Any) -> dict[str, str]:
    with pytest.raises(RecordValidationError) as info:
        validate_record(SPEC, {"title": "t", **data}, **kwargs)
    return info.value.errors


def test_normalizes_all_types() -> None:
    result = _ok(
        {
            "title": "  벤치프레스 ",
            "score": 7.5,
            "count": 3,
            "price": -4500,
            "done": False,
            "day": "2026-12-01",
            "at": "2026-12-01T09:00:00+09:00",
            "mood": "좋음",
            "tags": ["아침", " 아침", "", "야외"],
            "kinds": ["근력"],
            "minutes": 0,
        }
    )
    assert result == {
        "title": "벤치프레스",
        "score": 7.5,
        "count": 3,
        "price": -4500,
        "done": False,
        "day": "2026-12-01",
        "at": "2026-12-01T00:00:00+00:00",
        "mood": "좋음",
        "tags": ["아침", "야외"],
        "kinds": ["근력"],
        "minutes": 0,
    }


def test_number_keeps_int_and_float_distinct() -> None:
    assert _ok({"score": 7})["score"] == 7
    assert isinstance(_ok({"score": 7})["score"], int)
    assert isinstance(_ok({"score": 7.0})["score"], float)


def test_python_date_and_datetime_objects() -> None:
    result = _ok({"day": date(2026, 12, 1), "at": datetime(2026, 12, 1, 3, tzinfo=UTC)})
    assert result["day"] == "2026-12-01"
    assert result["at"] == "2026-12-01T03:00:00+00:00"
    assert _ok({"at": "2026-12-01T03:00:00Z"})["at"] == "2026-12-01T03:00:00+00:00"


@pytest.mark.parametrize(
    ("data", "field", "reason"),
    [
        ({"score": "12.5"}, "score", "문자열은 받지 않습니다"),
        ({"score": Decimal("12.5")}, "score", "숫자"),
        ({"score": True}, "score", "숫자"),
        ({"score": float("nan")}, "score", "유한한"),
        ({"count": 3.0}, "count", "정수여야"),
        ({"count": "3"}, "count", "정수여야"),
        ({"price": 4500.5}, "price", "정수여야"),
        ({"count": 2**63}, "count", "범위"),
        ({"done": 1}, "done", "true 또는 false"),
        ({"done": "true"}, "done", "true 또는 false"),
        ({"day": "2026/12/01"}, "day", "YYYY-MM-DD"),
        ({"day": datetime(2026, 12, 1, tzinfo=UTC)}, "day", "시각은 받지 않습니다"),
        ({"at": "2026-12-01T09:00:00"}, "at", "시간대"),
        ({"at": "어제"}, "at", "ISO 8601"),
        ({"mood": "최고"}, "mood", "선택지"),
        ({"tags": "아침"}, "tags", "문자열 목록"),
        ({"kinds": ["요가"]}, "kinds", "선택지에 없는 태그"),
        ({"minutes": -5}, "minutes", "0 이상"),
        ({"title": 3}, "title", "문자열"),
        ({"title": "x" * 2001}, "title", "2000자"),
        ({"unknown": 1}, "unknown", "없는 필드"),
        ({"old": "새 값"}, "old", "숨긴 필드"),
    ],
)
def test_field_errors(data: dict[str, Any], field: str, reason: str) -> None:
    errors = _error(data)
    assert reason in errors[field], errors


def test_multiple_errors_reported_per_field() -> None:
    errors = _error({"count": 1.5, "mood": "x", "minutes": -1})
    assert set(errors) == {"count", "mood", "minutes"}


def test_required_field_missing_or_blank() -> None:
    with pytest.raises(RecordValidationError) as info:
        validate_record(SPEC, {"score": 1})
    assert info.value.errors == {"title": "필수 필드입니다."}
    assert "비울 수 없습니다" in _error({"title": "   "})["title"]
    assert "비울 수 없습니다" in _error({"title": None})["title"]


def test_none_and_empty_values_are_dropped() -> None:
    assert _ok({"score": None, "tags": [], "kinds": None}) == {"title": "t"}


def test_partial_skips_required_and_keeps_none_for_deletion() -> None:
    assert validate_record(SPEC, {"score": None, "count": 2}, partial=True) == {
        "score": None,
        "count": 2,
    }
    assert validate_record(SPEC, {"old": None}, partial=True) == {"old": None}
    with pytest.raises(RecordValidationError):
        validate_record(SPEC, {"title": None}, partial=True)


def test_accepts_stored_schema_json() -> None:
    assert validate_record(SPEC.model_dump(mode="json"), {"title": "x"}) == {"title": "x"}


def test_non_mapping_data_rejected() -> None:
    with pytest.raises(RecordValidationError):
        validate_record(SPEC, ["x"])  # type: ignore[arg-type]
