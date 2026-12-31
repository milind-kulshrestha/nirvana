"""File-system configuration layer under ``~/.nirvana/``.

Exposes structured runtime settings — runnable models, API configs, financial
data hierarchy, market internals, RSS feeds, tool permissions, lifecycle hooks,
and heartbeat checklist — as editable files in the same workspace tree as
agents, skills, instructions, MCP servers, research, and views.

Every config file stays bidirectionally synced with ``config_manager`` (so the
existing ``/settings`` GUI pages and runtime consumers never drift) and
validates strictly on save.
"""

from __future__ import annotations

import copy
import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.lib.config_manager import SECRET_KEYS, config_manager, mask_secret
from app.lib.files import base as files_base
from app.lib.files.base import FrontmatterError, SlugError

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Financial Data Hierarchy defaults
# ---------------------------------------------------------------------------

DEFAULT_FINANCIAL_DATA_SOURCES: dict[str, dict[str, Any]] = {
    "yfinance": {
        "enabled": True,
        "role": "equities_market_data",
        "description": "Yahoo Finance quotes, historical OHLCV, fundamentals, and earnings",
    },
    "sec_edgar": {
        "enabled": True,
        "role": "filings_and_insiders",
        "description": "SEC EDGAR 10-K/10-Q/8-K filings, XBRL GAAP facts, and Form 4 insider trades",
    },
    "fred": {
        "enabled": True,
        "role": "macro_series",
        "timeout_seconds": 15,
        "description": "Federal Reserve Economic Data (rates, inflation, credit spreads, macro)",
    },
    "exa": {
        "enabled": True,
        "role": "web_research",
        "description": "Exa neural web search and clean page fetch",
    },
    "kalshi": {
        "enabled": True,
        "role": "prediction_markets",
        "description": "Kalshi prediction markets pricing and event contracts",
    },
    "rss_feeds": {
        "enabled": True,
        "role": "news_wire",
        "description": "Market news RSS wire (configured in news-feeds.json)",
    },
}

DEFAULT_CACHE_TTLS: dict[str, int] = {
    "quote": 15 * 60,
    "history": 60 * 60,
    "ohlcv": 60 * 60,
    "ma_200": 24 * 60 * 60,
    "performance": 15 * 60,
    "technicals": 15 * 60,
    "fundamentals": 24 * 60 * 60,
    "earnings": 24 * 60 * 60,
    "insider_trading": 24 * 60 * 60,
    "fred": 12 * 60 * 60,
}

_LLM_SECRET_KEYS = (
    "openrouter_api_key",
    "anthropic_api_key",
    "openai_api_key",
    "google_api_key",
    "groq_api_key",
    "zai_api_key",
)
_DATA_SECRET_KEYS = (
    "exa_api_key",
    "fred_api_key",
    "tavily_api_key",
    "kalshi_api_key_id",
    "kalshi_private_key_pem",
)

_DEFAULT_FEEDS = {
    "feeds": [
        {
            "name": "Reuters Business",
            "url": "https://feeds.reuters.com/reuters/businessNews",
            "category": "markets",
        },
        {
            "name": "CNBC Top News",
            "url": "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=100003114",
            "category": "markets",
        },
        {
            "name": "MarketWatch Top Stories",
            "url": "https://feeds.content.dowjones.io/public/rss/mw_topstories",
            "category": "markets",
        },
        {
            "name": "Federal Reserve Press Releases",
            "url": "https://www.federalreserve.gov/feeds/press_all.xml",
            "category": "macro",
        },
        {
            "name": "Yahoo Finance",
            "url": "https://finance.yahoo.com/news/rssindex",
            "category": "markets",
        },
    ],
    "lookback_hours": 36,
    "max_items_per_feed": 25,
}

_DEFAULT_HEARTBEAT = """# Heartbeat Checklist

Use this file to keep a personal market & portfolio monitoring checklist.
"""


@dataclass(frozen=True)
class ConfigFileSpec:
    slug: str
    name: str
    filename: str
    description: str
    format: str  # "json" | "markdown"
    category: str  # "llm" | "data" | "harness"


