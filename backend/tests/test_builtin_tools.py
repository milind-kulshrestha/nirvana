# backend/tests/test_builtin_tools.py
import pytest
from unittest.mock import MagicMock, patch
from app.lib.agent.tool_protocol import ToolContext, ToolClassification
from app.lib.agent.builtin_tools import build_builtin_registry


@pytest.fixture
def ctx():
    db = MagicMock()
    return ToolContext(db=db, user_id=1, conversation_id=1)


def test_registry_has_all_tools():
    reg = build_builtin_registry()
    expected = {
        "get_quote",
        "watchlist",  # composite folds the 6 legacy watchlist tools (epic #217)
        "get_price_history",
        "get_stock_metrics",
        "search_symbol",
        "propose_action",
        "get_user_memory",
        "create_monitor",
        "export_report",
        "query_market_data",
        "heartbeat",
        "skill",
    }
    assert expected.issubset(reg.names)


def test_read_tools_classified_correctly():
    reg = build_builtin_registry()
    read_tools = {
        "get_quote",
        "get_price_history",
        "get_stock_metrics",
        "search_symbol",
        "get_user_memory",
        "query_market_data",
        "skill",
    }
    for name in read_tools:
        tool = reg.get(name)
        assert tool is not None, f"Missing tool: {name}"
        assert tool.classification == ToolClassification.READ, f"{name} should be READ"


def test_watchlist_composite_registered():
    """The six legacy watchlist tools are folded into one composite (epic #217).
    Per-operation classification is asserted in test_register_domain.py."""
    reg = build_builtin_registry()
    assert reg.get("watchlist") is not None
    for legacy in (
        "get_watchlists",
        "get_watchlist_items",
        "create_watchlist",
        "add_to_watchlist",
        "remove_from_watchlist",
        "delete_watchlist",
    ):
        assert reg.get(legacy) is None, f"legacy {legacy} should be folded away"


def test_write_tools_classified_correctly():
    reg = build_builtin_registry()
    write_tools = {"propose_action", "create_monitor", "export_report", "heartbeat"}
    for name in write_tools:
        tool = reg.get(name)
        assert tool is not None, f"Missing tool: {name}"
        assert tool.classification == ToolClassification.WRITE, (
            f"{name} should be WRITE"
        )


@pytest.mark.asyncio
async def test_get_quote_handler(ctx):
    reg = build_builtin_registry()
    tool = reg.get("get_quote")
    quote_env = {
        "data": {
            "price": 150.0,
            "change": 1.5,
            "change_percent": 1.0,
            "volume": 1000000,
        },
        "meta": {
            "symbol": "AAPL",
            "as_of": "2026-05-10T00:00:00+00:00",
            "source": "yfinance",
            "ttl_seconds": 900,
            "is_stale": False,
        },
    }
    ma_env = {
        "data": 145.0,
        "meta": {
            "symbol": "AAPL",
            "source": "cache",
            "ttl_seconds": 86400,
            "is_stale": False,
            "as_of": "2026-05-10T00:00:00+00:00",
        },
    }
    with patch(
        "app.lib.agent.builtin_tools.market_data.get_quote", return_value=quote_env
    ):
        with patch(
            "app.lib.agent.builtin_tools.market_data.get_ma_200", return_value=ma_env
        ):
            result = await tool.handler({"symbol": "AAPL"}, ctx)
    assert not result.is_error
    assert result.output["data"]["price"] == 150.0
    assert result.output["data"]["ma_200"] == 145.0
    assert result.output["meta"]["symbol"] == "AAPL"
    assert "is_stale" in result.output["meta"]


@pytest.mark.asyncio
async def test_get_watchlists_handler(ctx):
    mock_watchlist = MagicMock()
    mock_watchlist.id = 1
    mock_watchlist.name = "Tech"
    mock_watchlist.items = [MagicMock(), MagicMock()]
    mock_watchlist.created_at = MagicMock()
    mock_watchlist.created_at.isoformat.return_value = "2026-01-01"
    ctx.db.query.return_value.filter.return_value.all.return_value = [mock_watchlist]

    reg = build_builtin_registry()
    result = await reg.get("watchlist").handler({"operation": "list"}, ctx)
    assert not result.is_error
    assert result.output[0]["name"] == "Tech"
    assert result.output[0]["item_count"] == 2


