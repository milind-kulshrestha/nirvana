"""Agent code-execution tool: tiered sandbox subprocess (issue #90, epic #89).

Layer 1 of the "agent that can code" design
(``docs/plans/2026-07-03-agent-code-execution-design.md``): one well-built
``execute_python`` tool inside the existing LiteLLM harness, not a coding agent.

The tiering is a **guardrail, not a security boundary** — Nirvana is a
single-user local app with the same trust model as Claude Code itself:

- **Tier A** (READ → auto-run): pure compute + data-bridge reads. An AST import
  scan proves no risky modules are imported; workspace-relative paths only.
- **Tier B** (WRITE → Ask): the agent declares ``capabilities`` in the tool
  input, or the AST scan finds an undeclared risky import (network/process/
  native). Routes through the existing ``resolve()`` permission pipeline.
"""

from __future__ import annotations

import ast
import logging
import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from app.lib.agent.tool_protocol import ToolClassification, ToolContext, ToolResult

logger = logging.getLogger(__name__)

# ── Runner constants ─────────────────────────────────────────────────
_ENTRYPOINT = "_main.py"
# Root for per-conversation scratch workspaces. Overridable in tests.
_EXEC_ROOT = Path.home() / ".nirvana" / "scratchpad" / "exec"
_DATA_BRIDGE = "nirvana_data.py"
_DEFAULT_TIMEOUT = 30  # wall-clock seconds
_DEFAULT_MAX_OUTPUT = 64_000  # bytes per stream before truncation
_DEFAULT_MEMORY_MB = 1024  # RLIMIT_AS cap (POSIX, best-effort)

# Files the runner writes itself — never surfaced as user artifacts.
_RESERVED_FILES = {_ENTRYPOINT, _DATA_BRIDGE}

# Recognized artifact extensions → canvas render hint.
_RENDER_HINTS: dict[str, str] = {
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".gif": "image",
    ".svg": "image",
    ".csv": "table",
    ".parquet": "table",
    ".md": "markdown",
    ".json": "json",
    ".html": "html",
    ".txt": "text",
}

# ── Risky-import → capability map ────────────────────────────────────
# Top-level module names that take a Tier-A script out of "pure compute".
# This is misuse resistance for a single-user local app, not a sandbox — the
# authoritative gate is the Ask prompt these escalations trigger.
_RISKY_IMPORTS: dict[str, str] = {
    # network
    "socket": "network",
    "ssl": "network",
    "requests": "network",
    "httpx": "network",
    "urllib": "network",
    "urllib3": "network",
    "http": "network",
    "ftplib": "network",
    "smtplib": "network",
    "telnetlib": "network",
    "aiohttp": "network",
    "websocket": "network",
    "websockets": "network",
    # process / execution
    "subprocess": "process",
    "multiprocessing": "process",
    "pty": "process",
    # native / FFI
    "ctypes": "native",
    "cffi": "native",
}


@dataclass(frozen=True)
class TierClassification:
    """Result of classifying a script for the permission pipeline."""

    tier: str  # "A" (auto-run) or "B" (Ask gate)
    classification: ToolClassification  # READ for Tier A, WRITE for Tier B
    required_capabilities: tuple[str, ...]
    reasons: tuple[str, ...]


def _imported_top_level_modules(tree: ast.AST) -> set[str]:
    """Collect the top-level name of every imported module in *tree*."""
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            # Relative imports (``from . import x``) have module=None.
            if node.module:
                modules.add(node.module.split(".")[0])
    return modules


