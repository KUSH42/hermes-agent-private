# Services — Logging Sweep Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** Insufficient logging in sessions.py and watchers.py
**Test file:** `tests/tui/test_logging_sweep.py`
**Estimated tests:** 28

---

## Summary

Two service files have silent exception swallows that make failures invisible. `sessions.py` has no logger at all — subprocess calls, index writes, and an entire worker body are swallowed with bare `pass`. `watchers.py` has a logger but (a) flashes "see log for details" without actually logging, (b) swallows feedback.flash errors that could indicate real failures, and (c) uses broad `except Exception` where `except NoMatches` would be precise. This spec adds a logger to sessions.py and fixes every non-trivial swallow in both files.

Scope: `hermes_cli/tui/services/sessions.py` and `hermes_cli/tui/services/watchers.py` only. No other files touched.

---

## LOG-1 — sessions.py: add logger; log subprocess and index failures in workers

### Problem

`sessions.py` has no `import logging` / `_log` declaration. Every `except Exception: pass` block in its `@work` threads is completely invisible — subprocess failures, index write failures, and an entire resume worker body silently discard errors.

Critical cases:

**`create_new_session` (line 260–271)** — git worktree cleanup after failed spawn:
```python
# sessions.py:260
try:
    _sp.run(["git", "worktree", "remove", "--force", str(worktree_path)], ...)
except Exception:
    pass  # worktree leak undetected
...
try:
    self.app._session_mgr.index.add_session(rec)
except Exception:
    pass  # session never registered, silent
```

**`kill_session_prompt` (line 291–296)**:
```python
try:
    if self.app._session_mgr:
        self.app._session_mgr.kill_session(rec)
    self.app._session_mgr.index.remove_session(session_id)
except Exception:
    pass  # kill or index removal failed, no trace
```

**`run_merge` (line 386–395)** — post-merge cleanup:
```python
try:
    if self.app._session_mgr:
        self.app._session_mgr.kill_session(rec)
        _sp.run(["git", "worktree", "remove", "--force", ...], ...)
        self.app._session_mgr.index.remove_session(session_id)
except Exception:
    pass  # worktree not removed, session index stale
```

**`reopen_orphan_session` (line 409–422)**:
```python
try:
    _sp.Popen([..., "--headless", ...], cwd=worktree_path, start_new_session=True)
except Exception:
    return  # Popen failed, no log at all
...
try:
    self.app._session_mgr.index.add_session(new_rec)
except Exception:
    pass  # index not updated
```

**`delete_orphan_session` (line 433–444)**:
```python
try:
    _sp.run(["git", "worktree", "remove", "--force", worktree_path], ...)
except Exception:
    pass  # worktree not removed
try:
    if self.app._session_mgr:
        self.app._session_mgr.index.remove_session(session_id)
except Exception:
    pass  # index stale
```

**`resume_session` (line 451–468)** — entire body:
```python
try:
    if hasattr(cli, "_handle_resume_command"):
        cli._handle_resume_command(...)
        ...
        self.app.call_from_thread(self.app.handle_session_resume, ...)
except Exception:
    pass  # resume silently no-ops
```

**`init_sessions` (line 82–83)** — notify listener start:
```python
try:
    self.app._notify_listener = _NotifyListener(sock_path, ...)
    self.app._notify_listener.start()
except Exception:
    pass  # IPC listener not started, no sessions notifications
```

**`poll_session_index` (line 114–124)** — periodic index read (2 Hz timer):
```python
try:
    records = self.app._session_mgr.index.get_sessions()
    ...
except Exception:
    pass  # index read failed, bar frozen
```

**`switch_to_session` (line 173–186)** — update_active + listener/timer stop:
```python
try:
    self.app._session_mgr.index.update_active(session_id)
except Exception:
    pass  # active-id not persisted
try:
    self.app._notify_listener.stop()
except Exception:
    pass  # listener not stopped (resource leak)
try:
    self.app._sessions_poll_timer.stop()
except Exception:
    pass
```

### Fix

Add at top of file (after `from __future__ import annotations`):
```python
import logging

_log = logging.getLogger(__name__)
```

Then replace each bare swallow according to this table:

