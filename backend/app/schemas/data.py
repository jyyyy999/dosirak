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

from typing import Annotated, Final, Literal, TypedDict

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
    # 출력
    PUSH: Final = "push"  # list[PushItem]: 서버가 보낼 푸시
    NOTIFICATIONS: Final = "notifications"  # list[NotificationPlanItem]: 폰 로컬 알림 계획


ManualInputKind = Literal["sms_text", "statement_file", "receipt_image"]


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


class PushItem(BaseModel):
    """서버가 보낼 Expo 푸시 한 건. 발송은 엔진(W1)이 실행 끝에 한다."""

    title: str
    body: str
    deeplink: str | None = None  # 예: "dosirak://ledger/report/weekly"


class NotificationPlanItem(BaseModel):
    """폰 로컬 알림 계획 한 건. NotificationPlan 테이블 행과 1:1."""

    plan_id: str
    fire_at: AwareDatetime
    title: str
    body: str = ""
    deeplink: str | None = None
    kind: NotificationKind
