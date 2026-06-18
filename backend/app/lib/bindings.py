"""Live data-binding vocabulary for agent-authored artifacts.

A binding is a declarative reference inside a research metric or view block:

    {"source": "fundamentals", "symbol": "AAPL", "field": "pe_ratio"}

``validate_binding`` is pure (importable by the file loaders without pulling
in the provider stack); ``resolve_binding`` lazy-imports ``market_data`` and
returns envelopes — never raises. This module is also the seam a future
scheduler (pinned-artifact refresh) calls into.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

_MAX_PARALLEL_RESOLVES = 8


@dataclass(frozen=True)
class BindingSource:
    """One resolvable source: the market_data function and its extra params."""

    fn_name: str
    params: dict[str, type] = field(default_factory=dict)


BINDING_SOURCES: dict[str, BindingSource] = {
    "quote": BindingSource("get_quote"),
    "history": BindingSource("get_history", {"months": int}),
    "ohlcv": BindingSource("get_ohlcv", {"days": int}),
    "ma_200": BindingSource("get_ma_200"),
    "performance": BindingSource("get_performance"),
    "fundamentals": BindingSource("get_fundamentals"),
    "earnings": BindingSource("get_earnings"),
    "insider_trading": BindingSource("get_insider_trading"),
}

_RESERVED_KEYS = ("source", "symbol", "field")


def _check_scalar(name: str, value: Any, typ: type) -> str | None:
    """Validate one binding param. Returns an error message, or None when ok.

    Rejects JSON booleans for ``int`` params (``bool`` is an ``int`` subclass,
    so a naive ``isinstance`` would let ``true``/``false`` through) and enforces
    that the numeric window sizes ``months``/``days`` are positive.
    """
    if typ is int:
        if isinstance(value, bool) or not isinstance(value, int):
            return f"binding param {name!r} must be int"
        if value <= 0:
            return f"binding param {name!r} must be a positive int"
        return None
    if not isinstance(value, typ):
        return f"binding param {name!r} must be {typ.__name__}"
    return None


def validate_binding(obj: Any) -> str | None:
    """Pure shape check. Returns an error message, or None when valid."""
    if not isinstance(obj, dict):
        return "binding must be an object like {source, symbol, field?}"

    source = obj.get("source")
    if not isinstance(source, str) or source not in BINDING_SOURCES:
        return (
            f"unknown binding source {source!r}; "
            f"valid sources: {', '.join(sorted(BINDING_SOURCES))}"
        )

    symbol = obj.get("symbol")
    if not isinstance(symbol, str) or not symbol.strip():
        return "binding requires a non-empty string 'symbol'"

    fld = obj.get("field")
    if fld is not None and not isinstance(fld, str):
        return "binding 'field' must be a string"

    spec = BINDING_SOURCES[source]
    extra = set(obj) - set(_RESERVED_KEYS) - set(spec.params)
    if extra:
        return (
            f"unknown binding params for source {source!r}: {', '.join(sorted(extra))}"
        )
    for name, typ in spec.params.items():
        if name in obj:
            err = _check_scalar(name, obj[name], typ)
            if err is not None:
                return err
    return None


def _error_envelope(binding: Any, message: str) -> dict:
    symbol = binding.get("symbol") if isinstance(binding, dict) else None
    return {
        "data": None,
        "meta": {
            "symbol": symbol,
            "source": "bindings",
            "as_of": datetime.now(timezone.utc).isoformat(),
            "is_stale": True,
            "error": message,
        },
    }


def resolve_binding(binding: Any) -> dict:
    """Resolve one binding to a market-data envelope. Never raises."""
    err = validate_binding(binding)
    if err is not None:
        return _error_envelope(binding, err)

    # Lazy import: keeps this module importable by the file loaders without
    # dragging in the provider stack + DuckDB cache.
    from app.lib import market_data

    spec = BINDING_SOURCES[binding["source"]]
    fn = getattr(market_data, spec.fn_name)
    kwargs = {k: binding[k] for k in spec.params if k in binding}
    try:
        envelope = fn(binding["symbol"], **kwargs)
    except Exception as exc:  # noqa: BLE001 — error envelopes, not exceptions
        return _error_envelope(binding, str(exc))

    fld = binding.get("field")
    if fld is None:
        return envelope

    data = envelope.get("data")
    meta = dict(envelope.get("meta", {}))
    meta["field"] = fld
    if not isinstance(data, dict):
        meta["error"] = (
            f"cannot extract field {fld!r}: {binding['source']} data is not a mapping"
        )
        return {"data": None, "meta": meta}
    if fld not in data:
        meta["error"] = f"field {fld!r} not present in {binding['source']} data"
        return {"data": None, "meta": meta}
    return {"data": data[fld], "meta": meta}


async def resolve_bindings(bindings: list[Any]) -> list[dict]:
    """Resolve a batch concurrently, preserving input order."""
    if not bindings:
        return []
    sem = asyncio.Semaphore(_MAX_PARALLEL_RESOLVES)

    async def _one(b: Any) -> dict:
        async with sem:
            return await asyncio.to_thread(resolve_binding, b)

    return list(await asyncio.gather(*(_one(b) for b in bindings)))
