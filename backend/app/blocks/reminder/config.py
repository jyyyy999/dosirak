"""recurring_reminder 블록 설정."""

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.blocks.reminder.cron import parse_cron
from app.schemas.data import NotificationAction

Weekday = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
WEEKDAY_INDEX: dict[str, int] = {
    "mon": 0,
    "tue": 1,
    "wed": 2,
    "thu": 3,
    "fri": 4,
    "sat": 5,
    "sun": 6,
}
MAX_ACTIONS = 3  # 안드로이드는 알림 버튼을 3개까지만 보여준다.
MAX_FIRES_PER_DAY = (
    24  # cron 하나가 하루에 만들 수 있는 알림 수(실수로 매분 알림이 되는 것을 막는다)
)


def is_internal_link(value: str) -> bool:
    """앱 안으로만 이동하는 딥링크인지. 모바일 deeplinkToHref와 같은 기준이다."""
    return value.lower().startswith("dosirak://") or (
        value.startswith("/") and not value.startswith("//")
    )


class ReminderSchedule(BaseModel):
    """반복 알림 규칙 한 개. `cron` 또는 `time`(+`weekdays`) 중 하나로 시각을 정한다."""

    model_config = ConfigDict(extra="forbid")

    cron: str | None = Field(
        title="직접 설정된 시간",
        default=None,
        description=(
            "5칸 cron(분 시 일 월 요일, Asia/Seoul). 요일은 이름(mon..sun)만 쓴다. "
            "예: '0 21 * * mon-fri'. time과 같이 쓸 수 없다"
        ),
    )
    time: str | None = Field(
        title="알림 시각",
        default=None,
        pattern=r"^([01]\d|2[0-3]):[0-5]\d$",
        description="알림 시각(Asia/Seoul, HH:MM). cron과 함께 쓸 수 없다",
    )
    weekdays: list[Weekday] | None = Field(
        title="알림 요일",
        default=None,
        max_length=7,
        description="time과 함께 쓰는 요일 목록(mon..sun). 비우면 매일",
    )
    title: str = Field(title="알림 제목", min_length=1, max_length=200, description="알림 제목")
    body: str = Field(title="알림 내용", default="", max_length=500, description="알림 본문")
    deeplink: str | None = Field(
        title="누르면 열 화면",
        default=None,
        max_length=300,
        description="알림 본문을 누르면 열 앱 화면. 예: dosirak://collections/3/new",
    )
    actions: list[NotificationAction] = Field(
        title="알림 버튼",
        default_factory=list,
        max_length=MAX_ACTIONS,
        description=(
            "알림 버튼. 누르면 record.collection 컬렉션에 record.data를 기록한다. "
            "예: [{'id': 'done', 'label': '먹었어요', "
            "'record': {'collection': 'meds', 'data': {}}}]"
        ),
    )

    @field_validator("cron")
    @classmethod
    def _validate_cron(cls, value: str | None) -> str | None:
        if value is None:
            return None
        spec = parse_cron(value)
        if spec.fires_per_day > MAX_FIRES_PER_DAY:
            raise ValueError(f"하루에 {MAX_FIRES_PER_DAY}번을 넘게 울리는 cron은 쓸 수 없습니다.")
        return value.strip()

    @field_validator("deeplink")
    @classmethod
    def _validate_deeplink(cls, value: str | None) -> str | None:
        if value is not None and not is_internal_link(value):
            raise ValueError("딥링크는 'dosirak://' 또는 '/'로 시작하는 앱 내부 주소여야 합니다.")
        return value

    @model_validator(mode="after")
    def _validate_when(self) -> Self:
        if (self.cron is None) == (self.time is None):
            raise ValueError("cron과 time 중 하나만 정해야 합니다.")
        if self.cron is not None and self.weekdays is not None:
            raise ValueError("weekdays는 time과 함께만 쓸 수 있습니다. cron은 요일 칸을 쓰세요.")
        ids = [action.id for action in self.actions]
        if len(set(ids)) != len(ids):
            raise ValueError("알림 버튼 id가 겹칩니다.")
        return self

    def weekday_numbers(self) -> frozenset[int]:
        """time 규칙이 울리는 요일(월=0). weekdays가 없으면 매일."""
        if self.weekdays is None:
            return frozenset(range(7))
        return frozenset(WEEKDAY_INDEX[name] for name in self.weekdays)


class RecurringReminderConfig(BaseModel):
    """반복 알림 계획"""

    model_config = ConfigDict(extra="forbid")

    schedules: list[ReminderSchedule] = Field(
        title="반복 알림", min_length=1, max_length=10, description="반복 알림 규칙 목록"
    )
    days_ahead: int = Field(
        title="계획 기간",
        json_schema_extra={"unit": "일"},
        default=7,
        ge=1,
        le=30,
        description="오늘부터 며칠 앞까지 알림 계획을 만들지",
    )