CONFIG_SPECS: tuple[ConfigFileSpec, ...] = (
    ConfigFileSpec(
        slug="models",
        name="models.json",
        filename="config/models.json",
        description="Runnable LLM models, providers, context windows, and default model selection",
        format="json",
        category="llm",
    ),
    ConfigFileSpec(
        slug="api-configs",
        name="api-configs.json",
        filename="config/api-configs.json",
        description="API keys (masked), refresh intervals, market-hours mode, and log verbosity",
        format="json",
        category="llm",
    ),
    ConfigFileSpec(
        slug="financial-data",
        name="financial-data.json",
        filename="config/financial-data.json",
        description="Financial data provider fallback hierarchy, enabled sources, and cache TTLs",
        format="json",
        category="data",
    ),
    ConfigFileSpec(
        slug="market-internals",
        name="market-internals.json",
        filename="market_internals.json",
        description="Market regime composite symbols, weights, scales, and risk-on/off bands",
        format="json",
        category="data",
    ),
    ConfigFileSpec(
        slug="news-feeds",
        name="news-feeds.json",
        filename="briefing/feeds.json",
        description="RSS news wire feeds, lookback window, and per-feed item caps",
        format="json",
        category="data",
    ),
    ConfigFileSpec(
        slug="permissions",
        name="permissions.json",
        filename="config/permissions.json",
        description="Agent tool allow/deny wildcard rules",
        format="json",
        category="harness",
    ),
    ConfigFileSpec(
        slug="hooks",
        name="hooks.json",
        filename="hooks.json",
        description="Lifecycle shell hooks (session_start, pre_tool_use, post_tool_use, pre_compaction)",
        format="json",
        category="harness",
    ),
    ConfigFileSpec(
        slug="heartbeat",
        name="HEARTBEAT.md",
        filename="HEARTBEAT.md",
        description="Manual monitoring checklist read and updated by the heartbeat tool",
        format="markdown",
        category="harness",
    ),
)

_SPEC_BY_SLUG: dict[str, ConfigFileSpec] = {s.slug: s for s in CONFIG_SPECS}


def _require_spec(slug: str) -> ConfigFileSpec:
    spec = _SPEC_BY_SLUG.get(slug)
    if spec is None:
        raise SlugError(
            f"unknown config file {slug!r}; expected one of {sorted(_SPEC_BY_SLUG)}"
        )
    return spec


def config_file_path(slug: str) -> Path:
    spec = _require_spec(slug)
    return files_base.NIRVANA_ROOT / spec.filename


def list_config_files() -> list[dict[str, Any]]:
    """Return metadata for every system config file in the sidebar tree."""
    return [
        {
            "slug": s.slug,
            "name": s.name,
            "filename": s.filename,
            "description": s.description,
            "format": s.format,
            "category": s.category,
            "exists": config_file_path(s.slug).exists(),
        }
        for s in CONFIG_SPECS
    ]


# ---------------------------------------------------------------------------
# Financial Data Hierarchy live reader (used by providers/registry & market_data)
# ---------------------------------------------------------------------------


def get_financial_data_config() -> dict[str, Any]:
    """Return the merged financial data hierarchy config."""
    from app.lib.providers.registry import DEFAULT_CHAINS, OPS

    default_chains = {op: list(DEFAULT_CHAINS[op]) for op in OPS}
    default_sources = copy.deepcopy(DEFAULT_FINANCIAL_DATA_SOURCES)
    default_ttls = dict(DEFAULT_CACHE_TTLS)

    disk_data: dict[str, Any] = {}
    path = config_file_path("financial-data")
    if path.is_file():
        try:
            parsed = json.loads(path.read_text())
            if isinstance(parsed, dict):
                disk_data = parsed
        except (OSError, json.JSONDecodeError):
            logger.warning("financial-data.json unreadable; using defaults")

    cfg_chains = config_manager.get("provider_chain")
    raw_chains = (
        disk_data.get("provider_chain")
        if isinstance(disk_data.get("provider_chain"), dict)
        else (cfg_chains if isinstance(cfg_chains, dict) else {})
    )
    chains = dict(default_chains)
    for op, providers in raw_chains.items():
        if op in OPS and isinstance(providers, list):
            chains[op] = [str(p) for p in providers if isinstance(p, str)]

    raw_sources = disk_data.get("sources")
    if not isinstance(raw_sources, dict):
        raw_sources = config_manager.get("financial_data_sources") or {}
    sources = copy.deepcopy(default_sources)
    if isinstance(raw_sources, dict):
        for name, entry in raw_sources.items():
            if not isinstance(entry, dict):
                continue
            if name in sources:
                sources[name].update(entry)
            else:
                sources[name] = dict(entry)

    raw_ttls = disk_data.get("cache_ttls_seconds")
    if not isinstance(raw_ttls, dict):
        raw_ttls = config_manager.get("cache_ttls_seconds") or {}
    ttls = dict(default_ttls)
    if isinstance(raw_ttls, dict):
        for op, val in raw_ttls.items():
            if op in ttls and isinstance(val, int) and not isinstance(val, bool) and val >= 0:
                ttls[op] = val

    return {
        "provider_chain": chains,
        "sources": sources,
        "cache_ttls_seconds": ttls,
    }


