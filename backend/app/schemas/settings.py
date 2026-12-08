"""사용자 설정 API 스키마(조용한 시간)."""

from pydantic import BaseModel, Field, model_validator

from app.schemas.today import HHMM


class QuietHours(BaseModel):
    """조용한 시간(Asia/Seoul HH:MM). 둘 다 null이면 끔. start > end이면 자정을 넘는다."""

    quiet_start: str | None = Field(default=None, pattern=HHMM, description="시작(HH:MM)")
    quiet_end: str | None = Field(default=None, pattern=HHMM, description="끝(HH:MM)")

    @model_validator(mode="after")
    def _both_or_none(self) -> "QuietHours":
        if (self.quiet_start is None) != (self.quiet_end is None):
            raise ValueError("조용한 시간은 시작과 끝을 함께 정하거나 둘 다 비워 주세요.")
        if self.quiet_start is not None and self.quiet_start == self.quiet_end:
            raise ValueError("조용한 시간의 시작과 끝이 같아요.")
        return self
