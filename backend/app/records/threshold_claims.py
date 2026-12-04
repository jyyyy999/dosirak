from sqlalchemy import Column, Date, ForeignKey, Integer, String, Table

from app.db import Base

claims = Table(
    "threshold_alert_claims",
    Base.metadata,
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("agent_id", Integer, ForeignKey("agents.id", ondelete="CASCADE"), primary_key=True),
    Column("rule", String(64), primary_key=True),
    Column("period_start", Date, primary_key=True),
)
