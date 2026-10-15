# TAUD-1 — Worker Exception Hardening Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** CORE-1
**Test file:** `tests/tui/test_worker_exception_hardening.py`
**Estimated tests:** 6

---

## Summary

CLAUDE.md mandates that every `@work(thread=True)` body wrap its top-level logic in try/except that logs — worker exceptions are invisible to the Textual event loop. Three workers in `app.py` violate this rule. `_run_git_poll` is the worst case because a crash leaves `_git_poll_in_flight=True` permanently and no further polls fire.

---

## CORE-1 — Wrap three worker bodies in logged try/except

### Problem

`hermes_cli/tui/app.py:1027-1044` `_init_workspace_tracker`
`hermes_cli/tui/app.py:1073-1082` `_run_git_poll`
`hermes_cli/tui/app.py:1105-1112` `_analyze_complexity`

None of these wrap their full body. A raised exception inside the worker is swallowed by Textual's worker bookkeeping with no log line.

- `_init_workspace_tracker`: has an inner `except Exception` for the `git rev-parse` subprocess (lines 1032–1041), but lines 1042–1044 (`WorkspaceTracker(...)`, `GitPoller(...)`, `call_from_thread(...)`) are outside that try-block and can crash silently.
- `_run_git_poll`: no try/except at all. `_git_poll_in_flight` is only reset in the `_workspace_updated` message handler, which is never reached if `poller.poll()` raises. Flag stays `True` permanently; no further polls fire.
- `_analyze_complexity`: no try/except at all. `analyze_complexity(path)` or `call_from_thread(...)` can raise silently.

Symptoms in production: stuck `_git_poll_in_flight`, missing workspace tracker, missing complexity hint.

### Fix

The module-level logger in `app.py` (line 173) is named `logger`, not `_log`. All log calls below use `logger.exception(...)`.

**`_init_workspace_tracker`** — wrap the entire body (including the existing inner try/except) in an outer logged try/except. No `finally` needed (no state flag to reset):

```python
@work(thread=True)
def _init_workspace_tracker(self) -> None:
    """Resolve repo root in a worker thread, then set tracker on event loop."""
    try:
        import os as _os
        import subprocess as _sp
        try:
            root = _sp.check_output(
                ["git", "rev-parse", "--show-toplevel"],
                stderr=_sp.DEVNULL,
                timeout=5,
            ).decode().strip()
            is_git_repo = True
        except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
            root = _os.getcwd()
            is_git_repo = False
        tracker = WorkspaceTracker(root, is_git_repo=is_git_repo)
        poller = GitPoller(root, is_git_repo=is_git_repo)
        self.call_from_thread(self._set_workspace_tracker, tracker, poller)
    except Exception:
        logger.exception("workspace tracker worker crashed")
```

**`_run_git_poll`** — wrap body; `finally` is mandatory to reset `_git_poll_in_flight` on any exit path:

```python
@work(thread=True, group="git-poll")
def _run_git_poll(self) -> None:
    try:
        import time as _t
        poller = getattr(self, "_git_poller", None)
        if poller is None:
            return
        _t0 = _t.perf_counter()
        snapshot = poller.poll()
        elapsed_ms = (_t.perf_counter() - _t0) * 1000.0
        self.post_message(WorkspaceUpdated(snapshot, poll_elapsed_ms=elapsed_ms))
    except Exception:
        logger.exception("git poll worker crashed")
    finally:
        self._git_poll_in_flight = False
```

Note: the existing `_workspace_updated` handler also sets `_git_poll_in_flight = False` on the happy path (line 1129). The `finally` here fires on *all* paths, so the double-reset on the happy path is harmless. When `poller is None` (early return), the `finally` also fires, but `_git_poll_in_flight` was never set to `True` (guarded in `_trigger_git_poll` before invocation), so the reset is a no-op.

**`_analyze_complexity`** — wrap body; no `finally` needed (no state flag):

