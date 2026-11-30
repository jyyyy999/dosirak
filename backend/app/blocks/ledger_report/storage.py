"""월 예산 푸시의 중복 방지 기록."""

from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.models import budget_alert_claims


def claim_budget_thresholds(
    db: Session, *, user_id: int, month: str, thresholds: list[tuple[str, int]]
) -> list[tuple[str, int]]:
    connection = db.connection()
    insert = postgres_insert if connection.dialect.name == "postgresql" else sqlite_insert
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
