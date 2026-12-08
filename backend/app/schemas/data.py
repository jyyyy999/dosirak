"""블록 사이에서 주고받는 공통 데이터 키와 그 값의 타입.

실행 엔진은 `data: dict[str, Any]`를 steps 순서대로 넘긴다. 블록마다 키 이름이 다르면 조합이
깨지므로, 여러 블록이 공유하는 키는 여기서만 정의한다. 표는 docs/OWNERSHIP.md "블록 계약" 참고.

규칙
- 블록은 자기 출력 키만 담은 dict를 반환하고, 엔진은 그것을 data에 덮어쓴다(shallow update).
- 목록 키(transactions, pending, push, notifications)에 항목을 "추가"하는 블록은 기존 값을 읽어
  이어붙인 전체 목록을 반환한다. 다른 블록의 결과를 지우지 않는다.
- 입력 블록(sms_parse, csv_parse, receipt_extract)은 자기 입력 키가 data에 없으면 `{}`를
  반환한다(건너뛰기). 그래서 템플릿에 입력 블록 셋을 모두 나열해도 들어온 입력만 처리된다.
- 값은 아래 Pydantic 모델 인스턴스로 담는다. AgentRun.output_summary에 남길 때는
  `model_dump(mode="json")`으로 직렬화한다.
"""

from typing import Annotated, Any, Final, Literal, TypedDict

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.models import NotificationKind, TransactionSource

# 원 단위 정수. float·문자열을 정수로 바꿔주지 않는다(strict).
KRW = Annotated[int, Field(strict=True)]


class DataKey:
    """공통 데이터 키 이름. 문자열을 직접 쓰지 말고 이 상수를 쓴다."""

    # 입력(트리거 manual_input이 채움)
    SMS_TEXT: Final = "sms_text"  # str: 결제 문자 원문. 여러 건이면 빈 줄로 구분
    STATEMENT_FILE: Final = "statement_file"  # InputFile: 카드사 CSV·엑셀
    RECEIPT_IMAGE: Final = "receipt_image"  # InputFile: 영수증 사진
    # 가계부 파이프라인
    TRANSACTIONS: Final = "transactions"  # list[TransactionCandidate]: 저장 전 후보 목록
    PARSE_FAILURES: Final = "parse_failures"
    PENDING: Final = "pending"  # list[TransactionCandidate]: 사용자 확인이 필요한 후보
    SAVED_TRANSACTION_IDS: Final = "saved_transaction_ids"  # list[int]: 이번 실행에서 저장된 id
    REPORT: Final = "report"  # dict: 리포트 블록의 구조화된 결과
    # 범용 기록(G0 계약, 블록 구현은 G1·G2)
    TEXT: Final = "text"  # str: 사용자가 입력한 자유 텍스트(manual_input)
    RECORDS: Final = "records"  # list[RecordCandidate]: 저장 전 기록 후보
    SAVED_RECORD_IDS: Final = "saved_record_ids"  # list[int]: 이번 실행에서 저장된 기록 id
    SUMMARY: Final = "summary"  # str: 요약 블록이 만든 사람이 읽는 요약문
    # 출력
    PUSH: Final = "push"  # list[PushItem]: 서버가 보낼 푸시
    NOTIFICATIONS: Final = "notifications"  # list[NotificationPlanItem]: 폰 로컬 알림 계획


INITIAL_LIST_KEYS = (DataKey.TRANSACTIONS, DataKey.PUSH, DataKey.NOTIFICATIONS)

ManualInputKind = Literal["sms_text", "statement_file", "receipt_image", "text"]


class ParseFailure(TypedDict):
    message_index: int  # 첫 번째 문자는 1
    reason: str


class InputFile(BaseModel):
    """업로드된 파일. 크기·형식 검증은 업로드 API에서 끝난 상태로 들어온다."""

    model_config = ConfigDict(frozen=True)

    filename: str
    content_type: str  # 예: text/csv, application/vnd.openxmlformats-..., image/jpeg
    content: bytes