def classify_source(
    source: str,
    declared_capabilities: list[str] | tuple[str, ...] = (),
) -> TierClassification:
    """Classify *source* into Tier A (auto-run) or Tier B (Ask gate).

    A script is Tier B when the agent declares any capability, or when the AST
    import scan finds a risky module the script did not declare. Everything
    else — pure compute and data-bridge reads — is Tier A. Unparseable source
    fails closed to Tier B (we cannot prove it is safe).
    """
    caps: set[str] = set(declared_capabilities)
    reasons: list[str] = []
    for cap in declared_capabilities:
        reasons.append(f"declared capability: {cap}")

    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return TierClassification(
            tier="B",
            classification=ToolClassification.WRITE,
            required_capabilities=tuple(sorted(caps)) or ("unknown",),
            reasons=(*reasons, f"could not parse source (syntax error): {exc.msg}"),
        )

    for module in sorted(_imported_top_level_modules(tree)):
        cap = _RISKY_IMPORTS.get(module)
        if cap:
            caps.add(cap)
            reasons.append(f"import '{module}' requires capability: {cap}")

    if caps:
        return TierClassification(
            tier="B",
            classification=ToolClassification.WRITE,
            required_capabilities=tuple(sorted(caps)),
            reasons=tuple(reasons),
        )

    return TierClassification(
        tier="A",
        classification=ToolClassification.READ,
        required_capabilities=(),
        reasons=("pure compute / data-bridge reads only",),
    )


# ── Runner ───────────────────────────────────────────────────────────


@dataclass
class ExecutionResult:
    """Structured outcome of a single subprocess run."""

    stdout: str
    stderr: str
    exit_code: int | None
    timed_out: bool
    stdout_truncated: bool = False
    stderr_truncated: bool = False
    artifacts: list[dict] = field(default_factory=list)
    duration_ms: int = 0


def _render_hint_for(name: str) -> str | None:
    return _RENDER_HINTS.get(Path(name).suffix.lower())


# Render hints whose files are text and worth inlining into the manifest so the
# canvas can render them without a second round-trip (and so the LLM sees the
# result). Binary tables (``.parquet``) decode-fail and fall back to url-only.
_INLINE_HINTS = {"table", "markdown", "json", "text", "html"}
_ARTIFACT_CONTENT_CAP = 64_000  # bytes of inline text per artifact


def resolve_exec_artifact(conv: str, name: str) -> Path | None:
    """Resolve a manifest artifact to its on-disk path inside its workspace.

    Returns the file Path if it exists within the ``conv`` exec workspace, or
    ``None`` if absent. Raises ``ValueError`` if ``name`` would escape the
    workspace (path-traversal guard for the read-only serving endpoint).
    """
    workspace = (_EXEC_ROOT / f"conv_{conv}").resolve()
    target = (workspace / name).resolve()
    if workspace not in target.parents:
        raise ValueError("artifact path escapes workspace")
    if not target.is_file():
        return None
    return target


def enrich_artifacts(artifacts: list[dict], conv: str) -> list[dict]:
    """Add a fetch ``url`` and, for small text artifacts, inline ``content``.

    The url is the read-only artifact endpoint keyed on the conversation's exec
    workspace (``/api/artifacts/exec/{conv}/{name}``); binary artifacts (images,
    parquet) are fetched from it. Text artifacts under the cap are inlined so the
    canvas renders synchronously and the model can reason over the output.
    """
    enriched: list[dict] = []
    for art in artifacts:
        out = dict(art)
        out["url"] = f"/api/artifacts/exec/{conv}/{art['name']}"
        if art.get("render_hint") in _INLINE_HINTS:
            try:
                raw = Path(art["path"]).read_bytes()
            except OSError:
                enriched.append(out)
                continue
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                # Binary file with a text-ish hint (e.g. .parquet) — url only.
                enriched.append(out)
                continue
            truncated = len(text) > _ARTIFACT_CONTENT_CAP
            out["content"] = text[:_ARTIFACT_CONTENT_CAP]
            out["content_truncated"] = truncated
        enriched.append(out)
    return enriched


def _truncate(text: str, max_bytes: int) -> tuple[str, bool]:
    """Truncate *text* to roughly *max_bytes* UTF-8 bytes, flagging if cut."""
    encoded = text.encode("utf-8", errors="replace")
    if len(encoded) <= max_bytes:
        return text, False
    clipped = encoded[:max_bytes].decode("utf-8", errors="ignore")
    return clipped + "\n… [output truncated]", True


