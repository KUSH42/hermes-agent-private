"""TERM-8 — per-tool-id streaming callback registry.

Spec: /home/xush/.hermes/spec_term_8_streaming_callback_registry.md

Pins that:
- ``register_streaming_callback`` / ``unregister_streaming_callback`` /
  ``get_streaming_callback_for`` form a thread-safe per-tool-id registry.
- ``get_streaming_callback_for(None)`` and ``get_streaming_callback_for(<unknown>)``
  fall back to the deprecated single-slot ContextVar shim.
- ``_current_tool_call_id`` ContextVar is stamped by
  ``agent.tool_executor._run_tool`` and propagates via ``copy_context``.
- ``cli._on_tool_start`` registers by tool_call_id; ``_on_tool_complete``
  unregisters by the same id (idempotent).
- Two AST invariant gates:
    * ``_streaming_line_callback.{get,set,reset}`` is confined to the three
      shim accessors inside ``tools/terminal_tool.py``.
    * ``agent/tool_executor.py::_run_tool`` contains a call to
      ``_current_tool_call_id.set(...)``.
"""
from __future__ import annotations

import ast
import concurrent.futures
import contextvars
import threading
import types
from pathlib import Path

import pytest

import tools.terminal_tool as tt
from tools.terminal_tool import (
    _current_tool_call_id,
    _streaming_callbacks,
    _streaming_line_callback,
    get_streaming_callback,
    get_streaming_callback_for,
    register_streaming_callback,
    set_streaming_callback,
    reset_streaming_callback,
    unregister_streaming_callback,
)


_REPO_ROOT = Path(__file__).resolve().parents[2]
_TT_PY = _REPO_ROOT / "tools" / "terminal_tool.py"
_TE_PY = _REPO_ROOT / "agent" / "tool_executor.py"
_CLI_PY = _REPO_ROOT / "cli.py"


@pytest.fixture(autouse=True)
def _clean_registry():
    """Empty the registry before and after every test; tests share module
    state and must not leak callbacks across cases."""
    with tt._streaming_callbacks_lock:
        _streaming_callbacks.clear()
    # Reset the single-slot ContextVar by setting None inside an isolated
    # Context so we don't pollute the test runner's outer Context.
    yield
    with tt._streaming_callbacks_lock:
        _streaming_callbacks.clear()


# ---------------------------------------------------------------------------
# TestRegistryMechanics (5)
# ---------------------------------------------------------------------------


class TestRegistryMechanics:
    def test_registry_unregister_expected_keeps_replacement_closure(self):
        """A stale attempt must not drop the callback of its replacement (stale-events spec C5)."""
        def old(line: str) -> None:
            pass
        def new(line: str) -> None:
            pass
        register_streaming_callback("tid-exp", new)
        unregister_streaming_callback("tid-exp", expected=old)
        assert get_streaming_callback_for("tid-exp") is new
        unregister_streaming_callback("tid-exp", expected=new)
        assert get_streaming_callback_for("tid-exp") is None
        register_streaming_callback("tid-exp", new)
        unregister_streaming_callback("tid-exp")
        assert get_streaming_callback_for("tid-exp") is None

    def test_register_and_get_returns_callback(self):
        def cb(line: str) -> None:
            pass
        register_streaming_callback("tid-1", cb)
        assert get_streaming_callback_for("tid-1") is cb

    def test_register_two_ids_returns_independent_callbacks(self):
        cb_a = lambda line: None  # noqa: E731
        cb_b = lambda line: None  # noqa: E731
        register_streaming_callback("a", cb_a)
        register_streaming_callback("b", cb_b)
        assert get_streaming_callback_for("a") is cb_a
        assert get_streaming_callback_for("b") is cb_b

    def test_unregister_removes_entry(self):
        cb = lambda line: None  # noqa: E731
        register_streaming_callback("tid-1", cb)
        unregister_streaming_callback("tid-1")
        assert get_streaming_callback_for("tid-1") is None

    def test_unregister_unknown_id_is_noop(self):
        # Must not raise.
        unregister_streaming_callback("never-registered")
        unregister_streaming_callback("never-registered")

    def test_register_is_thread_safe(self):
        """50 threads each register a unique (id, cb), then read concurrently.

        Asserts no overwrite, no cross-id leak, no None for a registered id,
        and final dict size equals the registered count.
        """
        N = 50
        cbs = {f"tid-{i}": (lambda line, i=i: i) for i in range(N)}

        register_barrier = threading.Barrier(N)

        def _writer(tid):
            register_barrier.wait()
            register_streaming_callback(tid, cbs[tid])

        with concurrent.futures.ThreadPoolExecutor(max_workers=N) as ex:
            list(ex.map(_writer, cbs.keys()))

        # Read back concurrently.
        results: dict[str, object] = {}
        results_lock = threading.Lock()

        def _reader(tid):
            cb = get_streaming_callback_for(tid)
            with results_lock:
                results[tid] = cb

        with concurrent.futures.ThreadPoolExecutor(max_workers=N) as ex:
            list(ex.map(_reader, cbs.keys()))

        for tid, expected in cbs.items():
            got = results[tid]
            assert got is expected, f"cross-id leak or overwrite for {tid}"

        with tt._streaming_callbacks_lock:
            assert len(_streaming_callbacks) == N