def is_data_source_enabled(source_name: str) -> bool:
    """Return False only if *source_name* is explicitly disabled in financial-data.json."""
    cfg = get_financial_data_config()
    entry = (cfg.get("sources") or {}).get(source_name)
    if isinstance(entry, dict) and "enabled" in entry:
        return bool(entry["enabled"])
    return True


def get_cache_ttl(op: str, fallback: int) -> int:
    """Return configured cache TTL in seconds for *op*, or *fallback*."""
    cfg = get_financial_data_config()
    val = (cfg.get("cache_ttls_seconds") or {}).get(op)
    if isinstance(val, int) and not isinstance(val, bool) and val >= 0:
        return val
    return fallback


# ---------------------------------------------------------------------------
# Structured readers (canonical JSON/dict representations)
# ---------------------------------------------------------------------------


def _read_models_dict() -> dict[str, Any]:
    from app.lib.agent.models import (
        DEFAULT_MODEL,
        MEMORY_EXTRACTION_MODEL,
        get_model_registry,
    )

    models = get_model_registry(include_disabled=True)
    normalized = [
        {
            "id": m["id"],
            "display_name": m.get("display_name") or m["id"],
            "provider": m.get("provider") or "openrouter",
            "config_key": m.get("config_key") or "openrouter_api_key",
            "enabled": bool(m.get("enabled", True)),
            **(
                {"base_url": m["base_url"]}
                if m.get("base_url")
                else {}
            ),
            **(
                {"context_window": m["context_window"]}
                if m.get("context_window")
                else {}
            ),
        }
        for m in models
    ]
    return {
        "default_model": config_manager.get("default_model") or DEFAULT_MODEL,
        "memory_extraction_model": (
            config_manager.get("memory_extraction_model") or MEMORY_EXTRACTION_MODEL
        ),
        "models": normalized,
    }


def _read_api_configs_dict() -> dict[str, Any]:
    cfg = config_manager.get_all()
    return {
        "llm_providers": {
            k: mask_secret(str(cfg.get(k) or "")) for k in _LLM_SECRET_KEYS
        },
        "data_providers": {
            k: mask_secret(str(cfg.get(k) or "")) for k in _DATA_SECRET_KEYS
        },
        "runtime": {
            "refresh_interval_minutes": int(cfg.get("refresh_interval_minutes") or 15),
            "market_hours_only": bool(cfg.get("market_hours_only", True)),
            "log_level": str(cfg.get("log_level") or "detailed"),
        },
    }


def _read_permissions_dict() -> dict[str, Any]:
    perms = config_manager.get("permissions", {}) or {}
    return {
        "allow": list(perms.get("allow", []) or []),
        "deny": list(perms.get("deny", []) or []),
    }


def _read_market_internals_dict() -> dict[str, Any]:
    from app.lib.market_internals import DEFAULT_CONFIG

    path = config_file_path("market-internals")
    base = copy.deepcopy(DEFAULT_CONFIG)
    if path.is_file():
        try:
            override = json.loads(path.read_text())
            if isinstance(override, dict):
                for k, v in override.items():
                    if isinstance(v, dict) and isinstance(base.get(k), dict):
                        base[k].update(v)
                    else:
                        base[k] = v
        except (OSError, json.JSONDecodeError):
            pass
    return base


