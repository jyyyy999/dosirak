"""말로 반찬 만들기 서비스.

순서(AGENTS.md): 제안 → 미리보기(카드) → 사용자 확인 → 반찬 v1 저장.
LLM은 설정 제안에만 쓰고, 검증·카드 요약·저장은 모두 코드가 한다.
"""

import json
import logging
from collections.abc import Iterator, Mapping
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.catalog import CATALOG
from app.compose.cards import (
    INPUT_PIPELINE,
    CollectionLabels,
    FieldLabel,
    card_summary,
    input_summary,
)
from app.compose.prompt import build_compose_messages, build_retry_messages
from app.compose.schemas import (
    CollectionBrief,
    ComposeCard,
    ComposeConfirmRequest,
    ComposeProposal,
    ComposeRequest,
    LLMComposeResponse,
    LunchboxChoice,
)
from app.compose.store import (
    ComposeAlreadyConfirmed,
    ComposeExpired,
    ComposeNotFound,
    ComposeStore,
    StoredCompose,
)
from app.db import utcnow
from app.editor.direct import Issue, Preview, step_issues
from app.editor.scheduling import reschedule_agent
from app.editor.service import (
    EditorError,
    EditorLLMContext,
    _append_version,
    _clean_unsupported,
    _sync,
    _validate_new_config,
    editor_registry,
    shared_specs,
)
from app.editor.summary import summarize_config_diff
from app.engine.block import AgentConfig, AgentConfigError, CallLLMFn
from app.lunchboxes import default_box, lock_owner
from app.models import Agent, FeatureRequest, Lunchbox
from app.records.service import shared_collections
from app.records.spec import CollectionSpec
from app.routers.blocks import block_metadata
from app.schemas.agents import AgentDetail

logger = logging.getLogger(__name__)

COMPOSER_BLOCK = "composer"  # LLMUsage.block
COMPOSE_ATTEMPTS = 2  # 검증 실패 시 오류를 붙여 1회 재요청
_MAX_FEATURE_REQUEST_CHARS = 1000


# ---------------------------------------------------------------------------
# 검증
# ---------------------------------------------------------------------------


def referenced_collections(value: Any) -> Iterator[str]:
    """재료 config 안의 모든 collection 참조(조건의 다른 기록 참조, 알림 버튼 기록 포함)."""
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "collection" and isinstance(item, str):
                yield item
            else:
                yield from referenced_collections(item)
    elif isinstance(value, list):
        for item in value:
            yield from referenced_collections(item)


def inspect(
    raw: Mapping[str, Any], fridge: Mapping[str, CollectionSpec]
) -> tuple[AgentConfig | None, list[Issue]]:
    """새 반찬 설정 검사: AgentConfig·재료 config(strict)·단계 입력 키·field_refs·냉장고 참조."""
    try:
        config = AgentConfig.model_validate(dict(raw))
    except ValidationError as exc:
        return None, [Issue(step_index=None, path="", message=f"설정 형식 오류: {exc}")]
    issues: list[Issue] = []
    registry = editor_registry()
    for section, specs in (("steps", config.steps), ("outputs", config.outputs)):
        for i, spec in enumerate(specs):
            if spec.block not in registry:
                issues.append(
                    Issue(
                        step_index=i,
                        path=f"{section}[{i}].block",
                        message=f"쓸 수 없는 재료입니다: '{spec.block}'",
                    )
                )
    for spec in config.collections:
        if spec.key in fridge:
            issues.append(
                Issue(
                    step_index=None,
                    path="collections",
                    message=(
                        f"냉장고에 이미 있는 기록 '{spec.key}'은 새로 만들지 말고 "
                        "collections에서 빼고 재사용하세요."
                    ),
                )
            )
    if issues:
        return None, issues
    try:
        _validate_new_config(config.model_dump(mode="json"), shared=fridge)
    except AgentConfigError as exc:
        return None, [Issue(step_index=None, path="", message=e) for e in exc.errors]
    issues = step_issues(config, {**fridge, **{c.key: c for c in config.collections}})
    return (None if issues else config), issues