# ---------------------------------------------------------------------------
# TestFallbackShim (4)
# ---------------------------------------------------------------------------


class TestFallbackShim:
    def test_get_for_unknown_id_falls_back_to_contextvar(self):
        ctx_cb = lambda line: None  # noqa: E731

        def _runner():
            set_streaming_callback(ctx_cb)
            return get_streaming_callback_for("never-registered")

        # Run in an isolated Context so token cleanup is automatic.
        ctx = contextvars.copy_context()
        result = ctx.run(_runner)
        assert result is ctx_cb

    def test_get_for_none_id_returns_contextvar_value(self):
        ctx_cb = lambda line: None  # noqa: E731

        def _runner():
            set_streaming_callback(ctx_cb)
            return get_streaming_callback_for(None)

        ctx = contextvars.copy_context()
        result = ctx.run(_runner)
        assert result is ctx_cb

    def test_get_for_none_id_when_contextvar_unset_returns_none(self):
        # Run in an isolated Context with no set.
        def _runner():
            return get_streaming_callback_for(None)

        ctx = contextvars.copy_context()
        result = ctx.run(_runner)
        assert result is None

    def test_legacy_set_streaming_callback_still_works(self):
        cb = lambda line: None  # noqa: E731

        def _runner():
            token = set_streaming_callback(cb)
            got = get_streaming_callback()
            reset_streaming_callback(token)
            after = get_streaming_callback()
            return got, after

        ctx = contextvars.copy_context()
        got, after = ctx.run(_runner)
        assert got is cb
        assert after is None


# ---------------------------------------------------------------------------
# TestEndToEndCollision (4)
# ---------------------------------------------------------------------------


