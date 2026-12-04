"""LLM 사용량에 프롬프트 캐시 쓰기·읽기 토큰."""
import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("llm_usage") as batch:
        batch.add_column(
            sa.Column("cache_creation_input_tokens", sa.Integer, nullable=False, server_default="0")
        )
        batch.add_column(
            sa.Column("cache_read_input_tokens", sa.Integer, nullable=False, server_default="0")
        )


def downgrade() -> None:
    with op.batch_alter_table("llm_usage") as batch:
        batch.drop_column("cache_read_input_tokens")
        batch.drop_column("cache_creation_input_tokens")