@pytest.mark.asyncio
async def test_create_watchlist_handler(ctx):
    reg = build_builtin_registry()
    existing_query = MagicMock()
    existing_query.filter.return_value.first.return_value = None
    count_query = MagicMock()
    count_query.filter.return_value.scalar.return_value = 0
    ctx.db.query.side_effect = [existing_query, count_query]
    ctx.db.refresh = MagicMock(side_effect=lambda x: setattr(x, "id", 1))

    result = await reg.get("watchlist").handler(
        {"operation": "create", "name": "Tech"}, ctx
    )
    assert not result.is_error
    assert result.output["status"] == "created"
    ctx.db.add.assert_called_once()
    ctx.db.commit.assert_called_once()


@pytest.mark.asyncio
async def test_create_watchlist_is_idempotent_for_existing_name(ctx):
    reg = build_builtin_registry()
    existing = MagicMock()
    existing.id = 7
    existing.name = "Tech"
    existing_query = MagicMock()
    existing_query.filter.return_value.first.return_value = existing
    ctx.db.query.return_value = existing_query

    result = await reg.get("watchlist").handler(
        {"operation": "create", "name": " tech "}, ctx
    )
    assert not result.is_error
    assert result.output == {"id": 7, "name": "Tech", "status": "exists"}
    ctx.db.add.assert_not_called()
    ctx.db.commit.assert_not_called()


@pytest.mark.asyncio
async def test_create_watchlist_rejects_empty_name(ctx):
    reg = build_builtin_registry()
    result = await reg.get("watchlist").handler(
        {"operation": "create", "name": ""}, ctx
    )
    assert result.is_error
    # Empty (or missing) name → clear handler-validated error naming the param.
    assert "name" in result.error.lower()


