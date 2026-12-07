"""Alembic 마이그레이션이 모델과 일치하는지 확인한다."""

from datetime import UTC, datetime
from pathlib import Path

from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import (
    Column,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    create_engine,
    inspect,
    select,
)

from alembic import command
from app.db import Base
from app.models import NotificationPlan, User, budget_alert_claims

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _config(url: str) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.set_main_option("sqlalchemy.url", url)
    config.attributes["configure_logger"] = False
    return config


def test_upgrade_matches_models_and_downgrade(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'migrate.db'}"
    config = _config(url)
    command.upgrade(config, "head")

    engine = create_engine(url)
    with engine.connect() as connection:
        diff = compare_metadata(MigrationContext.configure(connection), Base.metadata)
    assert diff == []
    assert "transactions" in inspect(engine).get_table_names()

    command.downgrade(config, "0002")
    assert not inspect(engine).has_table(budget_alert_claims.name)
    assert inspect(engine).has_table("transactions")

    command.upgrade(config, "head")
    assert inspect(engine).has_table(budget_alert_claims.name)
    command.downgrade(config, "base")
    assert set(inspect(engine).get_table_names()) <= {"alembic_version"}
    engine.dispose()


def test_budget_alert_migration_preserves_existing_claims(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'existing.db'}"
    config = _config(url)
    command.upgrade(config, "0002")
    engine = create_engine(url)
    legacy_claims = Table(
        "ledger_budget_alert_claims",
        MetaData(),
        Column("user_id", ForeignKey(User.id, ondelete="CASCADE"), primary_key=True),
        Column("month", String(7), primary_key=True),
        Column("category", String(50), primary_key=True),
        Column("threshold", Integer, primary_key=True),
    )
    with engine.begin() as connection:
        connection.execute(User.__table__.insert().values(id=1, device_token="test-token-hash"))
        legacy_claims.create(connection)
        connection.execute(
            legacy_claims.insert().values(user_id=1, month="2026-12", category="식비", threshold=80)
        )

    command.upgrade(config, "head")
    with engine.connect() as connection:
        assert connection.execute(budget_alert_claims.select()).one() == (1, "2026-12", "식비", 80)
    engine.dispose()


def test_briefing_migration_reclassifies_existing_rows(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'briefing.db'}"
    config = _config(url)
    command.upgrade(config, "0005")
    engine = create_engine(url)
    plans = NotificationPlan.__table__
    with engine.begin() as connection:
        connection.execute(User.__table__.insert().values(id=1, device_token="briefing-user"))
        connection.execute(
            plans.insert(),
            [
                {
                    "user_id": 1,
                    "plan_id": plan_id,
                    "kind": "other",
                    "fire_at": datetime(2026, 12, 7, tzinfo=UTC),
                    "title": "알림",
                }
                for plan_id in ("briefing-2026-12-07", "other-1")
            ],
        )

    command.upgrade(config, "head")
    with engine.connect() as connection:
        rows = connection.execute(select(plans.c.plan_id, plans.c.kind))
        kinds = {plan_id: kind for plan_id, kind in rows}
    assert kinds == {"briefing-2026-12-07": "briefing", "other-1": "other"}

    command.downgrade(config, "0005")
    with engine.connect() as connection:
        assert connection.execute(select(plans.c.kind)).scalars().all() == ["other", "other"]
    engine.dispose()


def test_assignment_details_migration_up_down(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'details.db'}"
    config = _config(url)
    command.upgrade(config, "0010")
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(User.__table__.insert().values(id=1, device_token="details-user"))
        connection.exec_driver_sql(
            "INSERT INTO assignments (user_id, title, due_at, done, created_at) "
            "VALUES (1, '가짜 과제', '2026-12-10 14:59:00.000000', 0, '2026-12-01 00:00:00.000000')"
        )

    new_columns = {"kind", "description", "details_json", "submitted_at", "source"}
    command.upgrade(config, "0011")
    columns = {c["name"] for c in inspect(engine).get_columns("assignments")}
    assert new_columns <= columns
    with engine.connect() as connection:
        row = connection.exec_driver_sql(
            "SELECT title, kind, description, details_json, submitted_at, source FROM assignments"
        ).one()
    assert row == (
        "가짜 과제",
        None,
        None,
        None,
        None,
        None,
    )  # 기존 과제는 그대로, 상세는 비어 있음

    command.downgrade(config, "0010")
    columns = {c["name"] for c in inspect(engine).get_columns("assignments")}
    assert not (new_columns & columns)
    with engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT title FROM assignments").scalar() == "가짜 과제"
    engine.dispose()
