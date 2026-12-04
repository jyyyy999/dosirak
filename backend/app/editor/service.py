"""설정 편집기 서비스: 에이전트 생성, 수정안(propose) → 확정(confirm), 버전 목록, 롤백.

설정 변경 순서(AGENTS.md): 수정안 → diff 미리보기 → 사용자 확인 → 새 버전 저장. 롤백도 새 버전이다.
LLM은 수정안(JSON Patch) 생성에만 쓰고, 검증·diff 요약·저장은 모두 코드가 한다.
"""

import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.blocks.generic.digest_report import DigestConfig
from app.blocks.generic.reporting import check_sum_field
from app.blocks.generic.threshold_alert import ThresholdConfig
from app.blocks.reminder.record_reminder import (
    ReminderConfig,
    reminder_configs,
    resolve_collection,
    sync_collection_reminders,
    sync_record,
)
from app.db import utcnow
from app.editor.jsonpatch import JsonPatchError, apply_patch
from app.editor.prompt import build_edit_messages, build_retry_messages
from app.editor.proposals import ProposalExpiredError, ProposalNotFoundError, ProposalStore
from app.editor.scheduling import reschedule_agent
from app.editor.schemas import EditProposal, LLMEditResponse, LLMPatchOperation
from app.editor.summary import summarize_config_diff
from app.engine.block import (
    BLOCK_REGISTRY,
    AgentConfig,
    AgentConfigError,
    Block,
    CallLLMFn,
    validate_agent_config,
)
from app.engine.periods import active_at, periods_for
from app.lunchboxes import default_box, lock_owner
from app.models import Agent, AgentVersion, Collection, FeatureRequest, Lunchbox, NotificationPlan
from app.records.service import (
    load_spec,
    record_query,
    shared_collections,
    stored_specs,
    sync_collections,
)
from app.records.spec import CollectionSpec
from app.schemas.agents import AgentCreate, AgentDetail
from app.templates import load_template

logger = logging.getLogger(__name__)

EDITOR_BLOCK = "editor"  # LLMUsage.block
# 편집기 LLM에 보여주지 않고, 새로 추가하지도 못하게 하는 블록(예시·테스트용).
EDITOR_EXCLUDED_BLOCKS = frozenset({"echo"})
# 패치 적용·설정 검증이 실패하면 오류를 붙여 1회 재요청한다.
EDIT_ATTEMPTS = 2
_MAX_FEATURE_REQUEST_CHARS = 1000


class EditorError(Exception):
    """HTTP 상태 코드와 사용자에게 보여줄 detail을 가진 편집기 오류.

    라우터가 HTTPException으로 바꾼다.
    """

    def __init__(self, status_code: int, detail: Any) -> None:
        super().__init__(str(detail))
        self.status_code = status_code
        self.detail = detail


@dataclass(frozen=True)
class EditorLLMContext:
    """call_llm 사용량 기록용 컨텍스트(LLMContext 프로토콜)."""

    user_id: int
    agent_id: int | None
    db: Session


def editor_registry() -> dict[str, type[Block[Any]]]:
    return {name: cls for name, cls in BLOCK_REGISTRY.items() if name not in EDITOR_EXCLUDED_BLOCKS}


# ---------------------------------------------------------------------------
# 공통
# ---------------------------------------------------------------------------


def _get_agent(db: Session, *, user_id: int, agent_id: int) -> Agent:
    agent = db.scalar(select(Agent).where(Agent.id == agent_id, Agent.user_id == user_id))
    if agent is None:
        raise EditorError(404, "에이전트를 찾을 수 없습니다.")
    return agent


def _current_version(db: Session, agent: Agent) -> AgentVersion:
    version = None
    if agent.current_version_id is not None:
        version = db.scalar(
            select(AgentVersion).where(
                AgentVersion.id == agent.current_version_id, AgentVersion.agent_id == agent.id
            )
        )
    if version is None:
        raise EditorError(409, "에이전트에 현재 버전이 없습니다.")
    return version


