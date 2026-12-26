"""View file loader (``~/.nirvana/views/<slug>.json``).

A view is an agent-composed dashboard: typed blocks where any data slot holds
either static data or a live binding (``app/lib/bindings.py``):

    {
      "schema_version": 1,
      "title": "Semiconductor Margins",
      "subjects": ["NVDA", "AMD"],
      "blocks": [
        {"kind": "markdown", "content": "## Why margins matter"},
        {"kind": "metric_grid", "items": [{"label": "...", "binding": {...}}]},
        {"kind": "chart", "binding": {"source": "history", "symbol": "NVDA"}},
        {"kind": "table", "columns": [...], "rows": [...]}
      ]
    }

``compute`` is reserved for future sandboxed execution: it validates on save
and round-trips, but nothing resolves or executes it.
"""

from __future__ import annotations

import json
import logging
import threading
from dataclasses import dataclass
from dataclasses import field as dc_field
from pathlib import Path
from typing import Any

from app.lib.bindings import validate_binding
from app.lib.files.base import (
    FrontmatterError,
    SlugError,
    dir_fingerprint,
    invalidate_caches,
    kind_root,
    register_cache_invalidator,
    slug_path,
    validate_slug,
)
from app.lib.files.research import (
    CONVICTIONS,
    Research,
    list_research,
    validate_metric_item,
)

logger = logging.getLogger(__name__)

_KIND = "views"

BLOCK_KINDS = ("markdown", "metric_grid", "table", "chart", "quote_card", "compute")
SCHEMA_VERSION = 1

# Single source of truth for *where bindings live* within each block kind, the
# backend mirror of frontend/src/components/blocks/blockBindings.js
# (BLOCK_BINDING_SLOTS) — the two must stay in sync. A slot path is
# 'block.binding' (one binding on the block) or 'items[].binding' (one binding
# per element of block.items). The collector and the binding-validation pass
# both read this; per-kind structural rules (XOR with static data, required vs
# optional) stay in _validate_block.
BLOCK_BINDING_SLOTS: dict[str, tuple[str, ...]] = {
    "metric_grid": ("items[].binding",),
    "table": ("block.binding",),
    "chart": ("block.binding",),
    "quote_card": ("block.binding",),
    # markdown, compute: no binding slots.
}


def _parse_slot_path(path: str) -> tuple[str | None, str]:
    """'items[].binding' -> ('items', 'binding'); 'block.binding' -> (None, 'binding')."""
    head, field = path.split(".")
    array = head[:-2] if head.endswith("[]") else None
    return array, field


def binding_slots_for_kind(kind: str | None) -> list[tuple[str | None, str]]:
    """Parsed (array, field) slot descriptors for a kind; [] if unbound/unknown."""
    return [_parse_slot_path(p) for p in BLOCK_BINDING_SLOTS.get(kind or "", ())]