def _stripped_env(workspace: Path) -> dict[str, str]:
    """Minimal environment for the child — no inherited secrets/config.

    Guardrail, not a sandbox: we launch ``sys.executable`` directly so the
    interpreter still finds its own site-packages (pandas/numpy). We just
    withhold the parent's env (API keys, PYTHONPATH) and force headless
    matplotlib so charts render to files instead of opening a window.
    """
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": os.environ.get("HOME", str(workspace)),
        "LANG": os.environ.get("LANG", "C.UTF-8"),
        "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "MPLBACKEND": "Agg",
        "TMPDIR": str(workspace),
    }
    return env


def _make_preexec(cpu_seconds: int, memory_mb: int):
    """Build a POSIX preexec_fn that applies CPU/memory rlimits, or None."""
    try:
        import resource
    except ImportError:  # non-POSIX (Windows) — rely on wall-clock timeout only
        return None

    def _limit() -> None:
        # CPU seconds: a hard backstop for CPU-bound loops (wall-clock timeout
        # is the primary kill). Give a small margin over the wall timeout.
        try:
            resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds + 1))
        except (ValueError, OSError):
            pass
        # Address-space cap. Best-effort: some platforms (macOS) enforce this
        # poorly and numpy reserves large virtual ranges, so failures are
        # swallowed rather than blocking a legitimate run.
        try:
            limit = memory_mb * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
        except (ValueError, OSError):
            pass

    return _limit


def run_python(
    source: str,
    *,
    workspace: Path,
    timeout: int = _DEFAULT_TIMEOUT,
    max_output_bytes: int = _DEFAULT_MAX_OUTPUT,
    memory_limit_mb: int = _DEFAULT_MEMORY_MB,
) -> ExecutionResult:
    """Run *source* as a subprocess in *workspace*, returning a structured result.

    The child runs ``sys.executable _main.py`` with ``cwd=workspace`` (so the
    workspace is ``sys.path[0]`` and the injected data bridge imports cleanly),
    a stripped env, POSIX CPU/memory rlimits, and a wall-clock timeout. Output
    is truncated per stream; files the script writes are returned as an artifact
    manifest. A timeout/kill is reported as a structured failure — never raised.
    """
    import time

    workspace = Path(workspace)
    workspace.mkdir(parents=True, exist_ok=True)
    script_path = workspace / _ENTRYPOINT
    script_path.write_text(source)

    # Snapshot pre-existing files so only script-written files count as artifacts.
    before = {p.name for p in workspace.iterdir() if p.is_file()}

    env = _stripped_env(workspace)
    preexec = _make_preexec(timeout, memory_limit_mb)

    start = time.monotonic()
    timed_out = False
    try:
        proc = subprocess.run(
            [sys.executable, _ENTRYPOINT],
            cwd=str(workspace),
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
            preexec_fn=preexec,
        )
        stdout, stderr, exit_code = proc.stdout, proc.stderr, proc.returncode
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        exit_code = None
        stdout = (
            exc.stdout.decode("utf-8", "replace")
            if isinstance(exc.stdout, bytes)
            else (exc.stdout or "")
        )
        stderr = (
            exc.stderr.decode("utf-8", "replace")
            if isinstance(exc.stderr, bytes)
            else (exc.stderr or "")
        )
        stderr = (
            stderr + f"\n… [killed: exceeded {timeout}s wall-clock timeout]"
        ).lstrip("\n")

    duration_ms = int((time.monotonic() - start) * 1000)

    stdout, stdout_truncated = _truncate(stdout, max_output_bytes)
    stderr, stderr_truncated = _truncate(stderr, max_output_bytes)

    artifacts: list[dict] = []
    for path in sorted(workspace.iterdir()):
        if not path.is_file() or path.name in _RESERVED_FILES:
            continue
        if path.name in before:
            continue
        hint = _render_hint_for(path.name)
        if hint is None:  # unrecognized extension — not surfaced as an artifact
            continue
        artifacts.append(
            {
                "name": path.name,
                "path": str(path),
                "size_bytes": path.stat().st_size,
                "render_hint": hint,
            }
        )

    return ExecutionResult(
        stdout=stdout,
        stderr=stderr,
        exit_code=exit_code,
        timed_out=timed_out,
        stdout_truncated=stdout_truncated,
        stderr_truncated=stderr_truncated,
        artifacts=artifacts,
        duration_ms=duration_ms,
    )


