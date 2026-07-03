"""Research file loader (``~/.nirvana/research/<symbol-slug>.md``).

Agent-authored, prose-first research per company — one document per symbol.
The slug is derived from the symbol (``BRK.B`` → ``brk-b``) and enforced on
save so the by-symbol lookup stays a pure path computation:

    ---
    symbol: AAPL
    name: Apple Inc.
    conviction: high
    last_updated: 2026-06-11
    tags: [mega-cap, services-transition]
    metrics:
      - label: Services Revenue Growth
        value: "14.2%"
        trend: up
      - label: Gross Margin
        binding: {source: fundamentals, symbol: AAPL, field: gross_margin}
    ---
    ## Investment Thesis
    ...

A metric item carries a static ``value`` and/or a live ``binding`` resolved at
render time (``app/lib/bindings.py``). The same item schema is shared with the
views kind's ``metric_grid`` block.
"""

from __future__ import annotations

import logging
import shutil
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.lib.bindings import validate_binding
from app.lib.files.base import (
    FrontmatterError,
    SlugError,
    dir_fingerprint,
    invalidate_caches,
    kind_root,
    parse_frontmatter,
    register_cache_invalidator,
    require,
    serialize_with_frontmatter,
    slug_path,
    validate_slug,
)

logger = logging.getLogger(__name__)

_KIND = "research"

CONVICTIONS = ("high", "medium", "low", "none")
TRENDS = ("up", "down", "flat")

# Durable home for artifacts attached to a research doc (charts/tables an
# execute_python run produced). Lives beside the .md files under a reserved dir
# ``_scan_disk`` ignores (it only picks up ``*.md`` files). Issue #92.
_ASSETS_DIRNAME = "_assets"


def symbol_to_slug(symbol: str) -> str:
    """Derive the canonical slug for a ticker symbol (one-way).

    ``BRK.B`` → ``brk-b``. Symbols that cannot form a valid slug (indices like
    ``^GSPC``, digit-leading tickers) raise ``SlugError`` — equities focus v1.
    """
    if not isinstance(symbol, str):
        raise SlugError(f"symbol must be a string, got {type(symbol).__name__}")
    slug = symbol.strip().lower().replace(".", "-")
    try:
        return validate_slug(slug)
    except SlugError as exc:
        raise SlugError(
            f"symbol {symbol!r} cannot be mapped to a research slug: {exc}"
        ) from exc


def validate_metric_item(item: Any, where: str) -> None:
    """Validate one metric item — shared with the views ``metric_grid`` block.

    Shape: ``{label: str, value?: str|number, trend?: up|down|flat,
    binding?: Binding}`` with at least one of ``value`` / ``binding``.
    """
    if not isinstance(item, dict):
        raise FrontmatterError(f"{where}: metric item must be a mapping")
    label = item.get("label")
    if not isinstance(label, str) or not label.strip():
        raise FrontmatterError(f"{where}: metric item requires a 'label'")
    if "value" not in item and "binding" not in item:
        raise FrontmatterError(
            f"{where}: metric '{label}' needs a 'value' or a 'binding'"
        )
    trend = item.get("trend")
    if trend is not None and trend not in TRENDS:
        raise FrontmatterError(
            f"{where}: metric '{label}' trend must be one of {TRENDS}, got {trend!r}"
        )
    if "binding" in item:
        err = validate_binding(item["binding"])
        if err is not None:
            raise FrontmatterError(f"{where}: metric '{label}' binding: {err}")


@dataclass(frozen=True)
class Research:
    slug: str
    symbol: str
    name: str | None
    conviction: str | None
    last_updated: str | None
    tags: list[str]
    metrics: list[dict[str, Any]]
    body: str
    path: Path
    raw_frontmatter: dict[str, Any]
    artifacts: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "slug": self.slug,
            "symbol": self.symbol,
            "name": self.name,
            "conviction": self.conviction,
            "last_updated": self.last_updated,
            "tags": list(self.tags),
            "metrics": [dict(m) for m in self.metrics],
            "artifacts": [
                {**a, "url": f"/api/artifacts/research/{self.slug}/{a['name']}"}
                for a in self.artifacts
            ],
            "body": self.body,
        }

    def summary(self) -> dict[str, Any]:
        d = self.to_dict()
        d.pop("body")
        d.pop("metrics")
        return d


# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------

_cache_lock = threading.RLock()
_cache: dict[str, Research] = {}
_cache_loaded = False
_cache_fingerprint: tuple[float, int] = (0.0, 0)


def _build(slug: str, path: Path, text: str) -> Research:
    doc = parse_frontmatter(text)
    meta = doc.frontmatter
    require(meta, ("symbol",))

    symbol = str(meta["symbol"]).strip().upper()
    expected = symbol_to_slug(symbol)
    if expected != slug:
        raise FrontmatterError(
            f"research '{slug}': symbol {symbol!r} maps to slug '{expected}' — "
            f"file slug must match (one research doc per symbol)"
        )

    conviction = meta.get("conviction")
    if conviction is not None and conviction not in CONVICTIONS:
        raise FrontmatterError(
            f"research '{slug}': conviction must be one of {CONVICTIONS}, "
            f"got {conviction!r}"
        )

    tags = meta.get("tags", []) or []
    if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
        raise FrontmatterError(f"research '{slug}': tags must be a list of strings")

    metrics = meta.get("metrics", []) or []
    if not isinstance(metrics, list):
        raise FrontmatterError(f"research '{slug}': metrics must be a list")
    for i, item in enumerate(metrics):
        validate_metric_item(item, f"research '{slug}' metrics[{i}]")

    artifacts = meta.get("artifacts", []) or []
    if not isinstance(artifacts, list) or not all(
        isinstance(a, dict) and isinstance(a.get("name"), str) for a in artifacts
    ):
        raise FrontmatterError(
            f"research '{slug}': artifacts must be a list of {{name, render_hint}}"
        )

    name = meta.get("name")
    last_updated = meta.get("last_updated")
    return Research(
        slug=slug,
        symbol=symbol,
        name=str(name) if name else None,
        conviction=conviction,
        last_updated=str(last_updated) if last_updated else None,
        tags=list(tags),
        metrics=[dict(m) for m in metrics],
        body=doc.body,
        path=path,
        raw_frontmatter=dict(meta),
        artifacts=[dict(a) for a in artifacts],
    )


def _scan_disk() -> dict[str, Research]:
    root = kind_root(_KIND)
    found: dict[str, Research] = {}
    for entry in root.iterdir():
        if not entry.is_file() or entry.suffix != ".md":
            continue
        slug = entry.stem
        try:
            validate_slug(slug)
        except SlugError:
            logger.warning("skipping research file with invalid slug: %s", entry.name)
            continue
        try:
            found[slug] = _build(slug, entry, entry.read_text())
        except FrontmatterError as exc:
            logger.warning("skipping malformed research '%s': %s", slug, exc)
    return found


def _ensure_loaded() -> None:
    global _cache_loaded, _cache_fingerprint
    with _cache_lock:
        current = dir_fingerprint(kind_root(_KIND))
        if _cache_loaded and current == _cache_fingerprint:
            return
        _cache.clear()
        _cache.update(_scan_disk())
        _cache_fingerprint = current
        _cache_loaded = True


def _invalidate(slug: str | None) -> None:
    """Refresh the cache after a write.

    With a known ``slug`` (the common save/delete path), re-read only that one
    file and re-sync the directory fingerprint, so the next access serves the
    warm cache instead of re-scanning + re-parsing every file on disk (GH #24).
    ``slug=None`` (or a cold cache) falls back to a full reset for external or
    unknown changes the fingerprint will catch.
    """
    global _cache_loaded, _cache_fingerprint
    with _cache_lock:
        if slug is None or not _cache_loaded:
            _cache.clear()
            _cache_loaded = False
            _cache_fingerprint = (0.0, 0)
            return
        try:
            _cache[slug] = load_strict(slug)
        except FileNotFoundError:
            _cache.pop(slug, None)  # deleted
        except FrontmatterError as exc:
            logger.warning("dropping malformed research '%s' from cache: %s", slug, exc)
            _cache.pop(slug, None)
        # The write changed mtime/count; adopt the new fingerprint so the next
        # _ensure_loaded sees a match and skips the full rescan.
        _cache_fingerprint = dir_fingerprint(kind_root(_KIND))


