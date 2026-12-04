import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from fastapi import FastAPI
from pydantic import ValidationError
from sqlalchemy import select

from app.db import SessionLocal
from app.engine.block import SEOUL, AgentConfig, DataChangedTrigger, DataEntity, ScheduleTrigger
from app.engine.periods import PeriodCron, periods_for
from app.engine.runner import AgentUnavailable, run_agent
from app.models import Agent, AgentRun, AgentVersion, RunTrigger

scheduler = AsyncIOScheduler(timezone=SEOUL)
logger = logging.getLogger(__name__)


def _active_configs(
    agent_id: int | None = None, user_id: int | None = None
) -> list[tuple[int, int, int, AgentConfig]]:
    query = (
        select(Agent.id, Agent.user_id, AgentVersion.id, AgentVersion.config_json)
        .join(
            AgentVersion,
            (Agent.current_version_id == AgentVersion.id) & (Agent.id == AgentVersion.agent_id),
        )
        .where(Agent.enabled.is_(True))
    )
    if agent_id is not None:
        query = query.where(Agent.id == agent_id)
    if user_id is not None:
        query = query.where(Agent.user_id == user_id)
    with SessionLocal() as db:
        configs = []
        for aid, owner, version, raw in db.execute(query):
            try:
                configs.append((aid, owner, version, AgentConfig.model_validate(raw)))
            except ValidationError:
                logger.warning("에이전트 %s의 트리거 설정이 올바르지 않습니다.", aid)
        return configs


async def _scheduled(agent_id: int, owner: int, version: int, output: int | None) -> None:
    try:
        await run_agent(
            agent_id,
            RunTrigger.SCHEDULE,
            {},
            user_id=owner,
            version_id=version,
            output_index=output,
        )
    except AgentUnavailable:
        logger.info("변경된 에이전트 %s의 이전 예약을 건너뜁니다.", agent_id)


def _register(aid: int, owner: int, version: int, config: AgentConfig) -> None:
    schedules: list[tuple[str, ScheduleTrigger, int | None]] = []
    crons: set[str] = set()
    for index, trigger in enumerate(config.triggers):
        if isinstance(trigger, ScheduleTrigger) and trigger.cron not in crons:
            schedules.append((f"trigger-{index}", trigger, None))
            crons.add(trigger.cron)
    schedules.extend(
        (f"output-{i}", output.trigger, i)
        for i, output in enumerate(config.outputs)
        if output.trigger is not None
    )
    periods = periods_for(config.model_dump())
    for name, trigger, index in schedules:
        cron = CronTrigger.from_crontab(trigger.cron, timezone=SEOUL)
        scheduler.add_job(
            _scheduled,
            PeriodCron(cron, periods) if periods else cron,
            args=(aid, owner, version, index),
            id=f"agent:{aid}:{name}",
            replace_existing=True,
        )


def reschedule_agent(agent_id: int) -> None:
    """설정 변경·비활성화 트랜잭션 커밋 뒤 호출한다."""
    configs = _active_configs(agent_id=agent_id)
    for job in scheduler.get_jobs():
        if job.id.startswith(f"agent:{agent_id}:"):
            scheduler.remove_job(job.id)
    for row in configs:
        _register(*row)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    scheduler.start(paused=True)
    try:
        for row in _active_configs():
            _register(*row)
        scheduler.resume()
        yield
    finally:
        scheduler.shutdown(wait=False)
        # AsyncIOScheduler는 종료를 이벤트 루프에 예약한다.
        await asyncio.sleep(0)


async def emit_data_changed(user_id: int, entity: DataEntity) -> list[AgentRun]:
    """커밋된 엔티티 변경을 구독하는 사용자의 에이전트를 실행한다."""
    runs = []
    for aid, owner, version, config in _active_configs(user_id=user_id):
        if any(isinstance(t, DataChangedTrigger) and t.entity == entity for t in config.triggers):
            try:
                runs.append(
                    await run_agent(
                        aid, RunTrigger.DATA_CHANGED, {}, user_id=owner, version_id=version
                    )
                )
            except AgentUnavailable:
                continue
    return runs
