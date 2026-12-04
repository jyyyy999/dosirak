"""schedule_plan 블록: 수업·과제로 알림 계획을 만들어 NotificationPlan에 저장한다."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.blocks.schedule.config import SchedulePlanConfig
from app.blocks.schedule.plan import PlanAssignment, PlanCourse, build_plan
from app.engine.block import Block, RunContext, register_block
from app.engine.periods import active_items
from app.models import Assignment, Course, NotificationKind, NotificationPlan
from app.schemas.data import DataKey, NotificationPlanItem


def load_courses(db: Session, user_id: int) -> list[PlanCourse]:
    rows = db.scalars(select(Course).where(Course.user_id == user_id).order_by(Course.id))
    return [
        PlanCourse(c.id, c.name, c.weekday, c.start_time, c.room, c.notify_before_min) for c in rows
    ]


def load_assignments(db: Session, user_id: int) -> list[PlanAssignment]:
    rows = db.scalars(
        select(Assignment)
        .where(Assignment.user_id == user_id, Assignment.done.is_(False))
        .order_by(Assignment.id)
    )
    return [PlanAssignment(a.id, a.course_id, a.title, a.due_at, a.done) for a in rows]


def replace_plan(db: Session, user_id: int, items: list[NotificationPlanItem]) -> None:
    """사용자의 NotificationPlan을 items로 교체한다(flush까지만, commit은 엔진 몫).

    plan_id가 내용 해시라 같은 id의 행은 바꿀 것이 없다. 사라진 id만 지우고 새 id만 넣는다.
    에이전트의 반복 알림(kind=reminder, recurring_reminder 블록이 관리)은 교체 대상이 아니다.
    """
    existing = {
        row.plan_id: row
        for row in db.scalars(
            select(NotificationPlan).where(
                NotificationPlan.user_id == user_id,
                NotificationPlan.kind != NotificationKind.REMINDER,
            )
        )
    }
    wanted = {item.plan_id for item in items}
    for plan_id, row in existing.items():
        if plan_id not in wanted:
            db.delete(row)
    db.flush()
    for item in items:
        if item.plan_id not in existing:
            db.add(
                NotificationPlan(
                    user_id=user_id,
                    plan_id=item.plan_id,
                    fire_at=item.fire_at,
                    title=item.title,
                    body=item.body,
                    deeplink=item.deeplink,
                    kind=item.kind,
                )
            )
    db.flush()


@register_block
class SchedulePlanBlock(Block[SchedulePlanConfig]):
    name = "schedule_plan"
    description = (
        "시간표(수업)와 과제를 읽어 앞으로 days_ahead일 동안의 폰 로컬 알림 계획을 만든다. "
        "수업 시작 전 알림, 과제 마감 N시간 전 알림, 아침 브리핑을 만들고 완료된 과제와 "
        "이미 지난 시각은 뺀다. 결과는 'notifications' 키로 돌려주고 "
        "NotificationPlan을 교체 저장한다. 수업·과제 알림에 쓴다. 입력 키는 필요 없다."
    )
    config_schema = SchedulePlanConfig
    input_keys = ()
    output_keys = (DataKey.NOTIFICATIONS,)

    async def run(
        self, ctx: RunContext, data: dict[str, Any], config: SchedulePlanConfig
    ) -> dict[str, Any]:
        items = build_plan(
            load_courses(ctx.db, ctx.user_id),
            load_assignments(ctx.db, ctx.user_id),
            config,
            ctx.now,
        )
        items = active_items(items)
        replace_plan(ctx.db, ctx.user_id, items)
        # 엔진이 이 키를 기존 목록 뒤에 이어붙이므로(runner), 이 블록이 만든 항목만 돌려준다.
        return {DataKey.NOTIFICATIONS: items}