| Location | Operation | Fix |
|----------|-----------|-----|
| `create_new_session:265` | git worktree remove (cleanup) | `_log.warning("create_new_session: worktree cleanup failed", exc_info=True)` |
| `create_new_session:270` | `index.add_session` | `_log.error("create_new_session: index.add_session failed", exc_info=True)` |
| `kill_session_prompt:295` | kill + index remove | `_log.warning("kill_session_prompt: kill or index remove failed", exc_info=True)` |
| `run_merge:394` | worktree remove + kill + index remove | `_log.warning("run_merge: post-merge cleanup failed", exc_info=True)` |
| `reopen_orphan_session:415` | `Popen` spawn | `_log.error("reopen_orphan_session: Popen failed", exc_info=True)` (keep `return`) |
| `reopen_orphan_session:421` | `index.add_session` | `_log.warning("reopen_orphan_session: index.add_session failed", exc_info=True)` |
| `delete_orphan_session:438` | git worktree remove | `_log.warning("delete_orphan_session: worktree remove failed %r", worktree_path, exc_info=True)` |
| `delete_orphan_session:443` | `index.remove_session` | `_log.warning("delete_orphan_session: index.remove_session failed", exc_info=True)` |
| `resume_session:467` | entire body | `_log.exception("resume_session: failed")` |
| `init_sessions:82` | `_NotifyListener.start()` | `_log.warning("init_sessions: notify listener failed to start", exc_info=True)` |
| `poll_session_index:123` | index read | `_log.warning("poll_session_index: index read failed", exc_info=True)` |
| `switch_to_session:176` | `update_active` | `_log.warning("switch_to_session: update_active failed", exc_info=True)` |
| `switch_to_session:181` | listener stop | `_log.debug("switch_to_session: listener stop failed: %s", exc)` |
| `switch_to_session:185` | timer stop | `_log.debug("switch_to_session: timer stop failed: %s", exc)` |

All signatures change from `except Exception:` to `except Exception as exc:` to capture the exception. Use `_log.warning(..., exc_info=True)` for operations that leave state inconsistent; `_log.error(..., exc_info=True)` for operations that silently discard a user action; `_log.debug(...)` for teardown operations where partial failure is recoverable. `_log.exception(...)` is reserved for `resume_session` (auto-captures traceback). All warning/error calls must include `exc_info=True` so the full traceback appears in the log — `%s` formatting alone only records the message string.

### Tests (14)

- `test_log_create_new_session_worktree_cleanup_failure` — patch `_sp.run` in worktree-cleanup branch to raise; assert `_log.warning` called with "worktree cleanup failed"
- `test_log_create_new_session_index_add_failure` — patch `index.add_session` to raise; assert `_log.error` called with "index.add_session failed"
- `test_log_kill_session_prompt_failure` — patch `kill_session` to raise; assert `_log.warning` called
- `test_log_run_merge_cleanup_failure` — patch `_sp.run` in cleanup branch to raise; assert `_log.warning` called
- `test_log_reopen_orphan_popen_failure` — patch `_sp.Popen` to raise; assert `_log.error` called; assert function returns (no crash)
- `test_log_reopen_orphan_index_add_failure` — patch `index.add_session` in reopen path to raise; assert `_log.warning` called
- `test_log_delete_orphan_worktree_failure` — patch `_sp.run` in delete path to raise; assert warning includes worktree_path
- `test_log_delete_orphan_index_failure` — patch `index.remove_session` to raise; assert `_log.warning` called
- `test_log_resume_session_failure` — patch `_handle_resume_command` to raise; assert `_log.exception` called
- `test_log_init_sessions_notify_listener_failure` — patch `_NotifyListener.start()` to raise; assert `_log.warning` called; sessions timer still starts (line 84)
- `test_log_poll_session_index_failure` — patch `index.get_sessions` to raise; assert `_log.warning` called with `exc_info=True`; no exception propagates to caller
- `test_log_switch_to_session_update_active_failure` — patch `index.update_active` to raise; assert `_log.warning` called; remaining cleanup (listener/timer stop) still executed
- `test_log_switch_to_session_listener_stop_failure` — patch `_notify_listener.stop` to raise; assert `_log.debug` called; timer stop still attempted
- `test_log_switch_to_session_timer_stop_failure` — patch `_sessions_poll_timer.stop` to raise; assert `_log.debug` called; no exception propagates

---

## LOG-2 — watchers.py: fix "see log" promise; narrow broad swallows

### Problem

