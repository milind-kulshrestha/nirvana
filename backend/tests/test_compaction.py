"""Tests for context compaction strategies (F-M2)."""
import pytest
from unittest.mock import MagicMock

from app.lib.agent.compaction import should_compact, compact_context


class TestShouldCompact:
    def test_under_threshold_no_compact(self):
        assert should_compact(token_count=50_000, threshold=100_000) is False

    def test_over_threshold_needs_compact(self):
        assert should_compact(token_count=110_000, threshold=100_000) is True

    def test_at_threshold_no_compact(self):
        assert should_compact(token_count=100_000, threshold=100_000) is False


class TestCompactContext:
    def test_tier1_clears_oldest_results(self):
        """Tier 1: clear oldest tool results from scratchpad."""
        scratchpad = MagicMock()
        scratchpad.clear_oldest_tool_results.return_value = 3

        result = compact_context(
            scratchpad=scratchpad,
            token_count=110_000,
            threshold=100_000,
            keep_tool_uses=5,
        )
        scratchpad.clear_oldest_tool_results.assert_called_once_with(5)
        assert result["tier"] == 1
        assert result["cleared"] == 3

    def test_tier2_aggressive_when_still_over(self):
        """Tier 2: if still over after tier 1, keep fewer results."""
        scratchpad = MagicMock()
        scratchpad.clear_oldest_tool_results.return_value = 0  # nothing left to clear

        result = compact_context(
            scratchpad=scratchpad,
            token_count=110_000,
            threshold=100_000,
            keep_tool_uses=5,
        )
        # Should try aggressive clear (keep only 2)
        assert scratchpad.clear_oldest_tool_results.call_count == 2
        assert result["tier"] == 2
