"""GET /usage/summary: Asia/Seoul 월 경계, 총합·에이전트별·모델별·블록별, 사용자 범위."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.llm.usage import current_month, month_range_utc, parse_month, summarize_usage
from app.models import Agent, LLMUsage, User
from tests.llm.conftest import Ctx, FakeProvider


def add_usage(
    db: Session,
    *,
    user_id: int,
    at: datetime,
    cost: int,
    agent_id: int | None = None,
    block: str = "categorize",
    model: str = "claude-haiku-5-5",
    input_tokens: int = 100,
    output_tokens: int = 10,
) -> None:
    db.add(
        LLMUsage(
            user_id=user_id,
            agent_id=agent_id,
            block=block,
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_krw=cost,
            created_at=at,
        )
    )


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)


@pytest.fixture
def seeded(client: TestClient, db: Session) -> tuple[dict[str, str], int, int]:
    """API 사용자(본인)와 다른 사용자의 사용량을 넣는다. (헤더, 가계부 id, 수업 알림 id)"""
    auth = client.post("/auth/device").json()
    headers = {"Authorization": f"Bearer {auth['token']}"}
    me = auth["user_id"]
    ledger = Agent(user_id=me, name="가계부")
    alarm = Agent(user_id=me, name="수업 알림")
    other = User(device_token="o" * 64)
    db.add_all([ledger, alarm, other])
    db.flush()

    # 12월(KST) 범위: 2026-11-30T15:00Z ~ 2026-12-31T15:00Z
    add_usage(db, user_id=me, at=utc(2026, 11, 30, 15, 30), cost=100, agent_id=ledger.id)
    add_usage(
        db,
        user_id=me,
        at=utc(2026, 12, 10),
        cost=300,
        agent_id=ledger.id,
        block="editor",
        model="claude-opus-5-5",
        input_tokens=5000,
        output_tokens=500,
    )
    add_usage(
        db, user_id=me, at=utc(2026, 12, 31, 14, 59, 59), cost=50, agent_id=alarm.id, block="x"
    )
    add_usage(db, user_id=me, at=utc(2026, 12, 15), cost=7, agent_id=None, block="editor")
    # 경계 밖
    add_usage(db, user_id=me, at=utc(2026, 11, 30, 14, 59), cost=1000)  # 11/30 23:59 KST
    add_usage(db, user_id=me, at=utc(2026, 12, 31, 15, 0), cost=1000)  # 1/1 00:00 KST
    # 다른 사용자
    add_usage(db, user_id=other.id, at=utc(2026, 12, 10), cost=5000)
    db.commit()
    return headers, ledger.id, alarm.id


def test_summary_for_month(client: TestClient, seeded: tuple[dict[str, str], int, int]) -> None:
    headers, _, _ = seeded
    response = client.get("/usage/summary", params={"month": "2026-12"}, headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["month"] == "2026-12"
    assert body["total_cost_krw"] == 457
    assert body["calls"] == 4
    assert body["total_input_tokens"] == 5300
    assert body["total_output_tokens"] == 530

    def pairs(key: str) -> list[tuple[str, int, int]]:
        return [(item["key"], item["cost_krw"], item["calls"]) for item in body[key]]

    assert pairs("by_agent") == [
        ("가계부", 400, 2),
        ("수업 알림", 50, 1),
        ("(에이전트 없음)", 7, 1),
    ]
    assert pairs("by_model") == [("claude-opus-5-5", 300, 1), ("claude-haiku-5-5", 157, 3)]
    assert pairs("by_block") == [("editor", 307, 2), ("categorize", 100, 1), ("x", 50, 1)]


def test_summary_other_months_and_validation(
    client: TestClient, seeded: tuple[dict[str, str], int, int]
) -> None:
    headers, _, _ = seeded
    november = client.get("/usage/summary", params={"month": "2026-11"}, headers=headers).json()
    assert (november["total_cost_krw"], november["calls"]) == (1000, 1)
    empty = client.get("/usage/summary", params={"month": "2025-01"}, headers=headers).json()
    assert empty["total_cost_krw"] == 0
    assert empty["by_agent"] == []

    for bad in ("2026-13", "2026-00", "2026-1", "26-12"):
        response = client.get("/usage/summary", params={"month": bad}, headers=headers)
        assert response.status_code == 422, bad


def test_summary_defaults_to_current_month(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    body = client.get("/usage/summary", headers=auth_headers).json()
    assert body["month"] == current_month(datetime.now(UTC))


def test_same_named_and_deleted_agents_are_distinguished(db: Session, user: User) -> None:
    first = Agent(user_id=user.id, name="가계부")
    second = Agent(user_id=user.id, name="가계부")
    db.add_all([first, second])
    db.flush()
    at = utc(2026, 12, 5)
    add_usage(db, user_id=user.id, at=at, cost=10, agent_id=first.id)
    add_usage(db, user_id=user.id, at=at, cost=20, agent_id=second.id)
    add_usage(db, user_id=user.id, at=at, cost=5, agent_id=999)  # FK 없이 남은 id
    db.commit()

    keys = [item.key for item in summarize_usage(db, user_id=user.id, month="2026-12").by_agent]
    assert keys == [f"가계부 #{second.id}", f"가계부 #{first.id}", "삭제된 에이전트 #999"]


async def test_summary_reflects_call_llm_usage(
    ctx: Ctx, provider: FakeProvider, db: Session
) -> None:
    from app.llm import call_llm
    from app.llm.providers import ProviderResult

    provider.results.append(
        ProviderResult(text="ok", model="claude-opus-5-5", input_tokens=10000, output_tokens=2000)
    )
    await call_llm(ctx, "weekly_report", [{"role": "user", "content": "리포트"}], "smart")
    db.commit()
    summary = summarize_usage(db, user_id=ctx.user_id, month=current_month(datetime.now(UTC)))
    assert summary.total_cost_krw == 116
    assert summary.by_block[0].key == "weekly_report"
    assert summary.by_agent[0].key == "가계부"


def test_month_helpers() -> None:
    assert parse_month("2026-12") == (2026, 12)
    with pytest.raises(ValueError):
        parse_month("2026-13")
    assert month_range_utc(2026, 12) == (utc(2026, 11, 30, 15), utc(2026, 12, 31, 15))
    assert current_month(utc(2026, 11, 30, 15)) == "2026-12"
