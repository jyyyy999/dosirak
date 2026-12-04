"""GET /today 항목 수집. 모든 조회는 user_id 범위이고 켜져 있는 반찬만 본다.

항목 출처
1. 냉장고 기록 — 보기(views)에 오늘·지남 조건이 있는 냉장고의 기록 중 그 보기에 맞는 것.
   보기에 '완료(예/아니오) 필드가 참이 아님' 조건이 있으면 그 필드를 완료 표시로 쓴다.
2. 계속 알림(record_reminder) — 알림 날짜가 그날인 기록, 오늘이면 기한이 지났는데 끝나지 않은 기록.
3. 수업·과제 — 시간표의 수업과 그날 마감하는 과제.
4. 알림 계획 — 수업·과제·기록에 붙이고, 독립 알림은 울리는 날의 항목으로 넣는다.
5. 반찬 실행 결과 — 그날 성공한 실행이 남긴 푸시 문구·요약.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from pydantic import ValidationError
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.blocks.generic.condition import RecordLookup
from app.blocks.reminder.record_reminder import ReminderConfig
from app.blocks.schedule.config import MAX_CLASS_NOTIFY_MIN
from app.blocks.schedule.plan import assignment_deeplink, class_deeplink
from app.engine.block import SEOUL
from app.models import (
    Agent,
    AgentRun,
    AgentVersion,
    Assignment,
    Collection,
    Course,
    Lunchbox,
    NotificationActionClaim,
    NotificationKind,
    NotificationPlan,
    Record,
    RunStatus,
)
from app.records.service import load_spec
from app.records.spec import CollectionSpec, CollectionViewSpec, ViewFilter
from app.records.validation import RecordValidationError, project_record
from app.records.views import matches
from app.schemas.data import NotificationAction
from app.schemas.today import (
    SourceRef,
    TodayAction,
    TodayItem,
    TodayOut,
    TodayReminder,
    TodaySource,
)

DATE_OPS = ("오늘", "지남")
MAX_RECORDS_PER_COLLECTION = 500
MAX_RESULTS = 20
_WEEKDAY_KO = "월화수목금토일"
# 같은 시각이면 이 순서로 보여준다.
KIND_ORDER: dict[str, int] = {
    "class": 0,
    "assignment": 1,
    "follow_up": 2,
    "record": 3,
    "reminder": 4,
    "result": 5,
}
# 알림 계획에 반찬이 없을 때(시간표 알림) 그 데이터를 구독하는 반찬을 출처로 본다.
PLAN_KIND_ENTITY = {NotificationKind.CLASS: "courses", NotificationKind.ASSIGNMENT: "assignments"}
DONE = TodayAction(id="done", label="완료")
SNOOZE = TodayAction(id="snooze", label="미루기")
UNDO = TodayAction(id="undo", label="완료 취소")


@dataclass(frozen=True)
class AgentInfo:
    id: int
    name: str
    lunchbox: SourceRef | None
    config: dict[str, Any]

    def source(self, collection: SourceRef | None = None) -> TodaySource:
        return TodaySource(
            lunchbox=self.lunchbox,
            agent=SourceRef(id=self.id, name=self.name),
            collection=collection,
        )

    def reminder_configs(self, key: str) -> list[ReminderConfig]:
        configs = []
        for step in [*self.config.get("steps", []), *self.config.get("outputs", [])]:
            if step.get("block") != "record_reminder":
                continue
            if step.get("config", {}).get("collection") != key:
                continue
            try:
                configs.append(ReminderConfig.model_validate(step["config"]))
            except ValidationError:
                continue
        return configs

    def subscribes(self, entity: str) -> bool:
        return any(
            trigger.get("type") == "data_changed" and trigger.get("entity") == entity
            for trigger in self.config.get("triggers", [])
        )


def day_bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time(), SEOUL).astimezone(UTC)
    return start, start + timedelta(days=1)


def hhmm(value: datetime) -> str:
    local = value.astimezone(SEOUL)
    return f"{local.hour:02d}:{local.minute:02d}"


def day_label(day: date) -> str:
    return f"{day.month}월 {day.day}일({_WEEKDAY_KO[day.weekday()]})"


def enabled_agents(db: Session, user_id: int) -> dict[int, AgentInfo]:
    rows = db.execute(
        select(Agent.id, Agent.name, Lunchbox.id, Lunchbox.name, AgentVersion.config_json)
        .join(
            AgentVersion,
            (AgentVersion.id == Agent.current_version_id) & (AgentVersion.agent_id == Agent.id),
        )
        .outerjoin(Lunchbox, (Lunchbox.id == Agent.lunchbox_id) & (Lunchbox.user_id == user_id))
        .where(Agent.user_id == user_id, Agent.enabled.is_(True))
        .order_by(Agent.id)
    )
    return {
        aid: AgentInfo(
            id=aid,
            name=name,
            lunchbox=SourceRef(id=box_id, name=box_name) if box_id is not None else None,
            config=config or {},
        )
        for aid, name, box_id, box_name, config in rows
    }


# ---------------------------------------------------------------------------
# 냉장고 기록·계속 알림
# ---------------------------------------------------------------------------


def _day_of(value: Any, kind: str) -> date | None:
    if not value:
        return None
    try:
        if kind == "datetime":
            return datetime.fromisoformat(value).astimezone(SEOUL).date()
        if kind == "date":
            return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return None


def record_title(spec: CollectionSpec, data: dict[str, Any], fallback: str) -> str:
    primary = spec.display.primary_field
    if primary and data.get(primary) not in (None, "", []):
        return str(data[primary])[:200]
    for item in spec.fields:
        if item.type == "text" and not item.hidden and data.get(item.key):
            return str(data[item.key])[:200]
    return fallback


@dataclass(frozen=True)
class ViewRule:
    """오늘 성격 보기 하나를 해석한 결과."""

    view: CollectionViewSpec
    date_field: str
    done_field: str | None
    others: tuple[ViewFilter, ...]


def is_done_filter(cond: ViewFilter, spec: CollectionSpec) -> bool:
    item = spec.field_map().get(cond.field)
    if item is None or item.type != "bool":
        return False
    return (cond.op == "!=" and cond.value is True) or (cond.op == "=" and cond.value is False)


def today_views(spec: CollectionSpec) -> list[ViewRule]:
    """보기 중 오늘·지남 조건이 있는 것. 완료 필드 조건은 따로 떼어 완료 표시로 쓴다."""
    result = []
    for view in spec.views:
        date_filter = next((f for f in view.filter if f.op in DATE_OPS), None)
        if date_filter is None:
            continue
        done_filter = next((f for f in view.filter if is_done_filter(f, spec)), None)
        others = tuple(f for f in view.filter if f is not done_filter)
        result.append(
            ViewRule(
                view=view,
                date_field=date_filter.field,
                done_field=done_filter.field if done_filter else None,
                others=others,
            )
        )
    return result


def reference_now(day: date, now: datetime) -> datetime:
    """오늘·지남 조건을 판단할 기준 시각. 다른 날을 볼 때는 그날 정오로 본다."""
    if now.astimezone(SEOUL).date() == day:
        return now
    return datetime.combine(day, time(12), SEOUL).astimezone(UTC)


@dataclass
class RecordContext:
    agent: AgentInfo
    collection: Collection
    spec: CollectionSpec
    configs: list[ReminderConfig]
    views: list[ViewRule]
    lookup: RecordLookup

    @property
    def collection_ref(self) -> SourceRef:
        return SourceRef(id=self.collection.id, name=self.collection.name)


def follow_up_item(
    ctx: RecordContext, row: Record, data: dict[str, Any], day: date, now: datetime
) -> TodayItem | None:
    today = now.astimezone(SEOUL).date()
    for config in ctx.configs:
        raw_due = data.get(config.when_field)
        if not raw_due:
            continue
        try:
            due = config.due_at(raw_due, datetime.combine(day, time(), SEOUL))
        except (TypeError, ValueError):
            continue
        if config.where and not config.where.accepts(data, ctx.spec, now, ctx.lookup, anchor=due):
            continue
        done = bool(data.get(config.until_field))
        due_day = due.astimezone(SEOUL).date()
        overdue = False
        if due_day != day:
            if not (day == today and due_day < day and not done):
                continue
            overdue = True
        labels = {button.id: button.label for button in config.actions}
        actions = (
            [UNDO]
            if done
            else [
                TodayAction(id="done", label=labels.get("done", DONE.label)),
                TodayAction(id="snooze", label=labels.get("snooze", SNOOZE.label)),
            ]
        )
        return TodayItem(
            id=f"record:{ctx.collection.id}:{row.id}",
            time=None if overdue else due.astimezone(UTC),
            kind="follow_up",
            title=record_title(ctx.spec, data, ctx.collection.name),
            subtitle=f"기한 지남 · {day_label(due_day)} {hhmm(due)}" if overdue else "",
            source=ctx.agent.source(ctx.collection_ref),
            actions=[] if config.repeat == "yearly" else actions,
            done=done,
            overdue=overdue,
            deeplink=f"dosirak://collections/{ctx.collection.id}",
        )
    return None


def view_item(
    ctx: RecordContext, row: Record, data: dict[str, Any], day: date, now: datetime
) -> TodayItem | None:
    fields = ctx.spec.field_map()
    ref_now = reference_now(day, now)
    for rule in ctx.views:
        if not all(
            cond.field in fields
            and matches(cond, data.get(cond.field), fields[cond.field].type, ref_now)
            for cond in rule.others
        ):
            continue
        date_kind = fields[rule.date_field].type
        record_day = _day_of(data.get(rule.date_field), date_kind)
        done = bool(data.get(rule.done_field)) if rule.done_field else False
        if record_day is None or record_day > day:
            continue
        overdue = record_day < day
        # 지난 기록은 완료 표시가 있는 보기에서 아직 끝나지 않은 것만 '오늘'에 남긴다.
        if overdue and (rule.done_field is None or done):
            continue
        when = None
        if not overdue and date_kind == "datetime":
            when = datetime.fromisoformat(data[rule.date_field]).astimezone(UTC)
        actions: list[TodayAction] = []
        if rule.done_field:
            actions.append(UNDO if done else DONE)
        if not done:
            actions.append(SNOOZE)
        return TodayItem(
            id=f"record:{ctx.collection.id}:{row.id}",
            time=when,
            kind="record",
            title=record_title(ctx.spec, data, ctx.collection.name),
            subtitle=f"기한 지남 · {day_label(record_day)}" if overdue else rule.view.label,
            source=ctx.agent.source(ctx.collection_ref),
            actions=actions,
            done=done,
            overdue=overdue,
            deeplink=f"dosirak://collections/{ctx.collection.id}/records/{row.id}",
        )
    return None


def record_contexts(
    db: Session, user_id: int, agents: dict[int, AgentInfo]
) -> Iterable[RecordContext]:
    if not agents:
        return
    collections = db.scalars(
        select(Collection)
        .where(
            Collection.user_id == user_id,
            Collection.archived.is_(False),
            Collection.agent_id.in_(agents),
        )
        .order_by(Collection.id)
    )
    for collection in collections:
        agent = agents[collection.agent_id]  # type: ignore[index]
        spec = load_spec(collection)
        configs = agent.reminder_configs(collection.key)
        views = today_views(spec)
        if not configs and not views:
            continue
        yield RecordContext(
            agent=agent,
            collection=collection,
            spec=spec,
            configs=configs,
            views=views,
            lookup=RecordLookup(db, user_id, collection.agent_id),
        )


def record_items(
    db: Session, user_id: int, agents: dict[int, AgentInfo], day: date, now: datetime
) -> list[TodayItem]:
    items = []
    for ctx in record_contexts(db, user_id, agents):
        rows = db.scalars(
            select(Record)
            .where(Record.user_id == user_id, Record.collection_id == ctx.collection.id)
            .order_by(Record.occurred_at.desc(), Record.id.desc())
            .limit(MAX_RECORDS_PER_COLLECTION)
        )
        for row in rows:
            try:
                data = project_record(ctx.spec, row.data_json)
            except RecordValidationError:
                continue
            item = follow_up_item(ctx, row, data, day, now) or view_item(ctx, row, data, day, now)
            if item is not None:
                items.append(item)
    return items


# ---------------------------------------------------------------------------
# 시간표·과제와 알림 계획
# ---------------------------------------------------------------------------


def schedule_items(
    db: Session, user_id: int, agents: dict[int, AgentInfo], day: date
) -> list[TodayItem]:
    sources = {}
    for kind, entity in PLAN_KIND_ENTITY.items():
        owner = next((agent for agent in agents.values() if agent.subscribes(entity)), None)
        sources[kind] = owner.source() if owner else TodaySource()
    courses = db.scalars(
        select(Course).where(Course.user_id == user_id, Course.weekday == day.weekday())
    )
    items = [
        TodayItem(
            id=f"class:{course.id}:{day.isoformat()}",
            time=datetime.combine(day, course.start_time, SEOUL).astimezone(UTC),
            end_time=datetime.combine(day, course.end_time, SEOUL).astimezone(UTC),
            kind="class",
            title=course.name,
            subtitle=course.room or "",
            source=sources[NotificationKind.CLASS],
            deeplink=class_deeplink(course.id),
        )
        for course in courses
    ]
    start, end = day_bounds(day)
    assignments = db.scalars(
        select(Assignment).where(
            Assignment.user_id == user_id, Assignment.due_at >= start, Assignment.due_at < end
        )
    )
    items.extend(
        TodayItem(
            id=f"assignment:{assignment.id}",
            time=assignment.due_at,
            kind="assignment",
            title=assignment.title,
            source=sources[NotificationKind.ASSIGNMENT],
            done=assignment.done,
            deeplink=assignment_deeplink(assignment.id),
        )
        for assignment in assignments
    )
    return items


def plan_actions(plan: NotificationPlan) -> list[TodayAction]:
    """기록을 남기는 알림 버튼이 있으면 그 버튼을, 없으면 '완료'를 준다."""
    recorded = [
        TodayAction(id=action.id, label=action.label)
        for action in (NotificationAction.model_validate(a) for a in plan.actions or [])
        if action.record is not None
    ]
    return recorded or [DONE]


def plan_items(
    db: Session,
    user_id: int,
    agents: dict[int, AgentInfo],
    day: date,
    scheduled: list[TodayItem],
    records: list[TodayItem],
) -> list[TodayItem]:
    start, end = day_bounds(day)
    by_link = {(item.kind, item.deeplink): item for item in scheduled}
    by_record = {item.id: item for item in records}
    links = {item.deeplink for item in scheduled if item.deeplink}
    links.update(
        f"dosirak://collections/{item.source.collection.id}"
        for item in records
        if item.source.collection is not None
    )
    rows = db.scalars(
        select(NotificationPlan)
        .where(
            NotificationPlan.user_id == user_id,
            NotificationPlan.kind != NotificationKind.BRIEFING,
            or_(NotificationPlan.agent_id.is_(None), NotificationPlan.agent_id.in_(agents)),
            or_(
                (NotificationPlan.fire_at >= start) & (NotificationPlan.fire_at < end),
                NotificationPlan.deeplink.in_(links),
            ),
        )
        .order_by(NotificationPlan.fire_at, NotificationPlan.id)
    )
    standalone = []
    class_notice = timedelta(minutes=MAX_CLASS_NOTIFY_MIN)
    for row in rows:
        if row.plan_id.startswith("record:"):
            target = by_record.get(":".join(row.plan_id.split(":", 3)[:3]))
        elif row.kind in PLAN_KIND_ENTITY:
            target = by_link.get((row.kind, row.deeplink))
            if target is None or target.time is None or row.fire_at > target.time:
                continue
            # 같은 수업의 딥링크는 매주 같으므로 이번 시작 시각의 알림만 붙인다.
            if row.kind == NotificationKind.CLASS and row.fire_at < target.time - class_notice:
                continue
        else:
            if start <= row.fire_at < end:
                standalone.append(row)
            continue
        if target is not None:
            target.reminders.append(TodayReminder(id=row.plan_id, time=row.fire_at))
    if not standalone:
        return []
    claimed = set(
        db.scalars(
            select(NotificationActionClaim.plan_id).where(
                NotificationActionClaim.user_id == user_id,
                NotificationActionClaim.plan_id.in_([row.plan_id for row in standalone]),
            )
        )
    )
    items = []
    for row in standalone:
        agent = agents.get(row.agent_id) if row.agent_id is not None else None
        done = row.plan_id in claimed
        items.append(
            TodayItem(
                id=f"plan:{row.id}",
                time=row.fire_at,
                kind="reminder",
                title=row.title,
                subtitle=row.body,
                source=agent.source() if agent else TodaySource(),
                actions=plan_actions(row) if agent and not done else [],
                done=done,
                deeplink=row.deeplink,
            )
        )
    return items


# ---------------------------------------------------------------------------
# 반찬 실행 결과
# ---------------------------------------------------------------------------


def result_items(
    db: Session, user_id: int, agents: dict[int, AgentInfo], day: date
) -> list[TodayItem]:
    if not agents:
        return []
    start, end = day_bounds(day)
    runs = db.scalars(
        select(AgentRun)
        .join(Agent, Agent.id == AgentRun.agent_id)
        .where(
            Agent.user_id == user_id,
            AgentRun.agent_id.in_(agents),
            AgentRun.status == RunStatus.SUCCEEDED,
            AgentRun.started_at >= start,
            AgentRun.started_at < end,
        )
        .order_by(AgentRun.started_at, AgentRun.id)
    )
    items = []
    for run in runs:
        agent = agents[run.agent_id]
        summary = run.output_summary or {}
        at = run.finished_at or run.started_at
        messages = [m for m in summary.get("messages") or [] if isinstance(m, dict)]
        for index, message in enumerate(messages):
            items.append(
                TodayItem(
                    id=f"run:{run.id}:{index}",
                    time=at,
                    kind="result",
                    title=str(message.get("title") or agent.name)[:200],
                    subtitle=str(message.get("body") or ""),
                    source=agent.source(),
                    deeplink=message.get("deeplink"),
                )
            )
        text = summary.get("summary")
        if not messages and isinstance(text, str) and text.strip():
            items.append(
                TodayItem(
                    id=f"run:{run.id}:0",
                    time=at,
                    kind="result",
                    title=agent.name,
                    subtitle=text,
                    source=agent.source(),
                    deeplink=f"dosirak://agents/{agent.id}",
                )
            )
    return items[-MAX_RESULTS:]


# ---------------------------------------------------------------------------
# 모으기
# ---------------------------------------------------------------------------


def is_task(item: TodayItem) -> bool:
    """시간표에서 완료할 수 있는 과제와 오늘에서 완료할 수 있는 항목을 센다."""
    return item.kind == "assignment" or (
        item.kind not in ("result", "class")
        and (item.done or any(action.id != "snooze" for action in item.actions))
    )


def summary_line(items: list[TodayItem], day: date, now: datetime) -> str:
    if not items:
        return ""
    tasks = [item for item in items if is_task(item)]
    remaining = [item for item in tasks if not item.done]
    parts = []
    if tasks:
        parts.append(f"남은 일 {len(remaining)}개" if remaining else "할 일을 모두 끝냈어요")
    if now.astimezone(SEOUL).date() == day:
        upcoming = sorted(
            (
                item
                for item in items
                if item.time is not None
                and item.time >= now
                and not item.done
                and not item.now
                and item.kind != "result"
            ),
            key=sort_key,
        )
        if upcoming:
            first = upcoming[0]
            assert first.time is not None
            parts.append(f"다음 {hhmm(first.time)} {first.title}")
    if not parts:
        others = [item for item in items if item.kind != "result"]
        results = len(items) - len(others)
        if others:
            parts.append(f"오늘 일정 {len(others)}개")
        if results:
            parts.append(f"반찬 소식 {results}개")
    return " · ".join(parts)


def sort_key(item: TodayItem) -> tuple[Any, ...]:
    return (
        item.time or datetime.min.replace(tzinfo=UTC),
        KIND_ORDER[item.kind],
        item.title,
        item.id,
    )


def build_today(db: Session, user_id: int, day: date, now: datetime) -> TodayOut:
    agents = enabled_agents(db, user_id)
    scheduled = schedule_items(db, user_id, agents, day)
    records = record_items(db, user_id, agents, day, now)
    items = [
        *scheduled,
        *records,
        *plan_items(db, user_id, agents, day, scheduled, records),
        *result_items(db, user_id, agents, day),
    ]
    for item in items:
        if item.end_time is not None and item.time is not None:
            item.now = item.time <= now < item.end_time
            item.past = item.end_time <= now
        elif item.time is not None:
            item.past = item.time < now
        else:
            item.past = item.overdue
    timeline = sorted((item for item in items if item.time is not None), key=sort_key)
    anytime = sorted(
        (item for item in items if item.time is None),
        key=lambda item: (item.done, not item.overdue, KIND_ORDER[item.kind], item.title, item.id),
    )
    return TodayOut(
        date=day.isoformat(),
        summary=summary_line(items, day, now),
        timeline=timeline,
        anytime=anytime,
    )
