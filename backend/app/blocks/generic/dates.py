from datetime import UTC, datetime, timedelta

from app.engine.block import SEOUL

_WEEKDAYS = ("월요일", "화요일", "수요일", "목요일", "금요일", "토요일", "일요일")
_DAYS_AGO = {"오늘": 0, "어제": 1, "그제": 2, "그저께": 2}


def resolve_occurred_at(expression: str | None, now: datetime) -> tuple[datetime, bool]:
    """추출된 날짜 표현을 UTC 시각과 추정 여부로 변환한다."""
    if expression is None:
        return now.astimezone(UTC), True

    local = now.astimezone(SEOUL)
    expression = expression.strip()
    days = _DAYS_AGO.get(expression)
    if expression in _WEEKDAYS:
        days = (local.weekday() - _WEEKDAYS.index(expression)) % 7
    if days is not None:
        return (local - timedelta(days=days)).astimezone(UTC), False

    try:
        parsed = datetime.fromisoformat(expression)
    except ValueError as exc:
        raise ValueError("기록의 날짜 표현을 해석할 수 없습니다.") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=SEOUL)
    return parsed.astimezone(UTC), False
