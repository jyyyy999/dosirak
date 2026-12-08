"""에이전트 CRUD·실행·편집·버전 API 스키마."""

from typing import Any, Literal, TypedDict

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app.engine.block import AgentConfig
from app.models import RunStatus, RunTrigger
from app.schemas.data import (
    NotificationPlanItem,
    ParseFailure,
    RecordCandidate,
    TransactionCandidate,
)


class _ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- 템플릿 ---------------------------------------------------------------


class TemplateOut(BaseModel):
    key: str
    config: AgentConfig


# --- 에이전트 CRUD ----------------------------------------------------------


class AgentCreate(BaseModel):
    """template_key와 config 중 정확히 하나를 준다. name을 주면 설정의 name을 덮어쓴다."""

    lunchbox_id: int | None = None
    template_key: str | None = None
    config: AgentConfig | None = None
    name: str | None = Field(default=None, min_length=1, max_length=100)

    @model_validator(mode="after")
    def _one_source(self) -> "AgentCreate":
        if (self.template_key is None) == (self.config is None):
            raise ValueError("template_key와 config 중 정확히 하나를 주세요.")
        return self


class AgentUpdate(BaseModel):
    """이름·활성화만 바꾼다. 설정(config) 변경은 반드시 edit/propose → edit/confirm으로 한다."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=100)
    enabled: bool | None = None


class AgentOut(_ORM):
    lunchbox_id: int | None = None
    id: int
    name: str
    template_key: str | None
    current_version_id: int | None
    enabled: bool
    created_at: AwareDatetime


class AgentListItem(AgentOut):
    """GET /agents 목록 항목. 문장을 만들지 못한 반찬은 summary·condition_summary가 null."""

    summary: str | None = Field(
        default=None, description="반찬 한 줄 문장(GET /agents/{id}/sentence와 같은 문장)"
    )
    condition_summary: str | None = Field(
        default=None, description="조건 재료만 짧게. 조건이 없으면 null"
    )


class AgentDetail(AgentOut):
    current_version: int | None = Field(description="현재 버전 번호(1부터)")
    config: AgentConfig | None


# --- 실행 -------------------------------------------------------------------


class RunRequest(BaseModel):
    """수동 실행. input은 실행 시작 data가 된다(키 규칙: app.schemas.data.DataKey).

    텍스트 입력은 여기로(예: {"sms_text": "..."}), 파일은 /agents/{id}/run/upload로 보낸다.
    """

    input: dict[str, Any] = Field(default_factory=dict)


UploadKind = Literal["statement_file", "receipt_image"]


class RunOutputSummary(TypedDict, total=False):
    saved_transaction_ids: list[int]
    records: list[RecordCandidate]
    saved_record_ids: list[int]
    pending: list[TransactionCandidate]
    parse_failures: list[ParseFailure]
    report: dict[str, Any]
    notifications: list[NotificationPlanItem]
    push: dict[str, int]


class RunOut(_ORM):
    id: int
    agent_id: int
    version_id: int
    trigger: RunTrigger
    status: RunStatus
    input_summary: str
    output_summary: RunOutputSummary | None
    error: str | None
    started_at: AwareDatetime
    finished_at: AwareDatetime | None


# --- 편집(수정안 → diff → 확인 → 새 버전) -----------------------------------


class EditProposeRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000, description="사용자의 자연어 수정 요청")


class ConfigDiffEntry(BaseModel):
    """설정 diff 한 줄. path는 JSON Pointer(예: /outputs/1/config/monthly_budget)."""

    op: Literal["add", "remove", "replace"]
    path: str
    before: Any = None
    after: Any = None


class EditProposal(BaseModel):
    """편집기 수정안. 저장되지 않는다. 사용자가 확인하면 edit/confirm으로 보낸다.

    블록 조합으로 불가능한 요청이면 proposed_config는 None이고 FeatureRequest가 기록된다.
    """

    base_version_id: int = Field(description="수정안의 기준 버전. confirm 때 그대로 보낸다.")
    proposed_config: AgentConfig | None
    diff: list[ConfigDiffEntry] = Field(default_factory=list)
    change_summary: str = Field(description="사용자에게 보여줄 한국어 변경 요약")
    feature_request_id: int | None = None


class EditConfirmRequest(BaseModel):
    """수정안 확정. 서버는 config를 다시 검증하고, base_version_id가 현재 버전과 다르면 409."""

    base_version_id: int
    config: AgentConfig
    change_summary: str = Field(min_length=1, max_length=500)


class AgentVersionOut(_ORM):
    id: int
    agent_id: int
    version: int
    config: AgentConfig = Field(validation_alias="config_json")
    change_summary: str
    created_at: AwareDatetime


class RollbackRequest(BaseModel):
    """대상 버전의 설정을 복사한 새 버전을 만든다(이력은 지우지 않는다)."""

    version_id: int
