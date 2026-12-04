"""조립 화면과 말로 만들기 미리보기의 재료 설명.

모바일 lunchbox/cardSummary.ts와 문구를 맞춘다. 두 구현은 같은 스냅샷을 검사한다.
"""

import re
from collections.abc import Mapping, Sequence
from typing import Any, Protocol

from pydantic import BaseModel, Field

from app.records.spec import AGG_LABELS, PERIOD_LABELS, CollectionSummary

INPUT_PIPELINE = ("text_input", "llm_extract", "save_records")
WEEKDAYS = dict(
    zip(("mon", "tue", "wed", "thu", "fri", "sat", "sun"), "월화수목금토일", strict=True)
)
DATE_OPS = {"오늘": "오늘", "이번주": "이번 주", "지남": "지남", "비어있음": "비어 있음"}


class CardMeta(Protocol):
    @property
    def display_name(self) -> str: ...

    @property
    def description(self) -> str: ...

    @property
    def text_templates(self) -> list[str]: ...


class FieldLabel(BaseModel):
    key: str
    label: str


class CollectionLabels(BaseModel):
    key: str
    name: str
    fields: list[FieldLabel]
    summaries: list[CollectionSummary] = Field(default_factory=list)


def _objects(value: Any) -> list[dict[str, Any]]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _source(key: Any, collections: Sequence[CollectionLabels]) -> CollectionLabels | None:
    return next((c for c in collections if c.key == key), None)


def _field(key: Any, collections: Sequence[CollectionLabels]) -> str:
    return next((f.label for c in collections for f in c.fields if f.key == key), "필드")


def _collection_name(source: CollectionLabels | None) -> str:
    return source.name if source else "대상 기록"


def _particle(name: str, vowel: str, consonant: str) -> str:
    last = ord(name[-1]) if name else 0
    return vowel if 0xAC00 <= last <= 0xD7A3 and (last - 0xAC00) % 28 == 0 else consonant


def _value(value: Any) -> str:
    if isinstance(value, bool):
        return "체크" if value else "미체크"
    if value is None:
        return "없음"
    if isinstance(value, list):
        return ", ".join(map(_value, value))
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _rules(
    config: Any, fields: Sequence[CollectionLabels], collections: Sequence[CollectionLabels]
) -> str:
    if not isinstance(config, dict):
        return ""
    rules = [_rule(r, fields, collections) for r in _objects(config.get("rules"))]
    if not rules and config.get("match") == "any":
        return "맞는 조건 없음"
    return (" 또는 " if config.get("match") == "any" else " 그리고 ").join(rules)


def _rule(
    rule: dict[str, Any],
    fields: Sequence[CollectionLabels],
    collections: Sequence[CollectionLabels],
) -> str:
    op = rule.get("op")
    if op in ("exists_in", "not_exists_in"):
        other = _source(rule.get("collection"), collections)
        name = _collection_name(other)
        if not name.endswith("기록"):
            name += " 기록"
        day = ""
        if rule.get("same_day") is not False:
            date_field, other_date_field = rule.get("date_field"), rule.get("other_date_field")
            if date_field or other_date_field:
                own_date = _field(date_field, fields) if date_field else "기준 시각"
                other_date = (
                    _field(other_date_field, [other] if other else [])
                    if other_date_field
                    else "기록 시각"
                )
                own_particle = _particle(own_date, "와", "과")
                other_particle = _particle(other_date, "가", "이")
                day = f"{own_date}{own_particle} {other_date}{other_particle} 같은 날 "
            else:
                day = "같은 날 "
        filters = _rules(rule, [other] if other else [], collections)
        if filters:
            name += f"({filters})"
        return day + name + ("이 있음" if op == "exists_in" else "이 없음")
    name = _field(rule.get("field"), fields)
    if op in DATE_OPS:
        return f"{name} {DATE_OPS[op]}"
    value = _value(rule.get("value"))
    if op == "=":
        return f"{name}{_particle(name, '가', '이')} {value}"
    operators = {"!=": "제외", "<": "미만", ">": "초과"}
    return f"{name} {value} {operators.get(op, '조건')}"


def _single_op(config: Any) -> Any:
    rules = _objects(config.get("rules")) if isinstance(config, dict) else []
    return rules[0].get("op") if len(rules) == 1 else None


