"""블록 인터페이스와 AgentConfig 스키마. dosirak의 핵심 계약이다.

- 에이전트 = 블록 조합 + 설정(JSON). 실행 엔진(W1)은 AgentConfig.steps를 순서대로 실행한다.
- 블록은 미리 작성된 함수다. 실행 중 LLM이 코드를 만들거나 다음 행동을 고르지 않는다.
  LLM은 블록 내부 도구 호출(ctx.call_llm)과 설정 수정안 생성(편집기, W2)에만 쓴다.
- 이 파일은 W0 이후 임의로 바꾸지 않는다. 바꿔야 하면 PR "인터페이스 변경 요청"에 적는다.

블록 작성 예시는 app/blocks/echo.py.
"""

import re
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import (
    TYPE_CHECKING,
    Annotated,
    Any,
    ClassVar,
    Literal,
    Protocol,
    Union,
    overload,
)
from zoneinfo import ZoneInfo

from apscheduler.triggers.cron import CronTrigger
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, create_model, field_validator
from sqlalchemy.orm import Session

from app import llm
from app.llm import LLMMessage, ModelTier
from app.records.spec import (
    CollectionSpec,
    check_collection_transition,
    check_unique_collection_keys,
)
from app.schemas.data import ManualInputKind

if TYPE_CHECKING:
    from app.records.service import CollectionView, RecordDraft
    from app.schemas.collections import RecordOut

SEOUL = ZoneInfo("Asia/Seoul")


# ---------------------------------------------------------------------------
# RunContext
# ---------------------------------------------------------------------------


class CallLLMFn(Protocol):
    """app.llm.call_llm과 같은 시그니처. 테스트에서는 가짜 함수를 넣는다."""

    def __call__(
        self,
        ctx: llm.LLMContext,
        block: str,
        messages: list[LLMMessage],
        model_tier: ModelTier,
        response_schema: type[BaseModel] | None = None,
    ) -> Awaitable[Any]: ...


