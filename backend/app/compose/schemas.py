"""말로 반찬 만들기 API 스키마와 LLM 출력 스키마."""

from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app.engine.block import AgentConfig

# --- API -------------------------------------------------------------------


class ComposeRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000, description="사용자의 자연어 요청")
    lunchbox_id: int | None = Field(default=None, description="담을 도시락을 정해 두면 그 도시락")


class ComposeCard(BaseModel):
    """조립 화면 카드와 같은 내용. summary는 모바일 summary()와 같은 문장이다."""

    section: Literal["steps", "outputs"]
    block: str
    category: str
    icon: str
    display_name: str
    summary: str
    ingredients: list["ComposeCard"] | None = None


class CollectionBrief(BaseModel):
    key: str
    name: str
    fields: list[str] = Field(description="보이는 필드 라벨")
    collection_id: int | None = Field(default=None, description="냉장고에서 가져온 기록의 id")


class LunchboxChoice(BaseModel):
    id: int | None = Field(
        description="기존 도시락 id. 새로 만들 도시락이거나 도시락이 아직 없으면(기본 도시락) null"
    )
    name: str
    is_new: bool


class ComposeProposal(BaseModel):
    """새 반찬 제안. 서버가 30분 보관하고 compose/confirm에서 proposal_id로 확정한다."""

    proposal_id: str | None = Field(
        description="confirm에 보낼 id. 만들 수 있는 재료가 없으면(지원 안 되는 요청만) null"
    )
    expires_at: AwareDatetime | None
    name: str
    lunchbox: LunchboxChoice
    config: AgentConfig
    cards: list[ComposeCard]
    new_collections: list[CollectionBrief]
    reused_collections: list[CollectionBrief]
    unsupported: list[str]


class ComposeConfirmRequest(BaseModel):
    proposal_id: str = Field(min_length=1, max_length=100)
    lunchbox_id: int | None = None
    new_lunchbox_name: str | None = Field(default=None, min_length=1, max_length=100)
    name: str | None = Field(default=None, min_length=1, max_length=100)

    @model_validator(mode="after")
    def _one_box(self) -> "ComposeConfirmRequest":
        if self.lunchbox_id is not None and self.new_lunchbox_name is not None:
            raise ValueError("lunchbox_id와 new_lunchbox_name 중 하나만 주세요.")
        return self


class ComposeValidateRequest(BaseModel):
    """확정 전 초안(조립 화면에서 고친 설정)을 검사한다."""

    proposal_id: str = Field(min_length=1, max_length=100)
    config: dict[str, object]


# --- LLM 출력 ----------------------------------------------------------------
# 구조화 출력(strict)은 임의 모양의 JSON을 표현하지 못하므로 설정은 JSON 문자열로 받는다.


class LLMComposeResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(description="반찬 이름. 짧은 한국어(20자 이내)")
    lunchbox_id: int | None = Field(description="담을 기존 도시락 id. 새 도시락을 제안하면 null")
    new_lunchbox_name: str | None = Field(
        description="맞는 도시락이 없을 때 제안할 새 도시락 이름. 기존 도시락이면 null"
    )
    config_json: str = Field(
        description=(
            "AgentConfig를 JSON으로 인코딩한 문자열. collections에는 새로 만들 기록만 넣는다. "
            "만들 수 있는 것이 없으면 steps·outputs를 빈 배열로"
        )
    )
    reused_collections: list[str] = Field(
        description="재사용하는 냉장고 기록의 key 목록. 없으면 빈 배열"
    )
    unsupported: list[str] = Field(
        description="재료로 할 수 없는 요청을 한 줄씩 한국어로. 없으면 빈 배열"
    )