@dataclass(frozen=True)
class View:
    slug: str
    title: str
    description: str | None
    subjects: list[str]
    blocks: list[dict[str, Any]]
    schema_version: int
    path: Path
    raw: dict[str, Any]
    # Unified notes (#222): research folded into views — additive, all optional.
    tags: list[str] = dc_field(default_factory=list)
    conviction: str | None = None
    artifacts: list[dict[str, Any]] = dc_field(default_factory=list)
    workflow: dict[str, Any] | None = None
    # Outcome of the most recent workflow run ({run_id, status, completed_at}),
    # stamped by views_runner so /workflows and the config page show a last-run
    # that survives a sidecar restart (the in-memory run registry does not).
    last_run: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "slug": self.slug,
            "title": self.title,
            # The sidebar file browser renders item.name — mirror title there.
            "name": self.title,
            "description": self.description,
            "subjects": list(self.subjects),
            "tags": list(self.tags),
            "conviction": self.conviction,
            "artifacts": [dict(a) for a in self.artifacts],
            "blocks": [dict(b) for b in self.blocks],
            "schema_version": self.schema_version,
            "workflow": dict(self.workflow) if self.workflow else None,
            "last_run": dict(self.last_run) if self.last_run else None,
        }

    def summary(self) -> dict[str, Any]:
        d = self.to_dict()
        d.pop("blocks")
        return d


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def _validate_block(slug: str, i: int, block: Any) -> None:
    where = f"view '{slug}' blocks[{i}]"
    if not isinstance(block, dict):
        raise FrontmatterError(f"{where}: block must be a mapping")
    kind = block.get("kind")
    if kind not in BLOCK_KINDS:
        raise FrontmatterError(
            f"{where}: unknown block kind {kind!r}; "
            f"valid kinds: {', '.join(BLOCK_KINDS)}"
        )

    # Per-kind structural rules (presence, XOR-with-static, shapes). Binding
    # *values* are validated below from BLOCK_BINDING_SLOTS, so binding location
    # is single-sourced — these branches only decide whether one is required.
    if kind == "markdown":
        if not isinstance(block.get("content"), str) or not block["content"].strip():
            raise FrontmatterError(f"{where}: markdown block requires 'content'")
    elif kind == "metric_grid":
        items = block.get("items")
        if not isinstance(items, list) or not items:
            raise FrontmatterError(
                f"{where}: metric_grid block requires a non-empty 'items' list"
            )
        for j, item in enumerate(items):
            validate_metric_item(item, f"{where} items[{j}]")
    elif kind == "table":
        has_binding = "binding" in block
        has_static = "columns" in block or "rows" in block
        if has_binding == has_static:
            raise FrontmatterError(
                f"{where}: table block requires either a 'binding' or "
                f"static 'columns' + 'rows' (not both, not neither)"
            )
        if not has_binding:
            cols = block.get("columns")
            rows = block.get("rows")
            if not isinstance(cols, list) or not all(isinstance(c, str) for c in cols):
                raise FrontmatterError(
                    f"{where}: table 'columns' must be a list of strings"
                )
            if not isinstance(rows, list):
                raise FrontmatterError(f"{where}: table 'rows' must be a list")
    elif kind == "chart":
        has_binding = "binding" in block
        has_series = "series" in block
        if has_binding == has_series:
            raise FrontmatterError(
                f"{where}: chart block requires either a 'binding' or a "
                f"static 'series' (not both, not neither)"
            )
        if has_series and not isinstance(block["series"], list):
            raise FrontmatterError(f"{where}: chart 'series' must be a list")
    elif kind == "quote_card":
        if "binding" not in block:
            raise FrontmatterError(f"{where}: quote_card block requires a 'binding'")
    elif kind == "compute":
        # Legacy placeholder compute blocks (no 'script') stay valid; script-backed
        # compute blocks validate slug and optional params dict (Epic H4 / #204).
        if "script" in block and block["script"] is not None:
            script_slug = block["script"]
            if not isinstance(script_slug, str) or not script_slug.strip():
                raise FrontmatterError(
                    f"{where}: compute 'script' must be a non-empty string slug"
                )
            try:
                validate_slug(script_slug)
            except SlugError as exc:
                raise FrontmatterError(f"{where}: invalid compute script slug: {exc}") from exc
        if "params" in block and block["params"] is not None:
            if not isinstance(block["params"], dict):
                raise FrontmatterError(f"{where}: compute 'params' must be an object")
        if "label" in block and block["label"] is not None:
            if not isinstance(block["label"], str):
                raise FrontmatterError(f"{where}: compute 'label' must be a string")

    # Validate any binding present at a block-level slot. metric_grid item
    # bindings are validated by validate_metric_item above, alongside the rest
    # of each item, so only block-level (array is None) slots are checked here.
    for array, field in binding_slots_for_kind(kind):
        if array is None and field in block:
            err = validate_binding(block[field])
            if err is not None:
                raise FrontmatterError(f"{where}: {err}")


# A workflow makes a view re-runnable: a headless agent turn that carries the
# same persona selectors a user would pick interactively (epic #86, #152). The
# selectors mirror Conversation columns so views_runner can rebuild the agent.
#
# ``schedule`` is a TYPED UNION (issue #176), not a keyword or cron string. The
# ``type`` discriminator picks the shape; the scheduler imports these option
# sets so no schedule literal lives there (they can't drift). One APScheduler
# CronTrigger fires per recurring view; event views fire from a daily calendar
# sweep. The legacy flat keywords (market_close/weekly) are retired — a string
# schedule now fails validation naming the valid frequencies.
SCHEDULE_TYPE_RECURRING = "recurring"
SCHEDULE_TYPE_EVENT = "event"
SCHEDULE_TYPES = (SCHEDULE_TYPE_RECURRING, SCHEDULE_TYPE_EVENT)