@dataclass
class RunContext:
    """블록 실행 한 번에 주어지는 환경.

    Attributes:
        user_id: 실행 주인. 블록의 모든 DB 조회·수정은 이 user_id로 범위를 제한한다.
        db: SQLAlchemy 세션. commit은 엔진이 실행 단위로 한다(블록은 flush까지만).
        agent_id: 실행 중인 에이전트. 에이전트 밖 실행(테스트 등)은 None.
        now: 실행 기준 시각(UTC aware). 블록은 datetime.now() 대신 이것을 쓴다(테스트 고정용).
        run_id: AgentRun.id. 엔진이 채운다.
        llm_fn: call_llm 구현. 기본은 app.llm.call_llm, 테스트에서 교체한다.
    """

    user_id: int
    db: Session
    agent_id: int | None
    now: datetime
    run_id: int | None = None
    llm_fn: CallLLMFn = field(default=llm.call_llm, repr=False)

    def __post_init__(self) -> None:
        if self.now.tzinfo is None:
            raise ValueError("RunContext.now는 tz 정보가 있어야 합니다(UTC).")

    @property
    def now_local(self) -> datetime:
        """now를 Asia/Seoul로 바꾼 값. 날짜 경계·요일 판단은 이것으로 한다."""
        return self.now.astimezone(SEOUL)

    @overload
    async def call_llm(
        self,
        block: str,
        messages: list[LLMMessage],
        model_tier: ModelTier,
        response_schema: None = None,
    ) -> str: ...

    @overload
    async def call_llm[T: BaseModel](
        self,
        block: str,
        messages: list[LLMMessage],
        model_tier: ModelTier,
        response_schema: type[T],
    ) -> T: ...

    async def call_llm(
        self,
        block: str,
        messages: list[LLMMessage],
        model_tier: ModelTier,
        response_schema: type[BaseModel] | None = None,
    ) -> str | BaseModel:
        """ctx가 바인딩된 call_llm. 블록은 반드시 이것으로 LLM을 부른다."""
        result: str | BaseModel = await self.llm_fn(
            self, block, messages, model_tier, response_schema
        )
        return result

    # --- 기록 저장소(app.records). 블록이 컬렉션을 읽고 쓰는 공식 통로 ----------------------
    # 모두 user_id와 이 에이전트(agent_id)의 컬렉션으로 범위가 정해진다. commit은 엔진이 한다.

    def get_collection(self, key: str) -> "CollectionView | None":
        """이 에이전트의 보관되지 않은 컬렉션(저장된 스키마 포함). 없으면 None."""
        from app.records import service

        return service.get_collection_view(
            self.db, user_id=self.user_id, agent_id=self.agent_id, key=key
        )

    def add_records(
        self, key: str, items: "Sequence[RecordDraft]", *, source: str = "agent"
    ) -> list[int]:
        """기록을 검증해 저장(flush)하고 새 id 목록을 돌려준다.

        items: 필드 값 dict(occurred_at = ctx.now) 또는 RecordCandidate(occurred_at 지정 가능).
        하나라도 검증에 실패하면 아무것도 저장하지 않고 RecordValidationError를 올린다
        (오류 키는 "0.weight" 같은 '순번.필드'). 미리 거르려면 validate_record를 쓴다.

        Raises:
            CollectionNotFound: 이 에이전트에 해당 key의 활성 컬렉션이 없음.
            RecordValidationError: 검증 실패.
        """
        from app.records import service

        return service.add_records(
            self.db,
            user_id=self.user_id,
            agent_id=self.agent_id,
            key=key,
            items=items,
            source=source,
            now=self.now,
        )

    def query_records(
        self,
        key: str,
        *,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 100,
        newest_first: bool = True,
    ) -> "list[RecordOut]":
        """기록 조회. occurred_at이 start 이상 end 미만. 기본은 최신순 100건.

        Raises:
            CollectionNotFound: 이 에이전트에 해당 key의 컬렉션이 없음(보관된 것은 읽을 수 있다).
        """
        from app.records import service

        return service.query_records(
            self.db,
            user_id=self.user_id,
            agent_id=self.agent_id,
            key=key,
            start=start,
            end=end,
            limit=limit,
            newest_first=newest_first,
        )


# ---------------------------------------------------------------------------
# Block
# ---------------------------------------------------------------------------


class EmptyConfig(BaseModel):
    """설정이 없는 블록용."""

    model_config = ConfigDict(extra="forbid")


class Block[ConfigT: BaseModel](ABC):
    """블록 추상 클래스.

    하위 클래스가 정할 것
        name: 고유 이름(snake_case). AgentConfig.steps[].block에 쓰인다.
        description: 한국어 설명. 설정 편집기 LLM이 읽고 블록을 고른다.
            무엇을 읽고(입력 키) 무엇을 만드는지(출력 키), 언제 쓰는지를 적는다.
        config_schema: 설정 Pydantic 모델. 모든 필드에 기본값과 description을 준다.
            extra="forbid" 권장(편집기 LLM의 오타를 잡는다).
        input_keys: data에서 읽는 키. 공통 키는 app.schemas.data.DataKey를 쓴다.
        output_keys: 반환하는 키. run()은 이 키만 담은 dict를 반환한다.

    run() 규칙
        - data를 직접 수정하지 않는다. 바꿀 키만 담은 새 dict를 반환한다.
        - 엔진은 반환값을 data에 덮어쓴다(merge_step_output 참고).
        - DB 접근은 ctx.db, ctx.user_id 범위로만. 외부 사이트 스크래핑 금지.
        - LLM은 ctx.call_llm으로만. LLMUnavailable에 대비한 대체 경로를 둔다.
    """

    name: ClassVar[str]
    description: ClassVar[str]
    config_schema: ClassVar[type[BaseModel]]
    input_keys: ClassVar[tuple[str, ...]] = ()
    output_keys: ClassVar[tuple[str, ...]] = ()

    @abstractmethod
    async def run(self, ctx: RunContext, data: dict[str, Any], config: ConfigT) -> dict[str, Any]:
        """블록을 실행하고 출력 키만 담은 dict를 반환한다."""

    def parse_config(self, raw: Mapping[str, Any]) -> ConfigT:
        """AgentConfig의 config dict를 config_schema로 검증한다."""
        parsed: ConfigT = self.config_schema.model_validate(dict(raw))  # type: ignore[assignment]
        return parsed


