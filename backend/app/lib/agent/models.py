"""Model registry — single source of truth for all supported LLM models.

The live registry lives in ~/.nirvana/config.json under "model_registry".
_BUILTIN_REGISTRY is the seed written on first boot; the agent can extend it
via the add_model tool without a code deploy.
"""

def _openrouter(slug: str, display_name: str) -> dict:
    return {
        "id": f"openrouter/{slug}",
        "display_name": display_name,
        "provider": "openrouter",
        "config_key": "openrouter_api_key",
    }


_BUILTIN_REGISTRY: list[dict] = [
    _openrouter("anthropic/claude-sonnet-4.6", "Claude Sonnet 4.6"),
    _openrouter("anthropic/claude-opus-4.6", "Claude Opus 4.6"),
    _openrouter("anthropic/claude-haiku-4.5", "Claude Haiku 4.5"),
    _openrouter("openai/gpt-6-astra", "GPT-6 Astra"),
    _openrouter("openai/gpt-5.6-sol", "GPT-5.6 Sol"),
    _openrouter("openai/gpt-5.6-luna", "GPT-5.6 Luna"),
    _openrouter("openai/gpt-4.1", "GPT-4.1"),
    _openrouter("openai/gpt-4.1-mini", "GPT-4.1 Mini"),
    _openrouter("openai/gpt-4.1-nano", "GPT-4.1 Nano"),
    _openrouter("openai/gpt-4o", "GPT-4o"),
    _openrouter("openai/gpt-4o-mini", "GPT-4o Mini"),
    _openrouter("openai/o4-mini", "o4 Mini"),
    _openrouter("openai/o3", "o3"),
    _openrouter("openai/o3-mini", "o3 Mini"),
    _openrouter("openai/o1", "o1"),
    _openrouter("meta-llama/llama-3.3-70b-instruct", "Llama 3.3 70B"),
    _openrouter("z-ai/glm-5.3", "GLM 5.3"),
    _openrouter("z-ai/glm-5.3-flash", "GLM 5.3 Flash"),
]

DEFAULT_MODEL = "openrouter/anthropic/claude-sonnet-4.6"
MEMORY_EXTRACTION_MODEL = "openrouter/anthropic/claude-haiku-4.5"

# Pre-OpenRouter built-in ids -> (openrouter id, or None when OpenRouter has no
# slug for it, direct-provider config_key). Drives the boot-time rewrite of the
# stored registry and legacy-id resolution for old conversations/agents.
LEGACY_BUILTINS: dict[str, tuple[str | None, str]] = {
    "anthropic/claude-sonnet-4-6": ("openrouter/anthropic/claude-sonnet-4.6", "anthropic_api_key"),
    "anthropic/claude-opus-4-6": ("openrouter/anthropic/claude-opus-4.6", "anthropic_api_key"),
    "anthropic/claude-haiku-4-5-20251001": ("openrouter/anthropic/claude-haiku-4.5", "anthropic_api_key"),
    "gpt-6-astra": ("openrouter/openai/gpt-6-astra", "openai_api_key"),
    "gpt-5.6-sol": ("openrouter/openai/gpt-5.6-sol", "openai_api_key"),
    "gpt-5.6-luna": ("openrouter/openai/gpt-5.6-luna", "openai_api_key"),
    "gpt-4.1": ("openrouter/openai/gpt-4.1", "openai_api_key"),
    "gpt-4.1-mini": ("openrouter/openai/gpt-4.1-mini", "openai_api_key"),
    "gpt-4.1-nano": ("openrouter/openai/gpt-4.1-nano", "openai_api_key"),
    "gpt-4o": ("openrouter/openai/gpt-4o", "openai_api_key"),
    "gpt-4o-mini": ("openrouter/openai/gpt-4o-mini", "openai_api_key"),
    "o4-mini": ("openrouter/openai/o4-mini", "openai_api_key"),
    "o3": ("openrouter/openai/o3", "openai_api_key"),
    "o3-mini": ("openrouter/openai/o3-mini", "openai_api_key"),
    "o1": ("openrouter/openai/o1", "openai_api_key"),
    "o1-mini": (None, "openai_api_key"),
    "gemini/gemini-2.0-flash": (None, "google_api_key"),
    "gemini/gemini-1.5-pro": (None, "google_api_key"),
    "groq/llama-3.3-70b-versatile": ("openrouter/meta-llama/llama-3.3-70b-instruct", "groq_api_key"),
    "zai/glm-5.3": ("openrouter/z-ai/glm-5.3", "zai_api_key"),
    "zai/glm-5.3-flash": ("openrouter/z-ai/glm-5.3-flash", "zai_api_key"),
}

# Provider → config_key default for the add_model tool.
_PROVIDER_CONFIG_KEY: dict[str, str] = {
    "anthropic": "anthropic_api_key",
    "openai": "openai_api_key",
    "google": "google_api_key",
    "groq": "groq_api_key",
    "zai": "zai_api_key",
    "openrouter": "openrouter_api_key",
}


def get_model_registry(*, include_disabled: bool = False) -> list[dict]:
    """Return the live model list from config, seeding it from _BUILTIN_REGISTRY on first call.

    Models with ``enabled: false`` are omitted unless ``include_disabled=True``
    (used by the models.json config editor).
    """
    from app.lib.config_manager import config_manager

    rewrite_stored_registry()  # no-op unless legacy ids are still stored
    stored = config_manager.get("model_registry")
    if stored is None:
        config_manager.set("model_registry", _BUILTIN_REGISTRY)
        stored = list(_BUILTIN_REGISTRY)
    if include_disabled:
        return list(stored)
    return [m for m in stored if m.get("enabled", True) is not False]


def get_model_ids() -> set[str]:
    return {m["id"] for m in get_model_registry()}


def rewrite_stored_registry() -> bool:
    """Boot-time migration: swap legacy built-ins in the stored registry for
    their OpenRouter equivalents. Custom entries are kept; the stored
    ``default_model`` is remapped. Returns True when config was rewritten.
    Idempotent — a registry with no legacy ids is left untouched.
    """
    from app.lib.config_manager import config_manager

    stored = config_manager.get("model_registry")
    if stored is None or not any(m.get("id") in LEGACY_BUILTINS for m in stored):
        return False
    builtin_ids = {m["id"] for m in _BUILTIN_REGISTRY}
    custom = [
        m
        for m in stored
        if m.get("id") not in LEGACY_BUILTINS and m.get("id") not in builtin_ids
    ]
    config_manager.set("model_registry", list(_BUILTIN_REGISTRY) + custom)

    default = config_manager.get("default_model")
    if default in LEGACY_BUILTINS:
        config_manager.set("default_model", LEGACY_BUILTINS[default][0] or DEFAULT_MODEL)
    return True


def cost_per_token(model: str, prompt_tokens: int | None, completion_tokens: int | None):
    """``litellm.cost_per_token`` with a fallback to the id minus ``openrouter/``
    for OpenRouter slugs LiteLLM's price map doesn't know yet."""
    import litellm

    pt = int(prompt_tokens or 0)
    ct = int(completion_tokens or 0)
    candidates = [model]
    if model.startswith("openrouter/"):
        stripped = model.removeprefix("openrouter/")
        candidates.append(stripped)
        if "/" in stripped:
            candidates.append(stripped.split("/", 1)[1])

    last_err: Exception | None = None
    for candidate in candidates:
        try:
            return litellm.cost_per_token(
                model=candidate, prompt_tokens=pt, completion_tokens=ct
            )
        except Exception as err:
            last_err = err
    assert last_err is not None
    raise last_err