@pytest.mark.asyncio
async def test_create_watchlist_seeds_optional_symbols():
    """create_watchlist accepts optional symbols[] so one confirmation can
    create + populate atomically (GH #19 compounding wrinkle)."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.database import Base
    from app.models.user import User
    from app.models.watchlist import Watchlist
    from app.models.watchlist_item import WatchlistItem

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    session.add(User(id=1, email="t@t.com", password_hash="x"))
    session.commit()

    reg = build_builtin_registry()
    local_ctx = ToolContext(db=session, user_id=1, conversation_id=1)
    result = await reg.get("watchlist").handler(
        {
            "operation": "create",
            "name": "Memory Stocks",
            "symbols": ["mu", "sk hynix", "MU", "WDC", ""],
        },
        local_ctx,
    )
    assert not result.is_error
    assert result.output["status"] == "created"
    # Dedup (MU appears twice) + uppercased + blanks dropped.
    assert result.output["symbols_added"] == ["MU", "SK HYNIX", "WDC"]

    wl = session.query(Watchlist).filter(Watchlist.user_id == 1).first()
    items = (
        session.query(WatchlistItem).filter(WatchlistItem.watchlist_id == wl.id).all()
    )
    assert {i.symbol for i in items} == {"MU", "SK HYNIX", "WDC"}
    session.close()


@pytest.mark.asyncio
async def test_create_watchlist_has_no_count_cap():
    """Creating beyond the old 10-watchlist limit must succeed (GH #28).

    The cap lived only in the agent tool (not the REST route), so an Ask-gated
    create at the limit returned an error at execute time → the pending action
    was marked ``rejected`` and the user saw a silently stuck confirm chip.
    """
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.database import Base
    from app.models.user import User
    from app.models.watchlist import Watchlist

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    session.add(User(id=1, email="t@t.com", password_hash="x"))
    # Already at the old cap of 10 watchlists.
    for n in range(10):
        session.add(Watchlist(user_id=1, name=f"List {n}"))
    session.commit()

    reg = build_builtin_registry()
    local_ctx = ToolContext(db=session, user_id=1, conversation_id=1)
    result = await reg.get("watchlist").handler(
        {"operation": "create", "name": "Eleventh"}, local_ctx
    )

    assert not result.is_error
    assert result.output["status"] == "created"
    assert session.query(Watchlist).filter(Watchlist.user_id == 1).count() == 11
    session.close()


def test_etf_tools_in_registry():
    reg = build_builtin_registry()
    for name in (
        "get_etf_snapshot",
        "get_etf_holdings",
        "add_etf_symbol",
        "remove_etf_symbol",
    ):
        assert reg.get(name) is not None, f"Missing tool: {name}"


def test_etf_read_tools_classified():
    reg = build_builtin_registry()
    for name in ("get_etf_snapshot", "get_etf_holdings"):
        assert reg.get(name).classification == ToolClassification.READ


def test_etf_write_tools_classified():
    reg = build_builtin_registry()
    for name in ("add_etf_symbol", "remove_etf_symbol"):
        assert reg.get(name).classification == ToolClassification.WRITE


# ---------------------------------------------------------------------------
# Artifact tools: save_research / get_research / save_view / get_view
# ---------------------------------------------------------------------------


@pytest.fixture
def nirvana_home(tmp_path, monkeypatch):
    """Redirect ~/.nirvana to a temp dir and reset artifact-kind caches."""
    monkeypatch.setenv("HOME", str(tmp_path))

    from app.lib.files import base

    monkeypatch.setattr(base, "NIRVANA_ROOT", tmp_path / ".nirvana")
    (tmp_path / ".nirvana").mkdir()

    from app.lib.files import research, views

    for mod in (research, views):
        mod._cache.clear()
        mod._cache_loaded = False
        mod._cache_fingerprint = (0.0, 0)

    yield tmp_path


def test_artifact_tools_in_registry():
    reg = build_builtin_registry()
    for name in ("save_research", "get_research", "save_view", "get_view"):
        assert reg.get(name) is not None, f"Missing tool: {name}"


def test_artifact_tools_classified():
    reg = build_builtin_registry()
    assert reg.get("save_research").classification == ToolClassification.WRITE
    assert reg.get("save_view").classification == ToolClassification.WRITE
    assert reg.get("get_research").classification == ToolClassification.READ
    assert reg.get("get_view").classification == ToolClassification.READ


@pytest.mark.asyncio
async def test_save_research_writes_doc_and_sets_last_updated(ctx, nirvana_home):
    from app.lib.files import research as research_lib

    reg = build_builtin_registry()
    result = await reg.get("save_research").handler(
        {
            "symbol": "AAPL",
            "name": "Apple Inc.",
            "conviction": "high",
            "tags": ["mega-cap"],
            "metrics": [{"label": "Gross Margin", "value": "46.6%", "trend": "up"}],
            "body": "## Thesis\nServices flywheel.",
        },
        ctx,
    )

    assert not result.is_error
    assert result.output["slug"] == "aapl"
    doc = research_lib.get_research_by_symbol("AAPL")
    assert doc is not None
    assert doc.last_updated  # set automatically by the tool
    assert "Services flywheel" in doc.body


@pytest.mark.asyncio
async def test_save_research_attaches_exec_artifacts(ctx, nirvana_home, monkeypatch):
    """artifacts=[filename] pins exec-workspace files into the doc (issue #92)."""
    import app.lib.agent.code_execution as ce
    from app.lib.files import research as research_lib

    exec_root = nirvana_home / "exec"
    monkeypatch.setattr(ce, "_EXEC_ROOT", exec_root)
    ws = exec_root / "conv_1"  # ctx.conversation_id == 1
    ws.mkdir(parents=True)
    (ws / "chart.png").write_bytes(b"\x89PNGchart")

    reg = build_builtin_registry()
    result = await reg.get("save_research").handler(
        {"symbol": "AAPL", "body": "## Thesis\n", "artifacts": ["chart.png"]},
        ctx,
    )

    assert not result.is_error
    doc = research_lib.get_research_by_symbol("AAPL")
    assert doc.artifacts == [{"name": "chart.png", "render_hint": "image"}]
    # Bytes persisted durably, independent of the ephemeral exec workspace.
    assert (
        research_lib.resolve_research_asset("aapl", "chart.png").read_bytes()
        == b"\x89PNGchart"
    )


@pytest.mark.asyncio
async def test_save_research_validation_error_reaches_model(ctx, nirvana_home):
    reg = build_builtin_registry()
    result = await reg.get("save_research").handler(
        {"symbol": "AAPL", "conviction": "yolo", "body": "x"}, ctx
    )

    assert result.is_error
    assert "conviction" in result.error


@pytest.mark.asyncio
async def test_get_research_single_and_missing(ctx, nirvana_home):
    from app.lib.files import research as research_lib

    research_lib.save_research(
        "aapl", {"symbol": "AAPL", "conviction": "high"}, "## Thesis\nGood."
    )
    reg = build_builtin_registry()

    found = await reg.get("get_research").handler({"symbol": "AAPL"}, ctx)
    assert not found.is_error
    assert found.output["conviction"] == "high"

    missing = await reg.get("get_research").handler({"symbol": "ZZZZ"}, ctx)
    assert not missing.is_error
    assert missing.output["found"] is False


@pytest.mark.asyncio
async def test_get_research_without_symbol_lists_summaries(ctx, nirvana_home):
    from app.lib.files import research as research_lib

    research_lib.save_research("aapl", {"symbol": "AAPL"}, "a")
    research_lib.save_research("msft", {"symbol": "MSFT"}, "b")
    reg = build_builtin_registry()

    result = await reg.get("get_research").handler({}, ctx)

    assert not result.is_error
    symbols = [r["symbol"] for r in result.output["research"]]
    assert symbols == ["AAPL", "MSFT"]


VIEW = {
    "schema_version": 1,
    "title": "Semis",
    "blocks": [
        {"kind": "markdown", "content": "## Margins"},
        {"kind": "quote_card", "binding": {"source": "quote", "symbol": "NVDA"}},
    ],
}


@pytest.mark.asyncio
async def test_save_view_round_trip(ctx, nirvana_home):
    from app.lib.files import views as views_lib

    reg = build_builtin_registry()
    result = await reg.get("save_view").handler({"slug": "semis", "view": VIEW}, ctx)

    assert not result.is_error
    assert result.output["slug"] == "semis"
    assert "/views/semis" in result.output["url"]
    assert views_lib.get_view("semis").title == "Semis"


@pytest.mark.asyncio
async def test_save_view_validation_error_verbatim(ctx, nirvana_home):
    reg = build_builtin_registry()
    bad = dict(VIEW, blocks=[{"kind": "hologram"}])

    result = await reg.get("save_view").handler({"slug": "bad", "view": bad}, ctx)

    assert result.is_error
    assert "hologram" in result.error


def _persona_ctx():
    """A real DB session with a persona-bearing Conversation the save_view
    snapshot reads from (issue #173)."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.database import Base
    from app.models.conversation import Conversation
    from app.models.user import User

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    session.add(User(id=1, email="t@t.com", password_hash="x"))
    session.add(
        Conversation(
            id=7,
            user_id=1,
            title="authoring",
            agent_slug="macro-strategist",
            model="anthropic/claude-opus-4-6",
            skill_slugs=["yield-curve-read"],
            custom_instruction_slugs=["no-hype"],
        )
    )
    session.commit()
    return ToolContext(db=session, user_id=1, conversation_id=7)


@pytest.mark.asyncio
async def test_save_view_snapshots_authoring_persona_into_unset_workflow(nirvana_home):
    """A workflow authored with only a prompt inherits the conversation's persona
    at save time, so a later headless run reproduces the authoring settings."""
    from app.lib.files import views as views_lib

    reg = build_builtin_registry()
    view = dict(VIEW, workflow={"prompt": "Weekly macro."})
    result = await reg.get("save_view").handler(
        {"slug": "macro", "view": view}, _persona_ctx()
    )

    assert not result.is_error
    wf = views_lib.get_view("macro").workflow
    assert wf["agent_slug"] == "macro-strategist"
    assert wf["model"] == "anthropic/claude-opus-4-6"
    assert wf["skill_slugs"] == ["yield-curve-read"]
    assert wf["custom_instruction_slugs"] == ["no-hype"]


@pytest.mark.asyncio
async def test_save_view_snapshot_does_not_override_explicit_fields(nirvana_home):
    """Explicit workflow values win; only unset fields are filled from the
    conversation."""
    from app.lib.files import views as views_lib

    reg = build_builtin_registry()
    view = dict(
        VIEW,
        workflow={"prompt": "Weekly macro.", "agent_slug": "value-hunter"},
    )
    await reg.get("save_view").handler({"slug": "macro", "view": view}, _persona_ctx())

    wf = views_lib.get_view("macro").workflow
    assert wf["agent_slug"] == "value-hunter"  # explicit, not overwritten
    assert wf["model"] == "anthropic/claude-opus-4-6"  # unset → snapshotted


@pytest.mark.asyncio
async def test_save_view_without_workflow_skips_snapshot(nirvana_home):
    """No workflow → nothing to snapshot; a plain view saves unchanged."""
    from app.lib.files import views as views_lib

    reg = build_builtin_registry()
    result = await reg.get("save_view").handler(
        {"slug": "semis", "view": VIEW}, _persona_ctx()
    )
    assert not result.is_error
    assert views_lib.get_view("semis").workflow is None


@pytest.mark.asyncio
async def test_get_view_single_and_list(ctx, nirvana_home):
    from app.lib.files import views as views_lib

    views_lib.save_view("semis", VIEW)
    reg = build_builtin_registry()

    one = await reg.get("get_view").handler({"slug": "semis"}, ctx)
    assert not one.is_error
    assert len(one.output["blocks"]) == 2

    listing = await reg.get("get_view").handler({}, ctx)
    assert not listing.is_error
    assert [v["slug"] for v in listing.output["views"]] == ["semis"]

    missing = await reg.get("get_view").handler({"slug": "nope"}, ctx)
    assert not missing.is_error
    assert missing.output["found"] is False
