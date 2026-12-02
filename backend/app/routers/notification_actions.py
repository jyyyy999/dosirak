"""알림 버튼 처리(G2). 알림 계획의 action을 누르면 지정한 컬렉션에 기록을 저장한다.

같은 알림(plan_id)의 같은 버튼(action_id)은 사용자당 한 번만 기록한다(두 번 눌러도, 오프라인 큐가
재전송해도 기록은 하나).
"""

import re
from datetime import datetime, timedelta

from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.blocks.reminder.record_reminder import reminder_configs, sync_record
from app.db import utcnow
from app.deps import CurrentUser, DbSession
from app.engine.block import RunContext
from app.models import (
    Agent,
    Collection,
    NotificationActionClaim,
    NotificationPlan,
    Record,
    RecordSource,
)
from app.records.service import CollectionNotFound, load_spec, lock_record
from app.records.validation import RecordValidationError, project_record
from app.schemas.data import NotificationAction
from app.schemas.notification_actions import NotificationActionIn, NotificationActionOut

router = APIRouter(prefix="/notifications", tags=["notifications"])


def _find_action(plan: NotificationPlan, action_id: str) -> NotificationAction:
    for raw in plan.actions or []:
        action = NotificationAction.model_validate(raw)
        if action.id == action_id:
            return action
    raise HTTPException(404, "알림 버튼을 찾을 수 없습니다.")


def _claim_of(
    db: Session, user_id: int, plan_id: str, action_id: str
) -> NotificationActionClaim | None:
    return db.scalar(
        select(NotificationActionClaim).where(
            NotificationActionClaim.user_id == user_id,
            NotificationActionClaim.plan_id == plan_id,
            NotificationActionClaim.action_id == action_id,
        )
    )


@router.post("/actions", response_model=NotificationActionOut)
def apply_notification_action(
    body: NotificationActionIn, user: CurrentUser, db: DbSession
) -> NotificationActionOut:
    match = re.fullmatch(
        r"record:(\d{1,19}):(\d{1,19}):[a-f0-9]{12}:[a-f0-9]{10}:-?\d+", body.plan_id
    )
    if match:
        cid, rid = map(int, match.groups())
        if max(cid, rid) >= 2**63:
            raise HTTPException(404, "알림 계획을 찾을 수 없습니다.")
        lock_record(db, user.id, cid, rid)
    claim = _claim_of(db, user.id, body.plan_id, body.action_id)
    if claim is not None:
        return NotificationActionOut(
            plan_id=body.plan_id,
            action_id=body.action_id,
            status="duplicate",
            record_id=claim.record_id,
        )

    plan = db.scalar(
        select(NotificationPlan).where(
            NotificationPlan.user_id == user.id, NotificationPlan.plan_id == body.plan_id
        )
    )
    if plan is None or plan.agent_id is None:
        raise HTTPException(404, "알림 계획을 찾을 수 없습니다.")
    action = _find_action(plan, body.action_id)
    is_record_plan = plan.plan_id.startswith("record:")
    if action.record is None and not is_record_plan:
        return NotificationActionOut(plan_id=body.plan_id, action_id=body.action_id, status="noop")

    if (
        db.scalar(select(Agent.id).where(Agent.id == plan.agent_id, Agent.user_id == user.id))
        is None
    ):
        raise HTTPException(404, "알림을 만든 에이전트를 찾을 수 없습니다.")
    now = utcnow()
    acted_at = min(body.acted_at, now) if body.acted_at else now
    ctx = RunContext(user_id=user.id, db=db, agent_id=plan.agent_id, now=acted_at)
    try:
        if is_record_plan:
            record_ids = [apply_record_button(db, plan, action, now)]
        else:
            assert action.record is not None
            record_ids = ctx.add_records(
                action.record.collection, [action.record.data], source=RecordSource.MANUAL
            )
    except CollectionNotFound as exc:
        raise HTTPException(
            409, f"기록할 컬렉션 '{action.record.collection}'을 쓸 수 없습니다."
        ) from exc
    except RecordValidationError as exc:
        # add_records의 오류 키는 "순번.필드"다. 버튼은 기록이 하나뿐이라 순번을 뗀다.
        errors = {key.partition(".")[2] or key: reason for key, reason in exc.errors.items()}
        raise HTTPException(
            422, {"message": "알림 버튼의 기록 값이 올바르지 않습니다.", "errors": errors}
        ) from exc

    db.add(
        NotificationActionClaim(
            user_id=user.id,
            plan_id=body.plan_id,
            action_id=body.action_id,
            record_id=record_ids[0],
        )
    )
    try:
        db.commit()
    except IntegrityError:
        # 거의 동시에 온 같은 요청이 먼저 저장했다. 이 요청의 기록은 함께 취소된다.
        db.rollback()
        claim = _claim_of(db, user.id, body.plan_id, body.action_id)
        return NotificationActionOut(
            plan_id=body.plan_id,
            action_id=body.action_id,
            status="duplicate",
            record_id=claim.record_id if claim else None,
        )
    return NotificationActionOut(
        plan_id=body.plan_id, action_id=body.action_id, status="recorded", record_id=record_ids[0]
    )


def apply_record_button(
    db: Session, plan: NotificationPlan, action: NotificationAction, now: datetime
) -> int:
    _, cid, rid, digest, _, _ = plan.plan_id.split(":")
    collection = db.scalar(
        select(Collection).where(
            Collection.user_id == plan.user_id,
            Collection.agent_id == plan.agent_id,
            Collection.id == int(cid),
            Collection.archived.is_(False),
        )
    )
    row = db.scalar(
        select(Record)
        .where(
            Record.user_id == plan.user_id, Record.collection_id == int(cid), Record.id == int(rid)
        )
        .with_for_update()
    )
    if row is None or collection is None:
        raise HTTPException(404, "알림 기록을 찾을 수 없습니다.")
    configs = reminder_configs(db, collection)
    config = next((c for c in configs if c.digest() == digest), None)
    if config is None or row.data_json.get(config.until_field):
        raise HTTPException(409, "이 알림은 만료되었습니다.")
    if action.id == "done":
        patch = {config.until_field: True}
    else:
        button = next(a for a in config.actions if a.id == action.id)
        due = datetime.fromisoformat(row.data_json[config.when_field])
        patch = {config.when_field: (due + timedelta(minutes=button.minutes)).isoformat()}
    row.data_json = {**row.data_json, **patch}
    project_record(load_spec(collection), row.data_json)
    sync_record(db, collection, row, now, configs)
    return row.id
