"""StateLog model — append-only audit trail for dashboard mutations."""
from datetime import datetime
from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, JSON

from app.database import Base


class StateLog(Base):
    """Append-only log of state mutations. Never update or delete rows."""

    __tablename__ = "state_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    conversation_id = Column(Integer, nullable=True, index=True)
    action_type = Column(String(80), nullable=False)
    before_json = Column(JSON, nullable=True)
    after_json = Column(JSON, nullable=True)
    applied_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    pending_action_id = Column(Integer, nullable=True)
    source = Column(String(40), default="harness", nullable=False)
    trigger = Column(String(32), nullable=True)

    def __repr__(self):
        return f"<StateLog(id={self.id}, action_type={self.action_type}, user_id={self.user_id})>"
