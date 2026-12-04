"""recurring_reminder 블록: 반복 규칙으로 앞으로 N일의 알림 계획을 NotificationPlan에 저장한다."""

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.blocks.reminder.config import RecurringReminderConfig
from app.blocks.reminder.plan import build_reminder_items
from app.engine.block import Block, RunContext, register_block
from app.engine.periods import active_items
from app.models import NotificationKind, NotificationPlan
from app.records.validation import RecordValidationError, validate_record
from app.schemas.data import DataKey, NotificationPlanItem

# 이미 울린 알림의 버튼을 늦게 눌러도 계획을 찾을 수 있게 지난 계획을 잠시 남긴다.
PAST_RETENTION = timedelta(days=7)


def replace_agent_reminders(
    db: Session, user_id: int, agent_id: int, items: list[NotificationPlanItem], now: datetime
) -> None:
    """이 에이전트의 반복 알림 계획만 items로 교체한다(flush까지만, commit은 엔진 몫).

    다른 에이전트의 계획과 schedule_plan 계획(agent_id가 NULL)은 건드리지 않는다.
    지난 계획은 지우지 않고 보존 기간(PAST_RETENTION)이 지난 것만 정리한다.
    """
    own = (
        NotificationPlan.user_id == user_id,
        NotificationPlan.agent_id == agent_id,
        NotificationPlan.kind == NotificationKind.REMINDER,
        ~NotificationPlan.plan_id.startswith("record:"),
    )
    db.execute(
        delete(NotificationPlan).where(*own, NotificationPlan.fire_at < now - PAST_RETENTION)
    )
    future = {
        row.plan_id: row
        for row in db.scalars(select(NotificationPlan).where(*own, NotificationPlan.fire_at > now))
    }
    wanted = {item.plan_id for item in items}
    for plan_id, row in future.items():
        if plan_id not in wanted:
            db.delete(row)
    db.flush()
    for item in items:
        if item.plan_id in future:
            continue
        db.add(
            NotificationPlan(
                user_id=user_id,
                plan_id=item.plan_id,
                fire_at=item.fire_at,
                title=item.title,
                body=item.body,
                deeplink=item.deeplink,
                kind=item.kind,
                agent_id=agent_id,
                actions=[a.model_dump(mode="json") for a in item.actions] if item.actions else None,
            )
        )
    db.flush()


def check_action_records(ctx: RunContext, config: RecurringReminderConfig) -> None:
    """알림 버튼이 기록할 컬렉션과 값이 지금 설정에서 유효한지 미리 확인한다(한국어 오류)."""
    for schedule in config.schedules:
        for action in schedule.actions:
            if action.record is None:
                continue
            view = ctx.get_collection(action.record.collection)
            if view is None:
                raise ValueError(
                    f"알림 버튼 '{action.label}'이 기록할 컬렉션 '{action.record.collection}'이 "
                    "이 에이전트에 없습니다."
                )
            try:
                validate_record(view.spec, action.record.data)
            except RecordValidationError as exc:
                detail = ", ".join(f"{field}: {reason}" for field, reason in exc.errors.items())
                raise ValueError(
                    f"알림 버튼 '{action.label}'이 기록할 값이 올바르지 않습니다. {detail}"
                ) from exc


@register_block
class RecurringReminderBlock(Block[RecurringReminderConfig]):
    name = "recurring_reminder"
    description = (
        "정해진 요일·시각(또는 cron)마다 울리는 반복 알림 계획을 만든다. 규칙(schedules)마다 "
        "제목·본문·열 화면(deeplink)·알림 버튼(actions)을 정하고, 앞으로 days_ahead일의 알림을 "
        "'notifications' 키로 돌려주며 이 에이전트의 NotificationPlan을 교체 저장한다. "
        "알림 버튼을 누르면 지정한 컬렉션에 기록이 저장된다(예: 약 먹기 '먹었어요', 회고 알림). "
        "복용·운동·회고처럼 매일·매주 반복되는 알림에 쓴다. 입력 키는 필요 없다."
    )
    config_schema = RecurringReminderConfig
    input_keys = ()
    output_keys = (DataKey.NOTIFICATIONS,)

    async def run(
        self, ctx: RunContext, data: dict[str, Any], config: RecurringReminderConfig
    ) -> dict[str, Any]:
        if ctx.agent_id is None:
            raise ValueError("recurring_reminder는 에이전트 안에서만 실행할 수 있습니다.")
        check_action_records(ctx, config)
        items = build_reminder_items(config.schedules, ctx.agent_id, ctx.now, config.days_ahead)
        items = active_items(items)
        replace_agent_reminders(ctx.db, ctx.user_id, ctx.agent_id, items, ctx.now)
        # 엔진이 이 키를 기존 목록 뒤에 이어붙이므로 이 블록이 만든 항목만 돌려준다.
        return {DataKey.NOTIFICATIONS: items}
