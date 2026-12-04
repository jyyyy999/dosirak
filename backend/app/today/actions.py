"""POST /today/actions: 오늘 항목의 완료·미루기·완료 취소.

- 기록 항목(record:{냉장고}:{기록}): 계속 알림이 걸린 기록이면 그 설정의 완료 필드·날짜 필드를,
  아니면 오늘 성격 보기의 완료 필드·날짜 필드를 고친다. 미루기는 계속 알림이면 알림 버튼의 분만큼,
  보기 기록이면 하루 뒤로. 고친 뒤 알림 계획을 다시 만든다.
- 알림 계획 항목(plan:{id}): 기록을 남기는 알림 버튼이면 알림 버튼과 같은 처리(POST
  /notifications/actions), 아니면 '완료' 표식만 남긴다.
"""

from datetime import date, datetime, timedelta
from typing import Any

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.blocks.reminder.record_reminder import (
    ReminderConfig,
    refresh_linked_reminders,
    sync_record,
)
from app.models import (
    Collection,
    NotificationActionClaim,
    NotificationPlan,
    Record,
    User,
)
from app.records.service import load_spec, lock_record
from app.records.spec import CollectionSpec
from app.records.validation import RecordValidationError, project_record, validate_record
from app.routers.notification_actions import apply_notification_action
from app.schemas.data import NotificationAction
from app.schemas.notification_actions import NotificationActionIn
from app.schemas.today import TodayActionOut
from app.today.collect import AgentInfo, enabled_agents, today_views

DEFAULT_SNOOZE_MIN = 60
STATUS = {"done": "done", "undo": "undone", "snooze": "snoozed"}


def _parse_ids(item_id: str, prefix: str, count: int) -> list[int]:
    parts = item_id.split(":")
    if len(parts) != count + 1 or parts[0] != prefix or not all(p.isdigit() for p in parts[1:]):
        raise HTTPException(404, "오늘 항목을 찾을 수 없습니다.")
    ids = [int(p) for p in parts[1:]]
    if any(value >= 2**63 for value in ids):
        raise HTTPException(404, "오늘 항목을 찾을 수 없습니다.")
    return ids


def _follow_up_config(configs: list[ReminderConfig], data: dict[str, Any]) -> ReminderConfig | None:
    return next((c for c in configs if c.repeat != "yearly" and data.get(c.when_field)), None)


def _shift_date(value: str, kind: str, delta: timedelta) -> str:
    if kind == "date":
        return (date.fromisoformat(value) + delta).isoformat()
    return (datetime.fromisoformat(value) + delta).isoformat()


def _record_patch(
    agent: AgentInfo,
    collection: Collection,
    spec: CollectionSpec,
    data: dict[str, Any],
    action: str,
) -> dict[str, Any]:
    config = _follow_up_config(agent.reminder_configs(collection.key), data)
    if config is not None:
        if action == "done":
            return {config.until_field: True}
        if action == "undo":
            return {config.until_field: False}
        button = next((b for b in config.actions if b.id == "snooze"), None)
        minutes = button.minutes if button else DEFAULT_SNOOZE_MIN
        due = datetime.fromisoformat(data[config.when_field])
        return {config.when_field: (due + timedelta(minutes=minutes)).isoformat()}
    fields = spec.field_map()
    for rule in today_views(spec):
        if action in ("done", "undo") and rule.done_field:
            return {rule.done_field: action == "done"}
        if action == "snooze" and data.get(rule.date_field):
            kind = fields[rule.date_field].type
            return {rule.date_field: _shift_date(data[rule.date_field], kind, timedelta(days=1))}
    raise HTTPException(422, "이 항목에는 그 동작을 할 수 없습니다.")


def apply_record_action(
    db: Session, user: User, item_id: str, action: str, now: datetime
) -> TodayActionOut:
    if action not in STATUS:
        raise HTTPException(422, "이 항목에는 그 동작을 할 수 없습니다.")
    collection_id, record_id = _parse_ids(item_id, "record", 2)
    agents = enabled_agents(db, user.id)
    collection = db.scalar(
        select(Collection).where(
            Collection.user_id == user.id,
            Collection.id == collection_id,
            Collection.archived.is_(False),
        )
    )
    if collection is None or collection.agent_id not in agents:
        raise HTTPException(404, "오늘 항목을 찾을 수 없습니다.")
    lock_record(db, user.id, collection.id, record_id)
    row = db.scalar(
        select(Record).where(
            Record.user_id == user.id, Record.collection_id == collection.id, Record.id == record_id
        )
    )
    if row is None:
        raise HTTPException(404, "오늘 항목을 찾을 수 없습니다.")
    spec = load_spec(collection)
    data = project_record(spec, row.data_json)
    patch = _record_patch(agents[collection.agent_id], collection, spec, data, action)
    try:
        patch = validate_record(spec, patch, partial=True)
    except RecordValidationError as exc:
        raise HTTPException(
            422, {"message": "기록 값이 올바르지 않습니다.", "errors": exc.errors}
        ) from exc
    row.data_json = {**row.data_json, **patch}
    db.flush()
    sync_record(db, collection, row, now)
    refresh_linked_reminders(db, user.id, collection.key, now)
    db.commit()
    return TodayActionOut(item_id=item_id, action=action, status=STATUS[action])  # type: ignore[arg-type]


def apply_plan_action(
    db: Session, user: User, item_id: str, action: str, now: datetime
) -> TodayActionOut:
    (plan_row_id,) = _parse_ids(item_id, "plan", 1)
    plan = db.scalar(
        select(NotificationPlan).where(
            NotificationPlan.user_id == user.id, NotificationPlan.id == plan_row_id
        )
    )
    if plan is None or plan.agent_id is None or plan.agent_id not in enabled_agents(db, user.id):
        raise HTTPException(404, "오늘 항목을 찾을 수 없습니다.")
    buttons = {
        a.id: a for a in (NotificationAction.model_validate(raw) for raw in plan.actions or [])
    }
    button = buttons.get(action)
    if button is not None and button.record is not None:
        result = apply_notification_action(
            NotificationActionIn(plan_id=plan.plan_id, action_id=action, acted_at=now), user, db
        )
        status = "duplicate" if result.status == "duplicate" else "recorded"
        return TodayActionOut(item_id=item_id, action=action, status=status)
    own_claim = (
        NotificationActionClaim.user_id == user.id,
        NotificationActionClaim.plan_id == plan.plan_id,
        NotificationActionClaim.action_id == "done",
        NotificationActionClaim.record_id.is_(None),
    )
    if action == "undo":
        db.execute(delete(NotificationActionClaim).where(*own_claim))
        db.commit()
        return TodayActionOut(item_id=item_id, action=action, status="undone")
    if action != "done":
        raise HTTPException(422, "이 항목에는 그 동작을 할 수 없습니다.")
    if db.scalar(select(NotificationActionClaim.id).where(*own_claim)) is not None:
        return TodayActionOut(item_id=item_id, action=action, status="duplicate")
    db.add(
        NotificationActionClaim(
            user_id=user.id, plan_id=plan.plan_id, action_id="done", record_id=None
        )
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return TodayActionOut(item_id=item_id, action=action, status="duplicate")
    return TodayActionOut(item_id=item_id, action=action, status="done")


def apply_today_action(
    db: Session, user: User, item_id: str, action: str, now: datetime
) -> TodayActionOut:
    if item_id.startswith("record:"):
        return apply_record_action(db, user, item_id, action, now)
    if item_id.startswith("plan:"):
        return apply_plan_action(db, user, item_id, action, now)
    raise HTTPException(422, "이 항목에는 그 동작을 할 수 없습니다.")
