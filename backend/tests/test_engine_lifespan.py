from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.engine.quiet import JOB_ID as QUIET_JOB_ID
from app.main import create_app
from app.models import Agent, AgentVersion, User
from app.today.briefing import JOB_ID


def test_app_scheduler_lifespan(db: Session, scheduler: AsyncIOScheduler) -> None:
    user = User(device_token="test")
    db.add(user)
    db.flush()

    active = Agent(user_id=user.id, name="active")
    disabled = Agent(user_id=user.id, name="disabled", enabled=False)
    db.add_all([active, disabled])
    db.flush()
    for agent in (active, disabled):
        version = AgentVersion(
            agent_id=agent.id,
            version=1,
            config_json={
                "name": agent.name,
                "triggers": [{"type": "schedule", "cron": "0 9 1 1 *"}],
            },
        )
        db.add(version)
        db.flush()
        agent.current_version_id = version.id
    db.commit()

    assert not scheduler.running
    with TestClient(create_app()):
        assert scheduler.running
        # 통합 브리핑 확인 작업은 앱 시작 때 등록된다.
        assert {job.id for job in scheduler.get_jobs()} == {
            f"agent:{active.id}:trigger-0",
            JOB_ID,
            QUIET_JOB_ID,
        }

    assert not scheduler.running
    assert scheduler.get_jobs() == []
