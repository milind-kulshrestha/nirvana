"""Session memory extraction and persistence (F-M4).

At the end of each turn, Haiku extracts a compact summary of what happened
and what the user cares about. This summary is stored on the Conversation
and injected into the session_layer on subsequent turns.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

import litellm

from app.lib.agent.llm_retry import nonstream_completion_with_retry
from app.lib.agent.models import MEMORY_EXTRACTION_MODEL

logger = logging.getLogger(__name__)

_EXTRACTION_PROMPT = """\
Summarize this agent turn for future context. Extract:
1. A 1-2 sentence summary of what happened.
2. Key facts learned (prices, ratios, user preferences expressed).

Return JSON: {"summary": "...", "key_facts": ["...", "..."]}
Only include genuinely useful facts. Return {} if nothing worth remembering."""


async def extract_session_summary(
    *,
    tool_results: str,
    query: str,
    api_key: str | None = None,
) -> dict:
    """Extract a session summary from the current turn using Haiku.

    Returns dict with "summary" and "key_facts", or {} on failure.
    """
    try:
        from app.config import settings

        key = api_key or settings.ANTHROPIC_API_KEY
        if not key:
            return {}

        response = await nonstream_completion_with_retry(
            litellm.acompletion,
            {
                "model": MEMORY_EXTRACTION_MODEL,
                "max_tokens": 300,
                "messages": [
                    {"role": "system", "content": _EXTRACTION_PROMPT},
                    {
                        "role": "user",
                        "content": f"Query: {query}\n\nTool results:\n{tool_results[:3000]}",
                    },
                ],
                "api_key": key,
                "stream": False,
            },
            logger=logger,
            operation="session-memory",
        )
        text = response.choices[0].message.content.strip()
        result = json.loads(text)
        if isinstance(result, dict) and "summary" in result:
            result["updated_at"] = datetime.now(timezone.utc).isoformat()
            return result
        return {}
    except (json.JSONDecodeError, Exception):
        logger.debug("Session memory extraction failed")
        return {}


def update_session_memory(
    db,
    *,
    conversation_id: int,
    summary: dict,
) -> None:
    """Persist a session summary to the Conversation model.

    Merges key_facts with any existing facts (deduped).
    """
    from app.models.conversation import Conversation

    conv = db.query(Conversation).filter(Conversation.id == conversation_id).first()
    if not conv:
        return

    existing = conv.session_memory or {}
    merged_facts = list(
        set(existing.get("key_facts", []) + summary.get("key_facts", []))
    )

    conv.session_memory = {
        "summary": summary.get("summary", existing.get("summary", "")),
        "key_facts": merged_facts,
        "updated_at": summary.get("updated_at", datetime.now(timezone.utc).isoformat()),
    }
    db.commit()