# ── Data bridge ──────────────────────────────────────────────────────

# Source of the ``nirvana_data`` helper injected into each workspace. It opens
# the DuckDB market cache read-only (same defense layer as ``query_market_data``)
# and exposes ergonomic read helpers. The DB path is baked in at injection time
# so the child needs no env/config. ``{db_path!r}`` is filled by inject_data_bridge.
_DATA_BRIDGE_TEMPLATE = '''\
"""Read-only bridge to Nirvana's market-data cache (auto-injected).

Available helpers:
  history(symbol, start=None, end=None, limit=None) -> pandas.DataFrame
  quotes(symbols)                                    -> dict[str, dict]
  fred(series_id, start=None, end=None)              -> pandas.DataFrame (date, value)
  result(handle)                                     -> DataFrame (tabular) or raw payload
  list_results()                                     -> list[{handle, tool, args}]
  connect()                                          -> read-only DuckDB connection

Reads a snapshot of the cache the app exported into this workspace, so it works
while the app holds the cache file open.
"""

import json as _json
import os as _os

import duckdb as _duckdb

_DB_PATH = __NIRVANA_DB_PATH__
_RESULTS_DIR = __NIRVANA_RESULTS_DIR__


def connect():
    """Return a read-only DuckDB connection to the market cache."""
    return _duckdb.connect(_DB_PATH, read_only=True)


def history(symbol, start=None, end=None, limit=None):
    """Daily OHLCV history for *symbol* as a pandas DataFrame (date-ascending)."""
    query = (
        "SELECT date, open, high, low, close, volume "
        "FROM daily_prices WHERE symbol = ?"
    )
    params = [symbol.upper()]
    if start is not None:
        query += " AND date >= ?"
        params.append(start)
    if end is not None:
        query += " AND date <= ?"
        params.append(end)
    query += " ORDER BY date"
    if limit is not None:
        query += f" LIMIT {int(limit)}"
    con = connect()
    try:
        return con.execute(query, params).df()
    finally:
        con.close()


def quotes(symbols):
    """Latest cached quote payload for each symbol as a dict keyed by symbol."""
    if isinstance(symbols, str):
        symbols = [symbols]
    syms = [s.upper() for s in symbols]
    if not syms:
        return {}
    placeholders = ",".join("?" for _ in syms)
    con = connect()
    try:
        rows = con.execute(
            f"SELECT symbol, data FROM quotes_cache WHERE symbol IN ({placeholders})",
            syms,
        ).fetchall()
    finally:
        con.close()
    return {sym: _json.loads(data) for sym, data in rows}


def fred(series_id, start=None, end=None):
    """FRED observations fetched earlier (via the macro tool) as a DataFrame."""
    query = "SELECT date, value FROM fred_observations WHERE series_id = ?"
    params = [series_id.upper()]
    if start is not None:
        query += " AND date >= ?"
        params.append(start)
    if end is not None:
        query += " AND date <= ?"
        params.append(end)
    con = connect()
    try:
        return con.execute(query + " ORDER BY date", params).df()
    finally:
        con.close()


def _find_rows(value, depth=0):
    if depth > 4:
        return None
    best = None
    if isinstance(value, list) and value and all(isinstance(v, dict) for v in value):
        best = value
    children = value.values() if isinstance(value, dict) else (
        value if isinstance(value, list) and best is None else []
    )
    for child in children:
        found = _find_rows(child, depth + 1)
        if found is not None and (best is None or len(found) > len(best)):
            best = found
    return best


def result(handle):
    """A stored tool result by handle (e.g. "r3"): its table as a DataFrame,
    or the raw payload when it has no table."""
    if not isinstance(handle, str) or not handle.startswith("r") or not handle[1:].isdigit():
        raise ValueError(f"Invalid result handle: {handle!r}")
    base = _os.path.realpath(_RESULTS_DIR)
    path = _os.path.realpath(_os.path.join(base, f"{handle}.json"))
    if _os.path.dirname(path) != base:
        raise ValueError(f"Invalid result handle: {handle!r}")
    with open(path) as f:
        payload = _json.load(f)["result"]
    rows = _find_rows(payload)
    if rows is None:
        return payload
    import pandas as _pd

    return _pd.DataFrame(rows)


def list_results():
    """Return metadata for every stored tool result handle in this conversation."""
    if not _os.path.isdir(_RESULTS_DIR):
        return []
    names = [
        n
        for n in _os.listdir(_RESULTS_DIR)
        if n.startswith("r") and n.endswith(".json") and n[1:-5].isdigit()
    ]
    names.sort(key=lambda n: int(n[1:-5]))
    items = []
    for name in names:
        try:
            with open(_os.path.join(_RESULTS_DIR, name)) as f:
                rec = _json.load(f)
            items.append(
                {
                    "handle": rec.get("handle", name[:-5]),
                    "tool": rec.get("tool"),
                    "args": rec.get("args"),
                }
            )
        except Exception:
            continue
    return items
'''


