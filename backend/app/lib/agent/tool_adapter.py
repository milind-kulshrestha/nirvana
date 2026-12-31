"""Convert between Anthropic and LiteLLM/OpenAI tool/message formats."""


def anthropic_tools_to_openai(
    tools: list[dict], *, cache_anthropic: bool = False
) -> list[dict]:
    converted = [
        {
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t.get("description", ""),
                "parameters": t.get("input_schema", {"type": "object", "properties": {}}),
            },
        }
        for t in tools
    ]
    if cache_anthropic and converted:
        # Anthropic/OpenRouter prompt caching: mark the end of the frozen tool
        # schema block so every iteration reuses the cached tool definitions.
        converted[-1]["cache_control"] = {"type": "ephemeral"}
    return converted


def convert_messages_to_openai(
    messages: list[dict],
    system_prompt: str | None = None,
    *,
    system_parts: list[tuple[str, str]] | None = None,
    cache_anthropic: bool = False,
) -> list[dict]:
    result = []
    if cache_anthropic and system_parts:
        stable_texts = [text for name, text in system_parts if name != "session" and text]
        session_texts = [text for name, text in system_parts if name == "session" and text]
        blocks: list[dict] = []
        if stable_texts:
            blocks.append(
                {
                    "type": "text",
                    "text": "\n\n".join(stable_texts),
                    "cache_control": {"type": "ephemeral"},
                }
            )
        if session_texts:
            blocks.append({"type": "text", "text": "\n\n".join(session_texts)})
        if blocks:
            result.append({"role": "system", "content": blocks})
    elif system_prompt:
        result.append({"role": "system", "content": system_prompt})
    result.extend(messages)
    return result