def _read_news_feeds_dict() -> dict[str, Any]:
    path = config_file_path("news-feeds")
    if path.is_file():
        try:
            data = json.loads(path.read_text())
            if isinstance(data, dict):
                return data
        except (OSError, json.JSONDecodeError):
            pass
    return copy.deepcopy(_DEFAULT_FEEDS)


def _read_hooks_dict() -> dict[str, Any]:
    from app.lib.agent.hooks import VALID_EVENTS

    path = config_file_path("hooks")
    base: dict[str, list[Any]] = {ev: [] for ev in sorted(VALID_EVENTS)}
    if path.is_file():
        try:
            data = json.loads(path.read_text())
            if isinstance(data, dict):
                for ev in VALID_EVENTS:
                    if isinstance(data.get(ev), list):
                        base[ev] = data[ev]
        except (OSError, json.JSONDecodeError):
            pass
    return base


def read_config(slug: str) -> dict[str, Any]:
    """Return structured representation of one config file."""
    spec = _require_spec(slug)
    if spec.format == "markdown":
        return {
            "slug": spec.slug,
            "name": spec.name,
            "filename": spec.filename,
            "description": spec.description,
            "format": spec.format,
            "body": read_text(slug),
        }

    readers = {
        "models": _read_models_dict,
        "api-configs": _read_api_configs_dict,
        "financial-data": get_financial_data_config,
        "market-internals": _read_market_internals_dict,
        "news-feeds": _read_news_feeds_dict,
        "permissions": _read_permissions_dict,
        "hooks": _read_hooks_dict,
    }
    payload = readers[slug]()
    result: dict[str, Any] = {
        "slug": spec.slug,
        "name": spec.name,
        "filename": spec.filename,
        "description": spec.description,
        "format": spec.format,
        "payload": payload,
    }
    if slug == "api-configs":
        cfg = config_manager.get_all()
        result["configured_keys"] = {
            k: bool(cfg.get(k)) for k in (*_LLM_SECRET_KEYS, *_DATA_SECRET_KEYS)
        }
    if slug == "financial-data":
        from app.lib.providers.registry import OPS, get_registry

        result["available_ops"] = list(OPS)
        result["registered_market_providers"] = sorted(
            get_registry().registered_provider_names()
        )
    return result


def read_text(slug: str) -> str:
    """Return raw text for the Monaco editor (always valid JSON or Markdown)."""
    spec = _require_spec(slug)
    if slug == "heartbeat":
        path = config_file_path(slug)
        if path.is_file():
            return path.read_text()
        return _DEFAULT_HEARTBEAT

    data = read_config(slug)["payload"]
    return json.dumps(data, indent=2) + "\n"


# ---------------------------------------------------------------------------
# Validators & writers
# ---------------------------------------------------------------------------


def _write_json_disk(slug: str, data: dict[str, Any], raw_text: str | None = None) -> None:
    path = config_file_path(slug)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(raw_text if raw_text is not None else json.dumps(data, indent=2) + "\n")


def _save_models(data: Any, raw_text: str | None = None) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise FrontmatterError("models.json must be a JSON object")
    models = data.get("models")
    if not isinstance(models, list) or len(models) == 0:
        raise FrontmatterError("models.json requires a non-empty 'models' list")
    cleaned: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for i, entry in enumerate(models):
        if not isinstance(entry, dict):
            raise FrontmatterError(f"models[{i}] must be an object")
        mid = str(entry.get("id") or "").strip()
        display = str(entry.get("display_name") or "").strip()
        provider = str(entry.get("provider") or "").strip()
        config_key = str(entry.get("config_key") or "").strip()
        if not mid or not display or not provider or not config_key:
            raise FrontmatterError(
                f"models[{i}] requires non-empty id, display_name, provider, and config_key"
            )
        if mid in seen_ids:
            raise FrontmatterError(f"duplicate model id '{mid}'")
        seen_ids.add(mid)
        item: dict[str, Any] = {
            "id": mid,
            "display_name": display,
            "provider": provider,
            "config_key": config_key,
            "enabled": bool(entry.get("enabled", True)),
        }
        if entry.get("base_url"):
            item["base_url"] = str(entry["base_url"]).strip()
        if entry.get("context_window") is not None:
            cw = entry["context_window"]
            if isinstance(cw, bool) or not isinstance(cw, int) or cw <= 0:
                raise FrontmatterError(
                    f"models[{i}].context_window must be a positive integer"
                )
            item["context_window"] = cw
        cleaned.append(item)

    if not any(m["enabled"] for m in cleaned):
        raise FrontmatterError("at least one model must be enabled")

    default_model = str(data.get("default_model") or "").strip()
    if not default_model:
        raise FrontmatterError("models.json requires 'default_model'")
    from app.lib.agent.models import MEMORY_EXTRACTION_MODEL

    memory_model = str(
        data.get("memory_extraction_model") or MEMORY_EXTRACTION_MODEL
    ).strip()

    normalized = {
        "default_model": default_model,
        "memory_extraction_model": memory_model,
        "models": cleaned,
    }
    config_manager.set("model_registry", cleaned)
    config_manager.update({"default_model": default_model})
    config_manager.set("memory_extraction_model", memory_model)
    _write_json_disk("models", normalized, raw_text=None)
    return normalized


