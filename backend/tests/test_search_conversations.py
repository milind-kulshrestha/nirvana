"""Tests for the search_conversations agent tool (issue #127).

A lean, agent-driven grep primitive over past conversations:
- browse mode (no query) lists recent conversations
- search mode (query) returns flat matches: conversation id + message id + snippet
- scroll mode (around_message_id) returns a context window around a message
- empty results are not an error; a missing FTS index IS an error state
- dual-mode: SQLite uses FTS5, Postgres falls back to ILIKE
"""

import datetime

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.database import Base, ensure_message_fts
from app.lib.agent.builtin_tools import handle_search_conversations
from app.lib.agent.tool_protocol import ToolContext
from app.models.conversation import Conversation
from app.models.message import Message
from app.models.user import User


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(bind=engine)
    ensure_message_fts(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    session.add(User(id=1, email="local@nirvana.app", password_hash="x"))
    session.commit()
    yield session
    session.close()


@pytest.fixture
def ctx(db):
    return ToolContext(db=db, user_id=1, conversation_id=None)


def _conv(db, title, minutes_ago=0, user_id=1):
    now = datetime.datetime.utcnow()
    ts = now - datetime.timedelta(minutes=minutes_ago)
    conv = Conversation(user_id=user_id, title=title, created_at=ts, updated_at=ts)
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return conv


def _msg(db, conv, role, content, minutes_ago=0):
    now = datetime.datetime.utcnow()
    msg = Message(
        conversation_id=conv.id,
        role=role,
        content=content,
        created_at=now - datetime.timedelta(minutes=minutes_ago),
    )
    db.add(msg)
    db.commit()
    db.refresh(msg)
    return msg


@pytest.mark.asyncio
async def test_browse_lists_recent_conversations(db, ctx):
    older = _conv(db, "Old ETF chat", minutes_ago=60)
    newer = _conv(db, "NVDA thesis", minutes_ago=5)
    _msg(db, older, "user", "hello")
    _msg(db, newer, "user", "what about NVDA")

    result = await handle_search_conversations({}, ctx)

    assert not result.is_error
    convs = result.output["conversations"]
    # newest first
    assert convs[0]["id"] == newer.id
    assert convs[0]["title"] == "NVDA thesis"
    assert convs[0]["message_count"] == 1
    assert {c["id"] for c in convs} == {older.id, newer.id}


@pytest.mark.asyncio
async def test_search_returns_flat_matches_with_snippet(db, ctx):
    conv = _conv(db, "NVDA thesis")
    hit = _msg(
        db, conv, "user", "My NVDA thesis is that datacenter demand keeps growing"
    )
    _msg(db, conv, "assistant", "Understood, tracking AMD instead")

    result = await handle_search_conversations({"query": "NVDA thesis"}, ctx)

    assert not result.is_error
    matches = result.output["matches"]
    assert len(matches) == 1
    m = matches[0]
    assert m["conversation_id"] == conv.id
    assert m["message_id"] == hit.id
    assert m["role"] == "user"
    assert "NVDA" in m["snippet"]
    assert m["conversation_title"] == "NVDA thesis"


@pytest.mark.asyncio
async def test_search_empty_is_not_an_error(db, ctx):
    conv = _conv(db, "AAPL chat")
    _msg(db, conv, "user", "talk about apple")

    result = await handle_search_conversations({"query": "tesla"}, ctx)

    assert not result.is_error
    assert result.output["matches"] == []


@pytest.mark.asyncio
async def test_search_only_returns_own_conversations(db, ctx):
    db.add(User(id=2, email="other@nirvana.app", password_hash="x"))
    db.commit()
    mine = _conv(db, "mine", user_id=1)
    theirs = _conv(db, "theirs", user_id=2)
    _msg(db, mine, "user", "secret sauce recipe")
    _msg(db, theirs, "user", "secret sauce recipe")

    result = await handle_search_conversations({"query": "secret sauce"}, ctx)

    assert not result.is_error
    conv_ids = {m["conversation_id"] for m in result.output["matches"]}
    assert conv_ids == {mine.id}
    assert theirs.id not in conv_ids


@pytest.mark.asyncio
async def test_search_paging_with_limit_and_offset(db, ctx):
    conv = _conv(db, "many")
    for i in range(5):
        _msg(db, conv, "user", f"widget number {i}", minutes_ago=5 - i)

    page1 = await handle_search_conversations({"query": "widget", "limit": 2}, ctx)
    page2 = await handle_search_conversations(
        {"query": "widget", "limit": 2, "offset": 2}, ctx
    )

    assert len(page1.output["matches"]) == 2
    assert len(page2.output["matches"]) == 2
    ids1 = {m["message_id"] for m in page1.output["matches"]}
    ids2 = {m["message_id"] for m in page2.output["matches"]}
    assert ids1.isdisjoint(ids2)


@pytest.mark.asyncio
async def test_scroll_returns_window_around_message(db, ctx):
    conv = _conv(db, "thread")
    msgs = [_msg(db, conv, "user", f"line {i}", minutes_ago=10 - i) for i in range(6)]
    target = msgs[3]

    result = await handle_search_conversations(
        {"around_message_id": target.id, "window": 1}, ctx
    )

    assert not result.is_error
    window = result.output["messages"]
    contents = [m["content"] for m in window]
    # target plus one on each side
    assert contents == ["line 2", "line 3", "line 4"]
    assert result.output["conversation_id"] == conv.id


@pytest.mark.asyncio
async def test_scroll_missing_message_is_error(db, ctx):
    result = await handle_search_conversations({"around_message_id": 99999}, ctx)
    assert result.is_error


@pytest.mark.asyncio
async def test_missing_fts_index_is_error_state(db, ctx):
    # Simulate an old install that never built the FTS index.
    db.execute(text("DROP TABLE IF EXISTS messages_fts"))
    db.commit()

    result = await handle_search_conversations({"query": "anything"}, ctx)

    assert result.is_error
    assert result.error_code == "fts_unavailable"


@pytest.mark.asyncio
async def test_fts_index_is_incremental(db, ctx):
    # A message inserted AFTER index creation must be searchable without a
    # manual rebuild — proves the trigger keeps the index in sync.
    conv = _conv(db, "incremental")
    late = _msg(db, conv, "user", "quantum computing breakthrough")

    result = await handle_search_conversations({"query": "quantum"}, ctx)

    assert not result.is_error
    assert result.output["matches"][0]["message_id"] == late.id


@pytest.mark.asyncio
async def test_postgres_mode_uses_like_fallback(db, ctx, monkeypatch):
    # In Postgres mode there is no FTS5 table; the tool must fall back to a
    # LIKE scan over the live messages table and still return matches.
    from app.config import Settings

    monkeypatch.setattr(Settings, "is_sqlite", property(lambda self: False))
    conv = _conv(db, "cloud chat")
    hit = _msg(db, conv, "user", "cloud gross margin expansion")

    result = await handle_search_conversations({"query": "margin"}, ctx)

    assert not result.is_error
    matches = result.output["matches"]
    assert len(matches) == 1
    assert matches[0]["message_id"] == hit.id