register_cache_invalidator(_KIND, _invalidate)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def list_research() -> list[Research]:
    """Return all research docs on disk, sorted by symbol."""
    _ensure_loaded()
    with _cache_lock:
        return sorted(_cache.values(), key=lambda r: r.symbol)


def get_research(slug: str) -> Research | None:
    """Return one research doc by slug, or None if missing/malformed."""
    validate_slug(slug)
    _ensure_loaded()
    with _cache_lock:
        return _cache.get(slug)


def get_research_by_symbol(symbol: str) -> Research | None:
    """Return the research doc for a ticker symbol, or None."""
    try:
        slug = symbol_to_slug(symbol)
    except SlugError:
        return None
    return get_research(slug)


def load_strict(slug: str) -> Research:
    """Read fresh from disk, bypassing the cache, raising on error."""
    path = slug_path(_KIND, slug)
    if not path.exists():
        raise FileNotFoundError(f"research '{slug}' not found at {path}")
    return _build(slug, path, path.read_text())


def save_research(slug: str, meta: dict[str, Any], body: str) -> Research:
    """Validate and write a research .md, then refresh the cache."""
    validate_slug(slug)
    path = slug_path(_KIND, slug)
    text = serialize_with_frontmatter(meta, body)
    doc = _build(slug, path, text)  # validates before any bytes hit disk
    path.write_text(text)
    invalidate_caches(_KIND, slug)
    return doc


def save_research_text(slug: str, text: str) -> Research:
    """Write raw editor text verbatim after validating frontmatter."""
    validate_slug(slug)
    doc = _build(slug, slug_path(_KIND, slug), text)
    doc.path.write_text(text)
    invalidate_caches(_KIND, slug)
    return doc


def read_text(slug: str) -> str:
    """Return the on-disk file contents for editor display."""
    path = slug_path(_KIND, slug)
    if not path.exists():
        raise FileNotFoundError(f"research '{slug}' not found at {path}")
    return path.read_text()


def _assets_dir(slug: str) -> Path:
    """Return the durable assets dir for a research slug (created on demand)."""
    validate_slug(slug)
    return kind_root(_KIND) / _ASSETS_DIRNAME / slug


def attach_assets(
    slug: str, sources: list[tuple[str, Path, str]]
) -> list[dict[str, Any]]:
    """Copy artifact files into the doc's durable assets dir.

    ``sources`` is a list of ``(name, source_path, render_hint)``. Missing
    sources are skipped (best-effort — a stale exec workspace must not fail a
    save). Returns the frontmatter manifest ``[{name, render_hint}]`` for the
    copied files, so ``save_research`` can record what actually persisted.
    """
    dest_dir = _assets_dir(slug)
    manifest: list[dict[str, Any]] = []
    for name, source, render_hint in sources:
        source = Path(source)
        if not source.is_file():
            logger.warning("attach_assets: source missing, skipping: %s", source)
            continue
        dest_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, dest_dir / Path(name).name)
        manifest.append({"name": Path(name).name, "render_hint": render_hint})
    return manifest


def resolve_research_asset(slug: str, name: str) -> Path | None:
    """Resolve an attached asset to its on-disk path, guarding traversal.

    Returns the file Path if present in the slug's assets dir, ``None`` if
    absent, and raises ``ValueError`` if ``name`` escapes the dir.
    """
    assets = _assets_dir(slug).resolve()
    target = (assets / name).resolve()
    if assets not in target.parents:
        raise ValueError("asset path escapes assets dir")
    if not target.is_file():
        return None
    return target


def delete_research(slug: str) -> bool:
    """Delete a research file. Returns True if removed, False if absent."""
    path = slug_path(_KIND, slug)
    if not path.exists():
        return False
    path.unlink()
    invalidate_caches(_KIND, slug)
    return True
