import json
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime
from pathlib import Path
from threading import Barrier
from unittest.mock import AsyncMock

import pytest
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.blocks.ledger_report.budget import BudgetAlertBlock, BudgetAlertConfig
from app.blocks.ledger_report.reports import (
    MonthlyReportBlock,
    ReportComment,
    ReportConfig,
    WeeklyReportBlock,
    WeeklyReportConfig,
)
from app.blocks.ledger_report.service import month_period, previous_period, summarize_spending
from app.blocks.ledger_report.storage import claim_budget_thresholds
from app.db import Base, get_db
from app.deps import hash_token
from app.engine import triggers
from app.engine.block import SEOUL, RunContext
from app.engine.runner import run_agent
from app.llm import LLMUnavailable
from app.main import create_app
from app.models import (
    Agent,
    AgentVersion,
    RunStatus,
    RunTrigger,
    Transaction,
    TransactionSource,
    User,
)
from app.routers import reports
from app.schemas.data import DataKey, PushItem

NOW = datetime(2024, 2, 29, 15, tzinfo=UTC)  # 서울 3월 1일 00:00
FEBRUARY = datetime(2024, 2, 29, 14, 59, tzinfo=UTC)
HEADERS = {"Authorization": "Bearer ledger-report-test"}


@pytest.fixture
def report_engine(tmp_path: Path) -> Iterator[Engine]:
    engine = create_engine(f"sqlite:///{tmp_path / 'ledger.db'}")
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def db(report_engine: Engine) -> Iterator[Session]:
    with Session(report_engine, autoflush=False, expire_on_commit=False) as session:
        session.add_all(
            [
                User(id=1, device_token=hash_token("ledger-report-test")),
                User(id=2, device_token=hash_token("other-ledger-report-test")),
            ]
        )
        session.commit()
        yield session


