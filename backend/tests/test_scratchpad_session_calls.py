"""Scratchpad session tool-call registry + external read interface (#277).

Covers the three additions that wire the verifier's input pipe:
- ``tool_use_id`` persisted on tool_result entries
- ``get_session_tool_calls()`` → {tool_use_id: envelope}
- ``read_entries()`` classmethod that reads without an init-write side effect
- ``agent`` field present (None) on every entry type
"""

from app.lib.agent.scratchpad import Scratchpad


def test_add_tool_result_persists_tool_use_id(tmp_path):
    sp = Scratchpad("q", conversation_id=1, scratchpad_dir=tmp_path)
    sp.add_tool_result(
        "get_quote",
        {"symbol": "AAPL"},
        '{"data": 1, "meta": {}}',
        tool_use_id="toolu_abc",
    )
    entries = Scratchpad.read_entries(1, tmp_path)
    results = [e for e in entries if e.get("type") == "tool_result"]
    assert results[0]["tool_use_id"] == "toolu_abc"


def test_add_tool_result_tool_use_id_defaults_none(tmp_path):
    sp = Scratchpad("q", conversation_id=2, scratchpad_dir=tmp_path)
    sp.add_tool_result("get_quote", {"symbol": "AAPL"}, "{}")
    entries = Scratchpad.read_entries(2, tmp_path)
    results = [e for e in entries if e.get("type") == "tool_result"]
    assert results[0]["tool_use_id"] is None


def test_get_session_tool_calls_maps_id_to_envelope(tmp_path):
    sp = Scratchpad("q", conversation_id=3, scratchpad_dir=tmp_path)
    sp.add_tool_result(
        "get_quote",
        {"symbol": "AAPL"},
        '{"data": 42, "meta": {"as_of": "2026-01-01T00:00:00+00:00"}}',
        tool_use_id="toolu_1",
    )
    # An entry with no id must not appear in the map.
    sp.add_tool_result("noop", {}, "{}")
    calls = sp.get_session_tool_calls()
    assert set(calls.keys()) == {"toolu_1"}
    assert calls["toolu_1"]["data"] == 42


def test_read_entries_does_not_write_init(tmp_path):
    sp = Scratchpad("q", conversation_id=4, scratchpad_dir=tmp_path)
    sp.add_tool_result("get_quote", {}, "{}", tool_use_id="t")
    before = (tmp_path / "conv_4.jsonl").read_text()

    entries = Scratchpad.read_entries(4, tmp_path)
    after = (tmp_path / "conv_4.jsonl").read_text()

    assert before == after  # no side-effect write
    assert any(e.get("type") == "tool_result" for e in entries)
    # Exactly one init (from the constructor), not a second from read_entries.
    assert sum(1 for e in entries if e.get("type") == "init") == 1


def test_read_entries_missing_file_returns_empty(tmp_path):
    assert Scratchpad.read_entries(999, tmp_path) == []


def test_agent_field_present_on_all_entry_types(tmp_path):
    sp = Scratchpad("q", conversation_id=5, scratchpad_dir=tmp_path)
    sp.add_tool_result("t", {}, "{}", tool_use_id="x")
    sp.add_thinking("thought")
    sp.clear_oldest_tool_results(0)  # emits a context_clear
    entries = Scratchpad.read_entries(5, tmp_path)
    for e in entries:
        assert "agent" in e
        assert e["agent"] is None


def test_existing_consumers_unaffected(tmp_path):
    sp = Scratchpad("q", conversation_id=6, scratchpad_dir=tmp_path)
    sp.record_tool_call("get_quote", "AAPL")
    sp.add_tool_result("get_quote", {"symbol": "AAPL"}, "{}", tool_use_id="x")
    assert "get_quote" in sp.get_tool_results()
    assert sp.can_call_tool("get_quote")["allowed"] is True