class BlockOutputError(ValueError):
    """블록이 output_keys에 없는 키를 반환함."""


def merge_step_output(
    block: Block[Any], data: Mapping[str, Any], output: Mapping[str, Any]
) -> dict[str, Any]:
    """블록 반환값을 data에 합친 새 dict를 돌려준다(엔진이 쓰는 표준 병합 규칙).

    - output의 키는 block.output_keys 안에 있어야 한다.
    - shallow update: 같은 키는 덮어쓴다. 목록 누적은 블록 책임(app.schemas.data 참고).
    """
    unknown = set(output) - set(block.output_keys)
    if unknown:
        raise BlockOutputError(
            f"블록 '{block.name}'이 선언하지 않은 키를 반환했습니다: {sorted(unknown)}"
        )
    return {**data, **output}


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

BLOCK_REGISTRY: dict[str, type[Block[Any]]] = {}

_BLOCK_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")


def register_block[B: type[Block[Any]]](cls: B) -> B:
    """블록 클래스를 BLOCK_REGISTRY에 등록하는 데코레이터.

    블록 모듈은 app/blocks/ 아래에 두면 app.blocks.load_blocks()가 자동으로 import한다.
    """
    for attr in ("name", "description", "config_schema"):
        if not hasattr(cls, attr):
            raise TypeError(f"{cls.__name__}에 '{attr}'이 없습니다.")
    if not _BLOCK_NAME_RE.match(cls.name):
        raise ValueError(f"블록 이름은 snake_case여야 합니다: {cls.name!r}")
    if not (isinstance(cls.config_schema, type) and issubclass(cls.config_schema, BaseModel)):
        raise TypeError(
            f"{cls.__name__}.config_schema는 Pydantic BaseModel 하위 클래스여야 합니다."
        )
    if not cls.description.strip():
        raise ValueError(f"{cls.__name__}.description이 비어 있습니다.")
    existing = BLOCK_REGISTRY.get(cls.name)
    if existing is not None and existing is not cls:
        raise ValueError(f"블록 이름이 중복됩니다: {cls.name!r}")
    BLOCK_REGISTRY[cls.name] = cls
    return cls


def get_block(name: str) -> Block[Any]:
    """이름으로 블록 인스턴스를 만든다. 없으면 KeyError."""
    try:
        return BLOCK_REGISTRY[name]()
    except KeyError:
        raise KeyError(f"등록되지 않은 블록입니다: {name!r}") from None


# ---------------------------------------------------------------------------
# AgentConfig
# ---------------------------------------------------------------------------

_DOW_NAME = r"(mon|tue|wed|thu|fri|sat|sun)"
_DOW_RE = re.compile(rf"^(\*(/\d+)?|{_DOW_NAME}(-{_DOW_NAME})?(,{_DOW_NAME}(-{_DOW_NAME})?)*)$")


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _drop_schema_default(schema: dict[str, Any]) -> None:
    schema.pop("default", None)


def _internal_field() -> Any:
    """트리거를 설정 문장에 보이지 않게 하는 표시(계획 재생성·데이터 변경 반응 등 내부 실행).

    실행에는 영향이 없다. 기본값 False는 저장할 때 빼서 기존 설정과 같은 JSON을 유지한다.
    응답에서 빠질 수 있어 JSON Schema에 default를 적지 않는다(앱 타입이 선택 필드가 되게).
    """
    return Field(
        default=False,
        exclude_if=lambda value: not value,
        description="true면 사용자가 정한 시각이 아닌 내부 실행이라 설정 문장에 보이지 않는다. "
        "적지 않으면 false.",
        json_schema_extra=_drop_schema_default,
    )


