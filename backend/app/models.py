"""SQLAlchemy 모델. 공용 인터페이스이므로 W0 이후 임의 변경 금지(AGENTS.md).

규칙
- 모든 사용자 데이터 테이블은 user_id를 가진다. 조회·수정은 항상 user_id로 범위를 제한한다.
- 시각 컬럼은 UTCDateTime(UTC aware). 예외: Course.start_time/end_time은 반복되는 벽시계 시각이라
  Asia/Seoul 기준 time으로 저장한다.
- 금액은 원 단위 정수(BigInteger). 취소·환불은 음수.
- 열거형 값은 DB enum 대신 String으로 저장하고 아래 StrEnum으로 검증한다(마이그레이션 단순화).
"""

from datetime import datetime, time
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Column,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    Time,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, UTCDateTime, utcnow


class TransactionSource(StrEnum):
    SMS = "sms"
    CSV = "csv"
    RECEIPT = "receipt"
    MANUAL = "manual"


class RecordSource(StrEnum):
    MANUAL = "manual"  # 앱에서 직접 입력(API)
    AGENT = "agent"  # 블록이 ctx.add_records로 저장
    IMPORT = "import"  # 파일 가져오기


class RunTrigger(StrEnum):
    MANUAL_INPUT = "manual_input"
    SCHEDULE = "schedule"
    DATA_CHANGED = "data_changed"


class RunStatus(StrEnum):
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED_LLM = "skipped_llm"


