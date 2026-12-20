"""Token estimation and context-composition telemetry helpers (#257)."""

import litellm


def _estimate_payload_tokens(
    model: str,
    messages: list[dict],
    tools: list[dict],
) -> int:
    """Estimate provider-bound payload tokens using the LiteLLM counter (#257).

    Single point of token-estimation knowledge for composition telemetry.
    Falls back to a char/3.5 heuristic when the tokenizer is unavailable.
    """
    try:
        return litellm.token_counter(model=model, messages=messages, tools=tools)
    except Exception:
        chars = sum(len(str(m.get("content", ""))) for m in messages)
        chars += len(str(tools)) if tools else 0
        return max(1, int(chars / 3.5))


def _compute_composition(
    model: str,
    system_message: dict,
    prior_messages: list[dict],
    current_message: dict,
    tools: list[dict],
) -> dict[str, int]:
    """Break a provider-bound payload into composition buckets (#257).

    Parts sum exactly to the total payload token count. Buckets are built
    additively — each one is the incremental token cost of adding that slice
    to the previous baseline — so per-message overhead is charged to the
    bucket that introduces it. Scratchpad receives the final remainder so the
    sum equals ``total`` exactly (never more, never less).

    Buckets:
    * ``system_prefix``  — stable system prompt (sent every call)
    * ``tool_schemas``   — tool schema list for this call
    * ``messages``       — prior conversation turns (context_messages)
    * ``scratchpad``     — current user message (query + tool results)
    """
    # Build cumulatively: empty → +system → +tools → +prior → +current.
    # Each step's increment is exactly that bucket's token cost.
    base = _estimate_payload_tokens(model, [], [])
    after_sys = _estimate_payload_tokens(model, [system_message], [])
    sys_tok = max(0, after_sys - base)

    after_tools = (
        _estimate_payload_tokens(model, [system_message], tools) if tools else after_sys
    )
    tools_tok = max(0, after_tools - after_sys)

    if prior_messages:
        after_msgs = _estimate_payload_tokens(
            model, [system_message] + prior_messages, tools
        )
        msgs_tok = max(0, after_msgs - after_tools)
    else:
        after_msgs = after_tools
        msgs_tok = 0

    # Total is authoritative (the exact payload the provider receives).
    total = _estimate_payload_tokens(
        model, [system_message] + prior_messages + [current_message], tools
    )
    # Scratchpad absorbs the remainder — guarantees sum == total.
    scratch_tok = max(0, total - sys_tok - tools_tok - msgs_tok)
    return {
        "system_prefix": sys_tok,
        "tool_schemas": tools_tok,
        "messages": msgs_tok,
        "scratchpad": scratch_tok,
    }
