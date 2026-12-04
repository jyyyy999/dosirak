"""subscription_reminder 블록: 구독 컬렉션의 '다음 결제 예정일' 전날에 울릴 알림을 계획한다.

recurring_reminder(G2)의 규칙·저장 방식을 그대로 쓴다. 구독마다 '결제 전날 HH:MM' 한 번짜리 cron
규칙(ReminderSchedule)을 만들고 build_reminder_items → replace_agent_reminders로 이 에이전트의
반복 알림 계획을 교체한다. 그래서 plan_id 형식·폰 동기화·지난 계획 정리가 recurring_reminder와 같다.

주의: replace_agent_reminders는 에이전트 단위로 교체하므로 같은 에이전트에 recurring_reminder를
함께 두면 서로의 계획을 지운다. 구독 관리 템플릿은 이 블록만 쓴다.
TODO(g2): recurring_reminder가 컬렉션의 날짜 필드로 알림을 만드는 옵션을 가지면 이 블록을 합친다.
"""

from datetime import date, datetime, time, timedelta
from typing import Any

from pydantic import Field

from app.blocks.reminder.config import ReminderSchedule
from app.blocks.reminder.plan import build_reminder_items
from app.blocks.reminder.recurring_reminder import replace_agent_reminders
from app.engine.block import SEOUL, Block, EmptyConfig, RunContext, register_block
from app.engine.periods import active_items
from app.records.service import MAX_QUERY_LIMIT
from app.schemas.collections import RecordOut
from app.schemas.data import DataKey

# 다음 결제는 길어야 한 달 뒤라 그 전날 알림도 이 안에 들어온다.
PLAN_DAYS_AHEAD = 35


class SubscriptionReminderConfig(EmptyConfig):
    collection: str = Field(
        title="구독 기록", default="subscriptions", min_length=1, description="구독 컬렉션 키"
    )
    time: str = Field(
        title="알림 시각",
        default="21:00",
        pattern=r"^([01]\d|2[0-3]):[0-5]\d$",
        description="알림 시각(Asia/Seoul, HH:MM)",
    )
    days_before: int = Field(
        title="미리 알릴 날",
        json_schema_extra={"unit": "일"},
        default=1,
        ge=0,
        le=7,
        description="결제 며칠 전에 알릴지(1=전날)",
    )
    title: str = Field(
        title="알림 제목",
        default="내일 {service} 결제일이에요",
        min_length=1,
        max_length=100,
        description="알림 제목. {service}=서비스명, {amount}=금액(예: 17,000원), {date}=결제일",
    )
    body: str = Field(
        title="알림 내용",
        default="{amount}이 {date}에 결제될 예정이에요.",
        max_length=200,
        description="알림 본문. 제목과 같은 자리표시자를 쓴다",
    )
    service_field: str = Field(
        title="서비스 이름 항목", default="service", description="서비스명 필드 키"
    )
    amount_field: str = Field(title="금액 항목", default="amount", description="금액 필드 키")
    next_payment_field: str = Field(
        title="다음 결제일 항목",
        default="next_payment_date",
        description="다음 결제 예정일(date) 필드 키",
    )


def _fill(template: str, service: str, amount: int | None, on: date) -> str:
    amount_text = f"{amount:,}원" if amount is not None else "구독료"
    date_text = f"{on.month}월 {on.day}일"
    return (
        template.replace("{service}", service)
        .replace("{amount}", amount_text)
        .replace("{date}", date_text)
    )


def reminder_schedules(
    rows: list[RecordOut],
    config: SubscriptionReminderConfig,
    *,
    today: date,
    deeplink: str | None,
) -> list[ReminderSchedule]:
    """구독 기록마다 '결제일 - days_before' HH:MM에 한 번 울리는 규칙. 지난 날짜는 뺀다."""
    hour, minute = (int(part) for part in config.time.split(":"))
    schedules: list[ReminderSchedule] = []
    for row in rows:
        raw_date = row.data.get(config.next_payment_field)
        service = row.data.get(config.service_field)
        if not isinstance(raw_date, str) or not isinstance(service, str) or not service:
            continue
        try:
            pay_on = date.fromisoformat(raw_date)
        except ValueError:
            continue
        remind_on = pay_on - timedelta(days=config.days_before)
        if remind_on < today:
            continue
        amount = row.data.get(config.amount_field)
        amount = amount if isinstance(amount, int) and not isinstance(amount, bool) else None
        schedules.append(
            ReminderSchedule(
                # 날짜·월을 박은 cron이라 계획 기간(35일) 안에서는 딱 한 번 울린다.
                cron=f"{minute} {hour} {remind_on.day} {remind_on.month} *",
                title=_fill(config.title, service, amount, pay_on)[:200],
                body=_fill(config.body, service, amount, pay_on)[:500],
                deeplink=deeplink,
            )
        )
    return schedules


@register_block
class SubscriptionReminder(Block[SubscriptionReminderConfig]):
    name = "subscription_reminder"
    description = (
        "구독 컬렉션의 다음 결제 예정일마다 결제 days_before일 전(기본 전날) time 시각에 울리는 "
        "알림을 recurring_reminder와 같은 방식으로 계획해 'notifications'로 돌려주고 이 에이전트의 "
        "NotificationPlan을 교체 저장한다. detect_subscriptions 다음에 쓴다. 입력 키는 필요 없다."
    )
    config_schema = SubscriptionReminderConfig
    input_keys = ()
    output_keys = (DataKey.NOTIFICATIONS,)

    async def run(
        self, ctx: RunContext, data: dict[str, Any], config: SubscriptionReminderConfig
    ) -> dict[str, Any]:
        if ctx.agent_id is None:
            raise ValueError("subscription_reminder는 에이전트 안에서만 실행할 수 있습니다.")
        view = ctx.get_collection(config.collection)
        if view is None:
            raise ValueError(f"컬렉션 '{config.collection}'을 찾을 수 없습니다.")
        today = ctx.now_local.date()
        # 이번 달 결제일(occurred_at) 기록만 본다. 해지돼 갱신되지 않은 구독은 지난달에 남는다.
        month_start = datetime.combine(today.replace(day=1), time(), SEOUL)
        rows = ctx.query_records(view.key, start=month_start, limit=MAX_QUERY_LIMIT)
        schedules = reminder_schedules(
            rows, config, today=today, deeplink=f"dosirak://collections/{view.id}"
        )
        items = build_reminder_items(schedules, ctx.agent_id, ctx.now, PLAN_DAYS_AHEAD)
        items = active_items(items)
        replace_agent_reminders(ctx.db, ctx.user_id, ctx.agent_id, items, ctx.now)
        # 엔진이 이 키를 기존 목록 뒤에 이어붙이므로 이 블록이 만든 항목만 돌려준다.
        return {DataKey.NOTIFICATIONS: items}
