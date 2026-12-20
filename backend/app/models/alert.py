"""Alert model — persisted price alert / background monitor (issue #77).

One row per user-created alert. ``condition_type`` names an evaluator in the
extensible registry (``app.lib.alerts.registry``); ``params`` carries the
condition-specific arguments (e.g. ``{"threshold": 200.0}`` for ``price_above``).
Decoupling the condition from the schema means adding a new alert kind requires
registering an evaluator, not a migration.

Status lifecycle: ``armed`` → ``triggered`` (one-shot) → ``disabled``. A
``repeat`` alert re-arms after firing instead of staying ``triggered``.
"""

from datetime import datetime

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    String,
)

from app.database import Base


class Alert(Base):
    """A single persisted price alert evaluated by the monitor harness."""

    __tablename__ = "alerts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # 80 chars: fits prefixed prediction-market symbols (PM:<id> / KX:<ticker>).
    symbol = Column(String(80), nullable=False)
    condition_type = Column(String(40), nullable=False)  # registry evaluator key
    params = Column(JSON, nullable=False, default=dict)
    repeat = Column(Boolean, nullable=False, default=False)
    status = Column(
        String(10), nullable=False, default="armed"
    )  # armed|triggered|disabled
    message = Column(String, nullable=True)
    # Autonomous companion action when this alert trips:
    # "notify" (default) | "investigate" (headless agent turn) | "run_workflow"
    on_trigger = Column(String(20), nullable=True, default="notify")
    on_trigger_prompt = Column(String, nullable=True)
    on_trigger_view_slug = Column(String(120), nullable=True)
    last_triggered_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    def __repr__(self):
        return (
            f"<Alert(id={self.id}, symbol={self.symbol!r}, "
            f"condition={self.condition_type!r}, status={self.status})>"
        )
