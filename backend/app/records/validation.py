"""validate_record(스키마, data) → 정규화된 data 또는 필드별 오류.

정규화 규칙 (data_json에 그대로 저장되는 JSON 값)
- text: str(앞뒤 공백 제거, 최대 2000자). 빈 문자열은 값 없음으로 본다.
- number: int 또는 float. 문자열("12.5")·Decimal·bool·NaN·무한대는 거부. 정수/실수 구분을 유지한다.
- integer: int만(3.0 같은 float도 거부). 64비트 범위. 금액성 필드는 이 타입을 쓴다.
- duration_min: 0 이상 int(분).
- bool: True/False만(0·1·"true" 거부).
- date: "YYYY-MM-DD" 문자열 또는 date → "YYYY-MM-DD".
- datetime: tz가 있는 ISO 8601 문자열 또는 aware datetime → UTC ISO("...+00:00"). naive 거부.
- select: options 중 하나인 문자열.
- tags: 문자열 목록. options가 있으면 그 안에서만. 중복 제거, 순서 유지.
- None은 값 없음이다. 정규화된 data에서 빠진다.
- 스키마에 없는 키, 숨긴(hidden) 필드에 새 값을 쓰는 것은 오류다.
"""

import math
from collections.abc import Mapping
from datetime import UTC, date, datetime
from typing import Any

from app.records.formula import calculate
from app.records.spec import CollectionField, CollectionSpec

MAX_TEXT_CHARS = 2000
MAX_TAGS = 50
_INT64 = 2**63


class RecordValidationError(ValueError):
    """기록 검증 실패. errors는 {필드 key: 한국어 사유}."""

    def __init__(self, errors: dict[str, str]) -> None:
        super().__init__("; ".join(f"{key}: {reason}" for key, reason in errors.items()))
        self.errors = errors


class _Invalid(ValueError):
    pass


def _as_spec(schema: CollectionSpec | Mapping[str, Any]) -> CollectionSpec:
    if isinstance(schema, CollectionSpec):
        return schema
    return CollectionSpec.model_validate(dict(schema))


def _plain_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _text(value: Any, _field: CollectionField) -> str | None:
    if not isinstance(value, str):
        raise _Invalid("문자열이어야 합니다.")
    text = value.strip()
    if len(text) > MAX_TEXT_CHARS:
        raise _Invalid(f"{MAX_TEXT_CHARS}자 이하여야 합니다.")
    return text or None


def _number(value: Any, _field: CollectionField) -> int | float:
    if _plain_int(value):
        if not -_INT64 <= value < _INT64:
            raise _Invalid("저장할 수 있는 범위를 벗어났습니다.")
        return int(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise _Invalid("유한한 숫자여야 합니다.")
        return value
    raise _Invalid("숫자(정수 또는 실수)여야 합니다. 문자열은 받지 않습니다.")


def _integer(value: Any, _field: CollectionField) -> int:
    if not _plain_int(value):
        raise _Invalid("정수여야 합니다. 실수·문자열은 받지 않습니다.")
    if not -_INT64 <= value < _INT64:
        raise _Invalid("저장할 수 있는 범위를 벗어났습니다.")
    return int(value)


def _duration(value: Any, field: CollectionField) -> int:
    minutes = _integer(value, field)
    if minutes < 0:
        raise _Invalid("0 이상의 분(정수)이어야 합니다.")
    return minutes


def _bool(value: Any, _field: CollectionField) -> bool:
    if not isinstance(value, bool):
        raise _Invalid("true 또는 false여야 합니다.")
    return value


def _date(value: Any, _field: CollectionField) -> str:
    if isinstance(value, datetime):
        raise _Invalid("날짜(YYYY-MM-DD)여야 합니다. 시각은 받지 않습니다.")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, str) and len(value) == 10:
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            pass
    raise _Invalid("날짜는 YYYY-MM-DD 형식이어야 합니다.")


