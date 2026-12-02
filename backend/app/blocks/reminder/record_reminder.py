"""기록별 알림 계획. CRUD와 버튼 처리도 같은 트랜잭션 안에서 계획을 갱신한다."""

import hashlib
import re
from datetime import UTC, datetime, time, timedelta
from typing import Annotated, Any, Literal

from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.blocks.generic.condition import Rules
from app.engine.block import SEOUL, Block, EmptyConfig, RunContext, register_block
from app.models import Agent, AgentVersion, Collection, NotificationKind, NotificationPlan, Record
from app.records.service import load_spec, lock_record, owned_collection, record_query
from app.records.spec import CollectionSpec
from app.records.validation import project_record
from app.schemas.data import DataKey, NotificationAction, NotificationPlanItem

Minutes = Annotated[int, Field(strict=True, ge=1, le=525600)]
Wall = Annotated[str, Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")]
NextDay = Annotated[str, Field(pattern=r"^다음날 (?:[01]\d|2[0-3]):[0-5]\d$")]


class QuietHours(EmptyConfig):
    start: Wall = "23:00"
    end: Wall = "07:30"


class Button(EmptyConfig):
    id: Literal["done", "snooze"]
    label: str = Field(min_length=1, max_length=20)
    minutes: Minutes = 10


class ReminderConfig(EmptyConfig):
    where: Rules | None = None
    collection: str
    when_field: str
    until_field: str
    title_template: str = Field(default="마감 알림", max_length=200)
    body_template: str = Field(default="", max_length=2000)
    before: list[Minutes] = Field(default_factory=list, max_length=20)
    escalation: list[Minutes | NextDay] = Field(
        default_factory=lambda: [30, 60, 180, "다음날 08:00"], max_length=20
    )
    quiet_hours: QuietHours = Field(default_factory=QuietHours)
    actions: list[Button] = Field(
        default_factory=lambda: [
            Button(id="done", label="완료"),
            Button(id="snooze", label="미루기"),
        ],
        max_length=2,
    )

    def check_fields(self, spec: CollectionSpec) -> None:
        fields = {f.key: f.type for f in spec.fields if not f.hidden}
        if self.where:
            for rule in self.where.rules:
                spec.validate_filter(rule)
        if fields.get(self.when_field) != "datetime" or fields.get(self.until_field) != "bool":
            raise ValueError(
                "알림의 when_field는 날짜·시간, until_field는 예/아니오 필드여야 합니다."
            )
        if len({a.id for a in self.actions}) != len(self.actions):
            raise ValueError("알림 버튼 id가 중복됩니다.")

    def digest(self) -> str:
        return hashlib.sha256(
            self.model_dump_json(exclude={"where"} if self.where is None else set()).encode()
        ).hexdigest()[:12]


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
    if not raw or collection.archived:
        return []
    return [
        ReminderConfig.model_validate(step["config"])
        for step in [*raw.get("steps", []), *raw.get("outputs", [])]
        if step["block"] == "record_reminder" and step["config"].get("collection") == collection.key
    ]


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
    for config in configs:
        config.check_fields(spec)
        data = project_record(spec, row.data_json)
        if config.where and not config.where.accepts(data, spec, now):
            continue
        if data.get(config.until_field) or not data.get(config.when_field):
            continue
        due = datetime.fromisoformat(data[config.when_field])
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
    for cid, rid in sorted(due_records):
        collection = owned_collection(db, user_id=user_id, collection_id=cid)
        if collection is None:
            continue
        lock_record(db, user_id, cid, rid)
        row = db.scalar(record_query(user_id=user_id, collection_id=cid).where(Record.id == rid))
        if row is not None:
            sync_record(db, collection, row, now)
    db.flush()


@register_block
class RecordReminder(Block[ReminderConfig]):
    name = "record_reminder"
    description = "컬렉션의 날짜·시간을 기준으로 완료할 때까지 기록별 알림을 계획합니다."
    config_schema = ReminderConfig
    input_keys = ()
    output_keys = (DataKey.NOTIFICATIONS,)

    async def run(
        self, ctx: RunContext, data: dict[str, Any], config: ReminderConfig
    ) -> dict[str, Any]:
        collection = ctx.db.scalar(
            select(Collection).where(
                Collection.user_id == ctx.user_id,
                Collection.agent_id == ctx.agent_id,
                Collection.key == config.collection,
                Collection.archived.is_(False),
            )
        )
        if collection is None:
            raise ValueError("알림 대상 컬렉션이 없습니다.")
        config.check_fields(load_spec(collection))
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
