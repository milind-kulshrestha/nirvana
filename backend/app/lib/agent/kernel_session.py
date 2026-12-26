"""Persistent per-conversation Python kernel sessions (Epic H4 / #204).

Keeps a lightweight child Python worker alive per conversation workspace so
variables, DataFrames, and imports survive across consecutive ``execute_python``
calls without re-loading data or re-importing pandas/numpy on every step.

Safety & lifecycle invariants:
- Uses the same stripped environment (``_stripped_env``) and workspace ``cwd``
  as one-shot ``run_python`` — no inherited API keys or secrets.
- Dedicated JSON-line protocol over the child's original stdin/stdout while
  user code executes with redirected ``io.StringIO`` stdout/stderr buffers, so
  arbitrary ``print()`` output can never corrupt RPC framing.
- Per-cell wall-clock timeout kills a hung worker and marks the session dead so
  the next call starts cleanly.
- Bounded pool (LRU eviction + idle TTL) and ``atexit`` shutdown hook prevent
  orphan processes or unbounded memory growth.
"""

from __future__ import annotations

import atexit
import json
import logging
import queue
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from app.lib.agent.code_execution import (
    _DEFAULT_MAX_OUTPUT,
    _DEFAULT_MEMORY_MB,
    _DEFAULT_TIMEOUT,
    _RESERVED_FILES,
    _SNAPSHOT_DB,
    ExecutionResult,
    _render_hint_for,
    _stripped_env,
    _truncate,
)

logger = logging.getLogger(__name__)

_DEFAULT_MAX_SESSIONS = 8
_DEFAULT_IDLE_TTL_SECONDS = 900.0  # 15 minutes
_IGNORED_FILES = _RESERVED_FILES | {_SNAPSHOT_DB}

_KERNEL_WORKER_CODE = r'''
import importlib
import io
import json
import os
import sys
import traceback
import types

_proto_in = sys.stdin
_proto_out = sys.stdout

if os.getcwd() not in sys.path:
    sys.path.insert(0, os.getcwd())

_ns = {"__name__": "__main__"}


def _summarize_vars(ns, limit=30):
    items = []
    for name in sorted(ns.keys()):
        if name.startswith("_"):
            continue
        val = ns[name]
        if isinstance(val, (types.ModuleType, types.FunctionType, type)):
            continue
        tname = type(val).__name__
        shape = getattr(val, "shape", None)
        if isinstance(shape, tuple) and shape:
            dims = "x".join(str(d) for d in shape)
            items.append(f"{name}: {tname}({dims})")
        elif isinstance(val, (list, tuple, dict, set)):
            items.append(f"{name}: {tname}[{len(val)}]")
        else:
            items.append(f"{name}: {tname}")
        if len(items) >= limit:
            break
    return items


for _raw_line in _proto_in:
    _line = _raw_line.strip()
    if not _line:
        continue
    try:
        _req = json.loads(_line)
    except Exception as _exc:
        _resp = {
            "stdout": "",
            "stderr": f"kernel protocol error: {_exc}\n",
            "exit_code": 1,
            "variables": [],
        }
        _proto_out.write(json.dumps(_resp) + "\n")
        _proto_out.flush()
        continue

    if _req.get("reset"):
        _ns.clear()
        _ns["__name__"] = "__main__"

    if _req.get("reload_bridge") and "nirvana_data" in sys.modules:
        try:
            importlib.reload(sys.modules["nirvana_data"])
        except Exception:
            pass

    _out_buf = io.StringIO()
    _err_buf = io.StringIO()
    _old_out, _old_err = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = _out_buf, _err_buf
    _exit_code = 0
    try:
        _compiled = compile(_req.get("code", ""), "<cell>", "exec")
        exec(_compiled, _ns)
    except SystemExit as _se:
        if _se.code is None:
            _exit_code = 0
        elif isinstance(_se.code, int):
            _exit_code = _se.code
        else:
            _err_buf.write(str(_se.code) + "\n")
            _exit_code = 1
    except Exception:
        traceback.print_exc(file=_err_buf)
        _exit_code = 1
    finally:
        sys.stdout, sys.stderr = _old_out, _old_err

    _resp = {
        "stdout": _out_buf.getvalue(),
        "stderr": _err_buf.getvalue(),
        "exit_code": _exit_code,
        "variables": _summarize_vars(_ns),
    }
    _proto_out.write(json.dumps(_resp) + "\n")
    _proto_out.flush()
'''


@dataclass
class KernelExecutionResult(ExecutionResult):
    """Structured outcome of a persistent kernel cell execution."""

    variables: list[str] = field(default_factory=list)
    kernel_restarted: bool = False


