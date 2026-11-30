"""시간표(수업·과제)와 알림 계획 API 스키마."""

from datetime import time

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app.schemas.data import NotificationPlanItem


class _ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class CourseBase(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    weekday: int = Field(ge=0, le=6, description="0=월 ... 6=일")
    start_time: time = Field(description="Asia/Seoul 벽시계 시각(HH:MM)")
    end_time: time = Field(description="Asia/Seoul 벽시계 시각(HH:MM)")
    room: str | None = Field(default=None, max_length=100)
    notify_before_min: int = Field(default=10, ge=0, le=24 * 60)

    @model_validator(mode="after")
    def _time_order(self) -> "CourseBase":
        if self.end_time <= self.start_time:
            raise ValueError("end_time은 start_time보다 늦어야 합니다.")
        return self


class CourseCreate(CourseBase):
    pass


class CourseUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    weekday: int | None = Field(default=None, ge=0, le=6)
    start_time: time | None = None
    end_time: time | None = None
    room: str | None = Field(default=None, max_length=100)
    notify_before_min: int | None = Field(default=None, ge=0, le=24 * 60)


class CourseOut(_ORM):
    id: int
    name: str
    weekday: int
    start_time: time
    end_time: time
    room: str | None
    notify_before_min: int


class AssignmentCreate(BaseModel):
    course_id: int | None = None
    title: str = Field(min_length=1, max_length=200)
    due_at: AwareDatetime
    done: bool = False


class AssignmentUpdate(BaseModel):
    course_id: int | None = None
    title: str | None = Field(default=None, min_length=1, max_length=200)
    due_at: AwareDatetime | None = None
    done: bool | None = None


class AssignmentOut(_ORM):
    id: int
    course_id: int | None
    title: str
    due_at: AwareDatetime
    done: bool


class NotificationPlanOut(BaseModel):
    """폰이 로컬 알림과 맞출 전체 계획. 폰은 plan_id 기준으로 추가·취소한다."""

    generated_at: AwareDatetime
    items: list[NotificationPlanItem]