def _as_lines(issues: list[Issue]) -> list[str]:
    return [f"{i.path}: {i.message}" if i.path else i.message for i in issues]


# ---------------------------------------------------------------------------
# 미리보기
# ---------------------------------------------------------------------------


def _labels(specs: list[CollectionSpec]) -> list[CollectionLabels]:
    return [
        CollectionLabels(
            key=s.key,
            name=s.name,
            fields=[FieldLabel(key=f.key, label=f.label) for f in s.fields if not f.hidden],
            summaries=s.display.summaries,
        )
        for s in specs
    ]


def build_cards(config: AgentConfig, collections: list[CollectionSpec]) -> list[ComposeCard]:
    labels = _labels(collections)
    cards: list[ComposeCard] = []
    record_source = None
    for section, specs in (("steps", config.steps), ("outputs", config.outputs)):
        items: list[ComposeCard] = []
        for spec in specs:
            meta = block_metadata(spec.block) if spec.block in CATALOG else None
            trigger = getattr(spec, "trigger", None)
            items.append(
                ComposeCard(
                    section=section,  # type: ignore[arg-type]
                    block=spec.block,
                    category=meta.category if meta else "",
                    icon=meta.icon if meta else "",
                    display_name=meta.display_name if meta else spec.block,
                    summary=card_summary(
                        spec.config,
                        meta,
                        labels,
                        block=spec.block,
                        record_source=record_source if not trigger else None,
                        cron=trigger.cron if trigger else None,
                    ),
                )
            )
            if spec.block == "llm_extract" and not trigger:
                record_source = spec.config.get("collection")
        index = 0
        while index < len(items):
            batch = specs[index : index + len(INPUT_PIPELINE)]
            if tuple(s.block for s in batch) == INPUT_PIPELINE and not any(
                getattr(s, "trigger", None) for s in batch
            ):
                end = index + len(INPUT_PIPELINE)
                cards.append(
                    items[index].model_copy(
                        update={
                            "display_name": "기록 입력",
                            "icon": "microphone",
                            "summary": input_summary(batch[1].config.get("collection"), labels),
                            "ingredients": items[index:end],
                        }
                    )
                )
                index = end
            else:
                cards.append(items[index])
                index += 1
    return cards


def _brief(spec: CollectionSpec, collection_id: int | None = None) -> CollectionBrief:
    return CollectionBrief(
        key=spec.key,
        name=spec.name,
        fields=[f.label for f in spec.fields if not f.hidden],
        collection_id=collection_id,
    )


def _reused_keys(config: AgentConfig, declared: list[str], fridge: Mapping[str, Any]) -> list[str]:
    own = {c.key for c in config.collections}
    used = set(referenced_collections([s.config for s in [*config.steps, *config.outputs]]))
    return sorted(k for k in used | set(declared) if k in fridge and k not in own)


# ---------------------------------------------------------------------------
# 제안
# ---------------------------------------------------------------------------


def _boxes(db: Session, user_id: int) -> list[tuple[int, str]]:
    return [
        (row.id, row.name)
        for row in db.execute(
            select(Lunchbox.id, Lunchbox.name)
            .where(Lunchbox.user_id == user_id)
            .order_by(Lunchbox.position, Lunchbox.id)
        )
    ]


def _check_response(
    response: LLMComposeResponse, fridge: Mapping[str, CollectionSpec]
) -> tuple[AgentConfig | None, list[str]]:
    try:
        raw = json.loads(response.config_json)
    except json.JSONDecodeError as exc:
        return None, [f"config_json이 올바른 JSON이 아닙니다({exc.msg})."]
    if not isinstance(raw, dict):
        return None, ["config_json이 JSON 객체가 아닙니다."]
    if response.name.strip():
        raw["name"] = response.name.strip()[:100]
    unknown = [k for k in response.reused_collections if k not in fridge]
    if unknown:
        return None, [f"냉장고에 없는 기록 key입니다: {', '.join(unknown)}"]
    config, issues = inspect(raw, fridge)
    if config is None:
        return None, _as_lines(issues)
    if not config.steps and not config.outputs and not _clean_unsupported(response.unsupported):
        return None, ["재료가 하나도 없습니다. 할 수 없는 요청이면 unsupported에 적으세요."]
    return config, []