class ManualInputTrigger(_StrictModel):
    """사용자가 앱에서 직접 입력하면 실행. accepts는 받는 입력 종류(=data 키 이름)."""

    type: Literal["manual_input"] = "manual_input"
    accepts: list[ManualInputKind] = Field(
        default_factory=list, description="받는 입력 종류. 앱이 입력 화면을 고를 때 쓴다."
    )


class ScheduleTrigger(_StrictModel):
    """cron 예약 실행. 시간대는 Asia/Seoul 고정.

    cron은 5필드(분 시 일 월 요일). 요일은 숫자 대신 이름(mon,tue,...,sun)만 쓴다.
    (APScheduler 3의 from_crontab은 0=월요일이라 표준 crontab의 0=일요일과 달라서 혼동을 막는다.)
    """

    type: Literal["schedule"] = "schedule"
    cron: str = Field(description="5필드 cron. 예: '0 21 * * sun' = 매주 일요일 21:00")
    timezone: Literal["Asia/Seoul"] = "Asia/Seoul"
    internal: bool = _internal_field()

    @field_validator("cron")
    @classmethod
    def _validate_cron(cls, value: str) -> str:
        fields = value.split()
        if len(fields) != 5:
            raise ValueError("cron은 '분 시 일 월 요일' 5필드여야 합니다.")
        if not _DOW_RE.match(fields[4]):
            raise ValueError(
                "cron 요일 필드는 이름(mon..sun)이나 '*'만 씁니다. 예: 'sun', 'mon-fri'"
            )
        try:
            CronTrigger.from_crontab(value, timezone=SEOUL)
        except ValueError as exc:
            raise ValueError(f"잘못된 cron 식입니다: {exc}") from exc
        return value


DataEntity = Literal["transactions", "courses", "assignments", "category_rules"]


class DataChangedTrigger(_StrictModel):
    """해당 엔티티가 생성·수정·삭제되면 실행."""

    type: Literal["data_changed"] = "data_changed"
    entity: DataEntity
    internal: bool = _internal_field()


Trigger = Annotated[
    ManualInputTrigger | ScheduleTrigger | DataChangedTrigger, Field(discriminator="type")
]


class StepSpec(_StrictModel):
    block: str = Field(description="블록 이름(BLOCK_REGISTRY 키)")
    config: dict[str, Any] = Field(default_factory=dict, description="블록 config_schema 값")


class OutputSpec(StepSpec):
    """출력 블록.

    trigger가 없으면 steps가 끝난 뒤 같은 실행 안에서 이어서 실행된다(같은 data를 받는다).
    trigger(schedule)가 있으면 그 시각에 이 출력 블록만 따로 실행된다(data는 빈 dict로 시작).
    """

    trigger: ScheduleTrigger | None = None


COLLECTIONS_DESCRIPTION = (
    "기록 저장소 정의(app.records.spec). 에이전트를 만들거나 버전을 확정·롤백하면 "
    "Collection 행으로 동기화된다. 없으면 빈 목록"
)


class AgentConfig(_StrictModel):
    """에이전트 설정. AgentVersion.config_json에 model_dump(mode="json")으로 저장된다."""

    name: str = Field(min_length=1, max_length=100)
    triggers: list[Trigger] = Field(default_factory=list)
    steps: list[StepSpec] = Field(default_factory=list)
    outputs: list[OutputSpec] = Field(default_factory=list)
    collections: list[CollectionSpec] = Field(
        default_factory=list, max_length=20, description=COLLECTIONS_DESCRIPTION
    )

    @field_validator("collections")
    @classmethod
    def _unique_collections(cls, value: list[CollectionSpec]) -> list[CollectionSpec]:
        check_unique_collection_keys(value)
        return value


class AgentConfigError(ValueError):
    """AgentConfig 검증 실패. errors는 사람이 읽는 한국어 메시지 목록."""

    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors))
        self.errors = errors


