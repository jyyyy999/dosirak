"""조립 화면에서 보낸 설정을 실행 순서대로 검사한다."""

from collections.abc import Iterator
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.blocks.generic.condition import Rules
from app.blocks.generic.digest_report import DigestConfig
from app.blocks.generic.reporting import check_sum_field
from app.blocks.generic.threshold_alert import ThresholdConfig
from app.blocks.reminder.record_reminder import ReminderConfig
from app.catalog import field_refs
from app.editor import service
from app.editor.summary import summarize_config_diff
from app.engine.block import BLOCK_REGISTRY, AgentConfig, ManualInputTrigger
from app.models import Agent, AgentVersion
from app.records.spec import CollectionSpec, ViewFilter, check_collection_transition
from app.schemas.data import INITIAL_LIST_KEYS


class Issue(BaseModel):
    step_index: int | None
    path: str
    message: str


class Preview(BaseModel):
    ok: bool
    errors: list[Issue]
    diff_summary: list[str]


def references(value: Any, keys: list[str], path: str) -> Iterator[tuple[str, str]]:
    if not keys:
        if isinstance(value, str):
            yield path, value
        return
    key, *tail = keys
    if not isinstance(value, dict):
        return
    if key.endswith("[]"):
        key = key[:-2]
        for i, item in enumerate(value.get(key) or []):
            yield from references(item, tail, f"{path}.{key}[{i}]")
    else:
        yield from references(value.get(key), tail, f"{path}.{key}")


def inspect_config(
    db: Session, agent: Agent, current: AgentVersion, raw: dict[str, Any]
) -> Preview:
    errors = []

    def issue(path: str, message: str, index: int | None = None) -> None:
        errors.append(Issue(step_index=index, path=path, message=message))

    def invalid(exc: ValidationError, prefix: str = "", index: int | None = None) -> None:
        for error in exc.errors():
            location_index = index
            path = prefix
            for part in error["loc"]:
                if isinstance(part, int):
                    if path in ("steps", "outputs"):
                        location_index = part
                    path += f"[{part}]"
                else:
                    path = f"{path}.{part}" if path else part
            issue(
                path,
                "필수 값을 입력해 주세요."
                if error["type"] == "missing"
                else "설정값을 확인해 주세요.",
                location_index,
            )

    try:
        config = AgentConfig.model_validate(raw)
    except ValidationError as exc:
        invalid(exc)
        return Preview(ok=False, errors=errors, diff_summary=[])

    for msg in check_collection_transition(
        service._previous_collections(db, agent, current.config_json), config.collections
    ):
        issue("collections", msg.replace("컬렉션", "냉장고"))
    collections = {
        **service.shared_specs(db, user_id=agent.user_id, exclude_agent_id=agent.id),
        **{c.key: c for c in config.collections},
    }
    errors.extend(step_issues(config, collections))
    return Preview(
        ok=not errors,
        errors=errors,
        diff_summary=[] if errors else summarize_config_diff(current.config_json, config),
    )


def step_issues(config: AgentConfig, collections: dict[str, CollectionSpec]) -> list[Issue]:
    """단계 입력 키·냉장고·필드 참조·조건·알림 필드를 실행 순서대로 검사한다.

    collections: 이 설정이 쓸 수 있는 컬렉션(설정의 것 + 냉장고에서 재사용하는 것).
    """
    errors: list[Issue] = []

    def issue(path: str, message: str, index: int | None = None) -> None:
        errors.append(Issue(step_index=index, path=path, message=message))

    def invalid(exc: ValidationError, prefix: str, index: int) -> None:
        for error in exc.errors():
            path = prefix
            for part in error["loc"]:
                path += f"[{part}]" if isinstance(part, int) else f".{part}"
            issue(
                path,
                "필수 값을 입력해 주세요."
                if error["type"] == "missing"
                else "설정값을 확인해 주세요.",
                index,
            )

    defaults = set(INITIAL_LIST_KEYS)
    available = defaults.copy()
    for trigger in config.triggers:
        if isinstance(trigger, ManualInputTrigger):
            available.update(trigger.accepts)
    source = None
    for section, specs in (("steps", config.steps), ("outputs", config.outputs)):
        for i, step in enumerate(specs):
            path = f"{section}[{i}]"
            block = BLOCK_REGISTRY.get(step.block)
            if block is None:
                issue(path + ".block", "등록된 재료를 선택해 주세요.", i)
                continue
            scheduled = getattr(step, "trigger", None) is not None
            inputs = defaults if scheduled else available
            if set(block.input_keys) - inputs:
                issue(path + ".block", "이 재료에 필요한 입력을 앞 단계에서 준비해 주세요.", i)
            if not scheduled:
                available.update(block.output_keys)
            try:
                options = block.config_schema.model_validate(step.config, strict=True)
            except ValidationError as exc:
                invalid(exc, path + ".config", i)
                continue
            values = options.model_dump()
            target = values.get("collection")
            if target is not None and target not in collections:
                issue(path + ".config.collection", "냉장고를 찾을 수 없습니다.", i)
            if not scheduled and target and "records" in block.output_keys:
                source = target
            key = target or (None if scheduled else source)
            candidates = [collections[key]] if key in collections else list(collections.values())
            fields = {f.key for c in candidates for f in c.fields if not f.hidden}
            for ref in field_refs(step.block):
                for location, field in references(values, ref.split("."), path + ".config"):
                    if field not in fields:
                        issue(location, "냉장고에서 사용할 수 있는 필드를 골라 주세요.", i)
            if isinstance(options, ThresholdConfig | DigestConfig) and target in collections:
                try:
                    check_sum_field(collections[target], options.sum_field)
                except ValueError as exc:
                    issue(path + ".config.sum_field", str(exc), i)
            rules = options if isinstance(options, Rules) else getattr(options, "where", None)
            if rules is not None:
                for j, rule in enumerate(rules.rules):
                    if not isinstance(rule, ViewFilter):
                        continue
                    for candidate in candidates:
                        if rule.field in candidate.field_map():
                            try:
                                candidate.validate_filter(rule)
                            except ValueError:
                                prefix = "where." if isinstance(options, ReminderConfig) else ""
                                issue(
                                    f"{path}.config.{prefix}rules[{j}]",
                                    "조건의 연산과 비교값을 확인해 주세요.",
                                    i,
                                )
                                break
            if (
                isinstance(options, ReminderConfig)
                and target in collections
                and not any(e.path.startswith(path + ".config") for e in errors)
            ):
                try:
                    options.check_fields(collections[target])
                except ValueError:
                    issue(
                        path + ".config", "알림 날짜와 완료 필드 및 버튼 설정을 확인해 주세요.", i
                    )
    return errors


async def save(
    db: Session, agent: Agent, current: AgentVersion, raw: dict[str, Any], base: int
) -> AgentVersion:
    if (
        base != current.version
        or not db.execute(
            update(Agent)
            .where(
                Agent.user_id == agent.user_id,
                Agent.id == agent.id,
                Agent.current_version_id == current.id,
            )
            .values(current_version_id=current.id)
        ).rowcount
    ):
        raise service.EditorError(409, "다른 변경이 먼저 저장되었습니다.")
    preview = inspect_config(db, agent, current, raw)
    if not preview.ok:
        raise service.EditorError(422, preview.model_dump())
    config = AgentConfig.model_validate(raw)
    version = service._append_version(db, agent, config, "\n".join(preview.diff_summary))
    service._sync(db, agent, config)
    service._commit_version(db)
    await service.reschedule_agent(agent.id)
    return version