def _save_api_configs(data: Any, raw_text: str | None = None) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise FrontmatterError("api-configs.json must be a JSON object")

    current = config_manager.get_all()
    updates: dict[str, Any] = {}

    for section, keys in (
        ("llm_providers", _LLM_SECRET_KEYS),
        ("data_providers", _DATA_SECRET_KEYS),
    ):
        sec_obj = data.get(section, {})
        if not isinstance(sec_obj, dict):
            raise FrontmatterError(f"api-configs.json '{section}' must be an object")
        for key in keys:
            if key not in sec_obj:
                continue
            incoming = sec_obj[key]
            if not isinstance(incoming, str):
                raise FrontmatterError(f"'{key}' must be a string")
            existing_val = str(current.get(key) or "")
            existing_masked = mask_secret(existing_val)
            # Keep existing secret untouched when the masked placeholder is unchanged.
            if incoming == existing_masked and existing_val:
                continue
            updates[key] = incoming.strip()

    runtime = data.get("runtime", {})
    if not isinstance(runtime, dict):
        raise FrontmatterError("api-configs.json 'runtime' must be an object")
    if "refresh_interval_minutes" in runtime:
        val = runtime["refresh_interval_minutes"]
        if isinstance(val, bool) or not isinstance(val, int) or val < 1:
            raise FrontmatterError("runtime.refresh_interval_minutes must be an integer >= 1")
        updates["refresh_interval_minutes"] = val
    if "market_hours_only" in runtime:
        if not isinstance(runtime["market_hours_only"], bool):
            raise FrontmatterError("runtime.market_hours_only must be a boolean")
        updates["market_hours_only"] = runtime["market_hours_only"]
    if "log_level" in runtime:
        lvl = runtime["log_level"]
        if lvl not in ("compact", "detailed"):
            raise FrontmatterError("runtime.log_level must be 'compact' or 'detailed'")
        updates["log_level"] = lvl

    if updates:
        config_manager.update(updates)

    # Persist only masked snapshot to config/api-configs.json; secrets live in config.json.
    masked_view = _read_api_configs_dict()
    _write_json_disk("api-configs", masked_view)
    return masked_view