class KernelSession:
    """One long-lived Python subprocess bound to a single workspace directory."""

    def __init__(self, workspace: Path, memory_limit_mb: int = _DEFAULT_MEMORY_MB):
        self.workspace = Path(workspace)
        self.memory_limit_mb = memory_limit_mb
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._reader_thread: threading.Thread | None = None
        self._responses: queue.Queue[str | None] = queue.Queue()
        self.last_used: float = time.monotonic()

    @property
    def is_alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def _start(self) -> None:
        self.workspace.mkdir(parents=True, exist_ok=True)
        env = _stripped_env(self.workspace)
        self._responses = queue.Queue()
        self._proc = subprocess.Popen(
            [sys.executable, "-u", "-c", _KERNEL_WORKER_CODE],
            cwd=str(self.workspace),
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        proc = self._proc

        def _pump() -> None:
            assert proc.stdout is not None
            try:
                for line in proc.stdout:
                    self._responses.put(line)
            finally:
                self._responses.put(None)

        self._reader_thread = threading.Thread(
            target=_pump, name="nirvana-kernel-reader", daemon=True
        )
        self._reader_thread.start()

    def _kill(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        try:
            if proc.stdin:
                proc.stdin.close()
        except Exception:
            pass
        if proc.poll() is None:
            try:
                proc.kill()
            except Exception:
                pass
        try:
            proc.wait(timeout=2)
        except Exception:
            pass

    def close(self) -> None:
        with self._lock:
            self._kill()

    def _snapshot_files(self) -> dict[str, tuple[int, int]]:
        snap: dict[str, tuple[int, int]] = {}
        if not self.workspace.exists():
            return snap
        for path in self.workspace.iterdir():
            if not path.is_file() or path.name in _IGNORED_FILES:
                continue
            try:
                st = path.stat()
                snap[path.name] = (st.st_mtime_ns, st.st_size)
            except OSError:
                continue
        return snap

    def _collect_artifacts(self, before: dict[str, tuple[int, int]]) -> list[dict]:
        artifacts: list[dict] = []
        if not self.workspace.exists():
            return artifacts
        for path in sorted(self.workspace.iterdir()):
            if not path.is_file() or path.name in _IGNORED_FILES:
                continue
            hint = _render_hint_for(path.name)
            if hint is None:
                continue
            try:
                st = path.stat()
            except OSError:
                continue
            prev = before.get(path.name)
            if prev is not None and prev == (st.st_mtime_ns, st.st_size):
                continue
            artifacts.append(
                {
                    "name": path.name,
                    "path": str(path),
                    "size_bytes": st.st_size,
                    "render_hint": hint,
                }
            )
        return artifacts

    def execute(
        self,
        code: str,
        *,
        timeout: int = _DEFAULT_TIMEOUT,
        reset: bool = False,
        max_output_bytes: int = _DEFAULT_MAX_OUTPUT,
        reload_bridge: bool = True,
    ) -> KernelExecutionResult:
        with self._lock:
            self.last_used = time.monotonic()
            restarted = False
            if not self.is_alive:
                self._kill()
                self._start()
                restarted = False  # clean initial boot

            before = self._snapshot_files()
            start = time.monotonic()

            assert self._proc is not None and self._proc.stdin is not None
            payload = json.dumps(
                {"code": code, "reset": bool(reset), "reload_bridge": bool(reload_bridge)}
            )
            try:
                self._proc.stdin.write(payload + "\n")
                self._proc.stdin.flush()
            except (BrokenPipeError, OSError):
                self._kill()
                self._start()
                restarted = True
                assert self._proc is not None and self._proc.stdin is not None
                self._proc.stdin.write(payload + "\n")
                self._proc.stdin.flush()

            try:
                raw_line = self._responses.get(timeout=timeout)
            except queue.Empty:
                self._kill()
                duration_ms = int((time.monotonic() - start) * 1000)
                return KernelExecutionResult(
                    stdout="",
                    stderr=(
                        f"… [killed: exceeded {timeout}s wall-clock timeout; "
                        "kernel reset for next run]"
                    ),
                    exit_code=None,
                    timed_out=True,
                    artifacts=self._collect_artifacts(before),
                    duration_ms=duration_ms,
                    variables=[],
                    kernel_restarted=True,
                )

            duration_ms = int((time.monotonic() - start) * 1000)
            if raw_line is None:
                # Worker exited unexpectedly (e.g. os._exit or native crash).
                extra_err = ""
                rc = 1
                if self._proc is not None:
                    rc = self._proc.poll() or 1
                    try:
                        if self._proc.stderr:
                            extra_err = self._proc.stderr.read() or ""
                    except Exception:
                        pass
                self._kill()
                stderr, stderr_trunc = _truncate(
                    (extra_err + "\n… [kernel exited unexpectedly; will restart]").lstrip("\n"),
                    max_output_bytes,
                )
                return KernelExecutionResult(
                    stdout="",
                    stderr=stderr,
                    exit_code=rc,
                    timed_out=False,
                    stderr_truncated=stderr_trunc,
                    artifacts=self._collect_artifacts(before),
                    duration_ms=duration_ms,
                    variables=[],
                    kernel_restarted=True,
                )

            try:
                resp = json.loads(raw_line)
            except json.JSONDecodeError as exc:
                self._kill()
                return KernelExecutionResult(
                    stdout="",
                    stderr=f"kernel response parse error: {exc}",
                    exit_code=1,
                    timed_out=False,
                    artifacts=self._collect_artifacts(before),
                    duration_ms=duration_ms,
                    variables=[],
                    kernel_restarted=True,
                )

            stdout, stdout_trunc = _truncate(resp.get("stdout", ""), max_output_bytes)
            stderr, stderr_trunc = _truncate(resp.get("stderr", ""), max_output_bytes)
            self.last_used = time.monotonic()

            return KernelExecutionResult(
                stdout=stdout,
                stderr=stderr,
                exit_code=resp.get("exit_code", 0),
                timed_out=False,
                stdout_truncated=stdout_trunc,
                stderr_truncated=stderr_trunc,
                artifacts=self._collect_artifacts(before),
                duration_ms=duration_ms,
                variables=list(resp.get("variables") or []),
                kernel_restarted=restarted,
            )


class KernelManager:
    """Thread-safe pool of per-conversation persistent Python kernels."""

    def __init__(
        self,
        *,
        max_sessions: int = _DEFAULT_MAX_SESSIONS,
        idle_ttl_seconds: float = _DEFAULT_IDLE_TTL_SECONDS,
    ):
        self.max_sessions = max(1, int(max_sessions))
        self.idle_ttl_seconds = float(idle_ttl_seconds)
        self._lock = threading.Lock()
        self._sessions: dict[str, KernelSession] = {}

    def _evict_locked(self, *, reserve_for: str | None = None) -> list[KernelSession]:
        """Reap idle sessions and enforce LRU max_sessions. Returns closed list."""
        now = time.monotonic()
        to_close: list[KernelSession] = []

        # 1. Reap idle sessions
        idle_keys = [
            k
            for k, s in self._sessions.items()
            if k != reserve_for and (now - s.last_used) > self.idle_ttl_seconds
        ]
        for k in idle_keys:
            to_close.append(self._sessions.pop(k))

        # 2. Enforce LRU cap
        limit = self.max_sessions - (1 if reserve_for and reserve_for not in self._sessions else 0)
        while len(self._sessions) > max(0, limit):
            oldest_key = min(
                (k for k in self._sessions if k != reserve_for),
                key=lambda k: self._sessions[k].last_used,
                default=None,
            )
            if oldest_key is None:
                break
            to_close.append(self._sessions.pop(oldest_key))

        return to_close

    def active_count(self) -> int:
        with self._lock:
            return sum(1 for s in self._sessions.values() if s.is_alive)

    def execute(
        self,
        session_key: str,
        code: str,
        *,
        workspace: Path,
        timeout: int = _DEFAULT_TIMEOUT,
        reset: bool = False,
        max_output_bytes: int = _DEFAULT_MAX_OUTPUT,
        memory_limit_mb: int = _DEFAULT_MEMORY_MB,
    ) -> KernelExecutionResult:
        with self._lock:
            evicted = self._evict_locked(reserve_for=session_key)
            session = self._sessions.get(session_key)
            if session is None or Path(session.workspace) != Path(workspace):
                if session is not None:
                    evicted.append(session)
                session = KernelSession(workspace=Path(workspace), memory_limit_mb=memory_limit_mb)
                self._sessions[session_key] = session

        for old in evicted:
            old.close()

        return session.execute(
            code,
            timeout=timeout,
            reset=reset,
            max_output_bytes=max_output_bytes,
        )

    def shutdown(self, session_key: str) -> bool:
        with self._lock:
            session = self._sessions.pop(session_key, None)
        if session is None:
            return False
        session.close()
        return True

    def shutdown_all(self) -> None:
        with self._lock:
            sessions = list(self._sessions.values())
            self._sessions.clear()
        for s in sessions:
            s.close()


default_kernel_manager = KernelManager()
atexit.register(default_kernel_manager.shutdown_all)
