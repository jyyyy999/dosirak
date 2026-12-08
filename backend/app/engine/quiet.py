"""조용한 시간: 사용자 설정(TodaySettings.quiet_start/quiet_end, Asia/Seoul) 안이면 알림을 미룬다.

- 서버 푸시(실행 결과·통합 브리핑·시험 발송)는 조용한 시간이면 보내지 않고 DeferredPush로
  보관했다가 끝나는 시각에 1분 작업(flush_deferred)이 보낸다. 급한 것은 구분하지 않는다.
- 폰 알림 계획(GET /notifications/plan)은 fire_at을 끝나는 시각으로 옮겨 내려준다.
  계속 알림(record_reminder, plan_id가 record:로 시작)은 설정에 자기 조용한 시간(quiet_hours)이
  있어 그 값이 우선이므로 옮기지 않는다.
- 둘 다 NULL이면 끈 것이다. start > end이면 자정을 넘는다(22:00–07:00). start == end는 받지 않는다.
"""

import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta

from apscheduler.schedulers.base import BaseScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import SessionLocal, utcnow
from app.engine.block import SEOUL
from app.models import DeferredPush, TodaySettings, User
from app.schemas.data import PushItem

logger = logging.getLogger(__name__)

JOB_ID = "quiet:deferred-push"
FLUSH_BATCH = 500

type Sender = Callable[[str | None, Sequence[PushItem]], Awaitable[dict[str, int]]]


@dataclass(frozen=True)
class QuietWindow:
    start: time
    end: time

    @property
    def overnight(self) -> bool:
        return self.start > self.end

    def contains(self, wall: time) -> bool:
        if self.overnight:
            return wall >= self.start or wall < self.end
        return self.start <= wall < self.end

    def release_at(self, at: datetime) -> datetime | None:
        """at이 조용한 시간 안이면 끝나는 시각(UTC), 아니면 None."""
        local = at.astimezone(SEOUL)
        wall = local.time().replace(tzinfo=None)
        if not self.contains(wall):
            return None
        day = local.date()
        if self.overnight and wall >= self.start:
            day += timedelta(days=1)
        return datetime.combine(day, self.end, SEOUL).astimezone(UTC)


def window_of(start: str | None, end: str | None) -> QuietWindow | None:
    if not start or not end or start == end:
        return None
    return QuietWindow(time.fromisoformat(start), time.fromisoformat(end))


def quiet_window(db: Session, user_id: int) -> QuietWindow | None:
    row = db.get(TodaySettings, user_id)
    return window_of(row.quiet_start, row.quiet_end) if row is not None else None


def shift_fire_at(window: QuietWindow | None, plan_id: str, fire_at: datetime) -> datetime:
    """폰 알림 계획 시각. 계속 알림(record:)은 자기 조용한 시간이 우선이라 그대로 둔다."""
    if window is None or plan_id.startswith("record:"):
        return fire_at
    return window.release_at(fire_at) or fire_at


async def deliver(
    db: Session,
    user_id: int,
    token: str | None,
    items: Sequence[PushItem],
    now: datetime,
    sender: Sender,
) -> dict[str, int]:
    """조용한 시간이면 보관하고({'deferred': n}), 아니면 sender로 바로 보낸다.

    보관은 commit까지 한다. 토큰이 없으면 보관하지 않고 sender에 맡긴다(건너뜀으로 센다).
    """
    window = quiet_window(db, user_id) if items and token else None
    release = window.release_at(now) if window else None
    if release is None:
        return await sender(token, items)
    for item in items:
        db.add(
            DeferredPush(
                user_id=user_id,
                send_at=release,
                title=item.title[:200],
                body=item.body,
                deeplink=item.deeplink,
            )
        )
    db.commit()
    return {"accepted": 0, "failed": 0, "skipped": 0, "deferred": len(items)}


async def flush_deferred(db: Session, now: datetime, sender: Sender | None = None) -> int:
    """send_at이 지난 미룬 푸시를 사용자별로 보내고 지운다. 보낸(지운) 개수를 돌려준다."""
    if sender is None:
        from app.engine.push import send_push

        sender = send_push
    rows = list(
        db.scalars(
            select(DeferredPush)
            .where(DeferredPush.send_at <= now)
            .order_by(DeferredPush.user_id, DeferredPush.send_at, DeferredPush.id)
            .limit(FLUSH_BATCH)
        )
    )
    if not rows:
        return 0
    by_user: dict[int, list[DeferredPush]] = {}
    for row in rows:
        by_user.setdefault(row.user_id, []).append(row)
    tokens: dict[int, str | None] = {
        uid: token
        for uid, token in db.execute(
            select(User.id, User.expo_push_token).where(User.id.in_(by_user))
        )
    }
    # 보내기 전에 지워 두 작업이 겹쳐도 두 번 보내지 않게 한다.
    for row in rows:
        db.delete(row)
    db.commit()
    for user_id, pending in by_user.items():
        items = [PushItem(title=r.title, body=r.body, deeplink=r.deeplink) for r in pending]
        try:
            await sender(tokens.get(user_id), items)
        except Exception:
            logger.exception("미룬 푸시 발송에 실패했습니다. (user=%s)", user_id)
    return len(rows)


async def flush_tick() -> None:
    with SessionLocal() as db:
        await flush_deferred(db, utcnow())


def register_job(scheduler: BaseScheduler) -> None:
    """앱 시작 때 1분마다 미룬 푸시를 보내는 작업을 등록한다."""
    scheduler.add_job(
        flush_tick,
        CronTrigger(minute="*", timezone=SEOUL),
        id=JOB_ID,
        replace_existing=True,
        coalesce=True,
        max_instances=1,
    )
