"""조용한 시간 설정, 미룬 서버 푸시, 과제 가져온 시각(U2c)."""

import sqlalchemy as sa
from alembic import op

import app.db

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("assignments") as batch:
        batch.add_column(sa.Column("imported_at", app.db.UTCDateTime(timezone=True), nullable=True))
    with op.batch_alter_table("today_settings") as batch:
        batch.add_column(sa.Column("quiet_start", sa.String(length=5), nullable=True))
        batch.add_column(sa.Column("quiet_end", sa.String(length=5), nullable=True))
    op.create_table(
        "deferred_pushes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("send_at", app.db.UTCDateTime(timezone=True), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("deeplink", sa.String(length=300), nullable=True),
        sa.Column("created_at", app.db.UTCDateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_deferred_pushes_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_deferred_pushes")),
    )
    with op.batch_alter_table("deferred_pushes") as batch:
        batch.create_index(batch.f("ix_deferred_pushes_user_id"), ["user_id"], unique=False)
        batch.create_index(batch.f("ix_deferred_pushes_send_at"), ["send_at"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("deferred_pushes") as batch:
        batch.drop_index(batch.f("ix_deferred_pushes_send_at"))
        batch.drop_index(batch.f("ix_deferred_pushes_user_id"))
    op.drop_table("deferred_pushes")
    with op.batch_alter_table("today_settings") as batch:
        batch.drop_column("quiet_end")
        batch.drop_column("quiet_start")
    with op.batch_alter_table("assignments") as batch:
        batch.drop_column("imported_at")