_SNAPSHOT_DB = "_nirvana_cache.duckdb"
_RESULTS_SUBDIR = "_nirvana_results"


def _export_cache_snapshot(snapshot: Path, db_path: Path | str | None) -> None:
    """Copy the cache tables into a workspace-local DuckDB file.

    Runs in the app process, which owns the cache's read-write lock; a sandbox
    subprocess opening the cache itself is refused by DuckDB ("Conflicting
    lock", C59/C189). ponytail: full copy per run (cache is ~17MB); copy only
    changed tables if runs get slow.
    """
    import uuid

    import duckdb

    if db_path is None:
        from app.lib import market_cache

        lock = market_cache._lock
        con = owned = market_cache._get_connection()
    else:
        lock = None
        con = owned = duckdb.connect(str(db_path))
    snapshot.unlink(missing_ok=True)
    alias = f"snap_{uuid.uuid4().hex[:8]}"

    def _copy():
        con.execute(f"ATTACH '{snapshot}' AS {alias}")
        try:
            tables = con.execute(
                "SELECT table_name FROM duckdb_tables() "
                "WHERE database_name = current_database() AND schema_name = 'main'"
            ).fetchall()
            for (table,) in tables:
                con.execute(
                    f'CREATE TABLE {alias}."{table}" AS SELECT * FROM main."{table}"'
                )
        finally:
            con.execute(f"DETACH {alias}")

    try:
        if lock is not None:
            with lock:
                _copy()
        else:
            _copy()
    finally:
        if owned is not None:
            owned.close()


def inject_data_bridge(
    workspace: Path,
    db_path: Path | str | None = None,
    conversation_id: int | None = None,
) -> Path:
    """Write ``nirvana_data.py`` into *workspace* plus the data it reads.

    The bridge reads a snapshot of the cache exported into the workspace (never
    the locked cache file) and the conversation's stored tool results (#328).
    Returns the path to the written bridge module.
    """
    import shutil

    from app.lib.agent import result_store

    workspace = Path(workspace)
    workspace.mkdir(parents=True, exist_ok=True)
    snapshot = workspace / _SNAPSHOT_DB
    results = workspace / _RESULTS_SUBDIR
    try:
        _export_cache_snapshot(snapshot, db_path)
    except Exception as exc:  # a missing cache must not block pure compute
        logger.warning("data bridge: cache snapshot failed: %s", exc)
    if conversation_id is not None:
        src = result_store.results_dir(conversation_id)
        if src.exists():
            shutil.copytree(src, results, dirs_exist_ok=True)
    bridge_path = workspace / _DATA_BRIDGE
    bridge_path.write_text(
        _DATA_BRIDGE_TEMPLATE.replace("__NIRVANA_DB_PATH__", repr(str(snapshot))).replace(
            "__NIRVANA_RESULTS_DIR__", repr(str(results))
        )
    )
    return bridge_path