def _save_financial_data(data: Any, raw_text: str | None = None) -> dict[str, Any]:
    from app.lib.providers.registry import OPS, reset_registry

    if not isinstance(data, dict):
        raise FrontmatterError("financial-data.json must be a JSON object")

    provider_chain = data.get("provider_chain")
    if not isinstance(provider_chain, dict):
        raise FrontmatterError("financial-data.json requires 'provider_chain' object")
    cleaned_chains: dict[str, list[str]] = {}
    for op, chain in provider_chain.items():
        if op not in OPS:
            raise FrontmatterError(
                f"unknown market operation {op!r}; allowed: {', '.join(OPS)}"
            )
        if not isinstance(chain, list) or not all(isinstance(p, str) and p.strip() for p in chain):
            raise FrontmatterError(f"provider_chain['{op}'] must be a list of provider names")
        cleaned_chains[op] = [p.strip() for p in chain]

    sources = data.get("sources", {})
    if not isinstance(sources, dict):
        raise FrontmatterError("financial-data.json 'sources' must be an object")
    for sname, sentry in sources.items():
        if not isinstance(sentry, dict):
            raise FrontmatterError(f"sources['{sname}'] must be an object")
        if "enabled" in sentry and not isinstance(sentry["enabled"], bool):
            raise FrontmatterError(f"sources['{sname}'].enabled must be a boolean")
        if "timeout_seconds" in sentry:
            ts = sentry["timeout_seconds"]
            if isinstance(ts, bool) or not isinstance(ts, (int, float)) or ts <= 0:
                raise FrontmatterError(
                    f"sources['{sname}'].timeout_seconds must be a positive number"
                )

    ttls = data.get("cache_ttls_seconds", {})
    if not isinstance(ttls, dict):
        raise FrontmatterError("financial-data.json 'cache_ttls_seconds' must be an object")
    cleaned_ttls: dict[str, int] = dict(DEFAULT_CACHE_TTLS)
    for op, val in ttls.items():
        if op not in DEFAULT_CACHE_TTLS:
            raise FrontmatterError(f"unknown cache TTL key {op!r}")
        if isinstance(val, bool) or not isinstance(val, int) or val < 0:
            raise FrontmatterError(f"cache_ttls_seconds['{op}'] must be a non-negative integer")
        cleaned_ttls[op] = val

    merged_sources = copy.deepcopy(DEFAULT_FINANCIAL_DATA_SOURCES)
    for k, v in sources.items():
        if k in merged_sources:
            merged_sources[k].update(v)
        else:
            merged_sources[k] = dict(v)

    normalized = {
        "provider_chain": cleaned_chains,
        "sources": merged_sources,
        "cache_ttls_seconds": cleaned_ttls,
    }
    _write_json_disk("financial-data", normalized)
    config_manager.set("provider_chain", cleaned_chains)
    config_manager.set("financial_data_sources", merged_sources)
    config_manager.set("cache_ttls_seconds", cleaned_ttls)
    reset_registry()
    return normalized


def _save_permissions(data: Any, raw_text: str | None = None) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise FrontmatterError("permissions.json must be a JSON object")
    allow = data.get("allow", [])
    deny = data.get("deny", [])
    if not isinstance(allow, list) or not all(isinstance(x, str) for x in allow):
        raise FrontmatterError("permissions.allow must be a list of strings")
    if not isinstance(deny, list) or not all(isinstance(x, str) for x in deny):
        raise FrontmatterError("permissions.deny must be a list of strings")
    normalized = {"allow": list(allow), "deny": list(deny)}
    config_manager.update({"permissions": normalized})
    _write_json_disk("permissions", normalized)
    return normalized


def _save_market_internals(data: Any, raw_text: str | None = None) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise FrontmatterError("market-internals.json must be a JSON object")
    for section in ("symbols", "weights", "scales", "bands"):
        if section in data and not isinstance(data[section], dict):
            raise FrontmatterError(f"market-internals.{section} must be an object")
    if "weights" in data:
        for k, v in data["weights"].items():
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
                raise FrontmatterError(f"weights['{k}'] must be a non-negative number")
    if "scales" in data:
        for k, v in data["scales"].items():
            if (
                not isinstance(v, list)
                or len(v) != 2
                or any(isinstance(n, bool) or not isinstance(n, (int, float)) for n in v)
            ):
                raise FrontmatterError(f"scales['{k}'] must be a 2-number array [low, high]")
    if "breadth_min_symbols" in data:
        b = data["breadth_min_symbols"]
        if isinstance(b, bool) or not isinstance(b, int) or b < 1:
            raise FrontmatterError("breadth_min_symbols must be an integer >= 1")
    _write_json_disk("market-internals", data, raw_text=raw_text)
    return data


def _save_news_feeds(data: Any, raw_text: str | None = None) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise FrontmatterError("news-feeds.json must be a JSON object")
    feeds = data.get("feeds")
    if not isinstance(feeds, list):
        raise FrontmatterError("news-feeds.json requires a 'feeds' list")
    for i, item in enumerate(feeds):
        if not isinstance(item, dict) or not item.get("name") or not item.get("url"):
            raise FrontmatterError(f"feeds[{i}] requires non-empty 'name' and 'url'")
    for key in ("lookback_hours", "max_items_per_feed"):
        if key in data:
            val = data[key]
            if isinstance(val, bool) or not isinstance(val, int) or val < 1:
                raise FrontmatterError(f"{key} must be an integer >= 1")
    _write_json_disk("news-feeds", data, raw_text=raw_text)
    return data