SCHEDULE_FREQS = ("daily", "weekly", "monthly", "quarterly", "annual")
SCHEDULE_DAYS_OF_WEEK = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
# day_of_month caps at 28 (+ "last") so a day-31 schedule can't silently skip
# short months; "last" resolves to the true month end in the CronTrigger.
SCHEDULE_DAY_OF_MONTH_MAX = 28
SCHEDULE_DAY_OF_MONTH_LAST = "last"
# ``on`` accepts any CalendarEvent.event_type in the contract, but only wired
# types validate; others unlock as calendar coverage lands (no contract change).
SCHEDULE_EVENT_TYPES = ("earnings",)
SCHEDULE_EVENT_OFFSETS = ("same_day_evening", "next_morning")
# Quarterly anchors to calendar quarters (Jan/Apr/Jul/Oct).
SCHEDULE_QUARTERLY_MONTHS = "1,4,7,10"

# Pre-#176 workflows stored ``schedule`` as a flat keyword string. #176 made it
# a typed union but shipped no migration, so an old file fails validation and
# _scan_disk *silently drops it* — the workflow vanishes from the dashboard.
# Upgrade the two retired keywords, on load, to the exact slots their scheduler
# jobs used (the same typed forms the daily/weekly market-summary seeds now
# carry) so old views stay visible and re-save typed. Save-time validation stays
# strict — new workflows must be authored in the typed form (_validate_schedule).
_LEGACY_SCHEDULE_MAP: dict[str, dict[str, Any]] = {
    "market_close": {"type": "recurring", "freq": "daily", "time": "16:05"},
    "weekly": {
        "type": "recurring",
        "freq": "weekly",
        "day_of_week": "fri",
        "time": "16:15",
    },
}

_WORKFLOW_STR_FIELDS = ("model", "agent_slug")
_WORKFLOW_LIST_FIELDS = ("skill_slugs", "custom_instruction_slugs")
_WORKFLOW_KEYS = {
    "prompt",
    "schedule",
    "tools",
    *_WORKFLOW_STR_FIELDS,
    *_WORKFLOW_LIST_FIELDS,
}


def _validate_tools(where: str, tools: Any) -> None:
    """``workflow.tools`` is an object with optional 'allow'/'deny' string lists
    (issue #173). The runner merges these over its defaults with user authority."""
    if not isinstance(tools, dict):
        raise FrontmatterError(
            f"{where}: 'tools' must be an object with 'allow'/'deny' lists"
        )
    unknown = set(tools) - {"allow", "deny"}
    if unknown:
        raise FrontmatterError(
            f"{where}: 'tools' has unknown keys {sorted(unknown)}; valid: allow, deny"
        )
    for key in ("allow", "deny"):
        value = tools.get(key)
        if value is not None and (
            not isinstance(value, list) or not all(isinstance(s, str) for s in value)
        ):
            raise FrontmatterError(f"{where}: 'tools.{key}' must be a list of strings")


_SCHEDULE_RECURRING_KEYS = {
    "type",
    "freq",
    "time",
    "day_of_week",
    "day_of_month",
    "month",
}
_SCHEDULE_EVENT_KEYS = {"type", "on", "when"}


def _validate_time_hhmm(where: str, value: Any) -> None:
    """24-hour ``HH:MM`` (ET), zero-padded — e.g. ``09:30``, ``16:15``."""
    if not isinstance(value, str) or ":" not in value:
        raise FrontmatterError(
            f"{where}: 'time' must be 'HH:MM' 24-hour (got {value!r})"
        )
    hh, _, mm = value.partition(":")
    if not (len(hh) == 2 and len(mm) == 2 and hh.isdigit() and mm.isdigit()):
        raise FrontmatterError(
            f"{where}: 'time' must be 'HH:MM' 24-hour (got {value!r})"
        )
    h, m = int(hh), int(mm)
    if not (0 <= h <= 23 and 0 <= m <= 59):
        raise FrontmatterError(f"{where}: 'time' out of range (got {value!r})")


