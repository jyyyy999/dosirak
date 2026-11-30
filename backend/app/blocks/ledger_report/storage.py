"""월 예산 푸시의 중복 방지 기록."""

from sqlalchemy import (
    Column,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    func,
    inspect,
    select,
)
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateTable

from app.models import User

budget_alert_claims = Table(
    "ledger_budget_alert_claims",
    MetaData(),
    Column("user_id", ForeignKey(User.id, ondelete="CASCADE"), primary_key=True),
    Column("month", String(7), primary_key=True),
    Column("category", String(50), primary_key=True),
    Column("threshold", Integer, primary_key=True),
)


def claim_budget_thresholds(
    db: Session, *, user_id: int, month: str, thresholds: list[tuple[str, int]]
) -> list[tuple[str, int]]:
    connection = db.connection()
    postgres = connection.dialect.name == "postgresql"
    # TODO(w0): 공용 Alembic 마이그레이션에 테이블을 등록하고 최초 사용 시 DDL을 제거한다.
    if not inspect(connection).has_table(budget_alert_claims.name):
        if postgres:
            connection.execute(
                select(func.pg_advisory_xact_lock(func.hashtext(budget_alert_claims.name)))
            )
        connection.execute(CreateTable(budget_alert_claims, if_not_exists=True))

    insert = postgres_insert if postgres else sqlite_insert
    claim = (
        insert(budget_alert_claims)
        .values(
            [
                {"user_id": user_id, "month": month, "category": category, "threshold": threshold}
                for category, threshold in thresholds
            ]
        )
        .on_conflict_do_nothing()
        .returning(budget_alert_claims.c.category, budget_alert_claims.c.threshold)
    )
    claimed = {(category, threshold) for category, threshold in connection.execute(claim)}
    return [key for key in thresholds if key in claimed]
