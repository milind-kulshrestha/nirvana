"""CalendarEvent model — cached macro/earnings/corporate-events calendar.

One row per event from FRED (macro releases) or Nasdaq (earnings, dividends,
IPOs, splits). Populated by ``app.lib.calendar_service.refresh_calendar_cache``
and served read-only to the ``/calendar`` dashboard. The natural key
``(event_type, title, event_date, ticker)`` makes refresh idempotent.
"""

from datetime import datetime

from sqlalchemy import (
    Column,
    Date,
    DateTime,
    Index,
    Integer,
    JSON,
    String,
    UniqueConstraint,
)

from app.database import Base


class CalendarEvent(Base):
    """A single calendar event (macro release or corporate/earnings event)."""

    __tablename__ = "calendar_events"
    __table_args__ = (
        UniqueConstraint(
            "event_type",
            "title",
            "event_date",
            "ticker",
            name="uq_calendar_event",
        ),
        Index("idx_calendar_date", "event_date"),
        Index("idx_calendar_type", "event_type"),
        Index("idx_calendar_ticker", "ticker"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    event_type = Column(String(20), nullable=False)  # macro|earnings|dividend|ipo|split
    title = Column(String, nullable=False)
    event_date = Column(Date, nullable=False)
    event_time = Column(String(10), nullable=True)  # BMO|AMC|TNS or HH:MM
    ticker = Column(String(20), nullable=True)  # NULL for macro events
    importance = Column(String(10), nullable=False, default="medium")  # high|medium|low
    source = Column(String(20), nullable=False)  # fred|nasdaq|yfinance
    meta_json = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    def __repr__(self):
        return (
            f"<CalendarEvent(id={self.id}, type={self.event_type}, "
            f"title={self.title!r}, date={self.event_date})>"
        )