def _validate_day_of_month(where: str, value: Any) -> None:
    if value == SCHEDULE_DAY_OF_MONTH_LAST:
        return
    # bool is an int subclass — reject it explicitly.
    if isinstance(value, bool) or not isinstance(value, int):
        raise FrontmatterError(
            f"{where}: 'day_of_month' must be 1-{SCHEDULE_DAY_OF_MONTH_MAX} or "
            f"{SCHEDULE_DAY_OF_MONTH_LAST!r} (got {value!r})"
        )
    if not (1 <= value <= SCHEDULE_DAY_OF_MONTH_MAX):
        raise FrontmatterError(
            f"{where}: 'day_of_month' must be 1-{SCHEDULE_DAY_OF_MONTH_MAX} or "
            f"{SCHEDULE_DAY_OF_MONTH_LAST!r} (got {value!r}); a day past 28 would "
            f"silently skip short months"
        )


def _validate_schedule(where: str, schedule: Any) -> None:
    """A typed-union schedule (issue #176): ``type`` picks recurring vs event,
    then per-type required fields are enforced. The legacy flat keyword form is
    retired — a non-object schedule fails with the valid frequencies named."""
    if not isinstance(schedule, dict):
        raise FrontmatterError(
            f"{where}: 'schedule' must be a typed object with 'type' "
            f"({' or '.join(SCHEDULE_TYPES)}); the flat keyword form "
            f"(market_close, weekly) is retired. Recurring frequencies: "
            f"{', '.join(SCHEDULE_FREQS)}."
        )

    stype = schedule.get("type")
    if stype not in SCHEDULE_TYPES:
        raise FrontmatterError(
            f"{where}: 'schedule.type' must be one of {', '.join(SCHEDULE_TYPES)} "
            f"(got {stype!r})"
        )

    allowed = (
        _SCHEDULE_RECURRING_KEYS
        if stype == SCHEDULE_TYPE_RECURRING
        else _SCHEDULE_EVENT_KEYS
    )
    unknown = set(schedule) - allowed
    if unknown:
        raise FrontmatterError(
            f"{where}: 'schedule' has unknown keys {sorted(unknown)} for "
            f"type {stype!r}; valid: {', '.join(sorted(allowed))}"
        )

    if stype == SCHEDULE_TYPE_RECURRING:
        freq = schedule.get("freq")
        if freq not in SCHEDULE_FREQS:
            raise FrontmatterError(
                f"{where}: 'schedule.freq' must be one of {', '.join(SCHEDULE_FREQS)} "
                f"(got {freq!r})"
            )
        if "time" not in schedule:
            raise FrontmatterError(f"{where}: recurring 'schedule' requires 'time'")
        _validate_time_hhmm(where, schedule["time"])

        if freq == "weekly":
            dow = schedule.get("day_of_week")
            if dow not in SCHEDULE_DAYS_OF_WEEK:
                raise FrontmatterError(
                    f"{where}: weekly 'schedule' requires 'day_of_week' in "
                    f"{', '.join(SCHEDULE_DAYS_OF_WEEK)} (got {dow!r})"
                )
        elif freq in ("monthly", "quarterly", "annual"):
            if "day_of_month" not in schedule:
                raise FrontmatterError(
                    f"{where}: {freq} 'schedule' requires 'day_of_month'"
                )
            _validate_day_of_month(where, schedule["day_of_month"])
            if freq == "annual":
                month = schedule.get("month")
                if not (
                    isinstance(month, int)
                    and not isinstance(month, bool)
                    and 1 <= month <= 12
                ):
                    raise FrontmatterError(
                        f"{where}: annual 'schedule' requires 'month' 1-12 "
                        f"(got {month!r})"
                    )
    else:  # event
        on = schedule.get("on")
        if on not in SCHEDULE_EVENT_TYPES:
            raise FrontmatterError(
                f"{where}: 'schedule.on' must be a wired event type "
                f"({', '.join(SCHEDULE_EVENT_TYPES)}); (got {on!r})"
            )
        when = schedule.get("when")
        if when not in SCHEDULE_EVENT_OFFSETS:
            raise FrontmatterError(
                f"{where}: event 'schedule' requires 'when' in "
                f"{', '.join(SCHEDULE_EVENT_OFFSETS)} (got {when!r})"
            )


