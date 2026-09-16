"""Model registry — single source of truth for all supported LLM models.

The live registry lives in ~/.nirvana/config.json under "model_registry".
_BUILTIN_REGISTRY is the seed written on first boot; the agent can extend it
via the add_model tool without a code deploy.
"""

_BUILTIN_REGISTRY: list[dict] = [
    {
        "id": "anthropic/claude-sonnet-4-6",
        "display_name": "Claude Sonnet 4.6",
        "provider": "anthropic",
        "config_key": "anthropic_api_key",
    },
    {
        "id": "anthropic/claude-opus-4-6",
        "display_name": "Claude Opus 4.6",
        "provider": "anthropic",
        "config_key": "anthropic_api_key",
    },
    {
        "id": "anthropic/claude-haiku-4-5-20251001",
        "display_name": "Claude Haiku 4.5",
        "provider": "anthropic",
        "config_key": "anthropic_api_key",
    },
    {
        "id": "gpt-6-astra",
        "display_name": "GPT-6 Astra",
        "provider": "openai",
        "config_key": "openai_api_key",
    },
    {
        "id": "gpt-5.6-sol",
        "display_name": "GPT-5.6 Sol",
        "provider": "openai",
        "config_key": "openai_api_key",
    },
    {
        "id": "gpt-5.6-luna",
        "display_name": "GPT-5.6 Luna",
        "provider": "openai",
        "config_key": "openai_api_key",
    },
    {
        "id": "gpt-4.1",
        "display_name": "GPT-4.1",
        "provider": "openai",
        "config_key": "openai_api_key",
    },
    {
        "id": "gpt-4.1-mini",
        "display_name": "GPT-4.1 Mini",
        "provider": "openai",
        "config_key": "openai_api_key",
    },
    {
        "id": "gpt-4.1-nano",
        "display_name": "GPT-4.1 Nano",
        "provider": "openai",
        "config_key": "openai_api_key",
    },
    {
        "id": "gpt-4o",
        "display_name": "GPT-4o",
        "provider": "openai",
        "config_key": "openai_api_key",
    },
    {
        "id": "gpt-4o-mini",
        "display_name": "GPT-4o Mini",
        "provider": "openai",
        "config_key": "openai_api_key",
    },
    {
        "id": "o4-mini",
        "display_name": "o4 Mini",
        "provider": "openai",
        "config_key": "openai_api_key",
    },
    {
        "id": "o3",
        "display_name": "o3",
        "provider": "openai",
        "config_key": "openai_api_key",
    },
    {
        "id": "o3-mini",
        "display_name": "o3 Mini",
        "provider": "openai",
        "config_key": "openai_api_key",
    },
    {
        "id": "o1",
        "display_name": "o1",
        "provider": "openai",
        "config_key": "openai_api_key",
    },
    {
        "id": "o1-mini",
        "display_name": "o1 Mini",
        "provider": "openai",
        "config_key": "openai_api_key",
    },
    {
        "id": "gemini/gemini-2.0-flash",
        "display_name": "Gemini 2.0 Flash",
        "provider": "google",
        "config_key": "google_api_key",
    },
    {
        "id": "gemini/gemini-1.5-pro",
        "display_name": "Gemini 1.5 Pro",
        "provider": "google",
        "config_key": "google_api_key",
    },
    {
        "id": "groq/llama-3.3-70b-versatile",
        "display_name": "Llama 3.3 70B",
        "provider": "groq",
        "config_key": "groq_api_key",
    },
    {
        "id": "zai/glm-5.3",
        "display_name": "GLM 5.3",
        "provider": "zai",
        "config_key": "zai_api_key",
    },
    {
        "id": "zai/glm-5.3-flash",
        "display_name": "GLM 5.3 Flash",
        "provider": "zai",
        "config_key": "zai_api_key",
    },
]

DEFAULT_MODEL = "anthropic/claude-sonnet-4-6"
MEMORY_EXTRACTION_MODEL = "anthropic/claude-haiku-4-5-20251001"

# Provider → config_key default for the add_model tool.
_PROVIDER_CONFIG_KEY: dict[str, str] = {
    "anthropic": "anthropic_api_key",
    "openai": "openai_api_key",
    "google": "google_api_key",
    "groq": "groq_api_key",
    "zai": "zai_api_key",
}


def get_model_registry() -> list[dict]:
    """Return the live model list from config, seeding it from _BUILTIN_REGISTRY on first call."""
    from app.lib.config_manager import config_manager

    stored = config_manager.get("model_registry")
    if stored is None:
        config_manager.set("model_registry", _BUILTIN_REGISTRY)
        return list(_BUILTIN_REGISTRY)
    return stored


def get_model_ids() -> set[str]:
    return {m["id"] for m in get_model_registry()}
