"""거래 API 스키마. 금액은 원 단위 정수(취소 음수)."""

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.models import TransactionSource
from app.schemas.data import KRW, TransactionCandidate


class TransactionCreate(BaseModel):
    """수동 입력. source는 항상 manual로 저장된다."""

    occurred_at: AwareDatetime
    amount: KRW
    merchant: str = Field(min_length=1, max_length=200)
    category: str | None = Field(default=None, max_length=50)
    payment_method: str | None = Field(default=None, max_length=100)
    memo: str | None = None


class TransactionUpdate(BaseModel):
    occurred_at: AwareDatetime | None = None
    amount: KRW | None = None
    merchant: str | None = Field(default=None, min_length=1, max_length=200)
    category: str | None = Field(default=None, max_length=50)
    payment_method: str | None = Field(default=None, max_length=100)
    memo: str | None = None


class TransactionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    occurred_at: AwareDatetime
    amount: int
    merchant: str
    category: str | None
    payment_method: str | None
    source: TransactionSource
    memo: str | None
    created_at: AwareDatetime


class TransactionConfirmRequest(BaseModel):
    """실행 결과의 pending 후보 중 사용자가 확인(필요하면 수정)한 것을 저장한다."""

    candidates: list[TransactionCandidate] = Field(min_length=1)


class TransactionConfirmResponse(BaseModel):
    saved: list[TransactionOut]
    skipped_duplicates: int = Field(description="dedup_hash가 이미 있어 건너뛴 수")
