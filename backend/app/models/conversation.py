"""Conversation model for AI agent chat sessions."""
from datetime import datetime
from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, JSON
from sqlalchemy.orm import relationship

from app.database import Base


class Conversation(Base):
    """Conversation model for tracking AI agent chat sessions."""

    __tablename__ = "conversations"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )
    session_memory = Column(JSON, nullable=True, default=None)

    # Live composition columns (Agent Workspace plan, 2026-05-05).
    # Each turn rebuilds the prompt from the *current* file contents referenced
    # by these slugs — there is no frozen snapshot. Editing the agent / skill /
    # MCP / instruction file propagates to the next turn.
    agent_slug = Column(String(100), nullable=True)
    skill_slugs = Column(JSON, nullable=True, default=None)
    mcp_server_slugs = Column(JSON, nullable=True, default=None)
    custom_instruction_slugs = Column(JSON, nullable=True, default=None)
    model = Column(String(100), nullable=True)

    # Relationships
    user = relationship("User", back_populates="conversations")
    messages = relationship(
        "Message", back_populates="conversation", cascade="all, delete-orphan",
        order_by="Message.created_at"
    )
    memory_facts = relationship("MemoryFact", back_populates="conversation")
    pending_actions = relationship(
        "PendingAction", back_populates="conversation", cascade="all, delete-orphan"
    )

    def __repr__(self):
        return f"<Conversation(id={self.id}, user_id={self.user_id}, title={self.title})>"
