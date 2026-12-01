"""리포트·사용량 API 스키마. 금액은 원 단위 정수, 날짜는 Asia/Seoul 기준."""

from datetime import date

from pydantic import BaseModel, Field


class CategoryAmount(BaseModel):
    category: str = Field(description="미분류는 '미분류'")
    amount: int
    count: int


class DailyAmount(BaseModel):
    date: date
    amount: int


class MerchantAmount(BaseModel):
    merchant: str
    amount: int
    count: int


class WeeklyReport(BaseModel):
    comment: str | None = None
    week_start: date = Field(description="월요일(Asia/Seoul)")
    week_end: date = Field(description="일요일(Asia/Seoul)")
    total_spent: int = Field(description="지출 합계(취소 반영 후)")
    transaction_count: int
    by_category: list[CategoryAmount]
    daily: list[DailyAmount]
    top_merchants: list[MerchantAmount]
    prev_week_total_spent: int


class MonthlyReport(BaseModel):
    comment: str | None = None
    month: str = Field(pattern=r"^\d{4}-\d{2}$", description="YYYY-MM")
    total_spent: int
    transaction_count: int
    by_category: list[CategoryAmount]
    daily: list[DailyAmount]
    budget: int | None = Field(default=None, description="budget_alert 설정의 월 예산")
    budget_used_percent: int | None = Field(default=None, description="정수 퍼센트(내림)")


class UsageByKey(BaseModel):
    key: str = Field(description="에이전트 이름, 모델 이름 또는 블록 이름")
    cost_krw: int
    input_tokens: int
    output_tokens: int
    calls: int


class UsageSummary(BaseModel):
    month: str = Field(pattern=r"^\d{4}-\d{2}$", description="YYYY-MM(Asia/Seoul)")
    total_cost_krw: int
    total_input_tokens: int
    total_output_tokens: int
    calls: int
    by_agent: list[UsageByKey]
    by_model: list[UsageByKey]
    by_block: list[UsageByKey]
