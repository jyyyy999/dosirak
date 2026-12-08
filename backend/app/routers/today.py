"""'오늘' 화면 API: 모든 도시락의 오늘 항목, 항목 동작, 통합 브리핑 설정."""

from datetime import date as Date
from typing import Annotated

from fastapi import APIRouter, Query

from app.db import utcnow
from app.deps import CurrentUser, DbSession
from app.engine.block import SEOUL
from app.schemas.today import (
    BriefingPreview,
    BriefingSlot,
    TodayActionIn,
    TodayActionOut,
    TodayOut,
    TodaySettingsIn,
    TodaySettingsOut,
)
from app.today import briefing
from app.today.actions import apply_today_action
from app.today.collect import build_today
from app.today.sections import build_sections

router = APIRouter(prefix="/today", tags=["today"])


@router.get("", response_model=TodayOut)
def get_today(
    user: CurrentUser,
    db: DbSession,
    date: Annotated[Date | None, Query(description="Asia/Seoul 날짜. 없으면 오늘")] = None,
) -> TodayOut:
    """모든 도시락의 반찬에서 그날 항목을 모은다. 시각이 있는 항목은 timeline(시간순),
    없는 항목·기한이 지난 항목은 anytime('오늘 중')."""
    now = utcnow()
    return build_today(db, user.id, date or now.astimezone(SEOUL).date(), now)


@router.post("/actions", response_model=TodayActionOut)
def post_action(body: TodayActionIn, user: CurrentUser, db: DbSession) -> TodayActionOut:
    """항목의 actions[].id(done·snooze·undo 또는 알림 버튼 id)를 실행한다."""
    return apply_today_action(db, user, body.item_id, body.action, utcnow())


@router.get("/settings", response_model=TodaySettingsOut)
def get_settings(user: CurrentUser, db: DbSession) -> TodaySettingsOut:
    return briefing.get_settings(db, user.id)


@router.put("/settings", response_model=TodaySettingsOut)
def put_settings(body: TodaySettingsIn, user: CurrentUser, db: DbSession) -> TodaySettingsOut:
    return briefing.save_settings(db, user.id, body)


@router.get("/briefing", response_model=BriefingPreview)
def get_briefing(
    user: CurrentUser, db: DbSession, slot: Annotated[BriefingSlot, Query()] = "morning"
) -> BriefingPreview:
    """지금 보낸다면 어떤 통합 브리핑이 갈지 미리 본다. 보낼 것이 없으면 title이 null.

    sections는 아침 브리핑 화면(첫 일정·오늘 마감·챙길 것·어제·저녁 질문)이다. 알림 본문과 같은
    /today 데이터 한 번으로 만든다.
    """
    now = utcnow()
    today = build_today(db, user.id, now.astimezone(SEOUL).date(), now)
    push = briefing.compose(today, slot)
    return BriefingPreview(
        slot=slot,
        title=push.title if push else None,
        body=push.body if push else None,
        date=today.date,
        sections=build_sections(db, user.id, today, now),
    )