def _append_version(
    db: Session, agent: Agent, config: AgentConfig, change_summary: str
) -> AgentVersion:
    latest = db.scalar(
        select(func.max(AgentVersion.version)).where(AgentVersion.agent_id == agent.id)
    )
    version = AgentVersion(
        agent_id=agent.id,
        version=(latest or 0) + 1,
        config_json=config.model_dump(mode="json"),
        change_summary=change_summary,
    )
    db.add(version)
    db.flush()
    agent.current_version_id = version.id
    agent.name = config.name
    return version


def _commit_version(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError:
        # (agent_id, version) 유니크 충돌 = 다른 요청이 먼저 새 버전을 저장했다.
        db.rollback()
        raise EditorError(409, "다른 변경이 먼저 저장되었습니다. 다시 시도해 주세요.") from None


def shared_specs(
    db: Session, *, user_id: int, exclude_agent_id: int | None = None
) -> dict[str, CollectionSpec]:
    """반찬이 재사용할 수 있는 냉장고 컬렉션 스키마(key → 스키마)."""
    return {
        key: load_spec(row)
        for key, row in shared_collections(
            db, user_id=user_id, exclude_agent_id=exclude_agent_id
        ).items()
    }


def _validate_new_config(
    raw: Mapping[str, Any],
    previous_collections: list[CollectionSpec] | None = None,
    shared: Mapping[str, CollectionSpec] | None = None,
) -> AgentConfig:
    """shared: 설정에 없지만 냉장고에서 재사용할 수 있는 컬렉션(자기 컬렉션이 우선)."""
    config = validate_agent_config(raw, previous_collections=previous_collections)
    available = {**(shared or {}), **{c.key: c for c in config.collections}}
    for spec in [*config.steps, *config.outputs]:
        try:
            options = BLOCK_REGISTRY[spec.block].config_schema.model_validate(
                spec.config, strict=True
            )
            if isinstance(options, ThresholdConfig | DigestConfig):
                target = available.get(options.collection)
                if target is None:
                    raise ValueError("집계할 냉장고가 없습니다.")
                check_sum_field(target, options.sum_field)
            if isinstance(options, ReminderConfig):
                target = available.get(options.collection)
                if target is None:
                    raise ValueError("알림 대상 컬렉션이 없습니다.")
                options.check_fields(target)
        except ValueError as exc:
            raise AgentConfigError([f"{spec.block}: {exc}"]) from exc
    return config


def _config_error(message: str, exc: AgentConfigError) -> EditorError:
    return EditorError(422, {"message": message, "errors": exc.errors})


def _previous_collections(
    db: Session, agent: Agent, current: Mapping[str, Any]
) -> list[CollectionSpec]:
    """타입 변경 검사 기준: DB에 저장된 컬렉션 스키마(숨긴 필드·보관 포함) + 현재 설정."""
    try:
        fallback = AgentConfig.model_validate(dict(current)).collections
    except ValueError:
        fallback = []
    return stored_specs(db, user_id=agent.user_id, agent_id=agent.id, fallback=fallback)


def _sync(db: Session, agent: Agent, config: AgentConfig) -> None:
    sync_collections(db, user_id=agent.user_id, agent_id=agent.id, collections=config.collections)
    old_plan = db.scalar(
        select(NotificationPlan.id)
        .where(
            NotificationPlan.user_id == agent.user_id,
            NotificationPlan.agent_id == agent.id,
            NotificationPlan.plan_id.startswith("record:"),
        )
        .limit(1)
    )
    own_keys = {c.key for c in config.collections}
    now = utcnow()
    periods = periods_for(config.model_dump())
    if periods:
        plans = db.scalars(
            select(NotificationPlan).where(
                NotificationPlan.user_id == agent.user_id,
                NotificationPlan.agent_id == agent.id,
                NotificationPlan.fire_at >= now,
                ~NotificationPlan.plan_id.startswith("record:"),
            )
        )
        for plan in plans:
            if not active_at(periods, plan.fire_at):
                db.delete(plan)
    # 냉장고에서 빌려 쓰는 컬렉션의 계속 알림도 이 설정 기준으로 다시 계획한다.
    for key in sorted(
        {
            str(step.config.get("collection"))
            for step in [*config.steps, *config.outputs]
            if step.block == "record_reminder" and step.config.get("collection") not in own_keys
        }
    ):
        shared = resolve_collection(db, user_id=agent.user_id, agent_id=agent.id, key=key)
        if shared is not None:
            sync_collection_reminders(db, shared, now)
    if old_plan is None and all(
        step.block != "record_reminder" for step in [*config.steps, *config.outputs]
    ):
        return
    for collection in db.scalars(
        select(Collection).where(
            Collection.user_id == agent.user_id, Collection.agent_id == agent.id
        )
    ):
        configs = reminder_configs(db, collection)
        for row in db.scalars(
            record_query(user_id=agent.user_id, collection_id=collection.id).with_for_update()
        ):
            sync_record(db, collection, row, now, configs)


# ---------------------------------------------------------------------------
# 에이전트 생성
# ---------------------------------------------------------------------------


async def create_agent(db: Session, *, user_id: int, body: AgentCreate) -> AgentDetail:
    """템플릿 또는 설정으로 에이전트와 버전 1을 만든다(strict 검증)."""
    if body.template_key is not None:
        try:
            raw = load_template(body.template_key)
        except KeyError:
            raise EditorError(422, f"없는 템플릿입니다: {body.template_key}") from None
        change_summary = f"레시피에서 만듦: {raw.get('name', body.template_key)}"
    else:
        assert body.config is not None  # AgentCreate가 둘 중 하나만 오도록 검증한다.
        raw = body.config.model_dump(mode="json")
        change_summary = "새로 만듦"
    if body.name:
        raw["name"] = body.name
    try:
        config = _validate_new_config(raw, shared=shared_specs(db, user_id=user_id))
    except AgentConfigError as exc:
        raise _config_error("설정 검증에 실패했습니다.", exc) from None

    lock_owner(db, user_id)
    box = default_box(db, user_id)
    if body.lunchbox_id is not None:
        box = db.scalar(
            select(Lunchbox).where(Lunchbox.user_id == user_id, Lunchbox.id == body.lunchbox_id)
        )
        if box is None:
            raise EditorError(404, "도시락을 찾을 수 없습니다.")
    agent = Agent(
        lunchbox_id=box.id, user_id=user_id, name=config.name, template_key=body.template_key
    )
    db.add(agent)
    db.flush()
    version = _append_version(db, agent, config, change_summary)
    _sync(db, agent, config)
    db.commit()
    await reschedule_agent(agent.id)
    return AgentDetail(
        id=agent.id,
        lunchbox_id=box.id,
        name=agent.name,
        template_key=agent.template_key,
        current_version_id=agent.current_version_id,
        enabled=agent.enabled,
        created_at=agent.created_at,
        current_version=version.version,
        config=config,
    )


# ---------------------------------------------------------------------------
# 수정안
# ---------------------------------------------------------------------------


def to_rfc6902(operations: list[LLMPatchOperation]) -> list[dict[str, Any]]:
    """LLM 출력(value는 JSON 문자열)을 RFC 6902 연산 목록으로 바꾼다."""
    patch: list[dict[str, Any]] = []
    for index, operation in enumerate(operations):
        item: dict[str, Any] = {"op": operation.op, "path": operation.path}
        if operation.op in ("move", "copy"):
            if operation.from_path is None:
                raise JsonPatchError(f"patch[{index}]: {operation.op}에는 from_path가 필요합니다.")
            item["from"] = operation.from_path
        if operation.op in ("add", "replace", "test"):
            if operation.value_json is None:
                raise JsonPatchError(f"patch[{index}]: {operation.op}에는 value_json이 필요합니다.")
            try:
                item["value"] = json.loads(operation.value_json)
            except json.JSONDecodeError as exc:
                raise JsonPatchError(
                    f"patch[{index}]: value_json이 올바른 JSON이 아닙니다({exc.msg})."
                ) from None
        patch.append(item)
    return patch


def validate_edit(
    base: Mapping[str, Any],
    new_raw: Any,
    registry: Mapping[str, type[Block[Any]]],
    previous_collections: list[CollectionSpec] | None = None,
    shared: Mapping[str, CollectionSpec] | None = None,
) -> AgentConfig:
    """패치 결과를 strict 검증한다. 편집기 블록 목록에 없는 블록을 새로 넣는 것도 막는다.

    previous_collections를 주면 컬렉션 필드의 호환되지 않는 타입 변경도 거부한다.
    """
    if not isinstance(new_raw, dict):
        raise AgentConfigError(["패치 결과가 JSON 객체가 아닙니다."])
    config = _validate_new_config(new_raw, previous_collections, shared)
    base_blocks = {
        str(spec.get("block"))
        for section in ("steps", "outputs")
        for spec in base.get(section, [])
        if isinstance(spec, Mapping)
    }
    errors = [
        f"편집기에서 추가할 수 없는 블록입니다: '{spec.block}'"
        for spec in [*config.steps, *config.outputs]
        if spec.block not in registry and spec.block not in base_blocks
    ]
    if errors:
        raise AgentConfigError(errors)
    return config


def _clean_unsupported(items: list[str]) -> list[str]:
    seen: list[str] = []
    for item in items:
        text = item.strip()
        if text and text not in seen:
            seen.append(text)
    return seen


async def propose_edit(
    db: Session,
    *,
    user_id: int,
    agent_id: int,
    message: str,
    llm_fn: CallLLMFn,
    store: ProposalStore,
) -> EditProposal:
    """자연어 요청 → JSON Patch → 적용·검증 → diff 요약. 수정안은 store에 30분 보관한다."""
    agent = _get_agent(db, user_id=user_id, agent_id=agent_id)
    version = _current_version(db, agent)
    current: dict[str, Any] = version.config_json
    registry = editor_registry()
    previous_collections = _previous_collections(db, agent, current)
    base_messages = build_edit_messages(current, message, registry)
    ctx = EditorLLMContext(user_id=user_id, agent_id=agent.id, db=db)

    messages = base_messages
    errors: list[str] = []
    accepted: tuple[LLMEditResponse, list[dict[str, Any]], AgentConfig] | None = None
    try:
        for _attempt in range(EDIT_ATTEMPTS):
            response: LLMEditResponse = await llm_fn(
                ctx, EDITOR_BLOCK, messages, "smart", LLMEditResponse
            )
            try:
                patch = to_rfc6902(response.patch)
                new_config = validate_edit(
                    current,
                    apply_patch(current, patch),
                    registry,
                    previous_collections,
                    shared_specs(db, user_id=user_id, exclude_agent_id=agent.id),
                )
            except (JsonPatchError, AgentConfigError) as exc:
                errors = exc.errors if isinstance(exc, AgentConfigError) else [str(exc)]
                logger.info("편집기 수정안 검증 실패(agent_id=%s): %s", agent.id, errors)
                messages = build_retry_messages(base_messages, response.model_dump_json(), errors)
                continue
            accepted = (response, patch, new_config)
            break
    finally:
        # call_llm이 남긴 LLMUsage는 수정안 실패·LLM 장애와 관계없이 저장한다.
        db.commit()

    if accepted is None:
        detail = "요청을 설정 변경으로 바꾸지 못했습니다. 다르게 말해 주세요."
        raise EditorError(422, {"message": detail, "errors": errors})

    response, patch, new_config = accepted
    new_dump = new_config.model_dump(mode="json")
    diff_summary = summarize_config_diff(current, new_dump)
    unsupported = _clean_unsupported(response.unsupported)
    for item in unsupported:
        db.add(
            FeatureRequest(
                user_id=user_id,
                agent_id=agent.id,
                message=f"{item}\n원문 요청: {message}"[:_MAX_FEATURE_REQUEST_CHARS],
            )
        )
    db.commit()

    stored = None
    if diff_summary:
        stored = store.add(
            user_id=user_id,
            agent_id=agent.id,
            base_version_id=version.id,
            patch=patch,
            new_config=new_dump,
            diff_summary=diff_summary,
            message=message,
        )
    return EditProposal(
        proposal_id=stored.id if stored else None,
        base_version_id=version.id,
        base_version=version.version,
        patch=patch,
        new_config=new_config,
        diff_summary=diff_summary,
        unsupported=unsupported,
        expires_at=stored.expires_at if stored else None,
    )


async def confirm_edit(
    db: Session, *, user_id: int, agent_id: int, proposal_id: str, store: ProposalStore
) -> AgentVersion:
    """수정안을 새 버전으로 저장하고 현재 버전으로 지정한 뒤 예약 실행을 다시 등록한다."""
    agent = _get_agent(db, user_id=user_id, agent_id=agent_id)
    try:
        proposal = store.get(proposal_id, user_id=user_id, agent_id=agent.id)
    except ProposalNotFoundError:
        raise EditorError(404, "수정안을 찾을 수 없습니다. 다시 요청해 주세요.") from None
    except ProposalExpiredError:
        raise EditorError(410, "수정안이 만료되었습니다(30분). 다시 요청해 주세요.") from None

    if agent.current_version_id != proposal.base_version_id:
        store.discard(proposal.id)
        raise EditorError(
            409, "수정안을 만든 뒤 설정이 바뀌었습니다. 현재 설정으로 다시 요청해 주세요."
        )
    current = _current_version(db, agent)
    try:
        config = _validate_new_config(
            proposal.new_config,
            _previous_collections(db, agent, current.config_json),
            shared_specs(db, user_id=user_id, exclude_agent_id=agent.id),
        )
    except AgentConfigError as exc:
        store.discard(proposal.id)
        raise _config_error("수정안이 현재 블록 구성으로 검증되지 않습니다.", exc) from None

    version = _append_version(db, agent, config, "\n".join(proposal.diff_summary))
    _sync(db, agent, config)
    _commit_version(db)
    store.discard(proposal.id)
    await reschedule_agent(agent.id)
    return version


# ---------------------------------------------------------------------------
# 버전·롤백
# ---------------------------------------------------------------------------


def list_versions(db: Session, *, user_id: int, agent_id: int) -> list[AgentVersion]:
    agent = _get_agent(db, user_id=user_id, agent_id=agent_id)
    return list(
        db.scalars(
            select(AgentVersion)
            .where(AgentVersion.agent_id == agent.id)
            .order_by(AgentVersion.version.desc())
        )
    )


async def rollback_to(db: Session, *, user_id: int, agent_id: int, version: int) -> AgentVersion:
    """대상 버전 설정을 복사한 새 버전을 만들어 현재 버전으로 지정한다."""
    agent = _get_agent(db, user_id=user_id, agent_id=agent_id)
    current = _current_version(db, agent)
    target = db.scalar(
        select(AgentVersion).where(
            AgentVersion.agent_id == agent.id, AgentVersion.version == version
        )
    )
    if target is None:
        raise EditorError(404, f"v{version} 버전이 없습니다.")
    if target.id == current.id:
        raise EditorError(400, "이미 현재 버전입니다.")
    try:
        config = validate_agent_config(
            target.config_json,
            previous_collections=_previous_collections(db, agent, current.config_json),
        )
    except AgentConfigError as exc:
        raise _config_error(
            f"v{version} 설정이 현재 블록 구성·기록 스키마로 검증되지 않아 되돌릴 수 없습니다.", exc
        ) from None

    lines = summarize_config_diff(current.config_json, config)
    new_version = _append_version(
        db, agent, config, "\n".join([f"v{version} 설정으로 되돌림", *lines])
    )
    _sync(db, agent, config)
    _commit_version(db)
    await reschedule_agent(agent.id)
    return new_version
