"""기록별 알림 계획. CRUD와 버튼 처리도 같은 트랜잭션 안에서 계획을 갱신한다."""

import calendar
import hashlib
import re
from datetime import UTC, datetime, time, timedelta
from typing import Annotated, Any, Literal

from pydantic import Field, PrivateAttr, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.blocks.generic.condition import RecordLookup, Rules
from app.engine.block import SEOUL, Block, EmptyConfig, RunContext, register_block
from app.engine.periods import Periods, active_at, periods_for, run_periods
from app.models import Agent, AgentVersion, Collection, NotificationKind, NotificationPlan, Record
from app.records.service import (
    load_spec,
    lock_record,
    owned_collection,
    record_query,
    shared_collections,
)
from app.records.spec import CollectionSpec
from app.records.validation import project_record
from app.schemas.data import DataKey, NotificationAction, NotificationPlanItem

Minutes = Annotated[int, Field(strict=True, ge=1, le=525600)]
Wall = Annotated[str, Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")]
NextDay = Annotated[str, Field(pattern=r"^다음날 (?:[01]\d|2[0-3]):[0-5]\d$")]


class QuietHours(EmptyConfig):
    start: Wall = Field(default="23:00", title="조용한 시간 시작")
    end: Wall = Field(default="07:30", title="조용한 시간 끝")


class Button(EmptyConfig):
    id: Literal["done", "snooze"] = Field(title="버튼 동작")
    label: str = Field(title="버튼 이름", min_length=1, max_length=20)
    minutes: Minutes = Field(default=10, title="미루는 시간", json_schema_extra={"unit": "분"})


class ShiftRule(EmptyConfig):
    """조건이 참이면 알림 기준 시각(when_field)을 옮긴다. 기록 값은 바꾸지 않는다."""

    when: Rules = Field(
        title="적용 조건",
        description=(
            "이 조건이 참이면 옮긴다. 다른 기록 참조(exists_in·not_exists_in)를 쓰면 "
            "기준 날짜는 이 기록의 알림 날짜다"
        ),
    )
    to: Wall | None = Field(
        title="옮길 시각", default=None, description="같은 날 이 시각(HH:MM, 서울)으로 옮긴다"
    )
    minutes: int | None = Field(
        title="옮길 시간",
        json_schema_extra={"unit": "분"},
        default=None,
        ge=-1440,
        le=1440,
        description="또는 이만큼(분) 옮긴다. 음수는 앞당김",
    )

    @model_validator(mode="after")
    def _one_target(self) -> "ShiftRule":
        if (self.to is None) == (self.minutes is None):
            raise ValueError("시각 이동은 to(HH:MM)와 minutes 중 하나만 정해야 합니다.")
        return self

    def apply(self, due: datetime) -> datetime:
        if self.minutes is not None:
            return due + timedelta(minutes=self.minutes)
        assert self.to is not None
        local = due.astimezone(SEOUL)
        return datetime.combine(local.date(), time.fromisoformat(self.to), SEOUL)


class ReminderConfig(EmptyConfig):
    where: Rules | None = Field(default=None, title="기록 조건")
    collection: str = Field(title="냉장고 기록")
    when_field: str = Field(title="알림 날짜 항목")
    until_field: str | None = Field(default=None, title="완료 표시 항목")
    repeat: Literal["once", "yearly"] = Field(default="once", title="반복 방식")
    _periods: Periods = PrivateAttr(default=())

    title_template: str = Field(title="알림 제목", default="마감 알림", max_length=200)
    body_template: str = Field(title="알림 내용", default="", max_length=2000)
    before: list[Minutes] = Field(
        title="미리 알릴 시점",
        json_schema_extra={"unit": "분"},
        default_factory=list,
        max_length=20,
    )
    escalation: list[Minutes | NextDay] = Field(
        title="다시 알릴 시점",
        json_schema_extra={"unit": "분"},
        default_factory=lambda: [30, 60, 180, "다음날 08:00"],
        max_length=20,
    )
    quiet_hours: QuietHours = Field(title="조용한 시간", default_factory=QuietHours)
    actions: list[Button] = Field(
        title="알림 버튼",
        default_factory=lambda: [
            Button(id="done", label="완료"),
            Button(id="snooze", label="미루기"),
        ],
        max_length=2,
    )
    shift_if: list[ShiftRule] = Field(
        title="알림을 옮길 조건",
        default_factory=list,
        max_length=5,
        description=(
            "조건이 참이면 알림 시각을 옮기는 규칙. 위에서부터 처음 맞는 하나만 쓴다. 예: 알바 "
            "근무 기록이 같은 날 있으면 저녁으로 → {'when': {'rules': [{'op': 'exists_in', "
            "'collection': 'shifts'}]}, 'to': '20:00'}"
        ),
    )

    @model_validator(mode="after")
    def check_repeat(self) -> "ReminderConfig":
        if self.repeat == "once" and not self.until_field:
            raise ValueError("계속 알림에는 완료 필드가 필요합니다.")
        if self.repeat == "yearly":
            if "escalation" not in self.model_fields_set:
                self.escalation = []
            if "actions" not in self.model_fields_set:
                self.actions = []
            if self.escalation or self.actions:
                raise ValueError("매년 알림에는 사전 알림(before)을 사용해 주세요.")
        return self

    def due_at(self, value: str, now: datetime) -> datetime:
        due = datetime.fromisoformat(value)
        if self.repeat != "yearly":
            return due
        local = due.astimezone(SEOUL) if due.tzinfo else due.replace(hour=9, tzinfo=SEOUL)
        today = now.astimezone(SEOUL)
        year = today.year
        day = min(local.day, calendar.monthrange(year, local.month)[1])
        occurrence = local.replace(year=year, day=day)
        if occurrence < today:
            year += 1
            day = min(local.day, calendar.monthrange(year, local.month)[1])
            occurrence = local.replace(year=year, day=day)
        return occurrence

    def check_fields(self, spec: CollectionSpec) -> None:
        fields = {f.key: f.type for f in spec.fields if not f.hidden}
        if self.where:
            self.where.check(spec)
        for rule in self.shift_if:
            rule.when.check(spec)
        when_types = {"date", "datetime"} if self.repeat == "yearly" else {"datetime"}
        if fields.get(self.when_field) not in when_types or (
            self.until_field is not None and fields.get(self.until_field) != "bool"
        ):
            raise ValueError(
                "알림의 when_field는 날짜·시간, until_field는 예/아니오 필드여야 합니다."
            )
        if len({a.id for a in self.actions}) != len(self.actions):
            raise ValueError("알림 버튼 id가 중복됩니다.")

    def digest(self) -> str:
        # 기본값인 선택 항목은 빼서 항목이 추가되기 전에 만든 계획 id가 그대로 유지되게 한다.
        exclude = {"where"} if self.where is None else set()
        if self.repeat == "once":
            exclude.add("repeat")
        if not self.shift_if:
            exclude.add("shift_if")
        descriptor = self.model_dump_json(exclude=exclude)
        descriptor += "".join(p.model_dump_json() for p in self._periods)
        return hashlib.sha256(descriptor.encode()).hexdigest()[:12]

    def shifted(
        self,
        due: datetime,
        data: dict[str, Any],
        spec: CollectionSpec,
        now: datetime,
        lookup: RecordLookup,
    ) -> datetime:
        """shift_if 중 처음 맞는 규칙으로 옮긴 알림 기준 시각. 맞는 규칙이 없으면 due."""
        for rule in self.shift_if:
            if rule.when.accepts(data, spec, now, lookup, anchor=due):
                return rule.apply(due)
        return due

    def linked_collections(self) -> set[str]:
        """where·shift_if가 참조하는 다른 냉장고 key."""
        rules = [self.where] if self.where else []
        rules.extend(rule.when for rule in self.shift_if)
        return {ref.collection for item in rules for ref in item.refs()}


def fire_times(due: datetime, config: ReminderConfig, now: datetime) -> list[datetime]:
    local = due.astimezone(SEOUL)
    times = {local, *(local - timedelta(minutes=m) for m in config.before)}
    for interval in config.escalation:
        if isinstance(interval, int):
            times.add(local + timedelta(minutes=interval))
        else:
            wall = time.fromisoformat(interval.split()[1])
            first = local.date() + timedelta(days=1)
            day = max(first, now.astimezone(SEOUL).date())
            # 마지막 벽시계 규칙은 완료될 때까지 매일 울리도록 일주일씩 계획한다.
            for offset in range(8):
                times.add(datetime.combine(day + timedelta(days=offset), wall, SEOUL))
    # 마지막 단계가 분 간격이면 그 간격을 유지한다. 오래 지난 기록도 현재 구간으로 바로 이동한다.
    last = config.escalation[-1] if config.escalation else None
    if isinstance(last, int):
        interval = timedelta(minutes=last)
        index = max(1, (now - local) // interval)
        times.update(local + interval * n for n in range(index, index + 100))
    start = time.fromisoformat(config.quiet_hours.start)
    end = time.fromisoformat(config.quiet_hours.end)
    result = set()
    for at in times:
        wall = at.time()
        overnight = start > end
        if (overnight and (wall >= start or wall < end)) or start <= wall < end:
            day = at.date() + timedelta(days=int(overnight and wall >= start))
            at = datetime.combine(day, end, SEOUL)
        if at >= now:
            result.add(at.astimezone(UTC))
    return sorted(result)


def reminder_configs(db: Session, collection: Collection) -> list[ReminderConfig]:
    raw = db.scalar(
        select(AgentVersion.config_json)
        .join(Agent, Agent.current_version_id == AgentVersion.id)
        .where(
            Agent.user_id == collection.user_id,
            Agent.id == collection.agent_id,
            AgentVersion.agent_id == Agent.id,
        )
    )
    if collection.archived:
        return []
    return _matching_configs(raw or {}, collection.key) + _borrowed_configs(db, collection)


def _matching_configs(raw: dict[str, Any], key: str) -> list[ReminderConfig]:
    configs = [
        ReminderConfig.model_validate(step["config"])
        for step in [*raw.get("steps", []), *raw.get("outputs", [])]
        if step["block"] == "record_reminder" and step["config"].get("collection") == key
    ]
    for config in configs:
        config._periods = periods_for(raw)
    return configs


def _borrowed_configs(db: Session, collection: Collection) -> list[ReminderConfig]:
    """냉장고 기록을 재사용하는 다른 반찬(켜진 것)의 계속 알림 설정.

    그 반찬에 같은 key의 자기 컬렉션이 없고, 냉장고에서 이 컬렉션으로 찾아질 때만 포함한다.
    알림 계획은 기록 주인 반찬(collection.agent_id) 이름으로 저장된다.
    """
    rows = db.execute(
        select(Agent.id, AgentVersion.config_json)
        .join(AgentVersion, AgentVersion.id == Agent.current_version_id)
        .where(
            Agent.user_id == collection.user_id,
            Agent.id != collection.agent_id,
            Agent.enabled.is_(True),
            AgentVersion.agent_id == Agent.id,
        )
        .order_by(Agent.id)
    )
    result: list[ReminderConfig] = []
    for agent_id, raw in rows:
        configs = _matching_configs(raw, collection.key)
        if not configs:
            continue
        own = db.scalar(
            select(Collection.id).where(
                Collection.user_id == collection.user_id,
                Collection.agent_id == agent_id,
                Collection.key == collection.key,
                Collection.archived.is_(False),
            )
        )
        shared = shared_collections(db, user_id=collection.user_id, exclude_agent_id=agent_id)
        found = shared.get(collection.key)
        if own is None and found is not None and found.id == collection.id:
            result.extend(configs)
    return result


def resolve_collection(
    db: Session, *, user_id: int, agent_id: int | None, key: str
) -> Collection | None:
    """반찬의 key 컬렉션. 자기 것이 없으면 냉장고(다른 반찬)의 같은 key 컬렉션."""
    own = db.scalar(
        select(Collection).where(
            Collection.user_id == user_id,
            Collection.agent_id == agent_id,
            Collection.key == key,
            Collection.archived.is_(False),
        )
    )
    if own is not None:
        return own
    return shared_collections(db, user_id=user_id, exclude_agent_id=agent_id).get(key)


def sync_collection_reminders(db: Session, collection: Collection, now: datetime) -> None:
    """컬렉션의 모든 기록 알림 계획을 다시 만든다(flush까지만)."""
    configs = reminder_configs(db, collection)
    for row in db.scalars(
        record_query(user_id=collection.user_id, collection_id=collection.id).with_for_update()
    ):
        sync_record(db, collection, row, now, configs)


def render(template: str, values: dict[str, Any]) -> str:
    return re.sub(r"\{([^{}]+)\}", lambda match: str(values.get(match[1], "")), template)


def sync_record(
    db: Session,
    collection: Collection,
    row: Record,
    now: datetime,
    configs: list[ReminderConfig] | None = None,
) -> list[NotificationPlanItem]:
    prefix = f"record:{collection.id}:{row.id}:"
    existing = {
        plan.plan_id: plan
        for plan in db.scalars(
            select(NotificationPlan).where(
                NotificationPlan.user_id == collection.user_id,
                NotificationPlan.agent_id == collection.agent_id,
                NotificationPlan.plan_id.startswith(prefix),
            )
        )
    }
    items = {}
    keep_past = set()
    spec = load_spec(collection)
    configs = reminder_configs(db, collection) if configs is None else configs
    lookup = RecordLookup(db, collection.user_id, collection.agent_id)
    for config in configs:
        if not active_at(config._periods, now):
            continue
        config.check_fields(spec)
        data = project_record(spec, row.data_json)
        if data.get(config.until_field) or not data.get(config.when_field):
            continue
        due = config.due_at(data[config.when_field], now)
        if config.where and not config.where.accepts(data, spec, now, lookup, anchor=due):
            continue
        due = config.shifted(due, data, spec, now, lookup)
        values = {**{f.label: data.get(f.key, "") for f in spec.fields}, **data}

        title = render(config.title_template, values)[:200]
        body = render(config.body_template, values)
        version = hashlib.sha256(repr((due.isoformat(), title, body)).encode()).hexdigest()[:10]
        namespace = f"{prefix}{config.digest()}:{version}:"
        keep_past.update(
            k
            for k, p in existing.items()
            if k.startswith(namespace) and now - timedelta(days=7) <= p.fire_at < now
        )
        for at in fire_times(due, config, now):
            if not active_at(config._periods, at):
                continue
            plan_id = f"{namespace}{int(at.timestamp() * 1000000)}"
            item = NotificationPlanItem(
                plan_id=plan_id,
                fire_at=at,
                title=title,
                body=body,
                deeplink=f"dosirak://collections/{collection.id}",
                kind=NotificationKind.REMINDER,
                agent_id=collection.agent_id,
                actions=[NotificationAction(id=a.id, label=a.label) for a in config.actions],
            )
            if plan_id not in existing and plan_id not in items:
                db.add(
                    NotificationPlan(
                        user_id=collection.user_id,
                        **item.model_dump(exclude={"actions"}),
                        actions=[a.model_dump() for a in item.actions or []],
                    )
                )
            items[plan_id] = item
    for key in existing.keys() - items.keys() - keep_past:
        db.delete(existing[key])
    db.flush()
    return list(items.values())


def replenish_reminders(db: Session, user_id: int, now: datetime) -> None:
    """블록에 예약 트리거가 없어도 폰이 동기화하면 소진된 기록의 계획을 이어 간다."""
    plans = db.execute(
        select(NotificationPlan.plan_id, NotificationPlan.fire_at)
        .join(Agent, Agent.id == NotificationPlan.agent_id)
        .where(
            Agent.user_id == user_id,
            Agent.enabled.is_(True),
            NotificationPlan.user_id == user_id,
            NotificationPlan.plan_id.startswith("record:"),
        )
    )
    # 한 기록에 여러 블록이 연결될 수 있어 각 규칙의 마지막 시각을 따로 확인한다.
    ends: dict[tuple[int, int, str], datetime] = {}
    for plan_id, at in plans:
        _, cid, rid, rule, _, _ = plan_id.split(":")
        key = (int(cid), int(rid), rule)
        ends[key] = max(ends.get(key, at), at)
    due_records = {
        (cid, rid) for (cid, rid, _), end in ends.items() if end <= now + timedelta(hours=1)
    }
    # 기간 시작 전에는 계획 자체가 없으므로, 열린 기간의 기록도 첫 동기화에서 찾는다.
    versions = db.execute(
        select(Agent.id, AgentVersion.config_json)
        .join(AgentVersion, AgentVersion.id == Agent.current_version_id)
        .where(Agent.user_id == user_id, Agent.enabled.is_(True), AgentVersion.agent_id == Agent.id)
    )
    for aid, raw in versions:
        periods = periods_for(raw)
        if not periods or not active_at(periods, now):
            continue
        keys = {
            s["config"]["collection"]
            for s in [*raw.get("steps", []), *raw.get("outputs", [])]
            if s["block"] == "record_reminder"
        }
        for key in keys:
            collection = resolve_collection(db, user_id=user_id, agent_id=aid, key=key)
            if collection is None:
                continue
            rules = _matching_configs(raw, key)
            ids = db.scalars(
                select(Record.id).where(
                    Record.user_id == user_id, Record.collection_id == collection.id
                )
            )
            for rid in ids:
                if any((collection.id, rid, rule.digest()) not in ends for rule in rules):
                    due_records.add((collection.id, rid))
    for cid, rid in sorted(due_records):
        collection = owned_collection(db, user_id=user_id, collection_id=cid)
        if collection is None:
            continue
        lock_record(db, user_id, cid, rid)
        row = db.scalar(record_query(user_id=user_id, collection_id=cid).where(Record.id == rid))
        if row is not None:
            sync_record(db, collection, row, now)
    db.flush()


def refresh_linked_reminders(db: Session, user_id: int, changed_key: str, now: datetime) -> None:
    """다른 냉장고(changed_key)를 참조하는 계속 알림을 다시 계획한다.

    where·shift_if의 다른 기록 참조는 상대 기록이 바뀌어야 결과가 달라지므로, 기록을 추가·수정·
    삭제한 뒤 부른다. 완료되지 않은 기록만 다시 계산한다(flush까지만).
    """
    rows = db.execute(
        select(Collection, AgentVersion.config_json)
        .join(Agent, Agent.id == Collection.agent_id)
        .join(
            AgentVersion,
            (AgentVersion.id == Agent.current_version_id) & (AgentVersion.agent_id == Agent.id),
        )
        .where(
            Collection.user_id == user_id,
            Collection.archived.is_(False),
            Agent.user_id == user_id,
            Agent.enabled.is_(True),
        )
    )
    for collection, _raw in rows:
        configs = reminder_configs(db, collection)
        if not any(changed_key in config.linked_collections() for config in configs):
            continue
        for record in db.scalars(
            record_query(user_id=user_id, collection_id=collection.id).with_for_update()
        ):
            if all(record.data_json.get(config.until_field) for config in configs):
                continue
            sync_record(db, collection, record, now, configs)
    db.flush()


@register_block
class RecordReminder(Block[ReminderConfig]):
    name = "record_reminder"
    description = (
        "컬렉션의 날짜·시간을 기준으로 완료할 때까지 기록별 알림을 계획합니다. shift_if로 "
        "조건(다른 기록 참조 exists_in 포함)이 참이면 알림 시각을 옮길 수 있습니다."
    )
    config_schema = ReminderConfig
    input_keys = ()
    output_keys = (DataKey.NOTIFICATIONS,)

    async def run(
        self, ctx: RunContext, data: dict[str, Any], config: ReminderConfig
    ) -> dict[str, Any]:
        collection = resolve_collection(
            ctx.db, user_id=ctx.user_id, agent_id=ctx.agent_id, key=config.collection
        )
        if collection is None:
            raise ValueError("알림 대상 컬렉션이 없습니다.")
        config.check_fields(load_spec(collection))
        config._periods = run_periods.get()
        configs = reminder_configs(ctx.db, collection) or [config]
        items = []
        for row in ctx.db.scalars(
            record_query(user_id=ctx.user_id, collection_id=collection.id).with_for_update()
        ):
            items.extend(
                i
                for i in sync_record(ctx.db, collection, row, ctx.now, configs)
                if i.plan_id.split(":")[3] == config.digest()
            )
        return {DataKey.NOTIFICATIONS: items}
