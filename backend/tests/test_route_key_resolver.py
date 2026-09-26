"""Memory call sites resolve key + base_url through the model registry (#303).

Memory extraction and session memory used to read ``settings.ANTHROPIC_API_KEY``
directly, so an OpenRouter-only setup returned ``no_api_key``. They now go
through ``_get_api_key_for_model`` / ``_get_base_url_for_model``.
"""

import json
import re
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.lib.agent import harness, session_memory
from app.lib.config_manager import config_manager

OR_MODEL = "openrouter/test/haiku"
OR_BASE = "https://openrouter.ai/api/v1"


def _resp(content):
    resp = MagicMock()
    resp.choices = [MagicMock()]
    resp.choices[0].message.content = content
    resp.choices[0].finish_reason = "stop"
    resp.usage = MagicMock(prompt_tokens=1, completion_tokens=1)
    resp._hidden_params = {"response_cost": 0.0}
    return resp


def _stub_config(monkeypatch, values):
    monkeypatch.setattr(config_manager, "get", lambda k, d=None: values.get(k, d))


@pytest.fixture
def openrouter_only(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    registry = [
        {
            "id": OR_MODEL,
            "provider": "openrouter",
            "config_key": "openrouter_api_key",
            "base_url": OR_BASE,
        }
    ]
    monkeypatch.setattr(harness, "get_model_registry", lambda: registry)
    monkeypatch.setattr(harness, "MEMORY_EXTRACTION_MODEL", OR_MODEL)
    monkeypatch.setattr(session_memory, "MEMORY_EXTRACTION_MODEL", OR_MODEL)
    _stub_config(monkeypatch, {"openrouter_api_key": "or-key"})


@pytest.mark.asyncio
async def test_memory_facts_openrouter_only(openrouter_only):
    body = json.dumps({"facts": [{"fact_type": "preference", "content": "x"}]})
    with patch.object(
        harness.litellm, "acompletion", new_callable=AsyncMock, return_value=_resp(body)
    ) as call:
        result = await harness.extract_memory_facts("User: hi", 1)
    assert result.reason != "no_api_key"
    kwargs = call.call_args.kwargs
    assert kwargs["model"] == OR_MODEL
    assert kwargs["api_key"] == "or-key"
    assert kwargs["api_base"] == OR_BASE


@pytest.mark.asyncio
async def test_session_memory_openrouter_only(openrouter_only):
    body = json.dumps({"summary": "s", "key_facts": []})
    with patch(
        "app.lib.agent.session_memory.litellm.acompletion",
        new_callable=AsyncMock,
        return_value=_resp(body),
    ) as call:
        result = await session_memory.extract_session_summary(
            tool_results="d", query="q"
        )
    assert result.reason != "no_api_key"
    kwargs = call.call_args.kwargs
    assert kwargs["model"] == OR_MODEL
    assert kwargs["api_key"] == "or-key"
    assert kwargs["api_base"] == OR_BASE


@pytest.mark.asyncio
async def test_openrouter_env_only_works(monkeypatch):
    """OPENROUTER_API_KEY in env with no config.json key works."""
    monkeypatch.setenv("OPENROUTER_API_KEY", "env-key")
    _stub_config(monkeypatch, {})
    body = json.dumps({"facts": []})
    with patch.object(
        harness.litellm, "acompletion", new_callable=AsyncMock, return_value=_resp(body)
    ) as call:
        result = await harness.extract_memory_facts("User: hi", 1)
    assert result.reason != "no_api_key"
    assert call.call_args.kwargs["api_key"] == "env-key"


@pytest.mark.asyncio
async def test_anthropic_key_alone_is_no_api_key(monkeypatch):
    """Memory extraction is OpenRouter-only (#302): a direct Anthropic key is not used."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "env-key")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    _stub_config(monkeypatch, {})
    result = await harness.extract_memory_facts("User: hi", 1)
    assert result.reason == "no_api_key"


@pytest.mark.asyncio
async def test_no_key_anywhere_is_no_api_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    _stub_config(monkeypatch, {})
    result = await harness.extract_memory_facts("User: hi", 1)
    assert result.reason == "no_api_key"
    result = await session_memory.extract_session_summary(tool_results="d", query="q")
    assert result.reason == "no_api_key"


APP = Path(__file__).resolve().parent.parent / "app"
# ponytail: config.py + config_manager.py default_model literals are owned by #302.
_LITERAL_ALLOW = {"lib/agent/models.py", "config.py", "lib/config_manager.py"}
_KEY_ALLOW = {"config.py"}


def _hits(pattern, allow):
    rx = re.compile(pattern)
    return [
        f"{p.relative_to(APP)}:{n}"
        for p in APP.rglob("*.py")
        if str(p.relative_to(APP)) not in allow
        for n, line in enumerate(p.read_text().splitlines(), 1)
        if rx.search(line)
    ]


def test_no_direct_anthropic_key_reads():
    assert _hits(r"settings\.ANTHROPIC_API_KEY", _KEY_ALLOW) == []


def test_no_hardcoded_anthropic_model_literals():
    assert _hits(r"anthropic/claude-", _LITERAL_ALLOW) == []
