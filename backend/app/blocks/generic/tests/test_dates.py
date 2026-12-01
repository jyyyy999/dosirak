from datetime import UTC, datetime

import pytest

from app.blocks.generic.dates import resolve_occurred_at


@pytest.mark.parametrize(
    ("expression", "day", "estimated"),
    [(None, 1, True), ("어제", 30, False), ("월요일", 30, False), ("화요일", 1, False)],
)
def test_relative_dates(expression: str | None, day: int, estimated: bool) -> None:
    # 한국은 화요일 00시, UTC는 아직 월요일이다.
    now = datetime(2026, 11, 30, 15, tzinfo=UTC)
    expected = datetime(2026, 11, 29 if day == 30 else 30, 15, tzinfo=UTC)
    assert resolve_occurred_at(expression, now) == (expected, estimated)
