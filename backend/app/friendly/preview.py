"""저장 전 설정 초안으로 앞으로 7일 동안 일어날 일을 미리 계산한다.

실제 실행과 같은 계획 함수(반복 알림·기록 알림·시간표 알림·구독 알림·예약 출력)를 쓰되
DB에는 쓰지 않고, 알림을 보내지도 않는다. 관련 기록이 하나도 없으면 예시 기록 1개를 가정한다.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Any

from apscheduler.triggers.cron import CronTrigger
from sqlalchemy.orm import Session

from app.blocks.generic.condition import RecordLookup
from app.blocks.integrations.subscription_reminder import (
    SubscriptionReminderConfig,
    reminder_schedules,
)
from app.blocks.reminder.config import RecurringReminderConfig
from app.blocks.reminder.plan import build_reminder_items
from app.blocks.reminder.record_reminder import (
    ReminderConfig,
    fire_times,
    render,
    resolve_collection,
)
from app.blocks.schedule.config import SchedulePlanConfig
from app.blocks.schedule.plan import PlanCourse, build_plan
from app.blocks.schedule.schedule_plan import load_assignments, load_courses
from app.catalog import CATALOG
from app.engine.block import SEOUL, AgentConfig, ScheduleTrigger
from app.engine.periods import active_at, periods_for
from app.models import Agent
from app.records.service import load_spec, record_query
from app.records.spec import CollectionSpec
from app.records.validation import project_record
from app.schemas.collections import RecordOut

HORIZON = timedelta(days=7)
MAX_EVENTS = 10
_WEEKDAY_KO = "월화수목금토일"
_EXAMPLE_TEXT = "예시"


@dataclass(frozen=True)
class Event:
    at: datetime  # UTC
    title: str
    body: str = ""
    deeplink: str | None = None


@dataclass
class Upcoming:
    events: list[Event]
    assumed_record: bool


def when_label(at: datetime, now: datetime) -> str:
    """'오늘 08:00', '내일 08:00', '모레 08:00', '12월 7일(월) 08:00'."""
    local, today = at.astimezone(SEOUL), now.astimezone(SEOUL).date()
    days = (local.date() - today).days
    prefix = {0: "오늘", 1: "내일", 2: "모레"}.get(
        days, f"{local.month}월 {local.day}일({_WEEKDAY_KO[local.weekday()]})"
    )
    return f"{prefix} {local:%H:%M}"


def event_text(event: Event, now: datetime) -> str:
    return f"{when_label(event.at, now)} · {event.title}"


class _Planner:
    def __init__(
        self,
        db: Session,
        agent: Agent,
        config: AgentConfig,
        collections: Mapping[str, CollectionSpec],
        now: datetime,
    ) -> None:
        self.db, self.agent, self.config, self.now = db, agent, config, now
        self.collections = collections
        self.end = now + HORIZON
        self.assumed = False
        self.periods = periods_for(config.model_dump(mode="json"))

    # --- 기록 ---------------------------------------------------------------------------

    def _spec(self, key: str) -> CollectionSpec | None:
        own = next((c for c in self.config.collections if c.key == key), None)
        return own or self.collections.get(key)

    def _rows(self, key: str) -> list[dict[str, Any]]:
        """저장된 기록 값(최신순 100건). 이 반찬·냉장고에 컬렉션이 아직 없으면 빈 목록."""
        found = resolve_collection(
            self.db, user_id=self.agent.user_id, agent_id=self.agent.id, key=key
        )
        if found is None:
            return []
        spec = load_spec(found)
        rows = self.db.scalars(
            record_query(user_id=self.agent.user_id, collection_id=found.id).limit(100)
        )
        return [project_record(spec, row.data_json) for row in rows]

    def _example(self, spec: CollectionSpec, overrides: Mapping[str, Any]) -> dict[str, Any]:
        """필드 형식에 맞는 예시 기록 1개."""
        self.assumed = True
        tomorrow = self.now.astimezone(SEOUL).date() + timedelta(days=1)
        values: dict[str, Any] = {}
        for f in spec.fields:
            if f.type == "datetime":
                values[f.key] = datetime.combine(tomorrow, time(8, 0), SEOUL).isoformat()
            elif f.type == "date":
                values[f.key] = tomorrow.isoformat()
            elif f.type == "bool":
                values[f.key] = False
            elif f.type in ("number", "integer"):
                values[f.key] = 1
            elif f.type == "select" and f.options:
                values[f.key] = f.options[0]
            else:
                values[f.key] = f"{_EXAMPLE_TEXT} {f.label}"
        return {**values, **overrides}

    # --- 재료별 계획 -----------------------------------------------------------------------

    def record_reminder(self, raw: Mapping[str, Any]) -> list[Event]:
        config = ReminderConfig.model_validate(dict(raw))
        spec = self._spec(config.collection)
        if spec is None:
            return []
        rows = [r for r in self._rows(config.collection) if not r.get(config.until_field or "")]
        lookup = RecordLookup(self.db, self.agent.user_id, self.agent.id)
        checked = True
        if not any(r.get(config.when_field) for r in rows):
            rows, checked = [self._example(spec, {})], False
        events: list[Event] = []
        for data in rows:
            if not data.get(config.when_field):
                continue
            due = config.due_at(data[config.when_field], self.now)
            # 예시 기록은 조건(where)·시각 이동 규칙을 맞췄다고 본다.
            if checked:
                if config.where and not config.where.accepts(
                    data, spec, self.now, lookup, anchor=due
                ):
                    continue
                due = config.shifted(due, data, spec, self.now, lookup)
            values = {**{f.label: data.get(f.key, "") for f in spec.fields}, **data}
            title = render(config.title_template, values)[:200]
            body = render(config.body_template, values)
            events.extend(Event(at, title, body) for at in fire_times(due, config, self.now))
        return events

    def recurring_reminder(self, raw: Mapping[str, Any]) -> list[Event]:
        config = RecurringReminderConfig.model_validate(dict(raw))
        items = build_reminder_items(config.schedules, self.agent.id, self.now, config.days_ahead)
        return [Event(i.fire_at, i.title, i.body, i.deeplink) for i in items]

    def schedule_plan(self, raw: Mapping[str, Any]) -> list[Event]:
        config = SchedulePlanConfig.model_validate(dict(raw))
        courses = load_courses(self.db, self.agent.user_id)
        assignments = load_assignments(self.db, self.agent.user_id)
        if not courses and not assignments:
            self.assumed = True
            tomorrow = self.now.astimezone(SEOUL) + timedelta(days=1)
            courses = [
                PlanCourse(0, f"{_EXAMPLE_TEXT} 과목", tomorrow.weekday(), time(10), None, 10)
            ]
        items = build_plan(courses, assignments, config, self.now)
        return [Event(i.fire_at, i.title, i.body, i.deeplink) for i in items]

    def subscription_reminder(self, raw: Mapping[str, Any]) -> list[Event]:
        config = SubscriptionReminderConfig.model_validate(dict(raw))
        spec = self._spec(config.collection)
        rows = self._rows(config.collection)
        if not rows and spec is not None:
            pay_on = self.now.astimezone(SEOUL).date() + timedelta(days=config.days_before + 1)
            rows = [
                self._example(
                    spec,
                    {
                        config.service_field: f"{_EXAMPLE_TEXT} 구독",
                        config.amount_field: 10000,
                        config.next_payment_field: pay_on.isoformat(),
                    },
                )
            ]
        # reminder_schedules는 기록 값(data)만 읽는다.
        records = [RecordOut.model_construct(id=i, data=data) for i, data in enumerate(rows)]
        today = self.now.astimezone(SEOUL).date()
        schedules = reminder_schedules(records, config, today=today, deeplink=None)
        items = build_reminder_items(schedules, self.agent.id, self.now, 35) if schedules else []
        return [Event(i.fire_at, i.title, i.body) for i in items]

    # --- 예약 실행 -----------------------------------------------------------------------

    def _cron_times(self, cron: str) -> Iterable[datetime]:
        trigger = CronTrigger.from_crontab(cron, timezone=SEOUL)
        at = trigger.get_next_fire_time(None, self.now + timedelta(seconds=1))
        for _ in range(MAX_EVENTS * 5):  # 7일 안의 앞쪽 몇 개면 충분하다.
            if at is None or at > self.end:
                return
            yield at.astimezone(UTC)
            at = trigger.get_next_fire_time(at, at + timedelta(seconds=1))

    def _output_title(self, block: str, raw: Mapping[str, Any]) -> str:
        title = raw.get("title")
        if isinstance(title, str) and title.strip():
            return title.strip()
        name = CATALOG.get(block, ("알림",))[0]
        return f"{name}을 보내요" if not name.endswith("알림") else f"{name}을 확인해요"

    def scheduled(self) -> list[Event]:
        events: list[Event] = []
        for output in self.config.outputs:
            if output.trigger is not None:
                title = self._output_title(output.block, output.config)
                events.extend(Event(at, title) for at in self._cron_times(output.trigger.cron))
        # 예약 트리거는 트리거 없는 출력이 있을 때만 사용자에게 보이는 일이 생긴다.
        # 나머지는 알림 계획을 새로 고치는 실행이라 보여주지 않는다.
        instant = [o for o in self.config.outputs if o.trigger is None]
        for trigger in self.config.triggers:
            if isinstance(trigger, ScheduleTrigger) and instant:
                title = self._output_title(instant[0].block, instant[0].config)
                events.extend(Event(at, title) for at in self._cron_times(trigger.cron))
        return events

    def plan(self) -> Upcoming:
        planners = {
            "record_reminder": self.record_reminder,
            "recurring_reminder": self.recurring_reminder,
            "schedule_plan": self.schedule_plan,
            "subscription_reminder": self.subscription_reminder,
        }
        events = self.scheduled()
        for spec in [*self.config.steps, *self.config.outputs]:
            planner = planners.get(spec.block)
            if planner is not None:
                events.extend(planner(spec.config))
        unique = {
            (e.at, e.title): e
            for e in events
            if self.now < e.at <= self.end and active_at(self.periods, e.at)
        }
        ordered = sorted(unique.values(), key=lambda e: (e.at, e.title))
        return Upcoming(events=ordered[:MAX_EVENTS], assumed_record=self.assumed)


def upcoming(
    db: Session,
    agent: Agent,
    config: AgentConfig,
    collections: Mapping[str, CollectionSpec],
    now: datetime,
) -> Upcoming:
    """앞으로 7일 동안 일어날 일(최대 10개, 시각순). DB에 쓰지 않는다."""
    return _Planner(db, agent, config, collections, now).plan()