```python
@work(thread=True, group="complexity")
def _analyze_complexity(self, path: str) -> None:
    try:
        tracker = getattr(self, "_workspace_tracker", None)
        if tracker is None:
            return
        warning = analyze_complexity(path)
        self.call_from_thread(tracker.set_complexity, path, warning)
        self.call_from_thread(self._refresh_workspace_overlay)
    except Exception:
        logger.exception("complexity analysis worker crashed")
```

### Behavior table

| Worker | Raise site | Pre-fix on raise | Post-fix on raise |
|---|---|---|---|
| `_init_workspace_tracker` | `WorkspaceTracker(...)` or `call_from_thread(...)` | silent; no tracker set | logged exception; no tracker set |
| `_run_git_poll` | `poller.poll()` or `post_message(...)` | silent; `_git_poll_in_flight` stuck `True` | logged exception; flag reset to `False`; next poll fires |
| `_analyze_complexity` | `analyze_complexity(path)` or `call_from_thread(...)` | silent; complexity hint absent | logged exception; hint absent |

### Tests (6)

- `test_init_workspace_tracker_logs_on_exception` — patch `hermes_cli.tui.app.WorkspaceTracker` to raise `RuntimeError("boom")`; run `_init_workspace_tracker` body directly (not via Textual worker); assert `hermes_cli.tui.app.logger.exception` was called with a message containing `"workspace tracker worker crashed"`.
- `test_init_workspace_tracker_does_not_propagate` — same patch; assert no exception escapes the worker body (call returns `None` without raising).
- `test_git_poll_resets_flag_on_exception` — construct a minimal `self` stub with `_git_poll_in_flight = True` and `_git_poller` set to a mock whose `poll` raises `RuntimeError`; run `_run_git_poll` body directly; assert `stub._git_poll_in_flight is False` after the call.
- `test_git_poll_logs_on_exception` — same stub; assert `hermes_cli.tui.app.logger.exception` called with a message containing `"git poll worker crashed"`.
- `test_git_poll_next_call_fires_after_crash` — crash one poll (flag resets to `False` via `finally`); call `_trigger_git_poll()` on a stub where `_run_git_poll` is replaced with a `MagicMock` (to avoid Textual worker dispatch); assert `_git_poll_in_flight` becomes `True` and `stub._run_git_poll` was called (i.e., the guard in `_trigger_git_poll` did not skip due to a stuck flag).
- `test_analyze_complexity_logs_on_exception` — patch `hermes_cli.tui.app.analyze_complexity` to raise `ValueError("bad")`; run `_analyze_complexity("some/path")` body directly with a stub that has a non-`None` `_workspace_tracker`; assert `hermes_cli.tui.app.logger.exception` called with a message containing `"complexity analysis worker crashed"`.

---

## Implementation order

1. **CORE-1 production fix** — land all three try/except wraps in `app.py` in one PR. No partial landings; all three must land together so the invariant (all workers wrapped) is atomically satisfied.
2. **CORE-1 tests** — add `tests/tui/test_worker_exception_hardening.py` in the same PR, running after the production fix is in place.
3. **TAUD-15** (out of scope for this spec) — a separate AST sweep gate that enforces the `@work(thread=True)` wrapping pattern repo-wide.

---

## Test file layout

```python
# tests/tui/test_worker_exception_hardening.py

class TestInitWorkspaceTrackerHardening:  # 2 tests
    def test_init_workspace_tracker_logs_on_exception(self): ...
    def test_init_workspace_tracker_does_not_propagate(self): ...

class TestGitPollHardening:  # 3 tests
    def test_git_poll_resets_flag_on_exception(self): ...
    def test_git_poll_logs_on_exception(self): ...
    def test_git_poll_next_call_fires_after_crash(self): ...

class TestAnalyzeComplexityHardening:  # 1 test
    def test_analyze_complexity_logs_on_exception(self): ...

# Total: 6 tests
```

All tests use `unittest.mock.patch` / `types.SimpleNamespace` / targeted mocks. No full Textual app runs — worker bodies are called directly as plain functions with a minimal `self` stub.
