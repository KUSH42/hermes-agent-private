# Spec D — Core App Lifecycle Fixes

**Status:** IMPLEMENTED
**Date:** 2026-05-17
**Branch base:** `feat/textual-migration`
**Addresses:** CORE-1, CORE-3, CORE-14, CORE-18, CORE-21, CORE-23, CORE-32 (from `audit_2026_05_17_part_core.md`)
**Test file:** `tests/tui/test_core_lifecycle.py` (new)
**Estimated tests:** ~20
**Owner paths touched:** `hermes_cli/tui/app.py`, `hermes_cli/tui/session_manager.py`, `hermes_cli/tui/services/commands.py`, `hermes_cli/tui/services/lifecycle_hooks.py`

---

## Summary

Seven core lifecycle / exception-handling fixes spanning startup focus race, session teardown ordering, cross-thread timer scheduling, and a CommandsService timer leak. Most are HIGH-severity user-visible (silent-app-death) bugs.

---

## CORE-1 — `_pending_exec` swallow masks session-switch failure (HIGH)

### Problem
`hermes_cli/tui/app.py:1233–1239` — the `_pending_exec` block catches all exceptions with `except Exception: pass` (tagged `il-ex-1-exempt: non-critical`). When session switch fails, user sees nothing.

### Fix
Replace the silent swallow with a log call:
```python
try:
    _exec = getattr(self, "_pending_exec", None)
    self._pending_exec = None
    if _exec is not None:
        _exec()
except Exception:
    _log.exception("pending exec failed during unmount")
    # unmount path — cannot flash here; error is captured in log
```
This is an on_unmount path; FeedbackService may already be torn down, so no flash.

### Tests (3)
- `test_pending_exec_failure_logs_with_traceback`
- `test_pending_exec_success_clears_pending_field`
- `test_pending_exec_failure_does_not_block_unmount`

---

## CORE-3 — `echo_user_message` only catches NoMatches (HIGH)

### Problem
`echo_user_message` (`app.py:1480`) has a single `try` block at line 1486–1507 wrapping both the `query_one(OutputPanel)` call and all render/mount calls. The only except clause is `except NoMatches: pass` at line 1508 (tagged `il-ex-1-exempt`). Any exception other than `NoMatches` — e.g. a Rich rendering error or a mount error — propagates uncaught and silently drops the user's message.

### Fix
Two separate handlers:
```python
try:
    target = self.query_one("#output-panel", OutputPanel)
except NoMatches:
    _log.warning("output panel not mounted; echo dropped")
    return
try:
    target.write_message(msg)
except Exception:
    _log.exception("echo_user_message render failed")
    self._svc_feedback.flash("Message rendered to log only; see hermes.log")
```

### Tests (3)
- `test_echo_no_matches_warns`
- `test_echo_render_error_logs_and_flashes`
- `test_echo_success_writes_message`

---

## CORE-14 / CORE-23 — Service teardown ordering (HIGH, grouped)

### Problem
`feedback` service is torn down before other services that may call `feedback.flash` during their own teardown. Result: late-teardown errors silently lost (or AttributeError on `None._svc_feedback`).

### Fix
Define an explicit teardown order constant in `hermes_cli/tui/services/lifecycle_hooks.py`. Services are listed in teardown order (first entry tears down first, last entry tears down last):

```python
# Teardown order: iterate this list in order. First = tears down first.
# feedback MUST be last because other services may call feedback.flash during their own teardown.
TEARDOWN_ORDER = (
    "watchers",       # first — depends on nothing
    "browse",
    "tools",
    "plan_sync",
    "context_menu",
    "io",
    "theme",
    "motion",
    "spinner",
    "clipboard",
    "sessions",
    "commands",
    "bash",
    "feedback",       # LAST — others may flash on shutdown
)
```

Iterate `TEARDOWN_ORDER` directly (no `reversed()`) from app on_unmount: `for name in TEARDOWN_ORDER: getattr(self, f"_svc_{name}").teardown()`.

### Tests (3)
- `test_teardown_order_feedback_last`
- `test_teardown_late_flash_does_not_raise` — kill a service that flashes during shutdown; assert no AttributeError.
- `test_unknown_service_in_teardown_order_warns`

---

## CORE-18 — `SessionIndex.write` cross-thread RuntimeError (HIGH)

