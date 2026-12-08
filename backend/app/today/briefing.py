"""통합 브리핑 '오늘의 도시락'.

- 사용자 설정의 아침·저녁 시각(Asia/Seoul)에 하루 한 번씩, 서버 푸시 하나만 보낸다.
- 본문은 /today 데이터로 만든다. 알릴 것이 없으면 보내지 않는다.
  아침: 오늘 일정·할 일·반찬 소식. 저녁: 아직 끝나지 않은 일.
- 그날 그 시간대는 BriefingDelivery 행으로 한 번만 처리한다(보냄·생략 모두 기록).
- 설정 시각을 놓쳐도(서버 재시작 등) CATCH_UP 안에서는 늦게라도 보낸다.
- merge_briefings가 켜져 있으면 반찬별 브리핑 알림(kind=briefing)은 폰에 내려주지 않는다
  (GET /notifications/plan). 끄면 원래대로 반찬별 브리핑이 울린다.
"""

import logging
from collections.abc import Awaitable, Callable, Sequence
from datetime import date, datetime, time, timedelta

from apscheduler.schedulers.base import BaseScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import SessionLocal, utcnow
from app.engine.block import SEOUL
from app.engine.push import send_push
from app.engine.quiet import deliver
from app.models import BriefingDelivery, TodaySettings, User
from app.schemas.data import PushItem
from app.schemas.today import BriefingSlot, TodayItem, TodayOut, TodaySettingsIn, TodaySettingsOut
from app.today.collect import build_today, day_label, hhmm, is_task

logger = logging.getLogger(__name__)

JOB_ID = "today:briefing"
CATCH_UP = timedelta(hours=1)
BRIEFING_TITLE = "오늘의 도시락"
DEEPLINK = "dosirak://"
# 아침 브리핑을 누르면 아침 브리핑 화면(섹션)으로, 저녁은 오늘 화면으로 간다.
MORNING_DEEPLINK = "dosirak://briefing"
LIST_LIMIT = 3

type Sender = Callable[[str | None, Sequence[PushItem]], Awaitable[dict[str, int]]]


# ---------------------------------------------------------------------------
# 설정
# ---------------------------------------------------------------------------


def get_settings(db: Session, user_id: int) -> TodaySettingsOut:
    row = db.get(TodaySettings, user_id)
    if row is None:
        return TodaySettingsOut()
    return TodaySettingsOut(
        morning_briefing=row.morning_briefing,
        evening_briefing=row.evening_briefing,
        merge_briefings=row.merge_briefings,
    )


def save_settings(db: Session, user_id: int, body: TodaySettingsIn) -> TodaySettingsOut:
    row = db.get(TodaySettings, user_id)
    if row is None:
        row = TodaySettings(user_id=user_id)
        db.add(row)
    row.morning_briefing = body.morning_briefing
    row.evening_briefing = body.evening_briefing
    row.merge_briefings = body.merge_briefings
    db.commit()
    return get_settings(db, user_id)


def merges_briefings(db: Session, user_id: int) -> bool:
    return get_settings(db, user_id).merge_briefings


# ---------------------------------------------------------------------------
# 본문
# ---------------------------------------------------------------------------


def _line(item: TodayItem) -> str:
    return f"{hhmm(item.time)} {item.title}" if item.time is not None else item.title


def _listing(label: str, items: list[TodayItem]) -> str:
    shown = ", ".join(_line(item) for item in items[:LIST_LIMIT])
    extra = len(items) - LIST_LIMIT
    return f"{label} {len(items)}개: {shown}" + (f" 외 {extra}개" if extra > 0 else "")


