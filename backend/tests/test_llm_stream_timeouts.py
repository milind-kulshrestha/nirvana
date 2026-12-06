"""Stream liveness = idle timeout between chunks; overall cap is a ceiling (#327).

C189: a stream that was still producing tokens was cut at exactly 120s by the
overall cap, while there was no idle check after the first chunk at all.
"""

import asyncio
from unittest.mock import MagicMock, patch

import pytest

from app.lib.agent import llm_retry


def _settings(connection=1.0, idle=0.3, overall=600.0):
    s = MagicMock()
    s.LLM_CONNECTION_TIMEOUT_SECONDS = connection
    s.LLM_STREAM_IDLE_TIMEOUT_SECONDS = idle
    s.LLM_OVERALL_TIMEOUT_SECONDS = overall
    return s


def _completion(gaps):
    """A stream that sleeps gaps[i] before chunk i."""

    async def completion(**kwargs):
        async def gen():
            for i, gap in enumerate(gaps):
                await asyncio.sleep(gap)
                yield i

        return gen()

    return completion


async def _collect(completion):
    return [c async for c in llm_retry.stream_chunks_with_timeouts(completion, {})]


@pytest.mark.asyncio
async def test_steady_stream_runs_past_the_old_overall_cap():
    # 12 chunks × 0.1s = 1.2s total, longer than overall=1.0 would allow if
    # it were the liveness check — but overall is a ceiling (600s here).
    with patch.object(llm_retry, "settings", _settings(idle=0.3)):
        chunks = await _collect(_completion([0.1] * 12))
    assert chunks == list(range(12))


@pytest.mark.asyncio
async def test_stall_after_first_chunk_hits_idle_timeout():
    with patch.object(llm_retry, "settings", _settings(idle=0.2)):
        with pytest.raises(asyncio.TimeoutError):
            await _collect(_completion([0.0, 0.0, 5.0]))


@pytest.mark.asyncio
async def test_overall_ceiling_still_applies():
    with patch.object(llm_retry, "settings", _settings(idle=0.3, overall=0.5)):
        with pytest.raises(asyncio.TimeoutError):
            await _collect(_completion([0.1] * 20))


def test_defaults_idle_60_overall_600(monkeypatch):
    from app.config import Settings

    monkeypatch.delenv("LLM_STREAM_IDLE_TIMEOUT_SECONDS", raising=False)
    monkeypatch.delenv("LLM_OVERALL_TIMEOUT_SECONDS", raising=False)
    manager = MagicMock()
    manager.get.side_effect = lambda key, default: default
    with patch("app.config._get_config_manager", return_value=manager):
        assert Settings().LLM_STREAM_IDLE_TIMEOUT_SECONDS == 60.0
        assert Settings().LLM_OVERALL_TIMEOUT_SECONDS == 600.0
