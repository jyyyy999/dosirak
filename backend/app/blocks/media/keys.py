"""media·integrations 블록이 주고받는 데이터 키와 값 타입.

TODO(w0): 여러 블록이 공유하게 되면 app.schemas.data.DataKey로 옮긴다(PR "인터페이스 변경 요청").
"""

from datetime import datetime
from typing import Final

from pydantic import AwareDatetime, BaseModel, Field

from app.llm.stt import Transcript

# 입력(manual_input). {"filename", "content_type", "data_base64", "recorded_at"?} 또는 InputFile.
AUDIO: Final = "audio"
# 입력(선택). 앱에서 고른 과목명. 없으면 녹음 시각으로 시간표(Course)에서 찾는다.
COURSE: Final = "course"
# voice_input 출력. LectureTranscript
TRANSCRIPT: Final = "transcript"
# chunk_text 출력. list[TextChunk]. llm_summarize가 있으면 조각별 요약 후 합친다(map-reduce).
CHUNKS: Final = "chunks"
# notion_export 출력. list[NotionPageResult]
NOTION_PAGES: Final = "notion_pages"
# detect_subscriptions 출력. list[DetectedSubscription]
SUBSCRIPTIONS: Final = "subscriptions"


class LectureTranscript(Transcript):
    """받아쓰기 결과 + 녹음 시작 시각(앱이 보낸 값, 없으면 None)."""

    recorded_at: AwareDatetime | None = None


class TextChunk(BaseModel):
    """나눈 조각 하나. 시간 단위로 나눴으면 start·end(원본 기준 초)가 있다."""

    index: int = Field(ge=1)
    text: str
    start_seconds: float | None = None
    end_seconds: float | None = None

    def label(self, total: int) -> str:
        if self.start_seconds is None or self.end_seconds is None:
            return f"조각 {self.index}/{total}"
        return f"{_clock(self.start_seconds)}~{_clock(self.end_seconds)}"


def _clock(seconds: float) -> str:
    whole = int(seconds)
    return f"{whole // 3600:d}:{whole % 3600 // 60:02d}:{whole % 60:02d}"


def recorded_at_or(transcript: LectureTranscript | None, now: datetime) -> datetime:
    return transcript.recorded_at if transcript and transcript.recorded_at else now
