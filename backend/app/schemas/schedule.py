"""시간표(수업·과제)와 알림 계획 API 스키마."""

from datetime import time
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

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


MAX_DESCRIPTION_CHARS = 4000
MAX_DETAIL_FIELDS = 12
MAX_ATTACHMENTS = 10
MAX_DETAIL_VALUE_CHARS = 200

AssignmentKind = Literal["report", "project", "exam"]


class AssignmentDetailField(BaseModel):
    """학교 과제 화면의 항목 한 줄(예: 배점 · 10)."""

    model_config = ConfigDict(str_strip_whitespace=True)

    label: str = Field(min_length=1, max_length=50)
    value: str = Field(max_length=MAX_DETAIL_VALUE_CHARS)


AttachmentName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_DETAIL_VALUE_CHARS)
]


class AssignmentDetails(BaseModel):
    """Assignment.details_json 모양. 첨부는 파일 이름만 담는다(파일은 받지 않는다)."""

    fields: list[AssignmentDetailField] = Field(default_factory=list, max_length=MAX_DETAIL_FIELDS)
    attachments: list[AttachmentName] = Field(default_factory=list, max_length=MAX_ATTACHMENTS)


class AssignmentOut(_ORM):
    id: int
    course_id: int | None
    title: str
    due_at: AwareDatetime
    done: bool
    kind: AssignmentKind | None = None
    description: str | None = None
    details: AssignmentDetails | None = Field(default=None, validation_alias="details_json")
    submitted_at: AwareDatetime | None = None
    source: str | None = None


MAX_IMPORT_ITEMS = 200


class AssignmentImportItem(BaseModel):
    """폰이 학교 사이트 화면에서 읽어 사용자가 고른 과제 한 건(X1 가져오기)."""

    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=200)
    course_name: str | None = Field(default=None, max_length=100, description="과목명. 분반 제외")
    section: str | None = Field(default=None, max_length=30, description="분반(예: 822-01)")
    due_at: AwareDatetime
    done: bool = Field(default=False, description="학교 화면에서 이미 '제출'이면 true")
    # 과제 상세 화면에서 읽은 내용(X2). 모두 선택. 사용자가 낸 답안은 담지 않는다.
    kind: AssignmentKind | None = None
    description: str | None = Field(default=None, max_length=MAX_DESCRIPTION_CHARS)
    fields: list[AssignmentDetailField] | None = Field(default=None, max_length=MAX_DETAIL_FIELDS)
    attachments: list[AttachmentName] | None = Field(default=None, max_length=MAX_ATTACHMENTS)
    submitted_at: AwareDatetime | None = None
    source: str | None = Field(
        default=None, max_length=30, pattern=r"^[a-z0-9-]+$", description="예: syu-eclass"
    )


class AssignmentImportRequest(BaseModel):
    items: list[AssignmentImportItem] = Field(min_length=1, max_length=MAX_IMPORT_ITEMS)


class AssignmentImportResult(BaseModel):
    created: list[AssignmentOut]
    skipped: int = Field(description="이미 있는 (과목, 제목, 마감)이라 건너뛴 개수")
    updated: int = Field(default=0, description="건너뛴 것 중 비어 있던 상세를 채운 개수")


class NotificationPlanOut(BaseModel):
    """폰이 로컬 알림과 맞출 전체 계획. 폰은 plan_id 기준으로 추가·취소한다."""

    generated_at: AwareDatetime
    items: list[NotificationPlanItem]
