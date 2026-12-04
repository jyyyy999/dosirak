"""schedule_plan 블록 설정."""

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_CLASS_NOTIFY_MIN = 180  # 수업 알림은 시작 3시간 전까지만 허용한다.
MAX_REMIND_HOURS = 24 * 30


class SchedulePlanConfig(BaseModel):
    """수업·과제 알림 계획"""

    model_config = ConfigDict(extra="forbid")

    days_ahead: int = Field(
        title="계획 기간",
        json_schema_extra={"unit": "일"},
        default=7,
        ge=1,
        le=30,
        description="오늘부터 며칠 앞까지 알림 계획을 만들지",
    )
    notify_before_min: int | None = Field(
        title="수업 알림 시점",
        json_schema_extra={"unit": "분"},
        default=None,
        ge=0,
        le=MAX_CLASS_NOTIFY_MIN,
        description="수업 시작 몇 분 전에 알릴지. 비워 두면 과목마다 정한 시간을 써요",
    )
    assignment_remind_before_hours: list[int] = Field(
        title="과제 알림 시점",
        json_schema_extra={"unit": "시간"},
        default_factory=lambda: [72, 24, 3],
        max_length=10,
        description="과제 마감 몇 시간 전에 알릴지 목록. 예: [72, 24, 3]은 3일·1일·3시간 전",
    )
    briefing_enabled: bool = Field(
        title="아침 브리핑", default=True, description="아침 브리핑 알림을 만들지"
    )
    briefing_time: str = Field(
        title="아침 브리핑 시각",
        default="08:00",
        pattern=r"^([01]\d|2[0-3]):[0-5]\d$",
        description="아침 브리핑 시각(Asia/Seoul, HH:MM)",
    )
    briefing_on_weekends: bool = Field(
        title="주말 브리핑", default=False, description="토·일요일에도 브리핑할지"
    )

    @field_validator("assignment_remind_before_hours")
    @classmethod
    def _validate_hours(cls, hours: list[int]) -> list[int]:
        if any(not 1 <= hour <= MAX_REMIND_HOURS for hour in hours):
            raise ValueError(f"마감 알림 시간은 1~{MAX_REMIND_HOURS}시간 사이여야 합니다.")
        return sorted(set(hours), reverse=True)