def validate_agent_config(
    raw: Mapping[str, Any] | AgentConfig,
    *,
    require_registered: bool = True,
    previous_collections: Iterable[CollectionSpec | Mapping[str, Any]] | None = None,
) -> AgentConfig:
    """AgentConfig를 검증한다.

    Args:
        raw: JSON dict 또는 AgentConfig.
        require_registered: True(기본)면 모든 블록이 BLOCK_REGISTRY에 있어야 하고,
            각 config를 블록의 config_schema로 검증한다. 저장·실행 전에는 항상 True.
            False면 구조만 검증한다(블록이 아직 구현되지 않은 템플릿 테스트용).
        previous_collections: 주면 기존 컬렉션 스키마(숨긴 필드 포함) 대비 타입 변경을 검사한다.
            기존 기록과 호환되지 않는 변경(text→number 등)은 한국어 이유와 함께 거부한다.
            편집기는 확정·롤백 전에 DB에 저장된 스키마를 넘긴다.

    Raises:
        AgentConfigError: 검증 실패.
    """
    try:
        config = raw if isinstance(raw, AgentConfig) else AgentConfig.model_validate(dict(raw))
    except ValueError as exc:
        raise AgentConfigError([str(exc)]) from exc

    if previous_collections is not None:
        transition_errors = check_collection_transition(previous_collections, config.collections)
        if transition_errors:
            raise AgentConfigError(transition_errors)

    if not require_registered:
        return config

    errors: list[str] = []
    for section, specs in (("steps", config.steps), ("outputs", config.outputs)):
        for index, spec in enumerate(specs):
            block_cls = BLOCK_REGISTRY.get(spec.block)
            if block_cls is None:
                errors.append(f"{section}[{index}]: 등록되지 않은 블록 '{spec.block}'")
                continue
            try:
                block_cls.config_schema.model_validate(spec.config)
            except ValueError as exc:
                errors.append(f"{section}[{index}] ({spec.block}) config 오류: {exc}")
    if errors:
        raise AgentConfigError(errors)
    return config


def _step_model(block_cls: type[Block[Any]], *, output: bool) -> type[BaseModel]:
    fields: dict[str, Any] = {
        "block": (Literal[block_cls.name], Field(description=block_cls.description)),  # type: ignore[valid-type]
        "config": (block_cls.config_schema, Field(default_factory=block_cls.config_schema)),
    }
    if output:
        fields["trigger"] = (ScheduleTrigger | None, None)
    prefix = "Output" if output else "Step"
    model_name = f"{prefix}_{block_cls.name}"
    model: type[BaseModel] = create_model(
        model_name, __config__=ConfigDict(extra="forbid"), **fields
    )
    return model


def build_agent_config_json_schema(
    registry: Mapping[str, type[Block[Any]]] | None = None,
) -> dict[str, Any]:
    """레지스트리 블록들의 config_schema를 합친 AgentConfig 전체 JSON Schema.

    steps[]/outputs[]의 각 항목은 block 값(const)으로 구분되는 oneOf가 된다.
    설정 편집기(W2)가 LLM 구조화 출력 스키마와 프롬프트로 쓴다.
    블록이 하나도 없으면 구조만 있는 기본 AgentConfig 스키마를 돌려준다.
    """
    registry = BLOCK_REGISTRY if registry is None else registry
    if not registry:
        return AgentConfig.model_json_schema()

    blocks = [registry[name] for name in sorted(registry)]
    step_union: Any = Union[tuple(_step_model(b, output=False) for b in blocks)]  # noqa: UP007
    output_union: Any = Union[tuple(_step_model(b, output=True) for b in blocks)]  # noqa: UP007

    full_model = create_model(
        "AgentConfig",
        __config__=ConfigDict(extra="forbid"),
        name=(str, Field(min_length=1, max_length=100)),
        triggers=(list[Trigger], Field(default_factory=list)),
        steps=(
            list[Annotated[step_union, Field(discriminator="block")]],
            Field(default_factory=list),
        ),
        outputs=(
            list[Annotated[output_union, Field(discriminator="block")]],
            Field(default_factory=list),
        ),
        collections=(
            list[CollectionSpec],
            Field(default_factory=list, max_length=20, description=COLLECTIONS_DESCRIPTION),
        ),
    )
    schema: dict[str, Any] = TypeAdapter(full_model).json_schema()
    return schema
