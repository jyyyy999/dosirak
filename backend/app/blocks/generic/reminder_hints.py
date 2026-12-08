"""원문에서 알림 시점("30분 전 알려줘")과 반복("매주")을 읽는다. 말이 있을 때만 값을 준다.

llm_extract가 기록 후보(RecordCandidate)의 reminder_offset_min·repeat를 채울 때 쓴다. LLM이 준 값도
원문에 그런 말이 있을 때만 받는다(없는 값을 지어내지 않게).
"""

import re
from dataclasses import dataclass
from typing import Literal

Repeat = Literal["daily", "weekly", "monthly", "yearly"]
MAX_OFFSET_MIN = 525600

_NOTIFY = re.compile(r"알려|알림|알람|리마인드|깨워|울려")
_NUMBERS = {
    "한": 1,
    "두": 2,
    "세": 3,
    "네": 4,
    "다섯": 5,
    "여섯": 6,
    "일곱": 7,
    "여덟": 8,
    "열": 10,
}
_NUM = r"(\d{1,4}|한|두|세|네|다섯|여섯|일곱|여덟|열)"
_OFFSET = re.compile(
    rf"(?:(?P<days>하루|이틀|사흘|{_NUM}\s*일)\s*)?"
    rf"(?:(?P<hours>{_NUM}\s*시간|반\s*시간)\s*)?"
    rf"(?:(?P<half>반)\s*)?"
    rf"(?:(?P<minutes>{_NUM}\s*분)\s*)?"
    r"전"
)
_REPEATS: tuple[tuple[Repeat, re.Pattern[str]], ...] = (
    ("daily", re.compile(r"매일|날마다|하루마다|매일매일")),
    ("weekly", re.compile(r"매주|주마다|일주일마다|[월화수목금토일]요일마다")),
    ("monthly", re.compile(r"매달|매월|달마다|한\s*달마다")),
    ("yearly", re.compile(r"매년|해마다|매해|일 년마다|1년마다")),
)


@dataclass(frozen=True)
class ReminderHints:
    reminder_offset_min: int | None = None
    repeat: Repeat | None = None


def _number(text: str) -> int:
    digits = re.search(r"\d+", text)
    if digits:
        return int(digits.group())
    word = next((w for w in sorted(_NUMBERS, key=len, reverse=True) if w in text), None)
    return _NUMBERS[word] if word else 0


def parse_offset(text: str) -> int | None:
    """'30분 전 알려줘' → 30, '1시간 반 전에 알림' → 90, '하루 전 알려줘' → 1440.

    알림 말(알려·알림·알람…)이 없으면 None.
    """
    if not _NOTIFY.search(text):
        return None
    for match in _OFFSET.finditer(text):
        days, hours, half, minutes = (match.group(k) for k in ("days", "hours", "half", "minutes"))
        if not (days or hours or minutes):
            continue
        total = 0
        if days:
            total += {"하루": 1, "이틀": 2, "사흘": 3}.get(days, 0) * 1440 or _number(days) * 1440
        if hours:
            total += 30 if hours.startswith("반") else _number(hours) * 60
        if half and hours and not hours.startswith("반"):
            total += 30
        if minutes:
            total += _number(minutes)
        if 0 < total <= MAX_OFFSET_MIN:
            return total
    return None


def parse_repeat(text: str) -> Repeat | None:
    for value, pattern in _REPEATS:
        if pattern.search(text):
            return value
    return None


def parse_hints(text: str) -> ReminderHints:
    return ReminderHints(reminder_offset_min=parse_offset(text), repeat=parse_repeat(text))