def recurring_cron_kwargs(schedule: dict[str, Any]) -> dict[str, Any]:
    """Translate a validated recurring schedule into APScheduler ``CronTrigger``
    kwargs (ET is applied by the caller). Quarterly anchors to Jan/Apr/Jul/Oct;
    ``day_of_month: "last"`` passes through as APScheduler's ``day="last"``."""
    hh, _, mm = schedule["time"].partition(":")
    kwargs: dict[str, Any] = {"hour": int(hh), "minute": int(mm)}
    freq = schedule["freq"]
    if freq == "weekly":
        kwargs["day_of_week"] = schedule["day_of_week"]
    elif freq in ("monthly", "quarterly", "annual"):
        kwargs["day"] = schedule["day_of_month"]
        if freq == "quarterly":
            kwargs["month"] = SCHEDULE_QUARTERLY_MONTHS
        elif freq == "annual":
            kwargs["month"] = schedule["month"]
    return kwargs


def _validate_workflow(slug: str, wf: Any) -> None:
    where = f"view '{slug}': 'workflow'"
    if not isinstance(wf, dict):
        raise FrontmatterError(f"{where} must be an object")

    unknown = set(wf) - _WORKFLOW_KEYS
    if unknown:
        raise FrontmatterError(
            f"{where}: unknown keys {sorted(unknown)}; "
            f"valid keys: {', '.join(sorted(_WORKFLOW_KEYS))}"
        )

    prompt = wf.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        raise FrontmatterError(f"{where}: 'prompt' is required (non-empty string)")

    if wf.get("schedule") is not None:
        _validate_schedule(where, wf["schedule"])

    for key in _WORKFLOW_STR_FIELDS:
        value = wf.get(key)
        if value is not None and not isinstance(value, str):
            raise FrontmatterError(f"{where}: '{key}' must be a string")

    for key in _WORKFLOW_LIST_FIELDS:
        value = wf.get(key)
        if value is not None and (
            not isinstance(value, list) or not all(isinstance(s, str) for s in value)
        ):
            raise FrontmatterError(f"{where}: '{key}' must be a list of strings")

    if wf.get("tools") is not None:
        _validate_tools(where, wf["tools"])


