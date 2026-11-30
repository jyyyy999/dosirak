"""Register budget alert claims in the database schema.

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from sqlalchemy.schema import CreateTable

from alembic import op

revision: str = "0003"
down_revision: str = "0002"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    metadata = sa.MetaData()
    sa.Table("users", metadata, sa.Column("id", sa.Integer, primary_key=True))
    claims = sa.Table(
        "ledger_budget_alert_claims",
        metadata,
        sa.Column("user_id", sa.Integer, nullable=False),
        sa.Column("month", sa.String(7), nullable=False),
        sa.Column("category", sa.String(50), nullable=False),
        sa.Column("threshold", sa.Integer, nullable=False),
        sa.PrimaryKeyConstraint(
            "user_id", "month", "category", "threshold", name="pk_ledger_budget_alert_claims"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_ledger_budget_alert_claims_user_id_users",
            ondelete="CASCADE",
        ),
    )
    # 이전 버전에서 첫 알림과 함께 만든 테이블의 중복 방지 기록을 보존한다.
    op.execute(CreateTable(claims, if_not_exists=True))


def downgrade() -> None:
    op.drop_table("ledger_budget_alert_claims")