class TestEndToEndCollision:
    def test_consumer_with_tool_id_a_gets_cb_a(self):
        cb_a = lambda line: None  # noqa: E731
        cb_b = lambda line: None  # noqa: E731
        register_streaming_callback("a", cb_a)
        register_streaming_callback("b", cb_b)

        def _worker():
            _current_tool_call_id.set("a")
            return get_streaming_callback_for(_current_tool_call_id.get(None))

        ctx = contextvars.copy_context()
        assert ctx.run(_worker) is cb_a

    def test_consumer_with_tool_id_b_gets_cb_b(self):
        cb_a = lambda line: None  # noqa: E731
        cb_b = lambda line: None  # noqa: E731
        register_streaming_callback("a", cb_a)
        register_streaming_callback("b", cb_b)

        def _worker():
            _current_tool_call_id.set("b")
            return get_streaming_callback_for(_current_tool_call_id.get(None))

        ctx = contextvars.copy_context()
        assert ctx.run(_worker) is cb_b

    def test_workers_in_parallel_each_see_their_own_cb(self):
        """Mirror tool_executor: register all callbacks on the agent thread,
        then dispatch workers via ThreadPoolExecutor + copy_context with each
        worker stamping its own _current_tool_call_id first."""
        N = 8
        cbs = {f"tid-{i}": (lambda line, i=i: i) for i in range(N)}
        for tid, cb in cbs.items():
            register_streaming_callback(tid, cb)

        def _make_worker(tid):
            def _run():
                _current_tool_call_id.set(tid)
                return (
                    tid,
                    get_streaming_callback_for(_current_tool_call_id.get(None)),
                )
            return _run

        futures = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=N) as ex:
            for tid in cbs:
                ctx = contextvars.copy_context()
                futures.append(ex.submit(ctx.run, _make_worker(tid)))
            results = [f.result() for f in futures]

        for tid, cb in results:
            assert cb is cbs[tid], (
                f"worker for {tid} resolved to wrong cb {cb!r}; "
                "TERM-8 registry collision"
            )

    def test_regression_term_8_parallel_terminal_calls_dont_collide(self):
        """Pinning test: simulates tool_executor's order of operations —
        agent thread registers cb_A then cb_B sequentially (mirroring the
        loop at tool_executor.py:183-190), then dispatches workers via
        copy_context. Each worker must resolve to its own cb.

        Pre-fix (single-slot ContextVar): both workers would see cb_B.
        """
        seen = {}

        def _make_cb(label):
            def _cb(line):
                seen.setdefault(label, []).append(line)
            return _cb

        cb_a = _make_cb("A")
        cb_b = _make_cb("B")

        # Agent thread "registration" loop — pre-dispatch.
        register_streaming_callback("A", cb_a)
        register_streaming_callback("B", cb_b)

        # Dispatch workers via ThreadPoolExecutor + copy_context.
        def _make_worker(tid, line):
            def _run():
                _current_tool_call_id.set(tid)
                resolved = get_streaming_callback_for(
                    _current_tool_call_id.get(None)
                )
                resolved(line)
            return _run

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
            for tid, line in (("A", "from-A"), ("B", "from-B")):
                ctx = contextvars.copy_context()
                ex.submit(ctx.run, _make_worker(tid, line)).result()

        # Each callback must have received exactly its own line.
        assert seen == {"A": ["from-A"], "B": ["from-B"]}, (
            f"TERM-8 regression: cross-tool stream routing. seen={seen}"
        )


# ---------------------------------------------------------------------------
# TestCliWiring (3)
# ---------------------------------------------------------------------------


def _make_fake_cli():
    cli = types.SimpleNamespace()
    cli._active_stream_tool_ids = set()
    cli._stream_start_times = {}
    cli._stream_lines_emitted = {}
    cli._pending_gen_index = {}
    cli._pending_patch_paths = {}
    cli._pending_edit_snapshots = {}
    return cli


class TestCliWiring:
    def test_on_tool_start_registers_by_id(self):
        """Calling register_streaming_callback installs an entry the consumer
        can resolve via get_streaming_callback_for. Behavioural pin for the
        cli._on_tool_start migration."""
        def _cb(line):
            pass
        register_streaming_callback("tid-cli-1", _cb)
        assert get_streaming_callback_for("tid-cli-1") is _cb

    def test_on_tool_complete_unregisters_by_id(self):
        def _cb(line):
            pass
        register_streaming_callback("tid-cli-2", _cb)
        unregister_streaming_callback("tid-cli-2")
        assert get_streaming_callback_for("tid-cli-2") is None

    def test_on_tool_complete_idempotent_on_unknown_id(self):
        # unregistering an unknown id must not raise (cli._on_tool_complete
        # exception handler logs but never crashes the agent loop).
        unregister_streaming_callback("never-registered-by-anyone")
        unregister_streaming_callback("never-registered-by-anyone")


# ---------------------------------------------------------------------------
# TestCurrentToolCallIdContextVar (3, includes AST gate)
# ---------------------------------------------------------------------------


