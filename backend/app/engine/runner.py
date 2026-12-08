import asyncio
import logging
from collections.abc import Awaitable, Callable, Hashable
from typing import Any

from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import SessionLocal, utcnow
from app.engine.block import RunContext, get_block, merge_step_output, validate_agent_config
from app.engine.periods import active_at, periods_for, run_periods
from app.engine.push import send_push
from app.engine.quiet import deliver
from app.llm import LLMUnavailable
from app.llm.usage import DailyLLMLimitReached, restore_usage_after_rollback
from app.models import Agent, AgentRun, AgentVersion, RunStatus, RunTrigger, User
from app.schemas.data import INITIAL_LIST_KEYS, DataKey, PushItem

logger = logging.getLogger(__name__)
_AFTER_COMMIT = "dosirak.run_after_commit"

type CommitHook = Callable[[], Awaitable[object]]


def after_commit(db: Session, key: Hashable, callback: CommitHook) -> None:
    """실행 중에 예약한 훅을 블록 변경의 커밋이 성공한 뒤 한 번 호출한다."""
    db.info.setdefault(_AFTER_COMMIT, {})[key] = callback


class AgentUnavailable(LookupError):
    """현재 버전이 있는 활성 에이전트가 없음."""


async def run_agent(
    agent_id: int,
    trigger: RunTrigger,
    input_data: dict[str, Any],
    *,
    user_id: int | None = None,
    timeout: float = 60,
    db: Session | None = None,
    version_id: int | None = None,
    output_index: int | None = None,
) -> AgentRun:
    if db is None:
        with SessionLocal() as session:
            return await run_agent(
                agent_id,
                trigger,
                input_data,
                user_id=user_id,
                timeout=timeout,
                db=session,
                version_id=version_id,
                output_index=output_index,
            )
    query = (
        select(Agent.user_id, AgentVersion.id, AgentVersion.config_json)
        .join(
            AgentVersion,
            (Agent.current_version_id == AgentVersion.id) & (Agent.id == AgentVersion.agent_id),
        )
        .where(Agent.id == agent_id, Agent.enabled.is_(True))
    )
    if user_id is not None:
        query = query.where(Agent.user_id == user_id)
    if version_id is not None:
        query = query.where(AgentVersion.id == version_id)
    snapshot = db.execute(query).one_or_none()
    if snapshot is None:
        raise AgentUnavailable("실행 가능한 에이전트를 찾을 수 없습니다.")
    owner, pinned_id, raw = snapshot
    now = utcnow()
    periods = periods_for(raw)
    if not active_at(periods, now):
        raise AgentUnavailable("반찬 실행 기간이 아닙니다.")
    run = AgentRun(
        agent_id=agent_id,
        version_id=pinned_id,
        trigger=trigger,
        input_summary=f"입력 항목 {len(input_data)}개",
        started_at=now,
    )
    db.add(run)
    db.commit()
    ctx = RunContext(owner, db, agent_id, run.started_at, run.id)
    data = dict(input_data)
    for key in INITIAL_LIST_KEYS:
        data.setdefault(key, [])
    hooks: dict[Hashable, CommitHook] = {}
    db.info[_AFTER_COMMIT] = hooks
    period_token = run_periods.set(periods)
    stage = "설정"
    try:
        config = validate_agent_config(raw)
        steps = (
            [*config.steps, *(s for s in config.outputs if s.trigger is None)]
            if output_index is None
            else [config.outputs[output_index]]
        )
        for step in steps:
            stage = step.block
            block = get_block(stage)
            settings = block.parse_config(step.config)
            # 템플릿의 입력 블록은 해당 종류의 파일·문자가 있는 경우에만 실행한다.
            source = {
                "sms_parse": DataKey.SMS_TEXT,
                "csv_parse": DataKey.STATEMENT_FILE,
                "receipt_extract": DataKey.RECEIPT_IMAGE,
            }.get(stage)
            if source is not None and source not in data:
                continue
            missing = set(block.input_keys).difference(data)
            if missing:
                raise ValueError(f"입력 키 누락: {sorted(missing)}")
            async with asyncio.timeout(timeout):
                output = await block.run(ctx, data, settings)
            merged = merge_step_output(block, data, output)
            for key in (DataKey.PUSH, DataKey.NOTIFICATIONS):
                if key in output:
                    prior = data.get(key, [])
                    # W0 블록은 누적된 전체 목록을 반환할 수도 있다.
                    if key not in block.input_keys or output[key][: len(prior)] != prior:
                        merged[key] = [*prior, *output[key]]
            data = merged
        stage = "출력"
        items = [PushItem.model_validate(item) for item in data.get(DataKey.PUSH, [])]
        token = db.scalar(select(User.expo_push_token).where(User.id == owner))
        summary = jsonable_encoder(
            {
                k: data[k]
                for k in (
                    DataKey.NOTIFICATIONS,
                    DataKey.SAVED_TRANSACTION_IDS,
                    DataKey.RECORDS,
                    DataKey.SAVED_RECORD_IDS,
                    DataKey.REPORT,
                    DataKey.PENDING,
                    DataKey.PARSE_FAILURES,
                )
                if k in data
            }
        )
        # '오늘' 화면이 실행 결과를 보여줄 수 있게 사람이 읽는 결과(푸시 문구·요약)를 남긴다.
        summary["messages"] = [item.model_dump(mode="json") for item in items]
        if isinstance(data.get(DataKey.SUMMARY), str) and data[DataKey.SUMMARY].strip():
            summary[DataKey.SUMMARY] = data[DataKey.SUMMARY][:500]
        db.commit()
    except Exception as exc:
        db.rollback()
        restore_usage_after_rollback(db)
        run.status = RunStatus.SKIPPED_LLM if isinstance(exc, LLMUnavailable) else RunStatus.FAILED
        run.error = (
            str(exc)
            if isinstance(exc, DailyLLMLimitReached)
            else f"{stage}: {str(exc) or type(exc).__name__}"
        )
    finally:
        run_periods.reset(period_token)
        db.info.pop(_AFTER_COMMIT, None)
    if run.status not in (RunStatus.FAILED, RunStatus.SKIPPED_LLM):
        for key, callback in hooks.items():
            try:
                await callback()
            except Exception:
                logger.exception("커밋 후 훅 실행에 실패했습니다. (%s)", key)
        # 조용한 시간이면 보관했다가 끝나는 시각에 보낸다(app.engine.quiet).
        summary["push"] = await deliver(db, owner, token, items, utcnow(), send_push)
        run.output_summary = summary
        run.status = RunStatus.SUCCEEDED
    run.finished_at = utcnow()
    db.commit()
    db.refresh(run)
    return run