def _validate_payload(slug: str, data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise FrontmatterError(f"view '{slug}' must be a JSON object")

    version = data.get("schema_version", SCHEMA_VERSION)
    if version != SCHEMA_VERSION:
        raise FrontmatterError(
            f"view '{slug}': unsupported schema_version {version!r} "
            f"(this build supports {SCHEMA_VERSION})"
        )

    title = data.get("title")
    if not isinstance(title, str) or not title.strip():
        raise FrontmatterError(f"view '{slug}' missing 'title'")

    description = data.get("description")
    if description is not None and not isinstance(description, str):
        raise FrontmatterError(f"view '{slug}': 'description' must be a string")

    subjects = data.get("subjects", []) or []
    if not isinstance(subjects, list) or not all(isinstance(s, str) for s in subjects):
        raise FrontmatterError(f"view '{slug}': 'subjects' must be a list of strings")

    # Unified notes (#222): validate the additive research fields as research does.
    conviction = data.get("conviction")
    if conviction is not None and conviction not in CONVICTIONS:
        raise FrontmatterError(
            f"view '{slug}': conviction must be one of {CONVICTIONS}, got {conviction!r}"
        )

    tags = data.get("tags", []) or []
    if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
        raise FrontmatterError(f"view '{slug}': tags must be a list of strings")

    artifacts = data.get("artifacts", []) or []
    if not isinstance(artifacts, list) or not all(
        isinstance(a, dict) and isinstance(a.get("name"), str) for a in artifacts
    ):
        raise FrontmatterError(
            f"view '{slug}': artifacts must be a list of {{name, render_hint}}"
        )

    blocks = data.get("blocks", [])
    if not isinstance(blocks, list):
        raise FrontmatterError(f"view '{slug}': 'blocks' must be a list")
    for i, block in enumerate(blocks):
        _validate_block(slug, i, block)

    workflow = data.get("workflow")
    if workflow is not None:
        _validate_workflow(slug, workflow)

    return data


def research_to_view(research: Research) -> dict[str, Any]:
    """Compose a legacy research doc onto the unified view schema (#222).

    Pure, no I/O. Used by dual-read (legacy ``.md`` → composed note) and, later,
    the ``save`` op's ``template:"research"`` path — one function, both callers.
    An empty ``body``/``metrics`` yields no ``markdown``/``metric_grid`` block
    (both reject empty per ``_validate_block``), so a sparse doc still composes
    to a valid payload.
    """
    blocks: list[dict[str, Any]] = []
    if research.body and research.body.strip():
        blocks.append({"kind": "markdown", "content": research.body})
    if research.metrics:
        blocks.append(
            {"kind": "metric_grid", "items": [dict(m) for m in research.metrics]}
        )
    return {
        "schema_version": SCHEMA_VERSION,
        # research.slug is already symbol_to_slug(symbol), enforced on save.
        "slug": research.slug,
        "title": research.name or research.symbol,
        "subjects": [research.symbol],
        "tags": list(research.tags),
        "conviction": research.conviction,
        "artifacts": [dict(a) for a in research.artifacts],
        "blocks": blocks,
    }


def collect_bindings(view: View) -> list[dict[str, Any]]:
    """Walk blocks in order and return every binding object (compute skipped).

    The frontend does the same walk client-side; this is the backend twin used
    by tests today and the pinned-refresh scheduler later.
    """
    found: list[dict[str, Any]] = []
    for block in view.blocks:
        for array, field in binding_slots_for_kind(block.get("kind")):
            if array is None:
                if isinstance(block, dict) and field in block:
                    found.append(block[field])
            else:
                for item in block.get(array, []):
                    if isinstance(item, dict) and field in item:
                        found.append(item[field])
    return found


def _build(slug: str, path: Path, data: dict[str, Any]) -> View:
    return View(
        slug=slug,
        title=str(data["title"]),
        description=data.get("description"),
        subjects=list(data.get("subjects", []) or []),
        tags=list(data.get("tags", []) or []),
        conviction=data.get("conviction"),
        artifacts=[dict(a) for a in data.get("artifacts", []) or []],
        blocks=[dict(b) for b in data.get("blocks", [])],
        schema_version=int(data.get("schema_version", SCHEMA_VERSION)),
        path=path,
        raw=dict(data),
        workflow=dict(data["workflow"]) if data.get("workflow") else None,
        last_run=dict(data["last_run"]) if data.get("last_run") else None,
    )


# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------

_cache_lock = threading.RLock()
_cache: dict[str, View] = {}
_cache_loaded = False
_cache_fingerprint: tuple = (0.0, 0)


def _combined_fingerprint() -> tuple[tuple[float, int], tuple[float, int]]:
    """Fingerprint spans BOTH views/ and research/ (#222): a legacy ``.md`` edit
    must invalidate the dual-read cache, not just a ``views/*.json`` change."""
    return (dir_fingerprint(kind_root(_KIND)), dir_fingerprint(kind_root("research")))


def _migrate_legacy_schedule(data: dict[str, Any]) -> None:
    """Upgrade a legacy flat-string workflow schedule to the typed union, in
    place. Unknown strings are left untouched for the validator to reject."""
    wf = data.get("workflow")
    if not isinstance(wf, dict):
        return
    sched = wf.get("schedule")
    if isinstance(sched, str) and sched in _LEGACY_SCHEDULE_MAP:
        wf["schedule"] = dict(_LEGACY_SCHEDULE_MAP[sched])


def _scan_disk() -> dict[str, View]:
    root = kind_root(_KIND)
    found: dict[str, View] = {}
    for entry in root.iterdir():
        if not entry.is_file() or entry.suffix != ".json":
            continue
        slug = entry.stem
        try:
            validate_slug(slug)
        except SlugError:
            logger.warning("skipping view file with invalid slug: %s", entry.name)
            continue
        try:
            data = json.loads(entry.read_text())
            _migrate_legacy_schedule(data)
            _validate_payload(slug, data)
        except (json.JSONDecodeError, FrontmatterError) as exc:
            logger.warning("skipping malformed view '%s': %s", slug, exc)
            continue
        found[slug] = _build(slug, entry, data)

    # Dual-read (#222): legacy research/*.md surface as composed notes. A .json
    # view of the same slug is canonical, so only fill slugs not already found.
    for doc in list_research():
        if doc.slug in found:
            continue
        try:
            composed = research_to_view(doc)
            _validate_payload(doc.slug, composed)
        except FrontmatterError as exc:
            logger.warning("skipping legacy note '%s': %s", doc.slug, exc)
            continue
        found[doc.slug] = _build(doc.slug, doc.path, composed)
    return found


def _ensure_loaded() -> None:
    global _cache_loaded, _cache_fingerprint
    with _cache_lock:
        current = _combined_fingerprint()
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
        except (json.JSONDecodeError, FrontmatterError) as exc:
            logger.warning("dropping malformed view '%s' from cache: %s", slug, exc)
            _cache.pop(slug, None)
        # The write changed mtime/count; adopt the new fingerprint so the next
        # _ensure_loaded sees a match and skips the full rescan.
        _cache_fingerprint = _combined_fingerprint()


register_cache_invalidator(_KIND, _invalidate)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def list_views() -> list[View]:
    """Return all views on disk, sorted by title."""
    _ensure_loaded()
    with _cache_lock:
        return sorted(_cache.values(), key=lambda v: v.title.lower())


def get_view(slug: str) -> View | None:
    """Return one view by slug, or None if missing/malformed."""
    validate_slug(slug)
    _ensure_loaded()
    with _cache_lock:
        return _cache.get(slug)


def search_views(
    query: str = "",
    *,
    subjects: list[str] | None = None,
    tags: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Search notes (#222). ``query`` is a case-insensitive substring over
    ``title`` + ``subjects`` + ``tags``; ``subjects``/``tags`` are
    case-insensitive exact membership filters (OR within a param). All
    conditions are AND'd; an empty query with no filters returns every note.
    Returns ``summary()`` dicts (no ``blocks``), sorted by title.

    # ponytail: linear scan of the in-memory cache; add an index if it outgrows memory.
    """
    q = query.strip().lower()
    want_subjects = {s.lower() for s in (subjects or [])}
    want_tags = {t.lower() for t in (tags or [])}

    results: list[dict[str, Any]] = []
    for v in list_views():
        hay_subjects = [s.lower() for s in v.subjects]
        hay_tags = [t.lower() for t in v.tags]
        if q and not any(q in h for h in (v.title.lower(), *hay_subjects, *hay_tags)):
            continue
        if want_subjects and want_subjects.isdisjoint(hay_subjects):
            continue
        if want_tags and want_tags.isdisjoint(hay_tags):
            continue
        results.append(v.summary())
    return results


def load_strict(slug: str) -> View:
    """Read fresh from disk, bypassing the cache, raising on error."""
    path = slug_path(_KIND, slug)
    if not path.exists():
        raise FileNotFoundError(f"view '{slug}' not found at {path}")
    data = json.loads(path.read_text())
    _validate_payload(slug, data)
    return _build(slug, path, data)


def _supersede_legacy_note(slug: str) -> None:
    """Migrate-on-write (#222): a saved view supersedes any same-slug legacy
    ``research/<slug>.md``. Unconditional — no "is this legacy?" bookkeeping, so
    the first save of a dual-read note naturally drops its ``.md``."""
    legacy = slug_path("research", slug)
    if legacy.exists():
        legacy.unlink()
        invalidate_caches("research", slug)


def save_view(slug: str, data: dict[str, Any]) -> View:
    """Validate and write a view .json, then refresh the cache."""
    validate_slug(slug)
    _validate_payload(slug, data)
    path = slug_path(_KIND, slug)
    path.write_text(json.dumps(data, indent=2, sort_keys=False))
    _supersede_legacy_note(slug)
    invalidate_caches(_KIND, slug)
    return _build(slug, path, data)


def save_view_text(slug: str, text: str) -> View:
    """Write raw editor JSON verbatim after validating shape."""
    validate_slug(slug)
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise FrontmatterError(f"view '{slug}' invalid JSON: {exc}") from exc
    _validate_payload(slug, data)
    path = slug_path(_KIND, slug)
    path.write_text(text)
    invalidate_caches(_KIND, slug)
    return _build(slug, path, data)


def read_text(slug: str) -> str:
    """Return the on-disk file contents for editor display."""
    path = slug_path(_KIND, slug)
    if not path.exists():
        raise FileNotFoundError(f"view '{slug}' not found at {path}")
    return path.read_text()


def delete_view(slug: str) -> bool:
    """Delete a view file. Returns True if removed, False if absent."""
    path = slug_path(_KIND, slug)
    if not path.exists():
        return False
    path.unlink()
    invalidate_caches(_KIND, slug)
    return True
