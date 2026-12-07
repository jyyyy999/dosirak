"""과제 상세(학교 가져오기로 읽은 종류·설명·항목·첨부 이름·제출 시각·출처)."""

import sqlalchemy as sa
from alembic import op

import app.db

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("assignments") as batch:
        batch.add_column(sa.Column("kind", sa.String(length=20), nullable=True))
        batch.add_column(sa.Column("description", sa.Text(), nullable=True))
        batch.add_column(sa.Column("details_json", sa.JSON(), nullable=True))
        batch.add_column(
            sa.Column("submitted_at", app.db.UTCDateTime(timezone=True), nullable=True)
        )
        batch.add_column(sa.Column("source", sa.String(length=30), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("assignments") as batch:
        batch.drop_column("source")
        batch.drop_column("submitted_at")
        batch.drop_column("details_json")
        batch.drop_column("description")
        batch.drop_column("kind")