@pytest.fixture
def client(
    report_engine: Engine, db: Session, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    app = create_app()
    session_factory = sessionmaker(bind=report_engine, autoflush=False, expire_on_commit=False)
    monkeypatch.setattr(triggers, "SessionLocal", session_factory)
    monkeypatch.setattr(triggers, "scheduler", AsyncIOScheduler(timezone=SEOUL))

    def get_test_db() -> Iterator[Session]:
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = get_test_db
    with TestClient(app) as client:
        yield client


def add_transaction(
    db: Session,
    occurred_at: datetime,
    amount: int,
    category: str | None = "식비",
    merchant: str = "테스트 식당",
    user_id: int = 1,
) -> None:
    db.add(
        Transaction(
            user_id=user_id,
            occurred_at=occurred_at,
            amount=amount,
            category=category,
            merchant=merchant,
            source=TransactionSource.MANUAL,
        )
    )
    db.flush()


def configure_budget_agent(db: Session, budget: int, user_id: int = 1) -> Agent:
    agent = Agent(user_id=user_id, name="예산")
    db.add(agent)
    db.flush()
    version = AgentVersion(
        agent_id=agent.id,
        version=1,
        config_json={
            "name": agent.name,
            "outputs": [{"block": "budget_alert", "config": {"monthly_budget": budget}}],
        },
    )
    db.add(version)
    db.flush()
    agent.current_version_id = version.id
    db.commit()
    return agent


def test_monthly_summary_seoul_leap_day_refunds_and_comparison(db: Session) -> None:
    start = datetime(2024, 1, 31, 15, tzinfo=UTC)
    add_transaction(db, start.replace(hour=14), 25, "식비")
    add_transaction(db, start.replace(hour=14), 10, "교육")
    add_transaction(db, start, 100, "식비")
    add_transaction(db, FEBRUARY, -20, "식비")
    add_transaction(db, FEBRUARY, 40, None, "기타 상점")
    add_transaction(db, NOW, 1_000)
    add_transaction(db, FEBRUARY, 2_000, user_id=2)

    period = month_period(FEBRUARY.date())
    report = summarize_spending(
        db, user_id=1, period=period, previous=previous_period(period, monthly=True)
    )

    assert (report.total_spent, report.transaction_count, report.daily_average) == (120, 3, 4)
    assert report.previous_total_spent == 35
    assert len(report.daily) == 29
    assert [item.amount for item in report.daily] == [100, *([0] * 27), 20]
    assert report.daily[-1].date == date(2024, 2, 29)
    assert [item.average_amount for item in report.weekday_averages] == [0, 0, 0, 24, 0, 0, 0]
    food, unknown, education = report.by_category
    assert (food.amount, food.count, food.share_percent) == (80, 2, 66)
    assert (food.previous_amount, food.change_amount, food.change_percent) == (25, 55, 220)
    assert (unknown.category, unknown.change_percent) == ("미분류", None)
    assert (education.amount, education.change_amount, education.change_percent) == (0, -10, -100)
    assert [item.amount for item in report.top_merchants] == [80, 40]
    assert [item.amount for item in report.largest_expenses] == [100, 40]


def test_rankings_have_limits_and_stable_ties(db: Session) -> None:
    for i in range(7):
        add_transaction(db, FEBRUARY, 1_000, merchant=f"상점 {i}")
    report = summarize_spending(db, user_id=1, period=month_period(FEBRUARY.date()), previous=None)

    assert [item.merchant for item in report.top_merchants] == [f"상점 {i}" for i in range(5)]
    assert [item.transaction_id for item in report.largest_expenses] == [1, 2, 3]


def test_weekly_api_uses_seoul_boundaries(db: Session, client: TestClient) -> None:
    sunday = datetime(2024, 2, 25, 14, 59, 59, tzinfo=UTC)
    monday = datetime(2024, 2, 25, 15, tzinfo=UTC)
    add_transaction(db, sunday, 100)
    add_transaction(db, monday, 200)
    add_transaction(db, datetime(2024, 3, 3, 14, 59, tzinfo=UTC), -50)
    add_transaction(db, datetime(2024, 3, 3, 15, tzinfo=UTC), 500)
    add_transaction(db, monday, 800, user_id=2)
    db.commit()

    response = client.get("/reports/weekly?week_start=2024-02-26", headers=HEADERS)

    assert response.status_code == 200
    data = response.json()
    assert (data["week_start"], data["week_end"]) == ("2024-02-26", "2024-03-03")
    assert (data["total_spent"], data["prev_week_total_spent"], data["transaction_count"]) == (
        150,
        100,
        2,
    )
    assert [item["amount"] for item in data["daily"]] == [200, 0, 0, 0, 0, 0, -50]


def test_monthly_api_reads_users_current_budget(
    db: Session, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(reports, "utcnow", lambda: NOW)
    configure_budget_agent(db, 500)
    configure_budget_agent(db, 1_000, user_id=2)
    add_transaction(db, FEBRUARY, 600)
    add_transaction(db, NOW, 401)
    db.commit()

    response = client.get("/reports/monthly", headers=HEADERS)

    assert response.status_code == 200
    data = response.json()
    assert data["month"] == "2024-03"
    assert data["total_spent"] == 401
    assert (data["budget"], data["budget_used_percent"]) == (500, 80)


@pytest.mark.parametrize(
    ("path", "days"), [("/reports/weekly", 7), ("/reports/monthly?month=2024-04", 30)]
)
def test_reports_api_empty_and_authenticated(client: TestClient, path: str, days: int) -> None:
    assert client.get(path).status_code == 401
    response = client.get(path, headers=HEADERS)

    assert response.status_code == 200
    data = response.json()
    assert data["total_spent"] == data["transaction_count"] == 0
    assert not data["by_category"]
    assert [item["amount"] for item in data["daily"]] == [0] * days


@pytest.mark.parametrize(
    "path",
    [
        "/reports/monthly?month=2024-13",
        "/reports/monthly?month=0001-01",
        "/reports/weekly?week_start=2024-02-29",
    ],
)
def test_reports_api_invalid_dates(client: TestClient, path: str) -> None:
    assert client.get(path, headers=HEADERS).status_code == 422


@pytest.mark.parametrize(
    ("block", "config"),
    [
        (WeeklyReportBlock(), WeeklyReportConfig()),
        (MonthlyReportBlock(), ReportConfig()),
    ],
)
async def test_block_continues_without_llm(
    db: Session, block: WeeklyReportBlock | MonthlyReportBlock, config: ReportConfig
) -> None:
    add_transaction(db, NOW, 234_000)
    add_transaction(db, NOW, -10_000)
    add_transaction(db, NOW, 10_000)
    llm = AsyncMock(side_effect=LLMUnavailable)
    ctx = RunContext(user_id=1, db=db, agent_id=None, now=NOW, llm_fn=llm)
    existing = PushItem(title="기존 알림", body="유지")
    data = {DataKey.PUSH: [existing]}

    result = await block.run(ctx, data, config)

    assert result[DataKey.REPORT]["total_spent"] == 234_000
    assert result[DataKey.REPORT]["comment"] is None
    assert result[DataKey.PUSH][0] is existing
    assert result[DataKey.PUSH][1].body.endswith("23만 4천원 썼어요.")
    assert data[DataKey.PUSH] == [existing]
    assert llm.call_args.args[1] == block.name
    assert llm.call_args.args[3] == "small"


async def test_comment_tone_and_highlights_send_only_aggregate_numbers(db: Session) -> None:
    add_transaction(db, NOW, 200, category="특정 카테고리", merchant="개인 가맹점")
    llm = AsyncMock(
        return_value=ReportComment(lines=["200원 썼어.", "{1}에 200원 썼어.", "지출은 1건이야."])
    )
    ctx = RunContext(user_id=1, db=db, agent_id=None, now=NOW, llm_fn=llm)
    config = WeeklyReportConfig(
        tone="반말", highlight_categories=["특정 카테고리"], compare_prev_week=False
    )

    result = await WeeklyReportBlock().run(ctx, {}, config)

    _, _, messages, tier, schema = llm.call_args.args
    assert tier == "small" and schema is ReportComment
    assert "반말" in messages[0]["content"]
    assert "특정 카테고리" not in str(messages)
    assert "개인 가맹점" not in str(messages)
    payload = json.loads(messages[1]["content"])
    assert payload["highlighted_amount_share_and_change"] == [[200, 100]]
    assert "previous_total_spent" not in payload
    assert result[DataKey.REPORT]["comment"].splitlines() == [
        "200원 썼어.",
        "특정 카테고리에 200원 썼어.",
        "지출은 1건이야.",
    ]
    assert result[DataKey.PUSH][0].body == "이번 주 200원 썼어."


async def test_comment_can_be_disabled(db: Session) -> None:
    llm = AsyncMock()
    ctx = RunContext(user_id=1, db=db, agent_id=None, now=NOW, llm_fn=llm)

    result = await MonthlyReportBlock().run(ctx, {}, ReportConfig(use_comment=False))

    llm.assert_not_called()
    assert result[DataKey.REPORT]["comment"] is None
    assert result[DataKey.REPORT]["total_spent"] == 0
    assert not result[DataKey.REPORT]["largest_expenses"]


async def test_budget_alert_once_per_user_month_category_and_stage(
    db: Session, report_engine: Engine
) -> None:
    config = BudgetAlertConfig(category_budgets={"식비": 101, "교통": 100})
    add_transaction(db, FEBRUARY, 80)
    add_transaction(db, FEBRUARY, 400, category="쇼핑")
    add_transaction(db, FEBRUARY, 101, user_id=2)
    db.commit()

    async def run(user_id: int = 1, now: datetime = FEBRUARY) -> list[str]:
        with Session(report_engine) as session:
            ctx = RunContext(user_id=user_id, db=session, agent_id=None, now=now)
            result = await BudgetAlertBlock().run(ctx, {}, config)
            session.commit()
            return [item.title for item in result[DataKey.PUSH]]

    assert await run() == []
    assert await run(user_id=2) == ["식비 예산 80% 도달", "식비 예산 100% 도달"]

    add_transaction(db, FEBRUARY, 1)
    db.commit()
    assert await run() == ["식비 예산 80% 도달"]
    assert await run() == []

    add_transaction(db, FEBRUARY, -1)
    db.commit()
    assert await run() == []
    add_transaction(db, FEBRUARY, 21)
    add_transaction(db, FEBRUARY, 80, category="교통")
    db.commit()
    assert await run() == ["교통 예산 80% 도달", "식비 예산 100% 도달"]
    assert await run() == []
    assert await run(now=NOW) == []

    add_transaction(db, NOW, 81)
    db.commit()
    assert await run(now=NOW) == ["식비 예산 80% 도달"]


async def test_budget_alert_runs_from_registered_engine_block(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    agent = configure_budget_agent(db, 100)
    add_transaction(db, NOW, 80)
    db.commit()
    send = AsyncMock(return_value={"accepted": 1, "failed": 0, "skipped": 0})
    monkeypatch.setattr("app.engine.runner.utcnow", lambda: NOW)
    monkeypatch.setattr("app.engine.runner.send_push", send)

    for _ in range(2):
        run = await run_agent(
            agent.id,
            RunTrigger.MANUAL_INPUT,
            {DataKey.SAVED_TRANSACTION_IDS: [1]},
            db=db,
            user_id=1,
        )
        assert run.status == RunStatus.SUCCEEDED, run.error
    assert [item.title for item in send.await_args_list[0].args[1]] == ["전체 예산 80% 도달"]
    assert send.await_args_list[1].args[1] == []


def test_budget_claim_can_retry_after_rollback(db: Session) -> None:
    claim = {"user_id": 1, "month": "2024-02", "thresholds": [("식비", 80)]}
    assert claim_budget_thresholds(db, **claim) == [("식비", 80)]
    db.rollback()
    assert claim_budget_thresholds(db, **claim) == [("식비", 80)]


def test_concurrent_budget_claims_only_one_succeeds(report_engine: Engine, db: Session) -> None:
    barrier = Barrier(2)

    def claim() -> list[tuple[str, int]]:
        with Session(report_engine) as session:
            barrier.wait(timeout=5)
            result = claim_budget_thresholds(
                session, user_id=1, month="2024-02", thresholds=[("식비", 80)]
            )
            session.commit()
            return result

    with ThreadPoolExecutor(max_workers=2) as executor:
        first, second = executor.submit(claim), executor.submit(claim)
        assert sorted([first.result(), second.result()]) == [[], [("식비", 80)]]