class TransactionCandidate(BaseModel):
    """파서·추출기가 만든 거래 후보. 저장 전 상태라 id가 없다."""

    occurred_at: AwareDatetime
    amount: KRW  # 결제 양수, 취소·환불 음수
    occurred_at_estimated: bool = False
    amount_estimated: bool = False
    merchant: str
    category: str | None = None
    payment_method: str | None = None  # 예: "신한카드", "현금"
    source: TransactionSource
    memo: str | None = None
    # 중복 판정용 해시. 비어 있으면 save_transactions가 계산한다.
    dedup_hash: str | None = None
    # 추출 신뢰도 0~1(금액 아님). LLM 추출·분류 결과에만 채운다.
    confidence: float | None = Field(default=None, ge=0, le=1)
    # pending으로 보낸 이유(사용자에게 보이는 한국어). 예: "금액을 확실히 읽지 못했어요"
    pending_reason: str | None = None


class AssignmentDraft(TypedDict):
    course_id: int | None
    title: str
    due_at: AwareDatetime


class RecordCandidate(BaseModel):
    """추출 블록(llm_extract 등)이 만든 기록 후보. 저장 전 상태라 id가 없다.

    data는 컬렉션 스키마로 아직 검증되지 않은 값이다. save_records(ctx.add_records)가 검증한다.
    """

    collection: str = Field(description="대상 컬렉션 key")
    occurred_at: AwareDatetime | None = None  # 없으면 실행 시각(ctx.now)
    data: dict[str, Any] = Field(default_factory=dict)
    estimated_fields: list[str] | None = None
    assignment: AssignmentDraft | None = None  # 과제 공지에서 추출한 과제 후보
    # 추출 신뢰도 0~1. LLM 추출 결과에만 채운다.
    confidence: float | None = Field(default=None, ge=0, le=1)
    # 확인이 필요한 이유(사용자에게 보이는 한국어)
    pending_reason: str | None = None
    # 원문에 "30분 전 알려줘"·"매주" 같은 말이 있을 때만 채운다(llm_extract). 저장하는 기록 값이
    # 아니라 확인 시트에서 보여주고 고르는 값이다(기록별 알림 설정으로 이어지는 경로는 아직 없다).
    reminder_offset_min: int | None = Field(
        default=None, ge=1, le=525600, description="일정 몇 분 전에 알릴지"
    )
    repeat: Literal["daily", "weekly", "monthly", "yearly"] | None = Field(
        default=None, description="반복(매일·매주·매달·매년)"
    )


class PushItem(BaseModel):
    """서버가 보낼 Expo 푸시 한 건. 발송은 엔진(W1)이 실행 끝에 한다."""

    title: str
    body: str
    deeplink: str | None = None  # 예: "dosirak://ledger/report/weekly"


class NotificationActionRecord(BaseModel):
    """알림 버튼을 누르면 저장할 기록. collection은 계획의 에이전트가 가진 컬렉션 key."""

    model_config = ConfigDict(extra="forbid")

    collection: str = Field(title="냉장고 기록", min_length=1, max_length=50)
    data: dict[str, Any] = Field(title="기록할 값", default_factory=dict)


class NotificationAction(BaseModel):
    """알림에 붙는 버튼 한 개. record가 없으면 누르기만 하는 버튼(알림 닫기)이다."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(
        title="버튼 동작",
        pattern=r"^[a-z][a-z0-9_]{0,29}$",
        description="계획 안에서 고유한 버튼 id",
    )
    label: str = Field(
        title="버튼 이름", min_length=1, max_length=20, description="버튼에 보이는 한국어 문구"
    )
    record: NotificationActionRecord | None = Field(default=None, title="누르면 남길 기록")


class NotificationPlanItem(BaseModel):
    """폰 로컬 알림 계획 한 건. NotificationPlan 테이블 행과 1:1."""

    plan_id: str
    fire_at: AwareDatetime
    title: str
    body: str = ""
    deeplink: str | None = None
    kind: NotificationKind
    # kind=reminder 계획에만 채운다. schedule_plan 계획은 둘 다 None.
    agent_id: int | None = None
    actions: list[NotificationAction] | None = None
