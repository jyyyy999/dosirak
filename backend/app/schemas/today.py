"""'오늘' 화면(GET /today)과 통합 브리핑 설정 스키마."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

# record: 냉장고 기록(보기에 오늘·지남 조건이 있는 것) / follow_up: 완료 대기 중인 계속 알림 /
# class·assignment: 시간표·과제 / reminder: 오늘의 독립 알림 / result: 오늘 실행된 반찬 결과
TodayKind = Literal["record", "follow_up", "class", "assignment", "reminder", "result"]
BriefingSlot = Literal["morning", "evening"]


class SourceRef(BaseModel):
    id: int
    name: str


class TodaySource(BaseModel):
    """항목이 어디서 왔는지. 알 수 없는 칸은 null."""

    lunchbox: SourceRef | None = None
    agent: SourceRef | None = None
    collection: SourceRef | None = None


class TodayAction(BaseModel):
    """항목 버튼. POST /today/actions에 item_id와 함께 id를 보낸다."""

    id: str = Field(description="done=완료, snooze=미루기, undo=완료 취소, 그 밖은 알림 버튼 id")
    label: str


class TodayReminder(BaseModel):
    id: str
    time: datetime


class TodayItem(BaseModel):
    id: str = Field(description="항목 id. 예: record:3:12, plan:40, run:7:0")
    time: datetime | None = Field(description="시각(UTC). null이면 '오늘 중' 그룹")
    end_time: datetime | None = Field(default=None, description="일정 종료 시각(UTC)")
    kind: TodayKind
    title: str
    subtitle: str = ""
    source: TodaySource
    actions: list[TodayAction] = Field(default_factory=list)
    done: bool = False
    past: bool = False
    now: bool = Field(default=False, description="현재 진행 중인 수업")
    reminders: list[TodayReminder] = Field(default_factory=list)
    overdue: bool = Field(default=False, description="기한이 지났는데 아직 끝나지 않음")
    deeplink: str | None = None


class TodayOut(BaseModel):
    date: str = Field(description="Asia/Seoul 날짜 YYYY-MM-DD")
    summary: str = Field(description="상단 한 줄 요약. 항목이 없으면 빈 문자열")
    timeline: list[TodayItem] = Field(description="시각이 있는 항목, 시간순")
    anytime: list[TodayItem] = Field(description="'오늘 중' 그룹(시각 없음·기한 지남)")


class TodayActionIn(BaseModel):
    item_id: str = Field(min_length=1, max_length=120)
    action: str = Field(min_length=1, max_length=30)


class TodayActionOut(BaseModel):
    item_id: str
    action: str
    status: Literal["done", "snoozed", "undone", "recorded", "duplicate"]


HHMM = r"^([01]\d|2[0-3]):[0-5]\d$"


class TodaySettingsIn(BaseModel):
    morning_briefing: str | None = Field(
        default="08:00", pattern=HHMM, description="아침 브리핑 시각(HH:MM). null이면 끔"
    )
    evening_briefing: str | None = Field(
        default="21:00", pattern=HHMM, description="저녁 브리핑 시각(HH:MM). null이면 끔"
    )
    merge_briefings: bool = Field(
        default=True,
        description="반찬별 브리핑 알림을 끄고 '오늘의 도시락' 하나로 합칠지. 끄면 원래대로",
    )


class TodaySettingsOut(TodaySettingsIn):
    pass


class BriefingPreview(BaseModel):
    slot: BriefingSlot
    title: str | None = Field(description="보낼 알림 제목. 보낼 것이 없으면 null")
    body: str | None = None
