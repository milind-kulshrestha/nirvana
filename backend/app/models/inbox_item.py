"""InboxItem model — persistent proactive feed from autonomous companion jobs.

Surfaces triggered alerts, autonomous alert investigations, completed daily
briefings, scheduled workflow outputs, and weekly signal-outcome reviews in one
unified, durable feed so nothing disappears with an ephemeral toast.
"""

from datetime import datetime

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
)

from app.database import Base


class InboxItem(Base):
    """One proactive notification or autonomous output waiting for the user."""

    __tablename__ = "inbox_items"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # alert_triggered | alert_investigation | briefing_ready | workflow_completed | outcome_review
    kind = Column(String(40), nullable=False, index=True)
    symbol = Column(String(40), nullable=True, index=True)
    title = Column(String(200), nullable=False)
    summary = Column(Text, nullable=True)
    # unread | read | snoozed | dismissed
    status = Column(String(20), nullable=False, default="unread", index=True)
    snoozed_until = Column(DateTime, nullable=True, index=True)
    alert_id = Column(Integer, nullable=True)
    conversation_id = Column(Integer, nullable=True)
    view_slug = Column(String(120), nullable=True)
    meta_json = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)

    def __repr__(self):
        return (
            f"<InboxItem(id={self.id}, kind={self.kind!r}, "
            f"symbol={self.symbol!r}, status={self.status!r})>"
        )
