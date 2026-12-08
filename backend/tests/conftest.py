from collections.abc import Iterator

import pytest
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import models  # noqa: F401
from app.db import Base, get_db
from app.engine import quiet, runner, triggers
from app.engine.block import SEOUL
from app.main import create_app
from app.today import briefing


@pytest.fixture
def engine() -> Iterator[Engine]:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def db(engine: Engine) -> Iterator[Session]:
    session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)()
    yield session
    session.close()


@pytest.fixture
def session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@pytest.fixture
def scheduler(
    session_factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone=SEOUL)
    monkeypatch.setattr(runner, "SessionLocal", session_factory)
    monkeypatch.setattr(triggers, "SessionLocal", session_factory)
    monkeypatch.setattr(triggers, "scheduler", scheduler)
    # 앱이 등록하는 통합 브리핑 작업도 테스트 DB를 쓰고, 실제 푸시를 보내지 않게 한다.
    monkeypatch.setattr(briefing, "SessionLocal", session_factory)
    monkeypatch.setattr(briefing, "send_push", _no_push)
    # 미룬 푸시를 보내는 1분 작업도 같다.
    monkeypatch.setattr(quiet, "SessionLocal", session_factory)
    return scheduler


async def _no_push(token: str | None, items: object) -> dict[str, int]:
    return {"accepted": 0, "failed": 0, "skipped": 0}


@pytest.fixture
def client(
    session_factory: sessionmaker[Session], scheduler: AsyncIOScheduler
) -> Iterator[TestClient]:

    def override_get_db() -> Iterator[Session]:
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def auth_headers(client: TestClient) -> dict[str, str]:
    response = client.post("/auth/device")
    assert response.status_code == 201
    return {"Authorization": f"Bearer {response.json()['token']}"}