### Problem
`SessionIndex` is defined in `hermes_cli/tui/session_manager.py` (NOT `services/sessions.py`). `SessionIndex.write` schedules a `set_timer` (requires main thread). Called from `@work(thread=True)` workers — `RuntimeError: no event loop` waiting to happen.

### Fix
Wrap the schedule call in `self.app.call_from_thread(...)`:
```python
def write(self, ...):
    ...
    if threading.current_thread() is threading.main_thread():
        self._schedule_flush()
    else:
        self.app.call_from_thread(self._schedule_flush)
```

### Tests (2)
- `test_session_index_write_from_worker_thread_no_runtime_error`
- `test_session_index_write_from_main_thread_uses_direct_schedule`

---

## CORE-21 — `on_mount` synchronous focus race (MED→HIGH)

### Problem
`on_mount` does `self.query_one("#input-area").focus()` synchronously. Mount order can place `#input-area` after the focus call. Racy across builds.

### Fix
```python
def on_mount(self) -> None:
    ...
    self.call_after_refresh(self._focus_input)

def _focus_input(self) -> None:
    try:
        self.query_one("#input-area").focus()
    except NoMatches:
        _log.warning("input-area not mounted at first refresh")
```

### Tests (2)
- `test_input_focus_deferred_to_call_after_refresh`
- `test_focus_input_handles_no_matches_gracefully`

---

## CORE-32 — `_revert_timers` append-only leak (HIGH)

### Problem
`hermes_cli/tui/services/commands.py:CommandsService` (line 51) appends to `_revert_timers` but never removes completed handles during normal operation. Over a long session each `/revert`-style command accumulates a dead `_TimerHandle`. `teardown()` (lines 53–60) does clear the list on shutdown, so this is an in-session accumulation leak, not a lifetime leak — but long sessions with many reverts will grow the list monotonically.

### Fix
On timer completion, remove from list:
```python
def _on_revert_fired(self, handle):
    try:
        self._revert_timers.remove(handle)
    except ValueError:
        pass
    # ... rest
```

OR use a `WeakSet` if all references are otherwise held.

OR cap to last N and drop the head.

Preferred: remove on completion (explicit, no GC dependency).

### Tests (3)
- `test_revert_timer_removed_on_fire`
- `test_revert_timers_does_not_grow_unbounded`
- `test_revert_timer_removal_idempotent`

---

## Files Changed

**Modified:**
- `hermes_cli/tui/app.py` — CORE-1 (pending_exec logging), CORE-3 (echo_user_message split handlers), CORE-21 (focus deferral)
- `hermes_cli/tui/session_manager.py` — CORE-18 (SessionIndex.write thread safety)
- `hermes_cli/tui/services/lifecycle_hooks.py` — CORE-14/23 (TEARDOWN_ORDER constant)
- `hermes_cli/tui/services/commands.py` — CORE-32 (remove completed revert timers)

**New:**
- `tests/tui/test_core_lifecycle.py` — 20 tests

---

## Cross-cutting: bare-thread closures need `_log` discovery

Several teardown paths (and the new CORE-* fixes above) require `_log = logging.getLogger(__name__)` at module top. Verify each touched module has it; add where missing.

### Tests (4)
- `test_app_module_has_logger`
- `test_services_commands_has_logger`
- `test_session_manager_has_logger`
- `test_services_lifecycle_hooks_has_logger`

---

## Implementation order

1. CORE-32 (timer leak — independent, smallest).
2. CORE-21 (focus race — small).
3. CORE-18 (cross-thread — small, isolated).
4. CORE-14/23 (teardown order — touches lifecycle_hooks foundation).
5. CORE-1, CORE-3 (exception handling — should land after teardown order to take advantage of feedback availability).

---

## Test file layout

```python
# tests/tui/test_core_lifecycle.py
class TestPendingExecSwallow: ...        # 3 (CORE-1)
class TestEchoUserMessage: ...           # 3 (CORE-3)
class TestTeardownOrder: ...             # 3 (CORE-14/23)
class TestSessionIndexThreadSafety: ...  # 2 (CORE-18)
class TestInputFocusDeferral: ...        # 2 (CORE-21)
class TestRevertTimerCleanup: ...        # 3 (CORE-32)
class TestModuleLoggers: ...             # 4 (cross-cutting)
# Total: 20
```
