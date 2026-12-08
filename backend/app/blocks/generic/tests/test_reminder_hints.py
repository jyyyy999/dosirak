"""원문의 알림 시점·반복 읽기(llm_extract의 기록 후보 reminder_offset_min·repeat)."""

import pytest

from app.blocks.generic.llm_extract import reminder_fields
from app.blocks.generic.reminder_hints import ReminderHints, parse_hints, parse_offset, parse_repeat


@pytest.mark.parametrize(
    ("text", "offset"),
    [
        ("내일 4시 조별 모임 30분 전 알려줘", 30),
        ("금요일 발표 1시간 전에 알림", 60),
        ("치과 예약 한 시간 반 전에 알려줘", 90),
        ("시험 하루 전 알려줘", 1440),
        ("면접 2일 전에 알람 맞춰줘", 2880),
        ("10분전 깨워줘", 10),
        # 알림 말이 없거나 시점이 없으면 채우지 않는다.
        ("3일 전에 산 우유", None),
        ("점심 김밥 4,500원", None),
        ("내일 알려줘", None),
    ],
)
def test_offset_only_when_said(text: str, offset: int | None) -> None:
    assert parse_offset(text) == offset


@pytest.mark.parametrize(
    ("text", "repeat"),
    [
        ("매일 아침 영양제", "daily"),
        ("매주 월요일 9시 팀 회의", "weekly"),
        ("화요일마다 수영", "weekly"),
        ("매달 25일 월세", "monthly"),
        ("매년 3월 2일 엄마 생일", "yearly"),
        ("내일 4시 조별 모임", None),
    ],
)
def test_repeat_only_when_said(text: str, repeat: str | None) -> None:
    assert parse_repeat(text) == repeat


def test_llm_values_need_words_in_text() -> None:
    said = parse_hints("매주 월요일 팀 회의 30분 전 알려줘")
    assert said == ReminderHints(reminder_offset_min=30, repeat="weekly")
    # LLM 값이 있으면 그것을, 없거나 이상하면 원문에서 읽은 값을 쓴다.
    assert reminder_fields({"reminder_offset_min": 20, "repeat": None}, said) == {
        "reminder_offset_min": 20,
        "repeat": "weekly",
    }
    assert reminder_fields({"reminder_offset_min": -5}, said)["reminder_offset_min"] == 30
    # 원문에 말이 없으면 LLM이 지어낸 값은 버린다.
    nothing = parse_hints("내일 4시 조별 모임")
    assert reminder_fields({"reminder_offset_min": 30, "repeat": "daily"}, nothing) == {}