async def propose(
    db: Session,
    *,
    user_id: int,
    body: ComposeRequest,
    llm_fn: CallLLMFn,
    store: ComposeStore,
) -> ComposeProposal:
    boxes = _boxes(db, user_id)
    fixed = None
    if body.lunchbox_id is not None:
        fixed = next((b for b in boxes if b[0] == body.lunchbox_id), None)
        if fixed is None:
            raise EditorError(404, "도시락을 찾을 수 없습니다.")
    fridge = shared_specs(db, user_id=user_id)
    base_messages = build_compose_messages(
        message=body.message,
        block_names=[n for n in editor_registry() if n in CATALOG],
        fridge=fridge,
        lunchboxes=boxes,
        fixed_lunchbox=fixed,
        now=utcnow(),
    )
    ctx = EditorLLMContext(user_id=user_id, agent_id=None, db=db)
    messages = base_messages
    errors: list[str] = []
    accepted: tuple[LLMComposeResponse, AgentConfig] | None = None
    try:
        for _attempt in range(COMPOSE_ATTEMPTS):
            response: LLMComposeResponse = await llm_fn(
                ctx, COMPOSER_BLOCK, messages, "smart", LLMComposeResponse
            )
            config, errors = _check_response(response, fridge)
            if config is None:
                logger.info("반찬 제안 검증 실패(user_id=%s): %s", user_id, errors)
                messages = build_retry_messages(base_messages, response.model_dump_json(), errors)
                continue
            accepted = (response, config)
            break
    finally:
        # call_llm이 남긴 LLMUsage는 제안 실패·LLM 장애와 관계없이 저장한다.
        db.commit()

    if accepted is None:
        raise EditorError(
            422,
            {"message": "요청을 반찬으로 만들지 못했어요. 다르게 말해 주세요.", "errors": errors},
        )
    response, config = accepted
    unsupported = _clean_unsupported(response.unsupported)
    for item in unsupported:
        db.add(
            FeatureRequest(
                user_id=user_id,
                agent_id=None,
                message=f"{item}\n원문 요청: {body.message}"[:_MAX_FEATURE_REQUEST_CHARS],
            )
        )
    db.commit()

    if fixed is not None:
        box = LunchboxChoice(id=fixed[0], name=fixed[1], is_new=False)
    elif (chosen := next((b for b in boxes if b[0] == response.lunchbox_id), None)) is not None:
        box = LunchboxChoice(id=chosen[0], name=chosen[1], is_new=False)
    elif response.new_lunchbox_name and response.new_lunchbox_name.strip():
        box = LunchboxChoice(id=None, name=response.new_lunchbox_name.strip()[:100], is_new=True)
    elif boxes:
        box = LunchboxChoice(id=boxes[0][0], name=boxes[0][1], is_new=False)
    else:
        # 도시락이 하나도 없으면 확정할 때 기본 도시락을 만든다.
        box = LunchboxChoice(id=None, name="기본 도시락", is_new=False)

    reused = _reused_keys(config, response.reused_collections, fridge)
    rows = shared_collections(db, user_id=user_id)
    stored = None
    if config.steps or config.outputs:
        stored = store.add(
            user_id=user_id,
            message=body.message,
            config=config.model_dump(mode="json"),
            lunchbox_id=box.id,
            new_lunchbox_name=box.name if box.is_new else None,
        )
    return ComposeProposal(
        proposal_id=stored.id if stored else None,
        expires_at=stored.expires_at if stored else None,
        name=config.name,
        lunchbox=box,
        config=config,
        cards=build_cards(config, [*config.collections, *(fridge[k] for k in reused)]),
        new_collections=[_brief(c) for c in config.collections],
        reused_collections=[_brief(fridge[k], rows[k].id) for k in reused],
        unsupported=unsupported,
    )


# ---------------------------------------------------------------------------
# 초안 검사·확정
# ---------------------------------------------------------------------------