# ── Tool handler ─────────────────────────────────────────────────────


def _workspace_for(conversation_id: object) -> Path:
    """Per-conversation scratch dir under _EXEC_ROOT (adhoc when unbound)."""
    cid = conversation_id if conversation_id is not None else "adhoc"
    return _EXEC_ROOT / f"conv_{cid}"


def classify_tool_input(tool_input: dict) -> ToolClassification:
    """Permission hook: classify an execute_python invocation by its script."""
    return classify_source(
        tool_input.get("code", ""), tool_input.get("capabilities", []) or []
    ).classification


async def handle_execute_python(input: dict, ctx: ToolContext) -> ToolResult:
    """Run agent-authored Python in a per-conversation sandbox workspace.

    When ``conversation_id`` is bound and ``persistent`` is true (default),
    executes inside a long-lived per-conversation kernel session so variables
    and DataFrames survive across calls (Epic H4 / #204). Pass ``reset=True``
    to clear namespace state or ``persistent=False`` for a one-shot subprocess.

    Tier A (pure compute / data-bridge reads) reaches here already auto-allowed;
    Tier B reaches here only after the Ask gate approved it. Either way the run
    itself is best-effort: a timeout or non-zero exit is reported as *structured
    output*, never as ``ToolResult.error`` — the harness circuit breaker keys on
    ``error``, and a single runaway script must not trip it (GH #90).
    """
    import asyncio

    code = input.get("code", "")
    capabilities = input.get("capabilities", []) or []
    timeout = int(input.get("_timeout", _DEFAULT_TIMEOUT))
    persistent_flag = bool(input.get("persistent", True))
    reset = bool(input.get("reset", False))

    classification = classify_source(code, capabilities)
    conv_id = getattr(ctx, "conversation_id", None)
    workspace = _workspace_for(conv_id)

    # Inject the read-only data bridge. Best-effort: a missing cache must not
    # block a pure-compute script that never touches market data.
    try:
        await asyncio.to_thread(
            inject_data_bridge, workspace, conversation_id=conv_id
        )
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("execute_python: data bridge injection failed: %s", exc)

    use_kernel = persistent_flag and conv_id is not None
    variables: list[str] = []
    kernel_restarted = False

    if use_kernel:
        from app.lib.agent.kernel_session import default_kernel_manager

        kres = await asyncio.to_thread(
            default_kernel_manager.execute,
            str(conv_id),
            code,
            workspace=workspace,
            timeout=timeout,
            reset=reset,
        )
        result = kres
        variables = kres.variables
        kernel_restarted = kres.kernel_restarted
    else:
        result = await asyncio.to_thread(
            run_python, code, workspace=workspace, timeout=timeout
        )

    conv = str(conv_id) if conv_id is not None else "adhoc"
    artifacts = enrich_artifacts(result.artifacts, conv=conv)

    return ToolResult(
        output={
            "tier": classification.tier,
            "capabilities": list(classification.required_capabilities),
            "stdout": result.stdout,
            "stderr": result.stderr,
            "exit_code": result.exit_code,
            "timed_out": result.timed_out,
            "stdout_truncated": result.stdout_truncated,
            "stderr_truncated": result.stderr_truncated,
            "artifacts": artifacts,
            "duration_ms": result.duration_ms,
            "persistent": use_kernel,
            "variables": variables,
            "kernel_restarted": kernel_restarted,
        }
    )