class NotificationKind(StrEnum):
    CLASS = "class"  # 수업 시작 전 알림
    ASSIGNMENT = "assignment"  # 과제 마감 알림
    BRIEFING = "briefing"  # 아침 브리핑
    REMINDER = "reminder"  # 에이전트(recurring_reminder)가 만든 반복 알림
    OTHER = "other"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # 익명 기기 토큰의 SHA-256 해시(hex). 원문 토큰은 저장하지 않는다.
    device_token: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expo_push_token: Mapped[str | None] = mapped_column(String(255), default=None)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class Lunchbox(Base):
    __tablename__ = "lunchboxes"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    icon: Mapped[str] = mapped_column(String(64), default="basket")
    position: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class Agent(Base):
    __tablename__ = "agents"

    lunchbox_id: Mapped[int | None] = mapped_column(ForeignKey("lunchboxes.id"))

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    # 만든 템플릿 키(ledger, class_alarm). 템플릿 없이 만들면 None.
    template_key: Mapped[str | None] = mapped_column(String(50), default=None)
    # 순환 참조라 FK 제약은 걸지 않는다. agent_versions.id를 가리킨다.
    current_version_id: Mapped[int | None] = mapped_column(Integer, default=None)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class AgentVersion(Base):
    """에이전트 설정의 불변 스냅샷. 수정·롤백은 항상 새 버전을 추가한다."""

    __tablename__ = "agent_versions"
    __table_args__ = (UniqueConstraint("agent_id", "version"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    agent_id: Mapped[int] = mapped_column(ForeignKey("agents.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)  # 에이전트별 1부터 증가
    config_json: Mapped[dict[str, Any]] = mapped_column(JSON)  # AgentConfig.model_dump(mode="json")
    change_summary: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class AgentRun(Base):
    __tablename__ = "agent_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    agent_id: Mapped[int] = mapped_column(ForeignKey("agents.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[int] = mapped_column(ForeignKey("agent_versions.id"))
    trigger: Mapped[str] = mapped_column(String(20))  # RunTrigger
    status: Mapped[str] = mapped_column(String(20), default=RunStatus.RUNNING)  # RunStatus
    # 사람이 읽는 입력 요약(예: "결제 문자 3건"). 원문 전체를 넣지 않는다.
    input_summary: Mapped[str] = mapped_column(Text, default="")
    # JSON 직렬화 가능한 결과 요약(예: {"saved": 3, "pending": [...], "push": [...]}).
    output_summary: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    error: Mapped[str | None] = mapped_column(Text, default=None)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), default=None)


class LLMUsage(Base):
    __tablename__ = "llm_usage"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    # 설정 편집기처럼 실행과 무관한 호출도 에이전트가 있으면 채운다.
    agent_id: Mapped[int | None] = mapped_column(
        ForeignKey("agents.id", ondelete="SET NULL"), default=None
    )
    block: Mapped[str] = mapped_column(String(50))  # 블록 이름 또는 "editor"
    model: Mapped[str] = mapped_column(String(100))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)  # 전체 입력(캐시 포함)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    # input_tokens 중 프롬프트 캐시에 쓴 토큰과 캐시에서 읽은 토큰(단가가 다르다).
    cache_creation_input_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    cache_read_input_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    cost_krw: Mapped[int] = mapped_column(Integer, default=0)  # 원 단위 정수(반올림)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class FeatureRequest(Base):
    """편집기가 블록 조합으로 해결할 수 없는 요청을 기록한다(블록 추가 후보)."""

    __tablename__ = "feature_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    agent_id: Mapped[int | None] = mapped_column(
        ForeignKey("agents.id", ondelete="SET NULL"), default=None
    )
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class Transaction(Base):
    __tablename__ = "transactions"
    # 같은 사용자 안에서 중복 저장 방지. 해시 계산 규칙은 save_transactions(W4)가 정한다.
    __table_args__ = (UniqueConstraint("user_id", "dedup_hash"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    occurred_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    amount: Mapped[int] = mapped_column(BigInteger)  # 원 단위. 결제 양수, 취소·환불 음수
    merchant: Mapped[str] = mapped_column(String(200))
    category: Mapped[str | None] = mapped_column(String(50), default=None)
    payment_method: Mapped[str | None] = mapped_column(String(100), default=None)
    source: Mapped[str] = mapped_column(String(20))  # TransactionSource
    memo: Mapped[str | None] = mapped_column(Text, default=None)
    dedup_hash: Mapped[str | None] = mapped_column(String(64), default=None)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class CategoryRule(Base):
    """가맹점명에 keyword가 포함되면 category로 분류한다(LLM보다 우선)."""

    __tablename__ = "category_rules"
    __table_args__ = (UniqueConstraint("user_id", "keyword"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    keyword: Mapped[str] = mapped_column(String(100))
    category: Mapped[str] = mapped_column(String(50))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


budget_alert_claims = Table(
    "ledger_budget_alert_claims",
    Base.metadata,
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("month", String(7), primary_key=True),
    Column("category", String(50), primary_key=True),
    Column("threshold", Integer, primary_key=True),
)


class Course(Base):
    __tablename__ = "courses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    weekday: Mapped[int] = mapped_column(Integer)  # 0=월 ... 6=일 (Python weekday())
    start_time: Mapped[time] = mapped_column(Time)  # Asia/Seoul 벽시계 시각
    end_time: Mapped[time] = mapped_column(Time)  # Asia/Seoul 벽시계 시각
    room: Mapped[str | None] = mapped_column(String(100), default=None)
    notify_before_min: Mapped[int] = mapped_column(Integer, default=10)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class Assignment(Base):
    __tablename__ = "assignments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    course_id: Mapped[int | None] = mapped_column(
        ForeignKey("courses.id", ondelete="SET NULL"), default=None
    )
    title: Mapped[str] = mapped_column(String(200))
    due_at: Mapped[datetime] = mapped_column(UTCDateTime())
    done: Mapped[bool] = mapped_column(Boolean, default=False)
    # 학교 가져오기(X1·X2)로 읽은 과제 상세. 직접 추가한 과제는 모두 NULL.
    # kind: 'report'·'project'·'exam'.
    # details_json: {"fields": [{"label", "value"}], "attachments": [파일 이름]}
    kind: Mapped[str | None] = mapped_column(String(20), default=None)
    description: Mapped[str | None] = mapped_column(Text, default=None)
    details_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON(none_as_null=True), default=None
    )
    submitted_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), default=None)
    source: Mapped[str | None] = mapped_column(String(30), default=None)  # 예: 'syu-eclass'
    # 학교 가져오기로 만들어졌거나 비어 있던 상세가 채워진 마지막 시각(UTC). 직접 추가하면 NULL.
    imported_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), default=None)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class NotificationPlan(Base):
    """폰이 로컬 알림으로 예약할 계획. schedule_plan(W6)이 만들고 폰이 동기화한다."""

    __tablename__ = "notification_plans"
    __table_args__ = (UniqueConstraint("user_id", "plan_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    # 안정적인 식별자. 같은 알림은 재계산해도 같은 plan_id(예: "class:3:2026-12-01").
    plan_id: Mapped[str] = mapped_column(String(100))
    fire_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, default="")
    deeplink: Mapped[str | None] = mapped_column(String(300), default=None)
    kind: Mapped[str] = mapped_column(String(20))  # NotificationKind
    # kind=reminder 계획의 주인 에이전트. schedule_plan 계획은 NULL. 에이전트별로 교체한다.
    agent_id: Mapped[int | None] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), index=True, default=None
    )
    # 알림 버튼 목록(NotificationAction dump). 없으면 NULL.
    actions: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, default=None)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class NotificationActionClaim(Base):
    """알림 버튼(plan_id + action_id)을 이미 처리했다는 표식. 같은 버튼은 한 번만 기록한다."""

    __tablename__ = "notification_action_claims"
    __table_args__ = (UniqueConstraint("user_id", "plan_id", "action_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    plan_id: Mapped[str] = mapped_column(String(100))
    action_id: Mapped[str] = mapped_column(String(30))
    # 이 버튼으로 저장된 기록 id. 기록이 없는 버튼이거나 기록이 지워졌으면 NULL.
    record_id: Mapped[int | None] = mapped_column(Integer, default=None)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class Collection(Base):
    """범용 기록 모음. AgentConfig.collections가 에이전트 생성·버전 확정·롤백 때 여기로 동기화된다.

    schema_json은 CollectionSpec(app.records.spec) dump다. 설정에서 빠진 필드도 hidden=True로
    남겨 기존 기록을 해석할 수 있게 한다. 설정에서 컬렉션이 빠지면 archived=True(기록은 유지).
    에이전트를 지워도 기록은 남는다(agent_id만 NULL).
    """

    __tablename__ = "collections"
    __table_args__ = (UniqueConstraint("agent_id", "key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    agent_id: Mapped[int | None] = mapped_column(
        ForeignKey("agents.id", ondelete="SET NULL"), index=True, default=None
    )
    key: Mapped[str] = mapped_column(String(50))
    name: Mapped[str] = mapped_column(String(100))
    schema_json: Mapped[dict[str, Any]] = mapped_column(JSON)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)


class Record(Base):
    """컬렉션의 기록 한 건. data_json은 validate_record로 정규화된 필드 값이다."""

    __tablename__ = "records"
    __table_args__ = (
        Index("ix_records_collection_id_occurred_at", "collection_id", "occurred_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    collection_id: Mapped[int] = mapped_column(ForeignKey("collections.id", ondelete="CASCADE"))
    occurred_at: Mapped[datetime] = mapped_column(UTCDateTime())
    data_json: Mapped[dict[str, Any]] = mapped_column(JSON)
    source: Mapped[str] = mapped_column(String(20))  # RecordSource
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)


class TodaySettings(Base):
    """'오늘' 화면과 통합 브리핑 설정. 행이 없으면 기본값(아침 08:00, 저녁 21:00, 합치기 켬)."""

    __tablename__ = "today_settings"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    # Asia/Seoul 벽시계 시각 HH:MM. NULL이면 그 브리핑을 보내지 않는다(그래서 열 기본값을 두지
    # 않는다. 기본값은 행이 없을 때 schemas.today.TodaySettingsIn이 준다).
    morning_briefing: Mapped[str | None] = mapped_column(String(5))
    evening_briefing: Mapped[str | None] = mapped_column(String(5))
    # 켜면 반찬별 브리핑 알림(kind=briefing)을 폰에 내려주지 않고 통합 브리핑 하나로 합친다.
    merge_briefings: Mapped[bool] = mapped_column(Boolean, default=True)
    # 조용한 시간(Asia/Seoul HH:MM). 둘 다 NULL이면 끔. start > end이면 자정을 넘는다(22:00–07:00).
    # 이 시간 안의 서버 푸시와 폰 알림 계획은 끝나는 시각으로 미룬다(app.engine.quiet).
    quiet_start: Mapped[str | None] = mapped_column(String(5), default=None)
    quiet_end: Mapped[str | None] = mapped_column(String(5), default=None)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)


class BriefingDelivery(Base):
    """통합 브리핑을 그날 그 시간대(아침·저녁)에 이미 처리했다는 표식. 하루 한 번만 보낸다."""

    __tablename__ = "briefing_deliveries"
    __table_args__ = (UniqueConstraint("user_id", "day", "slot"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    day: Mapped[str] = mapped_column(String(10))  # Asia/Seoul YYYY-MM-DD
    slot: Mapped[str] = mapped_column(String(10))  # morning | evening
    # sent: 보냄, empty: 알릴 항목이 없어 생략
    status: Mapped[str] = mapped_column(String(10))
    item_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class DeferredPush(Base):
    """조용한 시간이라 미룬 서버 푸시. send_at(UTC)이 지나면 1분 작업이 보내고 지운다."""

    __tablename__ = "deferred_pushes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    send_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, default="")
    deeplink: Mapped[str | None] = mapped_column(String(300), default=None)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
