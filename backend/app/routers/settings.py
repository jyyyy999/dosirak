"""사용자 설정 API: 조용한 시간."""

from fastapi import APIRouter

from app.deps import CurrentUser, DbSession
from app.models import TodaySettings
from app.schemas.settings import QuietHours
from app.schemas.today import TodaySettingsIn

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("/quiet-hours", response_model=QuietHours)
def get_quiet_hours(user: CurrentUser, db: DbSession) -> QuietHours:
    row = db.get(TodaySettings, user.id)
    if row is None:
        return QuietHours()
    return QuietHours(quiet_start=row.quiet_start, quiet_end=row.quiet_end)


@router.put("/quiet-hours", response_model=QuietHours)
def put_quiet_hours(body: QuietHours, user: CurrentUser, db: DbSession) -> QuietHours:
    """조용한 시간 안의 서버 푸시와 폰 알림은 끝나는 시각으로 미룬다(app.engine.quiet)."""
    row = db.get(TodaySettings, user.id)
    if row is None:
        # 행이 없을 때의 브리핑 기본값을 그대로 옮겨 적어, 조용한 시간만 바꿔도 브리핑이 꺼지지 않게 한다.
        defaults = TodaySettingsIn()
        row = TodaySettings(
            user_id=user.id,
            morning_briefing=defaults.morning_briefing,
            evening_briefing=defaults.evening_briefing,
            merge_briefings=defaults.merge_briefings,
        )
        db.add(row)
    row.quiet_start = body.quiet_start
    row.quiet_end = body.quiet_end
    db.commit()
    return QuietHours(quiet_start=row.quiet_start, quiet_end=row.quiet_end)
