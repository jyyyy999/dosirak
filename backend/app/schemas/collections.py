"""범용 기록 저장소 API 스키마(G0). 컬렉션 스키마 자체는 app.records.spec.CollectionSpec."""

from typing import Any

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.models import RecordSource
from app.records.spec import AggFn, CollectionSpec, SummaryPeriod


class _ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class CollectionOut(_ORM):
    id: int
    agent_id: int | None = Field(description="에이전트를 지우면 null(기록은 남는다)")
    key: str
    name: str
    spec: CollectionSpec = Field(
        validation_alias="schema_json",
        description="저장된 스키마. 설정에서 뺀 필드도 hidden=true로 남아 있다",
    )
    archived: bool = Field(description="설정에서 컬렉션이 빠짐. 읽기·삭제만 된다")
    created_at: AwareDatetime
    updated_at: AwareDatetime


class RecordOut(_ORM):
    id: int
    collection_id: int
    occurred_at: AwareDatetime
    data: dict[str, Any] = Field(validation_alias="data_json")
    source: RecordSource
    created_at: AwareDatetime
    updated_at: AwareDatetime


class RecordCreate(BaseModel):
    """직접 입력(source=manual). data는 컬렉션 스키마로 검증·정규화된다."""

    model_config = ConfigDict(extra="forbid")

    occurred_at: AwareDatetime | None = Field(default=None, description="없으면 지금")
    data: dict[str, Any]


class RecordUpdate(BaseModel):
    """부분 수정. data에 준 키만 바꾸고, 값이 null인 키는 지운다(필수 필드는 못 지움)."""

    model_config = ConfigDict(extra="forbid")

    occurred_at: AwareDatetime | None = None
    data: dict[str, Any] | None = None


class RecordPage(BaseModel):
    items: list[RecordOut]
    total: int = Field(description="필터에 맞는 전체 기록 수")
    limit: int
    offset: int


class SummaryItemOut(BaseModel):
    label: str
    field: str | None
    agg: AggFn
    period: SummaryPeriod
    start: AwareDatetime = Field(description="기간 시작(포함). Asia/Seoul 0시를 UTC로")
    end: AwareDatetime = Field(description="기간 끝(미포함)")
    value: int | float | None = Field(description="값이 없으면 sum·count는 0, 나머지는 null")
    count: int = Field(description="집계에 들어간 값의 수")
    unit: str | None


class CollectionSummaryOut(BaseModel):
    collection_id: int
    date: str = Field(description="기준 날짜(Asia/Seoul, YYYY-MM-DD)")
    period: SummaryPeriod | None = Field(description="요청한 기간 필터. null이면 전체 요약")
    items: list[SummaryItemOut]


class RecordErrorDetail(BaseModel):
    """422 응답 detail. errors는 {필드 key: 한국어 사유}."""

    message: str
    errors: dict[str, str]
