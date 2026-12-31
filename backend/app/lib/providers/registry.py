"""Provider registry — name-keyed lookup and op-keyed chains.

Default chains (1-deep in v1):
    quote, history, ohlcv, ma_200, performance, fundamentals, earnings -> [yfinance]
    insider_trading                                                    -> [sec_edgar]

User overrides live in ``~/.nirvana/config.json`` under ``provider_chain``,
e.g.::

    {
      "provider_chain": {
        "quote": ["yfinance", "iexcloud"]
      }
    }

Unrecognized provider names in a chain are dropped with a warning;
remaining providers form the chain. If a chain ends up empty, the orchestrator
falls back to the default for that op.
"""

from __future__ import annotations

import logging
from typing import Any

from app.lib.config_manager import config_manager
from app.lib.providers.sec_edgar import SECEdgarProvider
from app.lib.providers.yfinance import YFinanceProvider

logger = logging.getLogger(__name__)


# Operation names — one per Protocol method.
OPS: tuple[str, ...] = (
    "quote",
    "history",
    "ohlcv",
    "ma_200",
    "performance",
    "fundamentals",
    "earnings",
    "earnings_calendar",
    "insider_trading",
)

DEFAULT_CHAINS: dict[str, list[str]] = {
    "quote": ["yfinance"],
    "history": ["yfinance"],
    "ohlcv": ["yfinance"],
    "ma_200": ["yfinance"],
    "performance": ["yfinance"],
    "fundamentals": ["yfinance"],
    "earnings": ["yfinance"],
    "earnings_calendar": ["yfinance"],
    "insider_trading": ["sec_edgar"],
}


class ProviderRegistry:
    """Holds provider instances and resolves op -> ordered provider chain."""

    def __init__(self, providers: dict[str, Any], chains: dict[str, list[str]]):
        self._providers = providers
        self._chains = chains

    def get_provider(self, name: str) -> Any:
        """Return the provider instance registered under ``name``.

        Raises KeyError if not registered.
        """
        return self._providers[name]

    def chain_names(self, op: str) -> list[str]:
        """Return the ordered list of provider names for an op."""
        return list(self._chains.get(op, DEFAULT_CHAINS.get(op, [])))

    def chain(self, op: str) -> list[Any]:
        """Return the ordered list of provider instances for an op.

        Skips provider names that are not registered (logged at warning) or
        explicitly disabled in ``financial-data.json``.
        """
        from app.lib.files.config_files import is_data_source_enabled

        out: list[Any] = []
        for name in self.chain_names(op):
            provider = self._providers.get(name)
            if provider is None:
                logger.warning(
                    "Provider %r referenced by chain for op %r is not registered; skipping.",
                    name,
                    op,
                )
                continue
            if not is_data_source_enabled(name):
                logger.info(
                    "Provider %r is disabled in financial-data.json; skipping for op %r.",
                    name,
                    op,
                )
                continue
            out.append(provider)
        return out

    def list_ops(self) -> tuple[str, ...]:
        return OPS

    def registered_provider_names(self) -> list[str]:
        return list(self._providers.keys())


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------

_registry: ProviderRegistry | None = None


def _build_default_registry() -> ProviderRegistry:
    """Build the registry from defaults + user overrides in config.json."""
    providers: dict[str, Any] = {
        "yfinance": YFinanceProvider(),
        "sec_edgar": SECEdgarProvider(),
    }

    # Start from defaults, then layer user overrides on top.
    chains: dict[str, list[str]] = {op: list(DEFAULT_CHAINS[op]) for op in OPS}
    user_chains = config_manager.get("provider_chain", {}) or {}
    if isinstance(user_chains, dict):
        for op, names in user_chains.items():
            if op not in OPS:
                logger.warning("Ignoring unknown op %r in provider_chain config.", op)
                continue
            if not isinstance(names, list) or not all(
                isinstance(n, str) for n in names
            ):
                logger.warning(
                    "Ignoring malformed chain for op %r in provider_chain config.", op
                )
                continue
            # Filter to known providers; if nothing remains, keep the default.
            valid = [n for n in names if n in providers]
            if not valid:
                logger.warning(
                    "User chain for op %r had no recognized providers (%s); keeping default %s.",
                    op,
                    names,
                    chains[op],
                )
                continue
            chains[op] = valid

    return ProviderRegistry(providers=providers, chains=chains)


def get_registry() -> ProviderRegistry:
    """Return the process-wide ProviderRegistry singleton."""
    global _registry
    if _registry is None:
        _registry = _build_default_registry()
    return _registry


def reset_registry() -> None:
    """Force the next ``get_registry()`` to rebuild. Test-only."""
    global _registry
    _registry = None
