"""Record the addition of the skipped_llm run status.

Revision ID: 0002
Revises: 0001
"""

revision: str = "0002"
down_revision: str = "0001"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """The existing VARCHAR(20) column already accepts skipped_llm."""


def downgrade() -> None:
    """Preserve all run history because the column is unchanged."""
