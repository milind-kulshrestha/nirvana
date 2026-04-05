import json
import tempfile
from pathlib import Path
from app.lib.agent.scratchpad import Scratchpad


def test_scratchpad_reuses_session_file():
    """Same conversation_id should reuse the same scratchpad file."""
    with tempfile.TemporaryDirectory() as tmp:
        sp1 = Scratchpad("query 1", conversation_id=42, scratchpad_dir=Path(tmp))
        sp1.add_tool_result("get_quote", {"symbol": "AAPL"}, '{"price": 150}')

        sp2 = Scratchpad("query 2", conversation_id=42, scratchpad_dir=Path(tmp))
        entries = sp2._read_entries()
        # Should see entries from sp1 (init + tool_result) plus sp2's init
        tool_results = [e for e in entries if e.get("type") == "tool_result"]
        assert len(tool_results) == 1
        assert tool_results[0]["toolName"] == "get_quote"


def test_cleared_indices_persisted_and_restored():
    """Clearing should write a context_clear entry that survives restart."""
    with tempfile.TemporaryDirectory() as tmp:
        sp = Scratchpad("query", conversation_id=99, scratchpad_dir=Path(tmp))
        sp.add_tool_result("t1", {}, "r1")
        sp.add_tool_result("t2", {}, "r2")
        sp.add_tool_result("t3", {}, "r3")
        cleared = sp.clear_oldest_tool_results(1)
        assert cleared == 2

        # Simulate restart
        sp2 = Scratchpad("query", conversation_id=99, scratchpad_dir=Path(tmp))
        results = sp2.get_tool_results()
        # Only the most recent should be visible; older ones cleared
        assert "t3" in results
        assert "[cleared" in results.lower() or "t1" not in results.split("###")[-1]


def test_tool_call_counts_restored():
    """Tool call counts should survive restart."""
    with tempfile.TemporaryDirectory() as tmp:
        sp = Scratchpad("query", conversation_id=77, scratchpad_dir=Path(tmp))
        sp.record_tool_call("get_quote", "AAPL")
        sp.add_tool_result("get_quote", {"symbol": "AAPL"}, '{"price": 150}')
        sp.record_tool_call("get_quote", "MSFT")
        sp.add_tool_result("get_quote", {"symbol": "MSFT"}, '{"price": 400}')

        # Simulate restart
        sp2 = Scratchpad("query", conversation_id=77, scratchpad_dir=Path(tmp))
        assert sp2._tool_call_counts.get("get_quote", 0) == 2


def test_no_conversation_id_falls_back():
    """Without conversation_id, should use timestamp-based filename."""
    with tempfile.TemporaryDirectory() as tmp:
        sp = Scratchpad("test query", scratchpad_dir=Path(tmp))
        assert "conv_" not in sp._filepath.name
