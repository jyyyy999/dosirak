"""classify existing morning briefings

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

plans = sa.table("notification_plans", sa.column("kind"), sa.column("plan_id"))


def upgrade() -> None:
    op.execute(
        plans.update()
        .where(plans.c.kind == "other", plans.c.plan_id.startswith("briefing-"))
        .values(kind="briefing")
    )


def downgrade() -> None:
    op.execute(plans.update().where(plans.c.kind == "briefing").values(kind="other"))
