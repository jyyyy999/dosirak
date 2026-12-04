"""cron ↔ 사람이 읽는 시간 표현 변환.

화면에는 cron 문자열을 보여주지 않는다. "매일 08:00", "평일 21:00", "매주 월요일 08:00"처럼 읽고,
문장 빈칸에서는 요일(weekdays)과 시각(times)으로 나눠 고친 뒤 다시 cron으로 합친다.
일·월 칸을 쓰거나 범위·간격(*/5 등)을 쓰는 cron은 표현하지 않고 "직접 설정된 시간"으로 둔다.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

WEEKDAYS: tuple[str, ...] = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
WEEKDAY_LABELS: dict[str, str] = dict(zip(WEEKDAYS, "월화수목금토일", strict=True))
CUSTOM_LABEL = "직접 설정된 시간"
_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
_DAY_NAME = "|".join(WEEKDAYS)


class CronTextError(ValueError):
    """사람이 읽는 시간 표현을 cron으로 바꿀 수 없음. 메시지는 한국어."""


@dataclass(frozen=True)
class CronSlots:
    """cron을 문장 빈칸으로 나눈 값. weekdays가 비면 매일."""

    times: list[str]
    weekdays: list[str]


def _numbers(token: str, high: int) -> list[int] | None:
    if not re.fullmatch(r"\d{1,2}(,\d{1,2})*", token):
        return None
    values = sorted({int(part) for part in token.split(",")})
    return values if all(0 <= v <= high for v in values) else None


def _weekdays(token: str) -> list[str] | None:
    if token == "*":
        return []
    days: set[str] = set()
    for part in token.split(","):
        found = re.fullmatch(rf"({_DAY_NAME})(?:-({_DAY_NAME}))?", part)
        if found is None:
            return None
        start = WEEKDAYS.index(found[1])
        end = WEEKDAYS.index(found[2] or found[1])
        if end < start:
            return None
        days.update(WEEKDAYS[start : end + 1])
    ordered = [d for d in WEEKDAYS if d in days]
    return [] if len(ordered) == len(WEEKDAYS) else ordered


def cron_to_slots(cron: str) -> CronSlots | None:
    """요일과 시각만 쓰는 cron이면 빈칸 값으로 나눈다. 표현할 수 없으면 None."""
    parts = cron.lower().split()
    if len(parts) != 5:
        return None
    minute, hour, day, month, weekday = parts
    minutes, hours, days = _numbers(minute, 59), _numbers(hour, 23), _weekdays(weekday)
    if day != "*" or month != "*" or minutes is None or hours is None or days is None:
        return None
    return CronSlots([f"{h:02d}:{m:02d}" for h in hours for m in minutes], days)


def monthly_text(cron: str) -> str | None:
    """매달 같은 날·시각 cron이면 '매달 1일 09:00'. 빈칸으로 고칠 수는 없어 글로만 보여준다."""
    parts = cron.lower().split()
    if len(parts) != 5:
        return None
    minute, hour, day, month, weekday = parts
    minutes, hours, days = _numbers(minute, 59), _numbers(hour, 23), _numbers(day, 31)
    if month != "*" or weekday != "*" or not minutes or not hours or not days or 0 in days:
        return None
    times = ", ".join(f"{h:02d}:{m:02d}" for h in hours for m in minutes)
    return "매달 " + "·".join(f"{d}일" for d in days) + " " + times


def weekday_token(weekdays: Sequence[str]) -> str:
    """요일 목록을 cron 요일 칸으로. 비었거나 7일 모두면 '*', 이어지면 'mon-fri'."""
    unknown = [d for d in weekdays if d not in WEEKDAYS]
    if unknown:
        raise CronTextError("요일을 다시 골라 주세요.")
    indexes = sorted({WEEKDAYS.index(d) for d in weekdays})
    if not indexes or len(indexes) == len(WEEKDAYS):
        return "*"
    runs: list[list[int]] = []
    for i in indexes:
        if runs and runs[-1][-1] == i - 1:
            runs[-1].append(i)
        else:
            runs.append([i])
    return ",".join(
        f"{WEEKDAYS[r[0]]}-{WEEKDAYS[r[-1]]}" if len(r) >= 3 else ",".join(WEEKDAYS[i] for i in r)
        for r in runs
    )


def slots_to_crons(times: Sequence[str], weekdays: Sequence[str]) -> list[str]:
    """시각·요일 빈칸 값을 cron 목록으로 합친다.

    cron 한 줄은 '시 목록 × 분 목록'만 표현하므로, 시마다 분이 다르면
    같은 분끼리 나눠 여러 줄을 만든다.
    """
    pairs: dict[int, set[int]] = {}
    for value in times:
        found = _TIME_RE.match(str(value))
        if found is None:
            raise CronTextError("시각은 00:00 형식으로 골라 주세요.")
        pairs.setdefault(int(found[1]), set()).add(int(found[2]))
    if not pairs:
        raise CronTextError("시각을 하나 이상 골라 주세요.")
    day = weekday_token(weekdays)
    groups: dict[tuple[int, ...], list[int]] = {}
    for hour in sorted(pairs):
        groups.setdefault(tuple(sorted(pairs[hour])), []).append(hour)
    return [
        f"{','.join(map(str, minutes))} {','.join(map(str, hours))} * * {day}"
        for minutes, hours in groups.items()
    ]


def weekdays_text(weekdays: Sequence[str]) -> str:
    ordered = [d for d in WEEKDAYS if d in weekdays]
    if not ordered or len(ordered) == len(WEEKDAYS):
        return "매일"
    if ordered == list(WEEKDAYS[:5]):
        return "평일"
    if ordered == list(WEEKDAYS[5:]):
        return "주말"
    return "매주 " + "·".join(WEEKDAY_LABELS[d] for d in ordered) + "요일"


def describe_cron(cron: str) -> str:
    """'0 8 * * *' → '매일 08:00', '0 21 * * mon-fri' → '평일 21:00'."""
    slots = cron_to_slots(cron)
    if slots is None:
        return CUSTOM_LABEL
    return f"{weekdays_text(slots.weekdays)} {', '.join(slots.times)}"


def parse_schedule_text(text: str) -> str:
    """describe_cron의 반대. '매주 월·수요일 08:00, 21:00' → '0 8,21 * * mon,wed'.

    Raises:
        CronTextError: 표현을 읽을 수 없거나 cron 한 줄로 합칠 수 없음.
    """
    found = re.fullmatch(
        r"\s*(매일|평일|주말|매주 ([월화수목금토일](?:·[월화수목금토일])*)(?:요일)?)\s+(.+?)\s*",
        text,
    )
    if found is None:
        raise CronTextError("'매일 08:00', '평일 21:00', '매주 월요일 08:00'처럼 적어 주세요.")
    labels = {label: day for day, label in WEEKDAY_LABELS.items()}
    named = {"매일": [], "평일": list(WEEKDAYS[:5]), "주말": list(WEEKDAYS[5:])}
    days = named[found[1]] if found[1] in named else [labels[c] for c in found[2].split("·")]
    crons = slots_to_crons([t.strip() for t in found[3].split(",")], days)
    if len(crons) != 1:
        raise CronTextError("시마다 분이 다른 시각은 한 번에 정할 수 없어요.")
    return crons[0]