def _datetime(value: Any, _field: CollectionField) -> str:
    parsed: datetime | None = None
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            parsed = None
    if parsed is None:
        raise _Invalid("날짜·시간은 ISO 8601 형식이어야 합니다. 예: 2026-12-01T09:00:00+09:00")
    if parsed.tzinfo is None:
        raise _Invalid("시간대(+09:00 등)가 있어야 합니다.")
    return parsed.astimezone(UTC).isoformat()


def _select(value: Any, field: CollectionField) -> str:
    if not isinstance(value, str):
        raise _Invalid("문자열이어야 합니다.")
    if value not in (field.options or []):
        raise _Invalid(f"선택지({', '.join(field.options or [])}) 중 하나여야 합니다.")
    return value


def _tags(value: Any, field: CollectionField) -> list[str] | None:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise _Invalid("문자열 목록이어야 합니다.")
    tags: list[str] = []
    for item in value:
        tag = item.strip()
        if tag and tag not in tags:
            tags.append(tag)
    if len(tags) > MAX_TAGS:
        raise _Invalid(f"태그는 {MAX_TAGS}개까지입니다.")
    if field.options:
        unknown = [tag for tag in tags if tag not in field.options]
        if unknown:
            raise _Invalid(f"선택지에 없는 태그입니다: {', '.join(unknown)}")
    return tags or None


_NORMALIZERS = {
    "text": _text,
    "number": _number,
    "integer": _integer,
    "duration_min": _duration,
    "bool": _bool,
    "date": _date,
    "datetime": _datetime,
    "select": _select,
    "tags": _tags,
}


def validate_record(
    schema: CollectionSpec | Mapping[str, Any],
    data: Mapping[str, Any],
    *,
    partial: bool = False,
) -> dict[str, Any]:
    """기록 data를 컬렉션 스키마로 검증·정규화한다.

    Args:
        schema: CollectionSpec 또는 Collection.schema_json(숨긴 필드 포함).
        data: 필드 key → 값.
        partial: True면 data에 있는 키만 검사하고 required를 따지지 않는다(PATCH용).
            이때 값이 None인 키는 결과에 None으로 남는다(호출 쪽이 "지우기"로 해석).

    Returns:
        정규화된 data. partial=False면 None·빈 값은 빠진다.

    Raises:
        RecordValidationError: 필드별 오류.
    """
    spec = _as_spec(schema)
    fields = spec.field_map()
    errors: dict[str, str] = {}
    normalized: dict[str, Any] = {}

    if not isinstance(data, Mapping):
        raise RecordValidationError({"_": "기록 data는 객체여야 합니다."})

    for key, value in data.items():
        field = fields.get(key)
        if field is None:
            errors[key] = "컬렉션에 없는 필드입니다."
            continue
        if field.type == "computed":
            errors[key] = "계산 필드는 직접 입력할 수 없습니다."
            continue
        if field.hidden:
            if value is not None:
                errors[key] = "숨긴 필드라 새 값을 쓸 수 없습니다."
            elif partial:
                normalized[key] = None
            continue
        if value is None:
            if field.required:
                errors[key] = "필수 필드라 비울 수 없습니다."
            elif partial:
                normalized[key] = None
            continue
        try:
            result = _NORMALIZERS[field.type](value, field)
        except _Invalid as exc:
            errors[key] = str(exc)
            continue
        if result is None:
            if field.required:
                errors[key] = "필수 필드라 비울 수 없습니다."
            elif partial:
                normalized[key] = None
            continue
        normalized[key] = result

    if not partial:
        for field in spec.fields:
            if field.required and not field.hidden and field.key not in data:
                errors.setdefault(field.key, "필수 필드입니다.")

    if errors:
        raise RecordValidationError(errors)
    if not partial:
        project_record(spec, normalized)
    return normalized


def project_record(spec: CollectionSpec, data: Mapping[str, Any]) -> dict[str, Any]:
    try:
        return calculate(spec.definitions(), data)
    except ValueError as exc:
        raise RecordValidationError({"formula": str(exc)}) from exc
