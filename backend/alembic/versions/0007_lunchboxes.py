"""사용자별 기본 도시락 생성 및 기존 반찬 이동."""
from alembic import op
import sqlalchemy as sa

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table("lunchboxes",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("icon", sa.String(64), nullable=False),
        sa.Column("position", sa.Integer, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_lunchboxes_user_id", "lunchboxes", ["user_id"])
    # SQLite에서 참조되는 agents 테이블을 재생성하면 기존 자식 행이 삭제될 수 있다.
    if op.get_context().dialect.name == "sqlite":
        op.execute("ALTER TABLE agents ADD COLUMN lunchbox_id INTEGER REFERENCES lunchboxes(id)")
    else:
        op.add_column("agents", sa.Column("lunchbox_id", sa.Integer, sa.ForeignKey("lunchboxes.id")))
    op.execute("INSERT INTO lunchboxes (user_id,name,icon,position,created_at) "
               "SELECT id,'기본 도시락','basket',0,CURRENT_TIMESTAMP FROM users")
    op.execute("UPDATE agents SET lunchbox_id=(SELECT id FROM lunchboxes WHERE user_id=agents.user_id)")


def downgrade() -> None:
    if op.get_context().dialect.name == "sqlite":
        op.execute("ALTER TABLE agents DROP COLUMN lunchbox_id")
    else:
        op.drop_column("agents", "lunchbox_id")
    op.drop_table("lunchboxes")
