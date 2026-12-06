"""Tool result handles: every result on disk, receipts for big ones (#328).

C189: three FRED calls pushed ~60KB of raw observations into the model's
context; the agent then had to paste numbers back out to compute anything.
"""

import json

import pytest

from app.lib.agent import result_store


def _fred_result(n=300):
    obs = [{"date": f"{1990 + i // 12}-{i % 12 + 1:02d}-01", "value": 5 + i / 100} for i in range(n)]
    return json.dumps(
        {
            "data": {"series_id": "BAA", "observations": obs},
            "meta": {"symbol": "BAA", "source": "fred"},
        }
    )


def test_small_result_is_saved_and_shown_in_full():
    small = json.dumps({"data": {"price": 231.4}, "meta": {"symbol": "AAPL"}})
    view = result_store.for_model(7, "stocks", {"operation": "quote"}, small)
    assert view == small
    assert result_store.load(7, "r1")["result"] == json.loads(small)


def test_big_result_becomes_a_receipt_with_shape_and_stats():
    big = _fred_result()
    view = result_store.for_model(
        7, "macro", {"operation": "series", "series_id": "BAA"}, big
    )
    assert len(view) < 1500
    assert "r1" in view
    assert "macro" in view and "BAA" in view
    assert "300 rows" in view
    assert "date, value" in view
    assert "1990-01-01" in view and "2014-12-01" in view  # date span
    assert "min 5" in view and "max 7.99" in view
    assert 'nirvana_data.result("r1")' in view
    assert "read_result" in view
    # full data is on disk
    assert result_store.load(7, "r1")["result"] == json.loads(big)


def test_handles_are_sequential_per_conversation():
    for _ in range(3):
        result_store.for_model(8, "t", {}, "x")
    result_store.for_model(9, "t", {}, "x")
    assert [h for h, _ in result_store.list_handles(8)] == ["r1", "r2", "r3"]
    assert [h for h, _ in result_store.list_handles(9)] == ["r1"]


def test_no_conversation_means_inline_and_unsaved():
    big = _fred_result()
    assert result_store.for_model(None, "macro", {}, big) == big


def test_threshold_is_configurable(monkeypatch):
    monkeypatch.setattr(result_store, "inline_max_chars", lambda: 10)
    view = result_store.for_model(7, "t", {}, json.dumps({"a": "x" * 50}))
    assert view.startswith("[r1")


@pytest.mark.asyncio
async def test_read_result_slices_rows_by_date_and_columns():
    from app.lib.agent.tool_protocol import ToolContext

    result_store.for_model(7, "macro", {}, _fred_result())
    res = await result_store.handle_read_result(
        {"handle": "r1", "start": "2000-01-01", "end": "2000-12-31", "columns": ["value"]},
        ToolContext(db=None, user_id=1, conversation_id=7),
    )
    out = res.output
    assert out["total_rows"] == 300
    assert out["returned"] == 12
    assert out["rows"][0] == {"value": 5 + 120 / 100}


@pytest.mark.asyncio
async def test_read_result_output_stays_under_the_inline_cap():
    from app.lib.agent.tool_protocol import ToolContext

    result_store.for_model(7, "macro", {}, _fred_result(3000))
    res = await result_store.handle_read_result(
        {"handle": "r1"}, ToolContext(db=None, user_id=1, conversation_id=7)
    )
    # the model sees str(res) (indent=2) — that must fit, or it'd be receipted
    assert len(str(res)) <= result_store.inline_max_chars()
    assert res.output["truncated"] is True


@pytest.mark.asyncio
async def test_read_result_unknown_handle_errors():
    from app.lib.agent.tool_protocol import ToolContext

    res = await result_store.handle_read_result(
        {"handle": "r99"}, ToolContext(db=None, user_id=1, conversation_id=7)
    )
    assert res.is_error and "r99" in res.error


def test_read_result_registered_as_read_tool():
    from app.lib.agent.builtin_tools import build_builtin_registry
    from app.lib.agent.tool_protocol import ToolClassification

    tool = build_builtin_registry().get("read_result")
    assert tool is not None and tool.classification == ToolClassification.READ
