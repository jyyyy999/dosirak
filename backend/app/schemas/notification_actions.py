"""알림 버튼(POST /notifications/actions) 요청·응답 스키마."""

from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field


class NotificationActionIn(BaseModel):
    plan_id: str = Field(min_length=1, max_length=100)
    action_id: str = Field(min_length=1, max_length=30)
    # 버튼을 실제로 누른 시각. 오프라인 큐로 늦게 도착해도 기록 시각이 맞도록 폰이 보낸다.
    # 미래 시각이면 서버 현재 시각으로 바꾼다. 없으면 서버 현재 시각.
    acted_at: AwareDatetime | None = None


class NotificationActionOut(BaseModel):
    plan_id: str
    action_id: str
    # recorded: 이번 요청으로 기록 저장 / duplicate: 이미 처리한 버튼(저장 안 함) /
    # noop: 기록이 없는 버튼(누르기만 한 버튼)
    status: Literal["recorded", "duplicate", "noop"]
    record_id: int | None = None
