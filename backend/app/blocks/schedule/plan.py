"""알림 계획 계산. DB와 현재 시각을 직접 읽지 않는 순수 함수만 둔다.

날짜 경계·요일 판단은 Asia/Seoul 기준이고, 결과의 fire_at은 UTC aware다.
plan_id는 알림 내용(종류·원본 id·시각·제목·본문·딥링크)의 해시라서, 같은 알림은 다시 계산해도
같은 id이고 내용이 바뀌면 다른 id가 된다. 폰은 plan_id만 비교해 추가·취소하므로 이 성질이 필요하다.
"""

import hashlib
import json
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta

from app.blocks.schedule.config import MAX_CLASS_NOTIFY_MIN, SchedulePlanConfig
from app.engine.block import SEOUL
from app.models import NotificationKind
from app.schemas.data import NotificationPlanItem

# 브리핑 종류는 NotificationKind에 아직 없다(공용 모델이라 W6이 못 바꿈. PR "인터페이스 변경 요청").
_WEEKDAY_KO = "월화수목금토일"
_BRIEFING_LIST_LIMIT = 3


@dataclass(frozen=True)
class PlanCourse:
    id: int
    name: str
    weekday: int
    start_time: time
    room: str | None
    notify_before_min: int


@dataclass(frozen=True)
class PlanAssignment:
    id: int
    course_id: int | None
    title: str
    due_at: datetime
    done: bool


def class_deeplink(course_id: int) -> str:
    return f"dosirak://timetable?course={course_id}"


def assignment_deeplink(assignment_id: int) -> str:
    return f"dosirak://timetable?assignment={assignment_id}"


def briefing_deeplink() -> str:
    return "dosirak://timetable"