**A. `handle_file_drop` (line 294–297)** — tells user "see log for details" but never logs:
```python
try:
    self.handle_file_drop_inner(paths)
except Exception:
    self.app._flash_hint("file drop failed — see log for details", 2.0)
    # _log never called — "see log" is a lie
```

**B. `on_status_compaction_progress` (lines 163–167, 176–180)** — `feedback.flash` failures silently skipped; these could signal real FeedbackService wiring failures:
```python
try:
    self.app.feedback.flash("hint-bar", f"Context {int(_warn * 100)}% full ...", ...)
except Exception:
    pass  # flash failed, no trace
```

**C. `on_compact` (lines 114–127)** — broad `except Exception` on DOM ops that should be `NoMatches`:
```python
try:
    chev = self.app.query_one("#input-chevron", Static)
    chev.update(...)
except Exception:   # should be NoMatches; real errors swallowed
    pass

try:
    for tp in self.app.query(ToolPanel):
        tp.set_class(value, "--compact")
except Exception:   # tp.set_class failure swallowed
    pass

try:
    self.sync_compact_visibility()
except Exception:   # any error inside the call swallowed
    pass
```

**D. `on_status_error` (lines 479–496)** — two unrelated ops in one try/except; real errors on `inp.error_state` and `feedback.flash` silently skipped:
```python
try:
    inp = self.app.query_one("#input-area", HermesInput)
    inp.error_state = value if value else None
except Exception:   # NoMatches AND attribute errors both pass
    pass
try:
    if value:
        self.app.feedback.flash("hint-bar", ...)
    else:
        self.app.feedback.cancel("hint-bar")
except Exception:
    pass
```

**E. `on_approval_state` (line 385–389)** — `DrawbrailleOverlay.signal()` call uses `except Exception` but the only expected failure is `NoMatches`:
```python
try:
    self.app.query_one(DrawbrailleOverlay).signal(...)
except Exception:   # NoMatches is fine; unexpected errors swallowed
    pass
```

**F. `_post_interrupt_focus` (line 357–365)** — `except Exception: pass` on a focus call; unexpected errors invisible:
```python
try:
    if not self.app.agent_running ...:
        self.app.call_after_refresh(self.app.query_one("#input-area").focus)
    else:
        self.app.call_after_refresh(self.app.screen.focus)
except Exception:
    pass  # NoMatches or TypeError swallowed silently
```

**G. `on_undo_state` (lines 527–528, 532–534)** — `_set_input_locked` failures silently skipped (input may remain in wrong state):
```python
try:
    inp._set_input_locked(True)
except Exception:
    pass
```

### Fix

**A.** Add `_log.exception(...)` before the flash:
```python
except Exception:
    _log.exception("handle_file_drop: inner handler raised")
    self.app._flash_hint("file drop failed — see log for details", 2.0)
```

**B.** Add `_log.warning(...)` with `exc_info=True` in both feedback.flash swallows:
```python
except Exception as exc:
    _log.warning("on_status_compaction_progress: feedback.flash failed: %s", exc, exc_info=True)
```

**C.** Narrow the chevron query to `NoMatches`; remove the try/except around `query(ToolPanel)` entirely (`query()` never raises `NoMatches` — empty results return an empty `DOMQuery`); add `_log.debug` on the `sync_compact_visibility` swallow:
```python
try:
    chev = self.app.query_one("#input-chevron", Static)
    chev.update(...)
except NoMatches:
    pass

for tp in self.app.query(ToolPanel):
    tp.set_class(value, "--compact")

try:
    self.sync_compact_visibility()
except Exception as exc:
    _log.debug("on_compact: sync_compact_visibility failed: %s", exc)
```

Note: `query()` (multi-result) returns an empty `DOMQuery` when no widgets match — it never raises `NoMatches`. `NoMatches` is only raised by `query_one()`. The original try/except around the loop was therefore redundant regardless, and narrowing it to `NoMatches` would silently drop real `tp.set_class` errors. Remove the wrapper entirely.

**D.** Split into two separate try blocks; narrow the first to `NoMatches`; add `_log.warning` on the second:
```python
try:
    inp = self.app.query_one("#input-area", HermesInput)
    inp.error_state = value if value else None
except NoMatches:
    pass

try:
    if value:
        self.app.feedback.flash(...)   # existing call unchanged
    else:
        self.app.feedback.cancel(...)  # existing call unchanged
except Exception as exc:
    _log.warning("on_status_error: feedback flash/cancel failed: %s", exc, exc_info=True)
```

