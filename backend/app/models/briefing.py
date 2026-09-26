"""Briefing models — daily market-intelligence pipeline (issue #98).

Three tables back the SENSE→SCORE→WRITE→CHECK→LOG→LEARN loop:

* ``BriefingRun`` — one row per (user, day); the ``running`` row doubles as the
  double-run lock via the unique constraint.
* ``Signal`` — the persistent signal memory. Every scored signal is logged
  (not just the shortlist) so future runs can answer "what happened last
  time"; ``outcome_note``/``outcome_score`` are reserved for the weekly LEARN
  pass and need no migration later.
* ``NewsItem`` — staged SENSE input, deduped on ``guid_hash`` so re-runs are
  idempotent. ``source_kind`` reserves the seam for non-RSS fetchers.
"""

from datetime import datetime

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false as sa_false,
)

from app.database import Base


class BriefingRun(Base):
    """One daily briefing pipeline run per user per day."""

    __tablename__ = "briefing_runs"
    __table_args__ = (UniqueConstraint("user_id", "run_date"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    run_date = Column(Date, nullable=False, index=True)
    status = Column(
        String(10), nullable=False, default="running"
    )  # running|completed|failed|skipped
    started_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    completed_at = Column(DateTime, nullable=True)
    conversation_id = Column(
        Integer, ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True
    )
    view_slug = Column(String(80), nullable=False, default="daily-briefing")
    news_count = Column(Integer, nullable=True)
    signal_count = Column(Integer, nullable=True)
    shortlist_count = Column(Integer, nullable=True)
    error = Column(Text, nullable=True)

    def __repr__(self):
        return (
            f"<BriefingRun(id={self.id}, date={self.run_date}, status={self.status})>"
        )


class Signal(Base):
    """A scored signal from one briefing run — the pipeline's memory."""

    __tablename__ = "signals"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    run_id = Column(
        Integer,
        ForeignKey("briefing_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    run_date = Column(Date, nullable=False, index=True)
    subject = Column(String(80), nullable=False, index=True)  # "NVDA" or "ai-capex"
    subject_type = Column(String(10), nullable=False, default="symbol")  # symbol|theme
    signal_type = Column(String(40), nullable=False)  # earnings|guidance|macro|m&a|…
    evidence = Column(Text, nullable=False)  # the concrete, dated fact
    source_name = Column(String(120), nullable=True)
    source_url = Column(String, nullable=True)
    published_at = Column(DateTime, nullable=True)
    confidence = Column(Float, nullable=True)  # 0–1
    score = Column(Integer, nullable=True)  # 0–100
    why_now = Column(Text, nullable=True)  # one sentence
    recommended_move = Column(
        String(20), nullable=True
    )  # watch|dig-deeper|review-position|none
    included_in_briefing = Column(Boolean, nullable=False, default=False)
    outcome_note = Column(Text, nullable=True)  # reserved for LEARN
    outcome_score = Column(Float, nullable=True)  # reserved for LEARN
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    def __repr__(self):
        return f"<Signal(id={self.id}, subject={self.subject!r}, score={self.score})>"


class NewsItem(Base):
    """A staged raw news item (SENSE input), deduped on guid_hash."""

    __tablename__ = "news_items"

    id = Column(Integer, primary_key=True, autoincrement=True)
    guid_hash = Column(String(64), nullable=False, unique=True, index=True)
    feed_name = Column(String(120), nullable=False)
    feed_url = Column(String, nullable=False)
    title = Column(Text, nullable=False)
    link = Column(String, nullable=False)
    summary = Column(Text, nullable=True)
    source_kind = Column(String(20), nullable=False, default="rss")
    source_tier = Column(Integer, nullable=False, default=3, server_default="3")
    published_missing = Column(
        Boolean, nullable=False, default=False, server_default=sa_false()
    )
    published_at = Column(DateTime, nullable=True)
    fetched_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    def __repr__(self):
        return f"<NewsItem(id={self.id}, feed={self.feed_name!r}, title={self.title[:40]!r})>"


class NewsSymbolLink(Base):
    """A staged headline linked to a symbol it mentions (issue #183).

    A join table (not a JSON column on ``NewsItem``) so symbol -> news is an
    indexable query. Unique per (item, symbol) keeps re-linking idempotent.
    """

    __tablename__ = "news_symbol_links"
    __table_args__ = (UniqueConstraint("news_item_id", "symbol"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    news_item_id = Column(
        Integer,
        ForeignKey("news_items.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    symbol = Column(String(20), nullable=False, index=True)
    match_kind = Column(String(10), nullable=False)  # ticker|name
    matched_text = Column(String(200), nullable=False)

    def __repr__(self):
        return f"<NewsSymbolLink(item={self.news_item_id}, symbol={self.symbol!r})>"