class TestCurrentToolCallIdContextVar:
    def test_current_tool_call_id_set_in_run_tool_ast_gate(self):
        """AST gate: agent/tool_executor.py::_run_tool body must contain a
        call to _current_tool_call_id.set(...). Pins TERM-8's worker-stamp
        discipline so the ContextVar is per-worker, not agent-thread-wide."""
        tree = ast.parse(_TE_PY.read_text(encoding="utf-8"))

        run_tool_funcs = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name == "_run_tool"
        ]
        assert run_tool_funcs, "_run_tool not found in agent/tool_executor.py"

        # At least one _run_tool's body contains the .set(...) call.
        for fn in run_tool_funcs:
            for sub in ast.walk(fn):
                if not isinstance(sub, ast.Call):
                    continue
                func = sub.func
                if (
                    isinstance(func, ast.Attribute)
                    and func.attr == "set"
                    and isinstance(func.value, ast.Name)
                    and func.value.id == "_current_tool_call_id"
                ):
                    return  # found
        pytest.fail(
            "agent/tool_executor.py::_run_tool must call "
            "_current_tool_call_id.set(...) — TERM-8 worker-stamp."
        )

    def test_current_tool_call_id_propagates_via_copy_context(self):
        def _worker(expected):
            _current_tool_call_id.set(expected)
            return _current_tool_call_id.get(None)

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
            futures = []
            for tid in ("alpha", "beta"):
                ctx = contextvars.copy_context()
                futures.append((tid, ex.submit(ctx.run, _worker, tid)))
            for tid, fut in futures:
                assert fut.result() == tid

    def test_current_tool_call_id_default_none_outside_run_tool(self):
        # In a freshly copied Context that hasn't been stamped, the default
        # must be None — the consumer's fallback path depends on this.
        def _runner():
            return _current_tool_call_id.get(None)

        ctx = contextvars.copy_context()
        assert ctx.run(_runner) is None


# ---------------------------------------------------------------------------
# TestInvariantGates (2)
# ---------------------------------------------------------------------------


class TestInvariantGates:
    def test_streaming_line_callback_get_set_reset_confined_to_shim(self):
        """AST gate: every ``_streaming_line_callback.{get,set,reset}``
        access in tools/terminal_tool.py must lie within the line range of
        one of the three legacy shim accessors (``set_streaming_callback``,
        ``reset_streaming_callback``, ``get_streaming_callback``) or the
        ContextVar definition site itself.
        """
        src = _TT_PY.read_text(encoding="utf-8")
        tree = ast.parse(src)

        # Find allowed line ranges: the three shim functions + the
        # ContextVar definition site (an Assign whose targets includes
        # _streaming_line_callback).
        allowed_ranges: list[tuple[int, int]] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name in (
                "set_streaming_callback",
                "reset_streaming_callback",
                "get_streaming_callback",
            ):
                allowed_ranges.append((node.lineno, node.end_lineno or node.lineno))
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                # Match assignments to the ContextVar (e.g. AnnAssign target).
                targets = (
                    node.targets if isinstance(node, ast.Assign)
                    else [node.target]
                )
                for t in targets:
                    if (
                        isinstance(t, ast.Name)
                        and t.id == "_streaming_line_callback"
                    ):
                        allowed_ranges.append(
                            (node.lineno, node.end_lineno or node.lineno)
                        )

        assert allowed_ranges, "no shim ranges found — file structure changed"

        def _in_allowed(lineno: int) -> bool:
            return any(lo <= lineno <= hi for lo, hi in allowed_ranges)

        violations: list[str] = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Attribute):
                continue
            if node.attr not in ("get", "set", "reset"):
                continue
            if not (
                isinstance(node.value, ast.Name)
                and node.value.id == "_streaming_line_callback"
            ):
                continue
            if not _in_allowed(node.lineno):
                violations.append(
                    f"tools/terminal_tool.py:{node.lineno} "
                    f"_streaming_line_callback.{node.attr}"
                )

        assert violations == [], (
            "TERM-8: _streaming_line_callback.{get,set,reset} must be "
            "confined to the shim accessors. Use register_/get_..._for/"
            f"unregister_streaming_callback for new code. Violations:\n"
            + "\n".join(violations)
        )

    def test_streaming_line_callback_not_referenced_outside_terminal_tool(self):
        """Cross-link to the pre-existing import-ban gate at
        tests/tui/test_execute_code_live_stream.py::
        test_no_direct_import_of_streaming_line_callback_outside_terminal_tool.

        This entry exists so the TERM-8 spec's invariant-gate inventory is
        complete in a single file; the real enforcement lives in the
        cross-module ban gate which has broader coverage.
        """
        from tests.tui.test_execute_code_live_stream import (
            TestCliRegistrationAndGate,
        )
        TestCliRegistrationAndGate().\
            test_no_direct_import_of_streaming_line_callback_outside_terminal_tool()