def _when(
    config: Any, fields: Sequence[CollectionLabels], collections: Sequence[CollectionLabels]
) -> str:
    rules = _rules(config, fields, collections)
    if not rules:
        return "항상"
    op = _single_op(config)
    if op in ("exists_in", "not_exists_in"):
        return rules[:-1] + "으면"
    if op == "=":
        return rules + "일 때"
    return rules + " 조건이면"


def _weekday_label(days: Sequence[str]) -> str:
    ordered = [label for key, label in WEEKDAYS.items() if key in days]
    if len(ordered) == 7:
        return "매일"
    if ordered == list("월화수목금"):
        return "평일"
    if ordered == list("토일"):
        return "주말"
    return "·".join(ordered) + "요일" if ordered else "선택한 요일 없음"


def _cron_label(cron: str, *, either_day: bool = False) -> str:
    parts = cron.lower().split()
    if len(parts) != 5:
        return "예약 시각"
    minute, hour, day, month, weekday = parts
    date = []
    if month != "*":
        date.append(f"{month}월")
    month_day = f"{day}일" if day != "*" else ""
    if month_day and not date and weekday == "*":
        month_day = "매월 " + month_day
    week_day = ""
    if weekday != "*":
        if weekday == "mon-fri":
            week_day = "평일"
        elif all(token in WEEKDAYS for token in weekday.split(",")):
            week_day = _weekday_label(weekday.split(","))
        else:
            week_day = re.sub(r"[a-z]{3}", lambda m: WEEKDAYS.get(m[0], m[0]), weekday)
            week_day = week_day.replace("-", "~") + "요일"
    if (
        month_day
        and week_day
        and either_day
        and not day.startswith("*")
        and not weekday.startswith("*")
    ):
        date.append(f"{month_day} 또는 {week_day}")
    else:
        date.extend(x for x in (month_day, week_day) if x)
    times = (
        ", ".join(f"{int(h):02d}:{int(m):02d}" for h in hour.split(",") for m in minute.split(","))
        if re.fullmatch(r"[0-9,]+", hour)
        and re.fullmatch(r"[0-9,]+", minute)
        and all(s.isdigit() for s in [*hour.split(","), *minute.split(",")])
        else f"{hour}시 {minute}분".replace("*시", "매시간")
        .replace("*분", "매분")
        .replace("-", "~")
    )
    return f"{' '.join(date) or '매일'} {times}"


def _recurring(values: Mapping[str, Any]) -> str:
    grouped: dict[tuple[str, str, bool], list[str]] = {}
    for schedule in _objects(values.get("schedules")):
        title, body = schedule.get("title"), schedule.get("body")
        message = " / ".join(s for s in (title, body) if isinstance(s, str) and s)
        cron, at = schedule.get("cron"), schedule.get("time")
        if isinstance(cron, str) and cron:
            grouped.setdefault(("", message, True), []).append(_cron_label(cron, either_day=True))
        elif isinstance(at, str) and at:
            days = schedule.get("weekdays")
            day = _weekday_label(days) if isinstance(days, list) else "매일"
            grouped.setdefault((day, message, False), []).append(at)
    return " · ".join(
        " ".join(filter(None, (day, ", ".join(times) + ("에" if message else ""), message)))
        for (day, message, _), times in grouped.items()
    )


def _record_reminder(
    values: Mapping[str, Any],
    source: CollectionLabels | None,
    collections: Sequence[CollectionLabels],
) -> str:
    fields = [source] if source else []
    name = _collection_name(source)
    where = values.get("where")
    if _single_op(where) == "=":
        target = f"{name}에서 {_rules(where, fields, collections)}인 것"
    elif _rules(where, fields, collections):
        target = f"{name} · {_when(where, fields, collections)}"
    else:
        target = name
    at = _field(values.get("when_field"), fields) if values.get("when_field") else "시간"
    timings = [f"{at}{_particle(at, '가', '이')} 되면 알림"]
    before = values.get("before")
    if isinstance(before, list) and before:
        timings[0] = f"{'·'.join(map(str, before))}분 전과 {timings[0]}"
    yearly = values.get("repeat") == "yearly"
    if yearly:
        timings[0] = "매년 " + timings[0]
    until = _field(values.get("until_field"), fields) if values.get("until_field") else "완료"
    escalation = values.get("escalation", [30, 60, 180, "다음날 08:00"])
    for shift in _objects(values.get("shift_if")):
        when = _when(shift.get("when"), fields, collections)
        minutes = shift.get("minutes")
        if shift.get("to"):
            change = f"{shift['to']}에 알림"
        elif type(minutes) is int:
            change = (
                f"{abs(minutes)}분 " + ("앞당김" if minutes < 0 else "미룸")
                if minutes
                else "시각 유지"
            )
        else:
            continue
        timings.append(f"{when} {change}")
    if not yearly and isinstance(escalation, list) and escalation:
        offsets = [str(n) for n in escalation[:-1] if type(n) is int]
        last = escalation[-1]
        repeats = [f"{'·'.join(offsets)}분 뒤"] if offsets else []
        repeats += [
            str(n).replace("다음날 ", "다음 날부터 매일 ") for n in escalation if isinstance(n, str)
        ]
        if type(last) is int:
            repeats.append(f"{last}분마다")
        timings.append(f"{until} 체크 전까지 {', '.join(repeats)} 재알림")
    elif not yearly or values.get("until_field"):
        timings.append(f"{until} 체크 전까지")
    quiet = values.get("quiet_hours")
    if isinstance(quiet, dict):
        start, end = quiet.get("start", "23:00"), quiet.get("end", "07:30")
        if start != end:
            timings.append(f"{start}~{end} 알림 미룸")
    return " · ".join([target, *timings])


