"""실제 실행 엔진(run_agent)을 거쳐도 동작하는지 확인한다(skipped_llm, pending 왕복)."""

import io
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from PIL import Image
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.blocks import load_blocks
from app.blocks.ledger_ai.service import confirm_pending
from app.db import Base
from app.deps import hash_token
from app.engine import runner
from app.llm import service as llm_service
from app.llm.settings import LLMSettings
from app.models import Agent, AgentVersion, RunTrigger, Transaction, TransactionSource, User
from app.schemas.data import DataKey, InputFile, TransactionCandidate

LEDGER_STEPS = [
    {"block": "receipt_extract", "config": {}},
    {"block": "categorize", "config": {"use_llm": True}},
    {"block": "save_transactions", "config": {"min_confidence": 0.7}},  # ledger.json 템플릿과 동일
]


@pytest.fixture
def sessions(monkeypatch: pytest.MonkeyPatch) -> Iterator[sessionmaker[Session]]:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(runner, "SessionLocal", factory)
    # LLM 키가 없는 상태로 고정한다(개발자 .env의 실제 키가 섞이지 않게).
    monkeypatch.setattr(llm_service, "get_llm_settings", lambda: LLMSettings(_env_file=None))  # type: ignore[call-arg]
    load_blocks()
    yield factory
    engine.dispose()


def seed_agent(factory: sessionmaker[Session]) -> tuple[int, int]:
    with factory.begin() as db:
        user = User(device_token=hash_token("device-w4"))
        db.add(user)
        db.flush()
        agent = Agent(user_id=user.id, name="가계부")
        db.add(agent)
        db.flush()
        version = AgentVersion(
            agent_id=agent.id,
            version=1,
            config_json={"name": "가계부", "steps": LEDGER_STEPS},
        )
        db.add(version)
        db.flush()
        agent.current_version_id = version.id
        return agent.id, user.id


def receipt_file() -> InputFile:
    buffer = io.BytesIO()
    Image.new("RGB", (40, 40), "white").save(buffer, format="JPEG")
    return InputFile(filename="r.jpg", content_type="image/jpeg", content=buffer.getvalue())


async def test_receipt_without_llm_is_skipped_llm(sessions: sessionmaker[Session]) -> None:
    agent_id, _ = seed_agent(sessions)
    run = await runner.run_agent(
        agent_id, RunTrigger.MANUAL_INPUT, {DataKey.RECEIPT_IMAGE: receipt_file()}
    )
    assert run.status == "skipped_llm"
    assert run.error and run.error.startswith("receipt_extract:")
    with sessions() as db:
        assert db.scalars(select(Transaction)).all() == []


async def test_invalid_receipt_image_fails_with_korean_message(
    sessions: sessionmaker[Session],
) -> None:
    agent_id, _ = seed_agent(sessions)
    bad = InputFile(filename="r.pdf", content_type="application/pdf", content=b"%PDF-1.4")
    run = await runner.run_agent(agent_id, RunTrigger.MANUAL_INPUT, {DataKey.RECEIPT_IMAGE: bad})
    assert run.status == "failed" and "JPEG, PNG, HEIC" in (run.error or "")


async def test_template_defaults_leave_pending_in_summary_and_confirm_saves(
    sessions: sessionmaker[Session],
) -> None:
    """입력 블록(receipt_extract)은 건너뛰고, LLM 없이도 분류되어 pending으로 남는다."""
    agent_id, user_id = seed_agent(sessions)
    sms = TransactionCandidate(
        occurred_at=datetime(2026, 11, 30, 3, 0, tzinfo=UTC),
        amount=4500,
        merchant="스타벅스 강남점",
        source=TransactionSource.SMS,
    )
    run = await runner.run_agent(
        agent_id, RunTrigger.MANUAL_INPUT, {DataKey.TRANSACTIONS: [sms.model_dump(mode="json")]}
    )
    assert run.status == "succeeded", run.error
    summary: dict[str, Any] = run.output_summary or {}
    assert summary[DataKey.SAVED_TRANSACTION_IDS] == []
    (pending,) = summary[DataKey.PENDING]
    assert pending["category"] == "카페"
    assert pending["pending_reason"]

    with sessions.begin() as db:
        result = confirm_pending(db, user_id, [pending["dedup_hash"]])
        assert [(t.merchant, t.category, t.amount) for t in result.saved] == [
            ("스타벅스 강남점", "카페", 4500)
        ]
    with sessions() as db:
        assert len(db.scalars(select(Transaction)).all()) == 1
