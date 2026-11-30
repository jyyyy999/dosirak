"""설정 편집기 API 스키마와 편집기 LLM 출력 스키마.

W0의 app.schemas.agents에 있는 EditProposal / EditConfirmRequest / RollbackRequest는
"무상태 confirm(설정 전체를 다시 보냄)" 설계였다. W2 지시는 proposal_id 기반이라
여기서 새로 정의하고, W0 파일은 고치지 않았다(PR "인터페이스 변경 요청" 참고).
클래스 이름은 앱 타입 이름이 그대로 유지되도록 같게 두었다.
"""

from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.engine.block import AgentConfig

PatchOp = Literal["add", "remove", "replace", "move", "copy", "test"]


# --- API -------------------------------------------------------------------


class EditProposal(BaseModel):
    """설정 수정안. 서버가 30분 동안 보관하고, 사용자가 확인하면 proposal_id로 확정한다."""

    proposal_id: str | None = Field(
        description="edit/confirm에 보낼 id. 바뀌는 것이 없으면(지원 안 되는 요청만 있으면) null"
    )
    base_version_id: int = Field(description="수정안의 기준 버전 id")
    base_version: int = Field(description="수정안의 기준 버전 번호")
    patch: list[dict[str, Any]] = Field(description="현재 설정에 적용한 JSON Patch(RFC 6902)")
    new_config: AgentConfig = Field(description="패치를 적용하고 검증한 새 설정")
    diff_summary: list[str] = Field(
        description="사람이 읽는 한국어 변경 요약. 예: '주간 리포트: 일요일 21시 → 매일 21시'"
    )
    unsupported: list[str] = Field(
        description="지원하는 블록이 없어 반영하지 못한 요청(FeatureRequest로 기록됨)"
    )
    expires_at: AwareDatetime | None = Field(description="이 시각이 지나면 확정할 수 없다")


class EditConfirmRequest(BaseModel):
    """수정안 확정. 기준 버전이 현재 버전과 다르면 409, 만료됐으면 410."""

    proposal_id: str = Field(min_length=1, max_length=100)


class RollbackRequest(BaseModel):
    """대상 버전의 설정을 복사한 새 버전을 만든다(이력은 지우지 않는다)."""

    version: int = Field(ge=1, description="되돌릴 버전 번호(1부터)")


# --- 편집기 LLM 출력 ---------------------------------------------------------
# 구조화 출력(strict)은 임의 모양의 JSON 값을 표현하지 못하므로 value는 JSON 문자열로 받는다.


class LLMPatchOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    op: PatchOp = Field(description="RFC 6902 연산")
    path: str = Field(description="대상 JSON Pointer. 예: /outputs/0/trigger/cron, 배열 끝은 /-")
    from_path: str | None = Field(description="move·copy의 원본 JSON Pointer. 그 외에는 null")
    value_json: str | None = Field(
        description=(
            "add·replace·test의 값을 JSON으로 인코딩한 문자열. "
            '예: "30000", "\\"존댓말\\"", "[24, 1]", "{\\"block\\": \\"...\\"}". '
            "remove·move·copy는 null"
        )
    )


class LLMEditResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    patch: list[LLMPatchOperation] = Field(
        description="현재 설정에 적용할 JSON Patch. 반영할 것이 없으면 빈 배열"
    )
    unsupported: list[str] = Field(
        description=(
            "사용 가능한 블록·설정으로 할 수 없는 요청을 한 줄씩 한국어로. "
            "예: '이메일 발송(이메일을 보내는 블록이 없음)'. 없으면 빈 배열"
        )
    )
