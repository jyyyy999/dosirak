"""반복 알림 계획 계산. DB와 현재 시각을 직접 읽지 않는 순수 함수만 둔다.

날짜 경계·요일 판단은 Asia/Seoul 기준이고, 결과의 fire_at은 UTC aware다.
plan_id는 `reminder:{agent_id}:{YYYY-MM-DD}T{HH:MM}:{내용 해시}`다. 서울 날짜·시각이 들어가
사람이 읽기 쉽고, 내용(제목·본문·딥링크·버튼)이 바뀌면 해시가 달라져 폰이 옛 알림을 취소하고
새 알림을 예약한다(폰은 plan_id만 비교해 추가·취소한다).
"""

import hashlib
import json
from datetime import UTC, date, datetime, time, timedelta

from app.blocks.reminder.config import ReminderSchedule
from app.blocks.reminder.cron import parse_cron, times_on
from app.engine.block import SEOUL
from app.models import NotificationKind
from app.schemas.data import NotificationPlanItem

# 한 에이전트가 폰에 맡길 수 있는 알림 수. 넘으면 가까운 순으로 남긴다(iOS 64개 제한 보호).
MAX_ITEMS_PER_AGENT = 100
PLAN_ID_PREFIX = "reminder"


def content_digest(schedule: ReminderSchedule) -> str:
    raw = json.dumps(
        [
            schedule.title,
            schedule.body,
            schedule.deeplink,
            [action.model_dump(mode="json") for action in schedule.actions],
        ],
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:10]


def make_plan_id(agent_id: int, day: date, wall: time, digest: str) -> str:
    return (
        f"{PLAN_ID_PREFIX}:{agent_id}:{day.isoformat()}T{wall.hour:02d}:{wall.minute:02d}:{digest}"
    )


def _wall_times(schedule: ReminderSchedule, day: date) -> list[time]:
    if schedule.cron is not None:
        return times_on(parse_cron(schedule.cron), day)
    if schedule.time is None or day.weekday() not in schedule.weekday_numbers():
        return []
    hour, minute = (int(part) for part in schedule.time.split(":"))
    return [time(hour, minute)]


def build_reminder_items(
    schedules: list[ReminderSchedule], agent_id: int, now: datetime, days_ahead: int
) -> list[NotificationPlanItem]:
    """now부터 days_ahead일 안에 울릴 반복 알림. fire_at 오름차순, 같은 알림은 한 번만."""
    if now.tzinfo is None:
        raise ValueError("now는 tz 정보가 있어야 합니다.")
    end = now + timedelta(days=days_ahead)
    first = now.astimezone(SEOUL).date()
    last = end.astimezone(SEOUL).date()
    items: dict[str, NotificationPlanItem] = {}
    for schedule in schedules:
        digest = content_digest(schedule)
        actions = schedule.actions or None
        day = first
        while day <= last:
            for wall in _wall_times(schedule, day):
                # 서울 벽시계 시각을 UTC로 바꾼다. 자정 알림은 UTC로는 전날 15시다.
                fire_at = datetime.combine(day, wall, SEOUL).astimezone(UTC)
                if not now < fire_at <= end:
                    continue
                plan_id = make_plan_id(agent_id, day, wall, digest)
                items[plan_id] = NotificationPlanItem(
                    plan_id=plan_id,
                    fire_at=fire_at,
                    title=schedule.title,
                    body=schedule.body,
                    deeplink=schedule.deeplink,
                    kind=NotificationKind.REMINDER,
                    agent_id=agent_id,
                    actions=actions,
                )
            day += timedelta(days=1)
    ordered = sorted(items.values(), key=lambda item: (item.fire_at, item.plan_id))
    return ordered[:MAX_ITEMS_PER_AGENT]
