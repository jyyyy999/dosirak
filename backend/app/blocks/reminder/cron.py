"""5필드 cron 해석(분 시 일 월 요일). 순수 함수만 둔다.

- 시각은 Asia/Seoul 벽시계 기준이다(호출하는 쪽이 날짜를 서울 기준으로 넘긴다).
- 지원: `*`, `*/n`, `a`, `a-b`, `a-b/n`, `a/n`, 쉼표 목록.
- 요일 칸은 엔진의 ScheduleTrigger와 같이 이름(mon..sun)만 쓴다. 숫자는 cron(0=일)과 APScheduler
  (0=월)가 달라 혼동되므로 거부한다. 예: `0 21 * * mon-fri`.
- 일(day-of-month)과 요일이 둘 다 제한돼 있으면 표준 cron처럼 둘 중 하나만 맞아도 울린다.
"""

from dataclasses import dataclass
from datetime import date, time

_DOW_NAMES = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}  # weekday()


@dataclass(frozen=True)
class CronSpec:
    minutes: frozenset[int]
    hours: frozenset[int]
    days: frozenset[int]
    months: frozenset[int]
    weekdays: frozenset[int]  # 파이썬 weekday(): 월=0 ... 일=6
    days_restricted: bool
    weekdays_restricted: bool

    @property
    def fires_per_day(self) -> int:
        return len(self.minutes) * len(self.hours)


def _number(token: str, names: dict[str, int] | None) -> int:
    lowered = token.lower()
    if names and lowered in names:
        return names[lowered]
    if names or not token.isdigit():
        raise ValueError(f"cron 값을 읽을 수 없습니다: '{token}'")
    return int(token)


def _expand_field(text: str, low: int, high: int, names: dict[str, int] | None = None) -> set[int]:
    values: set[int] = set()
    for part in text.split(","):
        if not part:
            raise ValueError("cron 필드에 빈 항목이 있습니다.")
        base, slash, step_text = part.partition("/")
        if slash:
            if not step_text.isdigit() or int(step_text) < 1:
                raise ValueError(f"cron 간격이 올바르지 않습니다: '{part}'")
            step = int(step_text)
        else:
            step = 1
        if base == "*":
            start, end = low, high
        elif "-" in base:
            first, _, last = base.partition("-")
            start, end = _number(first, names), _number(last, names)
        else:
            start = _number(base, names)
            end = high if slash else start
        if not (low <= start <= high and low <= end <= high) or start > end:
            raise ValueError(f"cron 값이 범위({low}~{high})를 벗어났습니다: '{part}'")
        values.update(range(start, end + 1, step))
    return values


def parse_cron(expression: str) -> CronSpec:
    """cron 문자열을 해석한다. 잘못되면 한국어 메시지의 ValueError."""
    fields = expression.split()
    if len(fields) != 5:
        raise ValueError("cron은 '분 시 일 월 요일' 5칸이어야 합니다. 예: 0 21 * * 1-5")
    minute, hour, day, month, weekday = fields
    if any(char.isdigit() for char in weekday.partition("/")[0]):
        raise ValueError("cron 요일 칸은 숫자 대신 이름(mon..sun)이나 '*'만 씁니다. 예: mon-fri")
    return CronSpec(
        minutes=frozenset(_expand_field(minute, 0, 59)),
        hours=frozenset(_expand_field(hour, 0, 23)),
        days=frozenset(_expand_field(day, 1, 31)),
        months=frozenset(_expand_field(month, 1, 12)),
        weekdays=frozenset(_expand_field(weekday, 0, 6, _DOW_NAMES)),
        days_restricted=not day.startswith("*"),
        weekdays_restricted=not weekday.startswith("*"),
    )


def matches_day(spec: CronSpec, day: date) -> bool:
    if day.month not in spec.months:
        return False
    day_ok = day.day in spec.days
    weekday_ok = day.weekday() in spec.weekdays
    if spec.days_restricted and spec.weekdays_restricted:
        return day_ok or weekday_ok
    return day_ok and weekday_ok


def times_on(spec: CronSpec, day: date) -> list[time]:
    """그 날짜에 울리는 벽시계 시각(오름차순). 맞지 않는 날이면 빈 목록."""
    if not matches_day(spec, day):
        return []
    return [time(hour, minute) for hour in sorted(spec.hours) for minute in sorted(spec.minutes)]