def compose(today: TodayOut, slot: BriefingSlot) -> PushItem | None:
    """/today 데이터로 알림 하나를 만든다. 알릴 것이 없으면 None."""
    items = [*today.timeline, *today.anytime]
    open_items = [item for item in items if item.kind != "result" and not item.done]
    lines: list[str] = []
    if slot == "morning":
        timed = [item for item in today.timeline if item in open_items]
        loose = [item for item in today.anytime if item in open_items]
        if timed:
            lines.append(_listing("일정", timed))
        if loose:
            lines.append(_listing("오늘 중", loose))
        lines.extend(
            f"{item.title} · {item.subtitle}" if item.subtitle else item.title
            for item in items
            if item.kind == "result"
        )
    else:
        remaining = [item for item in open_items if is_task(item)]
        if remaining:
            lines.append(_listing("남은 일", remaining))
    if not lines:
        return None
    day = date.fromisoformat(today.date)
    return PushItem(
        title=f"{BRIEFING_TITLE} · {day_label(day)}",
        body="\n".join(lines[: LIST_LIMIT + 1]),
        deeplink=MORNING_DEEPLINK if slot == "morning" else DEEPLINK,
    )


def preview(db: Session, user_id: int, slot: BriefingSlot, now: datetime) -> PushItem | None:
    today = build_today(db, user_id, now.astimezone(SEOUL).date(), now)
    return compose(today, slot)


# ---------------------------------------------------------------------------
# 발송
# ---------------------------------------------------------------------------


def due_slots(settings: TodaySettingsOut, now: datetime) -> list[BriefingSlot]:
    """지금 보내야 할 시간대. 설정 시각 이후 CATCH_UP 안이면 해당한다."""
    day = now.astimezone(SEOUL).date()
    result: list[BriefingSlot] = []
    slots: tuple[tuple[BriefingSlot, str | None], ...] = (
        ("morning", settings.morning_briefing),
        ("evening", settings.evening_briefing),
    )
    for slot, wall in slots:
        if wall is None:
            continue
        at = datetime.combine(day, time.fromisoformat(wall), SEOUL)
        if at <= now < at + CATCH_UP:
            result.append(slot)
    return result


async def send_due_briefings(
    db: Session, now: datetime, sender: Sender | None = None
) -> list[BriefingDelivery]:
    """지금 보낼 차례인 사용자들의 통합 브리핑을 보낸다. 처리한 표식 목록을 돌려준다.

    sender가 없으면 이 모듈의 send_push(Expo)를 호출 시점에 찾는다(테스트에서 바꿔 끼운다).
    """
    sender = sender or send_push
    day = now.astimezone(SEOUL).date().isoformat()
    handled: list[BriefingDelivery] = []
    users = list(db.execute(select(User.id, User.expo_push_token).order_by(User.id)))
    for user_id, token in users:
        if not token:
            continue
        for slot in due_slots(get_settings(db, user_id), now):
            already = db.scalar(
                select(BriefingDelivery.id).where(
                    BriefingDelivery.user_id == user_id,
                    BriefingDelivery.day == day,
                    BriefingDelivery.slot == slot,
                )
            )
            if already is not None:
                continue
            today = build_today(db, user_id, now.astimezone(SEOUL).date(), now)
            push = compose(today, slot)
            claim = BriefingDelivery(
                user_id=user_id,
                day=day,
                slot=slot,
                status="sent" if push else "empty",
                item_count=len(today.timeline) + len(today.anytime),
            )
            db.add(claim)
            try:
                # 보내기 전에 표식을 확정해 동시에 돈 작업이 두 번 보내지 않게 한다.
                db.commit()
            except IntegrityError:
                db.rollback()
                continue
            handled.append(claim)
            if push is not None:
                try:
                    await deliver(db, user_id, token, [push], now, sender)
                except Exception:
                    logger.exception("통합 브리핑 발송에 실패했습니다. (user=%s)", user_id)
    return handled


async def briefing_tick() -> None:
    with SessionLocal() as db:
        await send_due_briefings(db, utcnow())


def register_job(scheduler: BaseScheduler) -> None:
    """앱 시작 때 1분마다 통합 브리핑 차례를 확인하는 작업을 등록한다."""
    scheduler.add_job(
        briefing_tick,
        CronTrigger(minute="*", timezone=SEOUL),
        id=JOB_ID,
        replace_existing=True,
        coalesce=True,
        max_instances=1,
    )
