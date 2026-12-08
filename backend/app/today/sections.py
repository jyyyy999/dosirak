"""아침 브리핑 화면 섹션(GET /today/briefing의 sections). /today 데이터(build_today)로 만든다.

- 첫 일정: 아직 끝나지 않은 오늘 첫 수업·일정(시각이 있는 냉장고 기록).
- 오늘 마감: 오늘 마감인 과제·계속 알림 중 끝나지 않은 것.
- 챙길 것: 그 밖에 완료할 수 있는 항목(반복 알림·오늘 보기 기록·기한 지난 일). 완료한 것도 남긴다.
- 어제: 어제 쓴 돈(지출 합계)과 이름에 '운동'이 들어간 냉장고의 어제 기록.
- 저녁에 물어볼게요: 오늘 17시 이후 아직 울리지 않은 반복 알림 하나(기록 버튼이 옵션).
앱은 이 섹션을 그대로 그리고 따로 조합하지 않는다.
"""

from datetime import date, datetime, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engine.block import SEOUL
from app.models import Assignment, Collection, Course, Record, Transaction
from app.records.service import load_spec
from app.records.validation import RecordValidationError, project_record
from app.schemas.today import (
    BriefingCheck,
    BriefingDue,
    BriefingFirstEvent,
    BriefingQuestion,
    BriefingSections,
    BriefingWorkout,
    BriefingYesterday,
    TodayItem,
    TodayOut,
)
from app.today.collect import day_bounds, enabled_agents, is_task, record_title

EVENING = time(17)
EVENT_KINDS = ("class", "record")
DUE_KINDS = ("assignment", "follow_up")
WORKOUT_WORD = "운동"


def leave_at(start: datetime, commute_min: int | None) -> datetime | None:
    """통학 시간이 있으면 나가야 할 시각."""
    if not commute_min or commute_min <= 0:
        return None
    return start - timedelta(minutes=commute_min)


def first_event(
    items: list[TodayItem], now: datetime, commute_min: int | None
) -> BriefingFirstEvent | None:
    for item in items:
        if item.kind not in EVENT_KINDS or item.time is None or item.done:
            continue
        if not item.now and item.time < now:
            continue
        return BriefingFirstEvent(
            id=item.id,
            time=item.time,
            end_time=item.end_time,
            now=item.now,
            title=item.title,
            subtitle=item.subtitle,
            leave_at=None if item.now else leave_at(item.time, commute_min),
            commute_min=commute_min,
            deeplink=item.deeplink,
        )
    return None


def _course_names(db: Session, user_id: int, items: list[TodayItem]) -> dict[str, str]:
    ids = [int(item.id.split(":")[1]) for item in items if item.kind == "assignment"]
    if not ids:
        return {}
    rows = db.execute(
        select(Assignment.id, Course.name)
        .join(Course, (Course.id == Assignment.course_id) & (Course.user_id == user_id))
        .where(Assignment.user_id == user_id, Assignment.id.in_(ids))
    )
    return {f"assignment:{aid}": name for aid, name in rows}


def evening_question(items: list[TodayItem], now: datetime) -> BriefingQuestion | None:
    for item in items:
        if item.kind != "reminder" or item.time is None or item.done or item.time < now:
            continue
        if item.time.astimezone(SEOUL).time() < EVENING:
            continue
        return BriefingQuestion(
            item_id=item.id,
            text=item.title,
            time=item.time,
            options=[a for a in item.actions if a.id not in ("done", "snooze", "undo")],
            deeplink=item.deeplink,
        )
    return None


def yesterday(db: Session, user_id: int, day: date) -> BriefingYesterday | None:
    start, end = day_bounds(day - timedelta(days=1))
    spent, count = db.execute(
        select(func.coalesce(func.sum(Transaction.amount), 0), func.count(Transaction.id)).where(
            Transaction.user_id == user_id,
            Transaction.occurred_at >= start,
            Transaction.occurred_at < end,
        )
    ).one()
    workout = _workout(db, user_id, start, end)
    if not count and workout is None:
        return None
    return BriefingYesterday(spent_krw=int(spent), spent_count=int(count), workout=workout)


def _workout(db: Session, user_id: int, start: datetime, end: datetime) -> BriefingWorkout | None:
    agents = enabled_agents(db, user_id)
    if not agents:
        return None
    collections = db.scalars(
        select(Collection)
        .where(
            Collection.user_id == user_id,
            Collection.archived.is_(False),
            Collection.agent_id.in_(agents),
            Collection.name.contains(WORKOUT_WORD),
        )
        .order_by(Collection.id)
    )
    for collection in collections:
        rows = list(
            db.scalars(
                select(Record)
                .where(
                    Record.user_id == user_id,
                    Record.collection_id == collection.id,
                    Record.occurred_at >= start,
                    Record.occurred_at < end,
                )
                .order_by(Record.occurred_at, Record.id)
            )
        )
        if not rows:
            continue
        spec = load_spec(collection)
        try:
            first = record_title(spec, project_record(spec, rows[0].data_json), collection.name)
        except RecordValidationError:
            first = collection.name
        extra = len(rows) - 1
        return BriefingWorkout(
            collection_id=collection.id,
            name=collection.name,
            count=len(rows),
            text=f"{first} 외 {extra}개" if extra else first,
        )
    return None


def build_sections(
    db: Session, user_id: int, today: TodayOut, now: datetime, commute_min: int | None = None
) -> BriefingSections:
    """/today 결과(today)로 아침 브리핑 섹션을 만든다. commute_min: 통학 시간(분), 없으면 None."""
    day = date.fromisoformat(today.date)
    timeline = today.timeline
    items = [*timeline, *today.anytime]
    question = evening_question(timeline, now)
    courses = _course_names(db, user_id, items)
    due = [
        item
        for item in timeline
        if item.kind in DUE_KINDS and item.time is not None and not item.done and not item.overdue
    ]
    due_ids = {item.id for item in due}
    skip = due_ids | ({question.item_id} if question else set())
    checklist = [
        BriefingCheck(
            id=item.id,
            title=item.title,
            subtitle=item.subtitle,
            done=item.done,
            actions=item.actions,
            deeplink=item.deeplink,
        )
        for item in items
        if is_task(item)
        and item.kind not in ("class", "assignment", "result")
        and item.id not in skip
    ]
    return BriefingSections(
        first_event=first_event(timeline, now, commute_min),
        due_today=[
            BriefingDue(
                id=item.id,
                title=item.title,
                subtitle=courses.get(item.id, item.subtitle),
                time=item.time,
                deeplink=item.deeplink,
            )
            for item in due
            if item.time is not None
        ],
        checklist=checklist,
        yesterday=yesterday(db, user_id, day),
        evening_question=question,
    )
