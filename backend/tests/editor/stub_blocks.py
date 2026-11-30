"""편집기 테스트용 가짜 블록. 실제 블록(W3~W6)이 없어도 템플릿을 strict 검증할 수 있게 한다.

config 필드는 docs/OWNERSHIP.md 블록 계약 표의 초안을 따르고, 한국어 픽스처에 필요한 필드
(카테고리별 한도, 말투, 수업 알림 분)를 더했다. 실제 블록의 최종 config와 다를 수 있다.
라벨 규칙(docstring 첫 줄 = 블록 라벨, Field description "라벨(단위)")을 따른다.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.engine.block import Block, RunContext


class _Config(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SmsParseConfig(_Config):
    """결제 문자 읽기"""

    ignore_keywords: list[str] = Field(default_factory=list, description="제외할 문자 키워드")
    default_payment_method: str | None = Field(default=None, description="기본 결제수단")


class CsvParseConfig(_Config):
    """카드 명세서 읽기"""

    card_company: str | None = Field(default=None, description="카드사. 비우면 자동 감지")
    encoding: str | None = Field(default=None, description="파일 인코딩")


class ReceiptExtractConfig(_Config):
    """영수증 인식"""

    default_payment_method: str | None = Field(default=None, description="기본 결제수단")


class CategorizeConfig(_Config):
    """카테고리 분류"""

    use_llm: bool = Field(default=True, description="AI 분류 사용. 규칙에 없는 것만 AI로")
    categories: list[str] = Field(
        default_factory=lambda: ["식비", "카페", "교통", "쇼핑", "생활", "문화", "기타"],
        description="카테고리 목록",
    )


class SaveTransactionsConfig(_Config):
    """거래 저장"""

    min_confidence: float = Field(default=0.7, ge=0, le=1, description="자동 저장 최소 신뢰도(0~1)")


class WeeklyReportConfig(_Config):
    """주간 리포트"""

    top_merchants: int = Field(default=3, ge=1, le=10, description="상위 가맹점 수(개)")
    compare_prev_week: bool = Field(default=True, description="지난주와 비교")
    tone: Literal["반말", "존댓말"] = Field(default="반말", description="말투")


class MonthlyReportConfig(_Config):
    """월간 리포트"""

    top_merchants: int = Field(default=5, ge=1, le=10, description="상위 가맹점 수(개)")


class BudgetAlertConfig(_Config):
    """예산 알림"""

    monthly_budget: int = Field(default=500000, ge=0, strict=True, description="월 예산(원)")
    thresholds_percent: list[int] = Field(
        default_factory=lambda: [80, 100], description="알림 기준(%). 예산 대비 사용 비율"
    )
    category_budgets: dict[str, int] = Field(
        default_factory=dict, description="카테고리별 월 한도(원). 키는 카테고리 이름"
    )


class SchedulePlanConfig(_Config):
    """수업 알림 계획"""

    days_ahead: int = Field(default=7, ge=1, le=31, description="미리 계획할 기간(일)")
    assignment_remind_before_hours: list[int] = Field(
        default_factory=lambda: [24, 1], description="과제 마감 알림(시간 전)"
    )
    class_remind_before_minutes: int = Field(
        default=10, ge=0, le=1440, description="수업 시작 전 알림(분 전)"
    )


def _make(name: str, schema: type[BaseModel], description: str) -> type[Block[Any]]:
    async def run(self: Block[Any], ctx: RunContext, data: dict[str, Any], config: Any) -> Any:
        return {}

    return type(
        f"Stub_{name}",
        (Block,),
        {
            "name": name,
            "description": description,
            "config_schema": schema,
            "run": run,
        },
    )


STUB_BLOCKS: list[type[Block[Any]]] = [
    _make("sms_parse", SmsParseConfig, "결제 문자(sms_text)를 거래 후보(transactions)로 바꾼다."),
    _make("csv_parse", CsvParseConfig, "카드사 CSV·엑셀(statement_file)을 거래 후보로 바꾼다."),
    _make("receipt_extract", ReceiptExtractConfig, "영수증 사진에서 거래 후보를 뽑는다."),
    _make("categorize", CategorizeConfig, "거래 후보에 카테고리를 붙인다."),
    _make("save_transactions", SaveTransactionsConfig, "거래 후보를 저장한다."),
    _make("weekly_report", WeeklyReportConfig, "주간 지출 리포트를 만들어 푸시한다."),
    _make("monthly_report", MonthlyReportConfig, "월간 지출 리포트를 만들어 푸시한다."),
    _make("budget_alert", BudgetAlertConfig, "예산 사용률이 기준을 넘으면 푸시한다."),
    _make("schedule_plan", SchedulePlanConfig, "수업·과제 로컬 알림 계획을 만든다."),
]
