import asyncio
from collections.abc import Iterator
from typing import Any
from unittest.mock import AsyncMock

import httpx
import pytest
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base, get_db
from app.deps import hash_token
from app.engine import runner, triggers
from app.engine.block import BLOCK_REGISTRY, SEOUL, Block, EmptyConfig, RunContext
from app.llm import LLMUnavailable
from app.main import app
from app.models import Agent, AgentRun, AgentVersion, RunStatus, RunTrigger, User


@pytest.fixture(autouse=True)
def isolated_scheduler(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(triggers, "scheduler", AsyncIOScheduler(timezone=SEOUL))


@pytest.fixture
def sessions(monkeypatch: pytest.MonkeyPatch) -> Iterator[sessionmaker[Session]]:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(runner, "SessionLocal", factory)
    monkeypatch.setattr(triggers, "SessionLocal", factory)
    yield factory
    engine.dispose()


def seed(factory: sessionmaker[Session], steps: list[dict], **config: Any) -> int:
    with factory.begin() as db:
        user = User(device_token=hash_token(f"device-{len(db.scalars(select(User)).all())}"))
        db.add(user)
        db.flush()
        agent = Agent(user_id=user.id, name="test")
        db.add(agent)
        db.flush()
        version = AgentVersion(
            agent_id=agent.id, version=1, config_json={"name": "test", "steps": steps, **config}
        )
        db.add(version)
        db.flush()
        agent.current_version_id = version.id
        return agent.id


class Fake(Block[EmptyConfig]):
    name = "fake"
    config_schema = EmptyConfig
    input_keys = ("count",)
    output_keys = ("count", "notifications", "push")

    async def run(self, ctx: RunContext, data: dict[str, Any], config: EmptyConfig) -> dict:
        count = data["count"] + 1
        return {
            "count": count,
            "notifications": [count],
            "push": [{"title": str(count), "body": "b"}],
        }


@pytest.fixture(autouse=True)
def fake(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(BLOCK_REGISTRY, "fake", Fake)


async def test_sequence_and_version(
    sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    aid = seed(sessions, [{"block": "fake"}] * 2)
    original = Fake.run

    async def edit(self: Fake, ctx: RunContext, data: dict, config: EmptyConfig) -> dict:
        if data["count"] == 0:
            with sessions.begin() as db:
                version = AgentVersion(agent_id=aid, version=2, config_json={"name": "empty"})
                db.add(version)
                db.flush()
                db.get(Agent, aid).current_version_id = version.id
        return await original(self, ctx, data, config)

    monkeypatch.setattr(Fake, "run", edit)
    run = await runner.run_agent(aid, RunTrigger.MANUAL_INPUT, {"count": 0})
    assert run.status == "succeeded"
    assert run.output_summary["notifications"] == [1, 2]
    assert run.output_summary["push"]["skipped"] == 2
    with sessions() as db:
        assert db.get(Agent, aid).current_version_id != run.version_id


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        ("config", "config"),
        ("input", "입력 키 누락"),
        ("exception", "boom"),
        ("timeout", "TimeoutError"),
        ("llm", "offline"),
    ],
)
async def test_failures(
    sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch, mode: str, expected: str
) -> None:
    async def fail(self: Fake, ctx: RunContext, data: dict, config: EmptyConfig) -> dict:
        ctx.db.add(User(device_token="rollback"))
        ctx.db.flush()
        if mode == "timeout":
            await asyncio.sleep(10)
        if mode == "llm":
            raise LLMUnavailable("offline")
        raise RuntimeError("boom")

    monkeypatch.setattr(Fake, "run", fail)
    aid = seed(sessions, [{"block": "fake", "config": {"bad": True} if mode == "config" else {}}])
    run = await runner.run_agent(
        aid, RunTrigger.MANUAL_INPUT, {} if mode == "input" else {"count": 0}, timeout=0.01
    )
    assert run.status == ("skipped_llm" if mode == "llm" else "failed")
    assert expected in run.error and "fake" in run.error
    with sessions() as db:
        assert db.scalar(select(User).where(User.device_token == "rollback")) is None
        assert db.get(AgentRun, run.id).finished_at is not None


@pytest.mark.parametrize("fail", [False, True])
async def test_commit_hook(
    sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch, fail: bool
) -> None:
    aid = seed(sessions, [{"block": "fake"}])
    called = []

    async def step(self: Fake, ctx: RunContext, data: dict, config: EmptyConfig) -> dict:
        async def after_commit() -> None:
            with sessions() as db:
                called.append(db.scalar(select(User.id).where(User.device_token == "hook")))

        ctx.db.add(User(device_token="hook"))
        ctx.db.flush()
        runner.after_commit(ctx.db, "hook", after_commit)
        runner.after_commit(ctx.db, "hook", after_commit)
        assert not called
        if fail:
            raise ValueError("rollback")
        return {}

    monkeypatch.setattr(Fake, "run", step)
    with sessions() as db:
        run = await runner.run_agent(aid, RunTrigger.MANUAL_INPUT, {"count": 0}, db=db)
        db.commit()
    assert run.status == ("failed" if fail else "succeeded")
    if fail:
        assert called == []
    else:
        (saved_id,) = called
        assert saved_id is not None


async def test_push(sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch) -> None:
    aid = seed(sessions, [{"block": "fake"}] * 2)
    with sessions.begin() as db:
        db.get(User, 1).expo_push_token = "token"
    post = AsyncMock(
        return_value=httpx.Response(
            200,
            request=httpx.Request("POST", "https://exp.host"),
            json={"data": [{"status": "ok"}, {"status": "error"}]},
        )
    )
    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    run = await runner.run_agent(aid, RunTrigger.MANUAL_INPUT, {"count": 0})
    assert run.output_summary["push"] == {"accepted": 1, "failed": 1, "skipped": 0}
    assert [i["title"] for i in post.call_args.kwargs["json"]] == ["1", "2"]


async def test_triggers(sessions: sessionmaker[Session]) -> None:
    schedules = [
        {"type": "schedule", "cron": "0 9 * * mon"},
        {"type": "data_changed", "entity": "courses"},
    ]
    aid = seed(sessions, [], triggers=schedules)
    seed(sessions, [], triggers=schedules)
    async with triggers.lifespan(app):
        job_id = f"agent:{aid}:trigger-0"
        job = triggers.scheduler.get_job(job_id)
        assert str(job.trigger.timezone) == "Asia/Seoul"
        await job.func(*job.args)
        with sessions.begin() as db:
            assert db.scalar(select(AgentRun.trigger)) == "schedule"
            agent = db.get(Agent, aid)
            version = AgentVersion(
                agent_id=aid,
                version=2,
                config_json={
                    "name": "v2",
                    "triggers": [{"type": "schedule", "cron": "0 10 * * mon"}, schedules[1]],
                },
            )
            db.add(version)
            db.flush()
            agent.current_version_id = version.id
        triggers.reschedule_agent(aid)
        assert "hour='10'" in str(triggers.scheduler.get_job(job_id).trigger)
        assert len(triggers.scheduler.get_jobs()) == 2
        assert [r.agent_id for r in await triggers.emit_data_changed(1, "courses")] == [aid]
        assert not await triggers.emit_data_changed(1, "assignments")
        with sessions.begin() as db:
            db.get(Agent, aid).enabled = False
        triggers.reschedule_agent(aid)
        assert triggers.scheduler.get_job(job_id) is None


def test_api(sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch) -> None:
    aid = seed(sessions, [])
    foreign = seed(sessions, [])

    def dependency() -> Iterator[Session]:
        with sessions() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, dependency)
    headers = {"Authorization": "Bearer device-0"}
    with TestClient(app, headers=headers) as client:
        path = f"/agents/{aid}/run"
        assert (
            client.post(path, json={"input": {"sms_text": "예시"}}).json()["status"] == "succeeded"
        )
        assert (
            client.post(
                path,
                data={"kind": "statement_file"},
                files={"file": ("x.csv", b"date,amount", "text/csv")},
            ).status_code
            == 200
        )
        assert (
            client.post(
                path, data={"kind": "receipt_image"}, files={"file": ("x.png", b"bad", "image/png")}
            ).status_code
            == 422
        )
        assert len(client.get(path + "s").json()) == 2
        assert client.get(f"/agents/{foreign}/runs").status_code == 404
        assert client.post(f"/agents/{foreign}/run", json={}).status_code == 404


def test_api_skipped_llm(sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch) -> None:
    aid = seed(sessions, [{"block": "fake"}])

    def dependency() -> Iterator[Session]:
        with sessions() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, dependency)
    monkeypatch.setattr(Fake, "run", AsyncMock(side_effect=LLMUnavailable("offline")))
    with TestClient(app, headers={"Authorization": "Bearer device-0"}) as client:
        response = client.post(f"/agents/{aid}/run", json={"input": {"count": 0}})
        assert response.status_code == 200
        assert response.json()["status"] == RunStatus.SKIPPED_LLM
        history = client.get(f"/agents/{aid}/runs")
        assert history.status_code == 200
        assert [run["status"] for run in history.json()] == [RunStatus.SKIPPED_LLM]
