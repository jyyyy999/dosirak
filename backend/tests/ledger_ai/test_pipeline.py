"""receipt_extract → categorize → save_transactions를 엔진처럼 이어서 돌린다(LLM은 가짜)."""

import io
from collections.abc import Callable
from typing import Any

import pytest
from PIL import Image
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.blocks.ledger_ai.categorize import CategoryAssignment, CategoryBatch
from app.blocks.ledger_ai.receipt_extract import ReceiptExtraction
from app.blocks.ledger_ai.service import confirm_pending
from app.engine.block import RunContext, get_block, merge_step_output
from app.llm import LLMUnavailable
from app.models import Agent, AgentRun, AgentVersion, Transaction, User
from app.schemas.data import DataKey, InputFile
from tests.ledger_ai.conftest import FakeLLM


def receipt_file() -> InputFile:
    buffer = io.BytesIO()
    Image.new("RGB", (100, 100), "white").save(buffer, format="JPEG")
    return InputFile(filename="r.jpg", content_type="image/jpeg", content=buffer.getvalue())


def fake_llm(merchant: str = "홍길동상점", confidence: float = 0.9) -> FakeLLM:
    def respond(messages: list[Any]) -> BaseModel:
        if "영수증" in str(messages[0]["content"]):
            return ReceiptExtraction(
                occurred_at="2026-11-30T12:00:00",
                merchant=merchant,
                total=8000,
                confidence=confidence,
            )
        return CategoryBatch(assignments=[CategoryAssignment(index=0, category="생활")])

    return FakeLLM(respond)


async def run_steps(
    ctx: RunContext, data: dict[str, Any], steps: list[tuple[str, dict[str, Any]]]
) -> dict[str, Any]:
    for name, config in steps:
        block = get_block(name)
        if name == "receipt_extract" and DataKey.RECEIPT_IMAGE not in data:
            continue  # 엔진이 입력이 없는 입력 블록을 건너뛴다
        output = await block.run(ctx, data, block.parse_config(config))
        data = merge_step_output(block, data, output)
    return data


STEPS = [("receipt_extract", {}), ("categorize", {}), ("save_transactions", {})]


async def test_default_template_config_ends_in_pending(
    db: Session, make_ctx: Callable[..., RunContext]
) -> None:
    data = await run_steps(
        make_ctx(fake_llm()),
        {DataKey.RECEIPT_IMAGE: receipt_file(), DataKey.TRANSACTIONS: []},
        STEPS,
    )
    assert db.scalars(select(Transaction)).all() == []
    (pending,) = data[DataKey.PENDING]
    assert (pending.merchant, pending.amount, pending.category) == ("홍길동상점", 8000, "생활")


async def test_confirm_off_saves_categorized_receipt(
    db: Session, make_ctx: Callable[..., RunContext]
) -> None:
    steps = [*STEPS[:2], ("save_transactions", {"confirm_before_save": False})]
    data = await run_steps(
        make_ctx(fake_llm()),
        {DataKey.RECEIPT_IMAGE: receipt_file(), DataKey.TRANSACTIONS: []},
        steps,
    )
    (row,) = db.scalars(select(Transaction)).all()
    assert data[DataKey.SAVED_TRANSACTION_IDS] == [row.id]
    assert (row.merchant, row.category, row.source) == ("홍길동상점", "생활", "receipt")


async def test_low_confidence_receipt_then_user_confirms(
    db: Session, user: User, make_ctx: Callable[..., RunContext]
) -> None:
    steps = [*STEPS[:2], ("save_transactions", {"confirm_before_save": False})]
    data = await run_steps(
        make_ctx(fake_llm(confidence=0.3)),
        {DataKey.RECEIPT_IMAGE: receipt_file(), DataKey.TRANSACTIONS: []},
        steps,
    )
    assert db.scalars(select(Transaction)).all() == []
    (pending,) = data[DataKey.PENDING]

    # 엔진이 output_summary에 JSON으로 남긴 pending을 사용자가 id로 확정한다.
    agent = Agent(user_id=user.id, name="가계부")
    db.add(agent)
    db.flush()
    version = AgentVersion(agent_id=agent.id, version=1, config_json={})
    db.add(version)
    db.flush()
    db.add(
        AgentRun(
            agent_id=agent.id,
            version_id=version.id,
            trigger="manual_input",
            output_summary={"pending": [pending.model_dump(mode="json")]},
        )
    )
    db.flush()
    result = confirm_pending(db, user.id, [pending.dedup_hash or ""])
    assert [t.merchant for t in result.saved] == ["홍길동상점"]


async def test_llm_unavailable_in_receipt_step_propagates_for_engine(
    make_ctx: Callable[..., RunContext],
) -> None:
    with pytest.raises(LLMUnavailable):
        await run_steps(
            make_ctx(FakeLLM()),
            {DataKey.RECEIPT_IMAGE: receipt_file(), DataKey.TRANSACTIONS: []},
            STEPS,
        )


async def test_without_receipt_categorize_still_works_offline(
    db: Session, make_ctx: Callable[..., RunContext]
) -> None:
    """문자 파서 등 다른 입력으로 들어온 후보는 LLM 없이도 분류·저장된다."""
    from datetime import UTC, datetime

    from app.models import TransactionSource
    from app.schemas.data import TransactionCandidate

    sms = TransactionCandidate(
        occurred_at=datetime(2026, 11, 30, 3, 0, tzinfo=UTC),
        amount=4500,
        merchant="스타벅스",
        source=TransactionSource.SMS,
    )
    steps = [("categorize", {}), ("save_transactions", {"confirm_before_save": False})]
    data = await run_steps(make_ctx(FakeLLM()), {DataKey.TRANSACTIONS: [sms]}, steps)
    (row,) = db.scalars(select(Transaction)).all()
    assert (row.category, data[DataKey.PENDING]) == ("카페", [])
