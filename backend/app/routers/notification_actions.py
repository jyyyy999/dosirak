"""알림 버튼 처리(G2). 알림 계획의 action을 누르면 지정한 컬렉션에 기록을 저장한다.

같은 알림(plan_id)의 같은 버튼(action_id)은 사용자당 한 번만 기록한다(두 번 눌러도, 오프라인 큐가
재전송해도 기록은 하나).
"""

from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import utcnow
from app.deps import CurrentUser, DbSession
from app.engine.block import RunContext
from app.models import Agent, NotificationActionClaim, NotificationPlan, RecordSource
from app.records.service import CollectionNotFound
from app.records.validation import RecordValidationError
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
    plan = db.scalar(
        select(NotificationPlan).where(
            NotificationPlan.user_id == user.id, NotificationPlan.plan_id == body.plan_id
        )
    )
    if plan is None or plan.agent_id is None:
        raise HTTPException(404, "알림 계획을 찾을 수 없습니다.")
    action = _find_action(plan, body.action_id)
    if action.record is None:
        return NotificationActionOut(plan_id=body.plan_id, action_id=body.action_id, status="noop")

    claim = _claim_of(db, user.id, body.plan_id, body.action_id)
    if claim is not None:
        return NotificationActionOut(
            plan_id=body.plan_id,
            action_id=body.action_id,
            status="duplicate",
            record_id=claim.record_id,
        )

    if (
        db.scalar(select(Agent.id).where(Agent.id == plan.agent_id, Agent.user_id == user.id))
        is None
    ):
        raise HTTPException(404, "알림을 만든 에이전트를 찾을 수 없습니다.")
    now = utcnow()
    acted_at = min(body.acted_at, now) if body.acted_at else now
    ctx = RunContext(user_id=user.id, db=db, agent_id=plan.agent_id, now=acted_at)
    try:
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