def _stored(store: ComposeStore, proposal_id: str, user_id: int, *, claim: bool) -> StoredCompose:
    try:
        if claim:
            return store.claim(proposal_id, user_id=user_id)
        return store.get(proposal_id, user_id=user_id)
    except ComposeNotFound:
        raise EditorError(404, "제안을 찾을 수 없어요. 다시 말해 주세요.") from None
    except ComposeExpired:
        raise EditorError(410, "제안이 만료됐어요(30분). 다시 말해 주세요.") from None
    except ComposeAlreadyConfirmed:
        raise EditorError(409, "이미 담은 반찬이에요.") from None


def validate_draft(
    db: Session, *, user_id: int, proposal_id: str, raw: dict[str, Any], store: ComposeStore
) -> Preview:
    item = _stored(store, proposal_id, user_id, claim=False)
    config, issues = inspect(raw, shared_specs(db, user_id=user_id))
    if config is None:
        return Preview(ok=False, errors=issues, diff_summary=[])
    return Preview(ok=True, errors=[], diff_summary=summarize_config_diff(item.config, config))


def _new_box(db: Session, user_id: int, name: str) -> Lunchbox:
    default_box(db, user_id)
    last = db.scalar(select(func.max(Lunchbox.position)).where(Lunchbox.user_id == user_id))
    box = Lunchbox(user_id=user_id, name=name, position=(last or 0) + 1)
    db.add(box)
    db.flush()
    return box


def _owned_box(db: Session, user_id: int, box_id: int) -> Lunchbox | None:
    return db.scalar(select(Lunchbox).where(Lunchbox.user_id == user_id, Lunchbox.id == box_id))


def _choose_box(
    db: Session, user_id: int, body: ComposeConfirmRequest, item: StoredCompose
) -> Lunchbox:
    if body.lunchbox_id is not None:
        box = _owned_box(db, user_id, body.lunchbox_id)
        if box is None:
            raise EditorError(404, "도시락을 찾을 수 없습니다.")
        return box
    if body.new_lunchbox_name:
        return _new_box(db, user_id, body.new_lunchbox_name.strip())
    if item.lunchbox_id is not None:
        return _owned_box(db, user_id, item.lunchbox_id) or default_box(db, user_id)
    if item.new_lunchbox_name:
        return _new_box(db, user_id, item.new_lunchbox_name)
    return default_box(db, user_id)


async def confirm(
    db: Session, *, user_id: int, body: ComposeConfirmRequest, store: ComposeStore
) -> AgentDetail:
    """제안을 반찬 v1로 저장한다: 도시락 → 새 기록(컬렉션) → 반찬·버전 → 알림·예약 등록."""
    item = _stored(store, body.proposal_id, user_id, claim=True)
    try:
        detail = await _create(db, user_id=user_id, body=body, item=item)
    except BaseException:
        db.rollback()
        store.release(item.id)
        raise
    store.finish(item.id, detail.id)
    return detail


async def _create(
    db: Session, *, user_id: int, body: ComposeConfirmRequest, item: StoredCompose
) -> AgentDetail:
    lock_owner(db, user_id)
    raw = dict(item.config)
    if body.name:
        raw["name"] = body.name.strip()
    config, issues = inspect(raw, shared_specs(db, user_id=user_id))
    if config is None:
        raise EditorError(
            422,
            {
                "message": "냉장고가 바뀌어 이 제안을 담을 수 없어요. 다시 말해 주세요.",
                "errors": _as_lines(issues),
            },
        )
    box = _choose_box(db, user_id, body, item)
    agent = Agent(lunchbox_id=box.id, user_id=user_id, name=config.name, template_key=None)
    db.add(agent)
    db.flush()
    version = _append_version(db, agent, config, f"말로 만듦: {item.message}"[:500])
    db.flush()
    _sync(db, agent, config)
    db.commit()
    await reschedule_agent(agent.id)
    return AgentDetail(
        id=agent.id,
        lunchbox_id=box.id,
        name=agent.name,
        template_key=None,
        current_version_id=agent.current_version_id,
        enabled=agent.enabled,
        created_at=agent.created_at,
        current_version=version.version,
        config=config,
    )