def _extract_summary(source: CollectionLabels | None, action: str) -> str:
    fields = ", ".join(f.label for f in source.fields) if source else ""
    return f"{action} → {_collection_name(source)}" + (f"({fields})" if fields else "")


def input_summary(collection: Any, collections: Sequence[CollectionLabels]) -> str:
    return _extract_summary(_source(collection, collections), "말로 기록하기")


def card_summary(
    config: Mapping[str, Any] | None,
    meta: CardMeta | None,
    collections: Sequence[CollectionLabels] = (),
    *,
    block: str = "",
    record_source: Any = None,
    cron: str | None = None,
) -> str:
    values = config or {}
    source = _source(values.get("collection"), collections)
    if block == "active_period" and values.get("active_from") and values.get("active_until"):
        prefix = "매년 " if values.get("yearly") else ""
        return f"{prefix}{values['active_from']} ~ {values['active_until']}에만 실행"
    if block == "threshold_alert" or (
        block == "digest_report" and values.get("summary_type") == "goal_remaining"
    ):
        period = PERIOD_LABELS.get(values.get("period", "week"), "기간")
        metric = (
            _field(values["sum_field"], [source] if source else []) + " 합계"
            if values.get("sum_field")
            else "기록 수"
        )
        title = f"{_collection_name(source)} {period} {metric}"
        if block == "threshold_alert":
            relation = "초과" if values.get("comparison") == "above" else "미만"
            label = f"{title} {_value(values.get('threshold'))} {relation}이면 한 번 알림"
        else:
            label = f"{title} 목표 {_value(values.get('target'))}까지 남은 양과 하루 권장량"
        return f"{label} · {_cron_label(cron)}" if cron else label
    if block == "record_reminder":
        return _record_reminder(values, source, collections)
    if block == "recurring_reminder" and (label := _recurring(values)):
        return label
    if block == "condition":
        fields = _source(record_source, collections)
        return _when(values, [fields] if fields else collections, collections)
    if block == "llm_extract":
        return _extract_summary(source, "입력에서 읽기")
    if block == "digest_report":
        period = values.get("period", "week")
        aggregates = (
            [
                f"{_field(s.field, [source])} {AGG_LABELS[s.agg]}" if s.field else "기록 수"
                for s in source.summaries
                if s.period == period
            ]
            if source
            else []
        )
        title = f"{_collection_name(source)} {PERIOD_LABELS.get(period, '기간')} 요약"
        return " · ".join(
            [title, ", ".join(aggregates) or "기록 수", *([_cron_label(cron)] if cron else [])]
        )
    for key in meta.text_templates if meta else []:
        if isinstance(text := values.get(key), str) and text:
            return re.sub(
                r"\{([a-z][a-z0-9_]*)\}",
                lambda m: "{" + _field(m[1], [source] if source else collections) + "}",
                text,
            )
    if isinstance(title := values.get("title"), str) and title:
        return title
    if values and block:
        # 값을 하나라도 정한 재료는 설명 대신 문장 틀에 값을 채워 보여준다.
        # 값이 없으면 모바일 cardSummary.ts와 같은 설명 문구를 유지한다(공동 스냅샷).
        from app.friendly.sentence import SENTENCES, block_text

        if block in SENTENCES:
            return block_text(block, values, collections)
    return (meta.description or meta.display_name if meta else "") or "알 수 없는 재료"