def _save_hooks(data: Any, raw_text: str | None = None) -> dict[str, Any]:
    from app.lib.agent.hooks import VALID_EVENTS

    if not isinstance(data, dict):
        raise FrontmatterError("hooks.json must be a JSON object")
    for event, entries in data.items():
        if event not in VALID_EVENTS:
            raise FrontmatterError(
                f"unknown hook event {event!r}; valid: {', '.join(sorted(VALID_EVENTS))}"
            )
        if not isinstance(entries, list):
            raise FrontmatterError(f"hooks['{event}'] must be a list")
        for i, entry in enumerate(entries):
            if not isinstance(entry, dict) or not entry.get("command"):
                raise FrontmatterError(
                    f"hooks['{event}'][{i}] must be an object with non-empty 'command'"
                )
    _write_json_disk("hooks", data, raw_text=raw_text)
    return data


def save_config_text(slug: str, text: str) -> str:
    """Validate and save raw text for a config file; returns canonical saved text."""
    spec = _require_spec(slug)
    if slug == "heartbeat":
        path = config_file_path(slug)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return text

    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise FrontmatterError(f"{spec.name}: invalid JSON: {exc}") from exc

    savers = {
        "models": _save_models,
        "api-configs": _save_api_configs,
        "financial-data": _save_financial_data,
        "market-internals": _save_market_internals,
        "news-feeds": _save_news_feeds,
        "permissions": _save_permissions,
        "hooks": _save_hooks,
    }
    saved = savers[slug](data, raw_text=text)
    # Return canonical masked JSON for api-configs so plaintext keys don't linger in editor.
    if slug == "api-configs":
        return json.dumps(saved, indent=2) + "\n"
    return text


def reset_config(slug: str) -> str:
    """Reset one config file back to its defaults (never clears API keys)."""
    _require_spec(slug)
    if slug == "models":
        from app.lib.agent.models import (
            DEFAULT_MODEL,
            MEMORY_EXTRACTION_MODEL,
            _BUILTIN_REGISTRY,
        )

        payload = {
            "default_model": DEFAULT_MODEL,
            "memory_extraction_model": MEMORY_EXTRACTION_MODEL,
            "models": [{**m, "enabled": True} for m in _BUILTIN_REGISTRY],
        }
        _save_models(payload)
        return read_text(slug)
    if slug == "api-configs":
        # Only reset non-secret runtime defaults; never wipe user API keys unexpectedly.
        config_manager.update(
            {
                "refresh_interval_minutes": 15,
                "market_hours_only": True,
                "log_level": "detailed",
            }
        )
        _write_json_disk("api-configs", _read_api_configs_dict())
        return read_text(slug)
    if slug == "financial-data":
        from app.lib.providers.registry import DEFAULT_CHAINS, OPS

        payload = {
            "provider_chain": {op: list(DEFAULT_CHAINS[op]) for op in OPS},
            "sources": copy.deepcopy(DEFAULT_FINANCIAL_DATA_SOURCES),
            "cache_ttls_seconds": dict(DEFAULT_CACHE_TTLS),
        }
        _save_financial_data(payload)
        return read_text(slug)
    if slug == "market-internals":
        from app.lib.market_internals import DEFAULT_CONFIG

        _save_market_internals(copy.deepcopy(DEFAULT_CONFIG))
        return read_text(slug)
    if slug == "news-feeds":
        _save_news_feeds(copy.deepcopy(_DEFAULT_FEEDS))
        return read_text(slug)
    if slug == "permissions":
        _save_permissions({"allow": [], "deny": []})
        return read_text(slug)
    if slug == "hooks":
        from app.lib.agent.hooks import VALID_EVENTS

        _save_hooks({ev: [] for ev in sorted(VALID_EVENTS)})
        return read_text(slug)
    if slug == "heartbeat":
        return save_config_text("heartbeat", _DEFAULT_HEARTBEAT)
    raise SlugError(f"unknown config file {slug!r}")