**E.** Narrow to `NoMatches`:
```python
try:
    self.app.query_one(DrawbrailleOverlay).signal(...)
except NoMatches:
    pass
```

**F.** Narrow to `NoMatches`; add `_log.debug` for non-query errors:
```python
try:
    if not self.app.agent_running and not getattr(self.app, "command_running", False):
        self.app.call_after_refresh(self.app.query_one("#input-area").focus)
    else:
        self.app.call_after_refresh(self.app.screen.focus)
except NoMatches:
    pass
except Exception as exc:
    _log.debug("_post_interrupt_focus: focus call failed: %s", exc)
```

**G.** Add `_log.debug` on `_set_input_locked` failures at both the lock (True) and unlock (False) sites:
```python
try:
    inp._set_input_locked(True)
except Exception as exc:
    _log.debug("on_undo_state: _set_input_locked(True) failed: %s", exc)

# ... and the corresponding unlock site:
try:
    inp._set_input_locked(False)
except Exception as exc:
    _log.debug("on_undo_state: _set_input_locked(False) failed: %s", exc)
```

### Tests (14)

- `test_handle_file_drop_logs_exception` — patch `handle_file_drop_inner` to raise; assert `_log.exception` called; assert flash hint called
- `test_handle_file_drop_inner_ok_no_log` — `handle_file_drop_inner` succeeds; assert no `_log.exception` call
- `test_compaction_flash_warn_logs_on_failure` — patch `feedback.flash` to raise; set value above warn threshold; assert `_log.warning` called
- `test_compaction_crit_flash_logs_on_failure` — same for crit threshold branch
- `test_on_compact_chevron_nomatch_no_log` — `query_one` raises `NoMatches`; assert no exception propagated; no `_log` call (narrow only)
- `test_on_compact_toolpanel_no_wrapping_try` — `query(ToolPanel)` returns empty result; assert loop body never entered; no exception; confirms the try/except wrapper is gone (test directly verifies the loop runs without a surrounding except clause by confirming `tp.set_class` is never called when query returns empty)
- `test_on_compact_sync_logs_on_failure` — `sync_compact_visibility` raises; assert `_log.debug` called
- `test_on_status_error_inp_nomatch_no_log` — query raises `NoMatches`; assert no log; feedback.flash branch still runs
- `test_on_status_error_feedback_logs_on_failure` — `feedback.flash` raises; assert `_log.warning` called
- `test_on_approval_state_drawbraille_nomatch_no_log` — query raises `NoMatches`; assert no exception propagated; no log
- `test_post_interrupt_focus_nomatch_no_log` — query raises `NoMatches`; assert narrowed to NoMatches; no log call
- `test_post_interrupt_focus_unexpected_logs_debug` — a non-NoMatches error (e.g. `RuntimeError`) from `call_after_refresh`; assert `_log.debug` called
- `test_on_undo_state_lock_failure_logs_debug` — patch `inp._set_input_locked` to raise on `True` call; assert `_log.debug` called; no exception propagates
- `test_on_undo_state_unlock_failure_logs_debug` — patch `inp._set_input_locked` to raise on `False` call; assert `_log.debug` called; no exception propagates

---

## Implementation order

1. **LOG-1** first — sessions.py is self-contained; adding the logger and fixing swallows requires no DOM mocking
2. **LOG-2** second — watchers.py already has a logger (added in current branch diff); changes are surgical

---

## Test file layout

```python
# tests/tui/test_logging_sweep.py

class TestSessionsLogging:     # 14 tests
    # All use types.SimpleNamespace fake app + patched _sp.run/_sp.Popen
    # Call worker methods directly (not via pilot) — they're plain functions
    # Use unittest.mock.patch("hermes_cli.tui.services.sessions._log") to assert log calls

class TestWatchersLogging:     # 14 tests
    # Use types.SimpleNamespace fake app with stubbed feedback/query_one
    # Call watcher methods directly (not via pilot)
    # Use unittest.mock.patch("hermes_cli.tui.services.watchers._log") to assert log calls
    # For NoMatches tests: raise textual.css.query.NoMatches from query_one stub

# Total: 28 tests
```