def make_plan_id(
    prefix: str,
    source: str,
    fire_at: datetime,
    title: str,
    body: str,
    deeplink: str | None,
) -> str:
    raw = json.dumps(
        [prefix, source, fire_at.astimezone(UTC).isoformat(), title, body, deeplink],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return f"{prefix}-{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:24]}"


def _at(day: date, wall: time) -> datetime:
    return datetime.combine(day, wall.replace(tzinfo=None), SEOUL)


def _hhmm(value: datetime | time) -> str:
    return f"{value.hour:02d}:{value.minute:02d}"


def _duration_before(minutes: int) -> str:
    if minutes >= 60 and minutes % 60 == 0:
        return f"{minutes // 60}시간"
    return f"{minutes}분"


def _hours_label(hours: int) -> str:
    return f"{hours // 24}일" if hours >= 24 and hours % 24 == 0 else f"{hours}시간"


def _due_label(due_at: datetime) -> str:
    local = due_at.astimezone(SEOUL)
    weekday = _WEEKDAY_KO[local.weekday()]
    return f"{local.month}월 {local.day}일({weekday}) {_hhmm(local)}"


def _item(
    prefix: str,
    kind: NotificationKind,
    source: str,
    fire_at: datetime,
    title: str,
    body: str,
    deeplink: str,
) -> NotificationPlanItem:
    return NotificationPlanItem(
        plan_id=make_plan_id(prefix, source, fire_at, title, body, deeplink),
        fire_at=fire_at.astimezone(UTC),
        title=title,
        body=body,
        deeplink=deeplink,
        kind=kind,
    )


def class_items(
    courses: list[PlanCourse], now: datetime, end: datetime
) -> list[NotificationPlanItem]:
    """매주 반복되는 수업의 시작 전 알림. 알림 시각이 (now, end] 안인 것만."""
    first = now.astimezone(SEOUL).date()
    # 알림은 수업 시작보다 최대 3시간 앞이라 수업 날짜는 end 다음 날까지 볼 수 있다.
    last = end.astimezone(SEOUL).date() + timedelta(days=1)
    items = []
    for course in courses:
        notify_min = max(0, min(course.notify_before_min, MAX_CLASS_NOTIFY_MIN))
        day = first + timedelta(days=(course.weekday - first.weekday()) % 7)
        while day <= last:
            start = _at(day, course.start_time)
            fire_at = start - timedelta(minutes=notify_min)
            if now < fire_at <= end:
                title = (
                    f"{course.name} 수업 시작"
                    if notify_min == 0
                    else f"{course.name} 수업 {_duration_before(notify_min)} 전"
                )
                body = f"{_hhmm(start)} 시작" + (f" · {course.room}" if course.room else "")
                items.append(
                    _item(
                        "class",
                        NotificationKind.CLASS,
                        f"{course.id}:{day.isoformat()}",
                        fire_at,
                        title,
                        body,
                        class_deeplink(course.id),
                    )
                )
            day += timedelta(days=7)
    return items


def assignment_items(
    assignments: list[PlanAssignment],
    course_names: dict[int, str],
    hours_before: list[int],
    now: datetime,
    end: datetime,
) -> list[NotificationPlanItem]:
    """미완료 과제의 마감 N시간 전 알림. 이미 지난 시각은 제외한다."""
    items = []
    for assignment in assignments:
        if assignment.done:
            continue
        course = course_names.get(assignment.course_id) if assignment.course_id else None
        label = f"[{course}] {assignment.title}" if course else assignment.title
        body = f"{label} · {_due_label(assignment.due_at)} 마감"
        for hours in hours_before:
            fire_at = assignment.due_at - timedelta(hours=hours)
            if not now < fire_at <= end:
                continue
            items.append(
                _item(
                    "assignment",
                    NotificationKind.ASSIGNMENT,
                    f"{assignment.id}:{hours}",
                    fire_at,
                    f"과제 마감 {_hours_label(hours)} 전",
                    body,
                    assignment_deeplink(assignment.id),
                )
            )
    return items


def _summary(label: str, entries: list[str]) -> str:
    shown = ", ".join(entries[:_BRIEFING_LIST_LIMIT])
    extra = len(entries) - _BRIEFING_LIST_LIMIT
    return f"{label} {len(entries)}개: {shown}" + (f" 외 {extra}개" if extra > 0 else "")


def briefing_body(classes: list[PlanCourse], due: list[PlanAssignment]) -> str:
    """오늘 수업과 마감 과제를 한눈에 보는 본문. 둘 다 없으면 빈 문자열."""
    lines = []
    if classes:
        ordered = sorted(classes, key=lambda c: (c.start_time, c.id))
        lines.append(_summary("수업", [f"{_hhmm(c.start_time)} {c.name}" for c in ordered]))
    if due:
        ordered_due = sorted(due, key=lambda a: (a.due_at, a.id))
        lines.append(
            _summary(
                "마감", [f"{_hhmm(a.due_at.astimezone(SEOUL))} {a.title}" for a in ordered_due]
            )
        )
    return "\n".join(lines)


def briefing_items(
    courses: list[PlanCourse],
    assignments: list[PlanAssignment],
    config: SchedulePlanConfig,
    now: datetime,
    end: datetime,
) -> list[NotificationPlanItem]:
    """매일 아침 브리핑. 알릴 수업·마감이 없는 날은 만들지 않는다."""
    if not config.briefing_enabled:
        return []
    hour, minute = (int(part) for part in config.briefing_time.split(":"))
    wall = time(hour, minute)
    day = now.astimezone(SEOUL).date()
    last = end.astimezone(SEOUL).date()
    items = []
    while day <= last:
        fire_at = _at(day, wall)
        weekend = day.weekday() >= 5
        if now < fire_at <= end and (config.briefing_on_weekends or not weekend):
            classes = [c for c in courses if c.weekday == day.weekday()]
            due = [
                a
                for a in assignments
                if not a.done and a.due_at > fire_at and a.due_at.astimezone(SEOUL).date() == day
            ]
            body = briefing_body(classes, due)
            if body:
                weekday = _WEEKDAY_KO[day.weekday()]
                items.append(
                    _item(
                        "briefing",
                        NotificationKind.BRIEFING,
                        day.isoformat(),
                        fire_at,
                        f"오늘의 브리핑 · {day.month}월 {day.day}일({weekday})",
                        body,
                        briefing_deeplink(),
                    )
                )
        day += timedelta(days=1)
    return items


def build_plan(
    courses: list[PlanCourse],
    assignments: list[PlanAssignment],
    config: SchedulePlanConfig,
    now: datetime,
) -> list[NotificationPlanItem]:
    """now부터 days_ahead일 안에 울릴 알림 계획. fire_at 오름차순."""
    if now.tzinfo is None:
        raise ValueError("now는 tz 정보가 있어야 합니다.")
    end = now + timedelta(days=config.days_ahead)
    if config.notify_before_min is not None:
        # 반찬에서 정한 수업 알림 시점이 있으면 과목별 설정보다 먼저 쓴다.
        courses = [replace(c, notify_before_min=config.notify_before_min) for c in courses]
    course_names = {c.id: c.name for c in courses}
    items = [
        *class_items(courses, now, end),
        *assignment_items(
            assignments, course_names, config.assignment_remind_before_hours, now, end
        ),
        *briefing_items(courses, assignments, config, now, end),
    ]
    unique = {item.plan_id: item for item in items}
    return sorted(unique.values(), key=lambda item: (item.fire_at, item.plan_id))
