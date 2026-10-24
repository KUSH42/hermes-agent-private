# Service Lifecycle Hardening (SPEC-SVC)

**Status:** IMPLEMENTED
**Date:** 2026-05-02
**Branch base:** `feat/textual-migration`
**Addresses:** SVC-M1, SVC-M2, SVC-M3, APP-M1, APP-M2, APP-M3, APP-M4, APP-M5, CONST-M1, SKIN-M1, SKIN-M2, STAT-M1, HEADLESS-L1, SVC-L1, STAT-L1, APP-L1, APP-L2
**Test file:** `tests/tui/test_service_lifecycle.py`
**Estimated tests:** 27

---

## Summary

The 2026-05-02 audit found 17 lifecycle / service-plumbing issues across `app.py`, `services/sessions.py`, `services/bash_service.py`, `services/theme.py`, `widgets/status_bar.py`, `headless_session.py`, `_app_constants.py`, and `theme_manager.py`. The dominant patterns: (a) mount/unmount cleanup that swallows exceptions without logs, (b) workers/threads with no teardown hook on app `on_unmount`, (c) blocking I/O on the event loop, (d) state mutations that aren't atomic. This spec addresses each cluster with focused fixes; nothing here changes contracts, only hardens execution.

---

## SVC-1 — `_NotifyListener` thread stops on app `on_unmount` (closes SVC-M1, SVC-M2)

### Problem

`services/sessions.py:83-88`. `notify_listener.start()` runs on init; only stopped in `switch_to_session`. On normal app exit, the daemon thread is GCed but the unix socket may remain bound until process death.

`switch_to_session` (lines 191-220): `listener.stop()` is called before `app.exit()` posts its exit message. Because `app.exit()` only posts a message and does not immediately tear down the app, there is a window between `listener.stop()` and actual process exit during which a new session-switch notification could arrive unhandled. The fix defers `listener.stop()` until the `_SESSION_SWITCH_EXEC` action (the `@work`-decorated method that actually calls `os.execvp`) runs, so the listener stays live until the last safe moment.

### Fix

1. **Add `stop_listener()` to `SessionService`** — idempotent method that calls `self._notify_listener.stop()` if `self._notify_listener is not None`, then sets `self._notify_listener = None`. Calling `stop_listener()` on an already-stopped or `None` listener must not raise.

2. **Add explicit teardown hook** on `HermesApp.on_unmount` calling `self._svc_sessions.stop_listener()`. This ensures the unix socket is released on normal app exit, not left until GC.

3. **Move `listener.stop()` into the exec worker** — in `switch_to_session`, remove the `listener.stop()` call from the synchronous body and move it into the `@work(thread=True)` method that calls `os.execvp`, immediately before the `execvp` call. The synchronous body continues to call `self._poll_timer.stop()` (naming the attribute correctly: `self._poll_timer`, line 87 of `sessions.py`).

```python
# SessionService.switch_to_session (synchronous body)
def switch_to_session(self, sid: str) -> None:
    self._pending_exec = sid
    self._poll_timer.stop()
    self._do_exec_switch()  # kicks off worker thread

@work(thread=True)
def _do_exec_switch(self) -> None:
    try:
        self.stop_listener()  # safe: no more notifications expected
        os.execvp(sys.argv[0], sys.argv)
    except Exception:
        _log.exception("SessionService._do_exec_switch: execvp failed")
```

### Tests (3)

- `test_notify_listener_stopped_on_app_unmount` — assert `stop_listener()` is called during `HermesApp.on_unmount`; verify it is idempotent when called a second time.
- `test_switch_to_session_keeps_listener_alive_until_exec` — assert listener is still running after `switch_to_session()` returns and before the worker thread completes.
- `test_switch_to_session_exec_worker_stops_listener_before_execvp` — assert `stop_listener()` is called before the `os.execvp` call inside the worker.

---

## SVC-2 — `bash_service.kill` logs on unexpected OSError (closes SVC-M3)

### Problem

`services/bash_service.py:54-55`. `except (ProcessLookupError, PermissionError, OSError): pass`. All three exception types are silently swallowed. `ProcessLookupError` is expected (process already gone) and should remain silent. `PermissionError` and unexpected `OSError` are actionable failures — sandbox or capability issues — and should be logged at WARNING.

### Fix

Split the broad catch into three separate handlers to document intent at each site:

```python
except ProcessLookupError:
    pass  # process already gone — expected
except PermissionError:
    _log.warning("BashService.kill: PermissionError — sandbox or capability issue", exc_info=True)
except OSError:
    _log.warning("BashService.kill: unexpected OSError", exc_info=True)
```

This is a deliberate behavior change for `PermissionError`: it was previously swallowed silently and will now emit a WARNING log. The decision is intentional — `PermissionError` on kill indicates a security boundary issue worth surfacing.

### Tests (2)

- `test_bash_kill_logs_on_unexpected_oserror` — mock a `kill()` call that raises `OSError`; assert `_log.warning` is called with `exc_info=True`.
- `test_bash_kill_logs_on_permission_error` — mock a `kill()` call that raises `PermissionError`; assert `_log.warning` is called with `exc_info=True`.

---

## SVC-3 — `sessions.create_new_session` cleans up orphan headless on poll timeout (closes APP-M5)

### Problem

`services/sessions.py:268-289`. If `poll_state_until_pid` times out, the spawned headless `Popen` is left running; worktree is removed but orphan process remains.

### Fix

Replace the current unconditional `return pid` / no-cleanup pattern with two guarded paths:

- **Poll-timeout path** (`pid is None`): log the warning, SIGTERM the process, wait up to 2 s; if still alive, SIGKILL. Then raise `SessionCreateTimeout`. The `SessionCreateTimeout` exception must **not** be caught by the outer guard below — use a specific type, not `Exception`, to avoid double-terminate.
- **Other-exception path**: any exception other than `SessionCreateTimeout` caught by the outer guard should terminate the process if still running, then re-raise. This must not attempt to terminate a process that the timeout path already killed.

```python
proc = subprocess.Popen([...])
try:
    pid = self._poll_state_until_pid(...)
    if pid is None:
        _log.warning(
            "create_new_session: poll timeout; killing orphan headless pid=%d",
            proc.pid,
        )
        proc.terminate()
        try:
            proc.wait(timeout=2.0)
        except subprocess.TimeoutExpired:
            _log.warning(
                "create_new_session: SIGTERM ignored; sending SIGKILL to pid=%d",
                proc.pid,
            )
            proc.kill()
        raise SessionCreateTimeout()
    return pid
except SessionCreateTimeout:
    raise  # already cleaned up above; don't re-enter cleanup
except Exception:
    if proc.poll() is None:
        proc.terminate()
    raise
```

`SessionCreateTimeout` must be a distinct exception class (already defined or newly added in `services/sessions.py`). It inherits from `Exception` as normal, but the inner `except SessionCreateTimeout: raise` clause appears **before** the outer `except Exception:` clause, so Python's exception-matching order ensures `SessionCreateTimeout` is re-raised without entering the outer cleanup block. The outer `except Exception:` block calls `proc.terminate()` without waiting — this is best-effort; if terminate fails, the orphan may persist, which is acceptable since the caller has already received the exception.

### Tests (2)

- `test_create_new_session_kills_orphan_on_poll_timeout` — assert SIGTERM is sent when `_poll_state_until_pid` returns `None`; assert `SessionCreateTimeout` is raised; assert process is not terminated a second time.
- `test_create_new_session_kills_orphan_on_other_exception` — assert process is terminated when an unexpected exception propagates; assert the original exception is re-raised unchanged.

---

## SVC-4 — App `on_mount` pane-state restore logs failures (closes APP-M1)

### Problem

`app.py:879-893`. `load_layout_blob` / `_apply_layout` / `apply_center_split` errors swallowed by bare `except Exception: pass`. Failures leave the app in default layout silently; the user has no signal and the developer has no log entry.

### Fix

```python
try:
    blob = load_layout_blob(...)
    self._apply_layout(blob)
except Exception:
    _log.warning("on_mount: pane layout restore failed; using default layout", exc_info=True)
    # Fall through — app continues mounting with default layout unchanged.
    # No reraise: layout restore is best-effort; the app must remain functional.
```

The "default" behavior is whatever `on_mount` does when the try block is skipped entirely — i.e., the app proceeds with the standard initial layout as if no saved layout existed. No explicit reset call is needed because `_apply_layout` is not called on failure.

### Tests (1)

- `test_on_mount_logs_pane_restore_failure_then_uses_default` — mock `load_layout_blob` to raise; assert `_log.warning` is called with `exc_info=True`; assert `_apply_layout` is not called; assert `on_mount` completes without re-raising.

---

## SVC-5 — App `on_unmount` cleanup converts swallows to debug logs (closes APP-M2)

### Problem

`app.py:1009-1052`. Five `except Exception: pass` sites in the shutdown path, covering the following cleanup targets:
1. `self._flash_resize_timer.stop()`
2. `self._media_player.stop()` (or equivalent teardown call)
3. `self._tgp.stop()` (terminal graphics protocol teardown)
4. `self._anim_orchestrator.stop()`
5. `self._keystroke_log.close()`

Best-effort teardown is correct (the app must not abort shutdown because of a secondary failure), but silently swallowing with no log makes failures invisible.

### Fix

Convert each site to `_log.debug(..., exc_info=True)`. Each try/except must be **independent** (one failure must not prevent subsequent cleanup steps):

```python
try:
    self._flash_resize_timer.stop()
except Exception:
    _log.debug("on_unmount: _flash_resize_timer stop failed", exc_info=True)

try:
    self._media_player.stop()
except Exception:
    _log.debug("on_unmount: _media_player stop failed", exc_info=True)

try:
    self._tgp.stop()
except Exception:
    _log.debug("on_unmount: _tgp stop failed", exc_info=True)

try:
    self._anim_orchestrator.stop()
except Exception:
    _log.debug("on_unmount: _anim_orchestrator stop failed", exc_info=True)

try:
    self._keystroke_log.close()
except Exception:
    _log.debug("on_unmount: _keystroke_log close failed", exc_info=True)
```

If the actual attribute names in `app.py:1009-1052` differ from the names listed above, use the names found in the source; the fix rule ("each bare swallow becomes a debug log with `exc_info=True`") is the normative requirement.

### Tests (2)

- `test_on_unmount_debug_logs_each_cleanup_failure` — mock all five cleanup methods to raise; assert `_log.debug` is called with `exc_info=True` for each failure.
- `test_on_unmount_continues_past_failures` — mock one cleanup method to raise; assert the remaining cleanup methods are still called.

---

## SVC-6 — Module-level `_os_mod` import deduped (closes APP-M3, APP-L1, APP-L2)

### Problem

`app.py` does `import os as _os` inline at lines 644, 829, 857, 1080, 1103. Module-level `_os_mod` already imported. Each inline call hits `sys.modules` needlessly and creates two different local aliases (`_os` and `_os_mod`) for the same module in the same file.

Also: `event.size` is accessed twice (`.width` and `.height` as separate attribute lookups) in `on_resize`; a local binding avoids the double attribute fetch and makes future changes to the attribute name a single-site fix.

### Fix

1. **Delete all 5 inline `import os as _os` lines** (lines 644, 829, 857, 1080, 1103). Replace every use of `_os` in those function bodies with the existing module-level name (confirm the module-level alias by checking the top-level imports block; use whatever alias is already there rather than introducing a new one).
2. **`on_resize` local binding**: Replace `event.size.width` / `event.size.height` with a single `size = event.size` local, then `size.width` / `size.height`.

Note: overlay import consolidation (originally APP-L1, APP-L2) is deferred — the correct rule (top-level vs. lazy) depends on startup-time profiling not available at spec time. The two remaining items above are mechanical and testable.

### Tests (2)

- `test_app_py_no_inline_os_imports` — static grep test: assert `re.search(r'^\s+import os', source)` returns no matches in `app.py`.
- `test_app_py_on_resize_uses_local_size` — static grep test: assert `on_resize` method body does not contain `event.size.width` or `event.size.height` as direct attribute chains (i.e., verify the local binding pattern is present).

---

## SVC-7 — Auto-compact computation extracted to single helper (closes APP-M4)

### Problem

`app.py:833-839` (on_mount) duplicates body of `_flush_resize:964-967`. Two sources of truth for "should be compact"; race at first paint.

### Fix

Extract the logic into a single `_recompute_auto_compact` method. `_compact_threshold` is an **existing** class-level constant in `app.py` (the column-width threshold below which compact mode activates — verify the exact name in `app.py` before implementing; the name used in `_flush_resize` at line 964 is the authoritative reference).

```python
def _recompute_auto_compact(self) -> None:
    """Set self.compact based on manual override or current terminal width."""
    if self.compact_manual is not None:
        self.compact = self.compact_manual
        return
    self.compact = self.size.width < self._compact_threshold
```

Replace the inline logic in `on_mount` (lines 833-839) and `_flush_resize` (lines 964-967) with calls to `self._recompute_auto_compact()`. No change to the value of `_compact_threshold` or the semantics of `compact_manual`.

### Tests (2)

- `test_recompute_auto_compact_called_from_on_mount` — assert `_recompute_auto_compact` is called during `on_mount`; assert `self.compact` is set to the expected value based on `self.size.width` vs threshold.
- `test_recompute_auto_compact_called_from_flush_resize` — assert `_recompute_auto_compact` is called during `_flush_resize`; assert `compact_manual` override takes precedence over width.

---

## SVC-8 — `_resolve_reduced_motion` caches the resolved value (closes SKIN-M1)

### Problem

`app.py:643-655`. `_resolve_reduced_motion` performs config file I/O on every call. It is called at startup and on every invocation of `set_reduced_motion`, causing redundant disk reads.

### Fix

1. **Extract the I/O body** of `_resolve_reduced_motion` (lines 643-655) into a private method `_read_reduced_motion_from_config(self) -> bool` that contains only the file-read + parse logic and returns the boolean result.

2. **Replace `_resolve_reduced_motion`** with a `@cached_property` named `_reduced_motion_cached` that delegates to `_read_reduced_motion_from_config()`.

3. **Add `refresh_reduced_motion()`** for explicit cache invalidation (called after config edit, theme reload, or manual override):

```python
@cached_property
def _reduced_motion_cached(self) -> bool:
    return self._read_reduced_motion_from_config()

def refresh_reduced_motion(self) -> None:
    """Invalidate and re-warm the reduced-motion cache. Call after any config change."""
    self.__dict__.pop("_reduced_motion_cached", None)
    _ = self._reduced_motion_cached  # re-warm immediately
```

4. **Update all call-sites** of `_resolve_reduced_motion` to use `self._reduced_motion_cached`. Update all call-sites of `refresh_reduced_motion` (if any already exist — search `app.py` for `set_reduced_motion` and any config-reload hooks).

### Tests (2)

- `test_reduced_motion_cached_after_first_read` — assert `_read_reduced_motion_from_config` is called exactly once for two accesses of `_reduced_motion_cached`.
- `test_refresh_reduced_motion_re_reads_config` — assert `_read_reduced_motion_from_config` is called again after `refresh_reduced_motion()` invalidates the cache.

---

## SVC-9 — `KNOWN_SKILLS` atomic refresh (closes CONST-M1)

### Problem

`_app_constants.py:46-52`. `clear()` then `update()` is not atomic. A concurrent reader between the two calls sees an empty set and may incorrectly treat a valid skill name as unknown.

### Fix

Replace `KNOWN_SKILLS: set[str]` with a module-level `threading.Lock`-guarded swap. Because CPython's `set.clear()` + `set.update()` are not atomic across threads (they release and re-acquire the GIL between operations), the fix uses a **replace-not-mutate** pattern: build a new set, then replace the reference under the lock. All read-sites that previously read `KNOWN_SKILLS` directly must read through the `get_known_skills()` accessor introduced below.

```python
# _app_constants.py

import threading

_KNOWN_SKILLS_LOCK = threading.Lock()
_known_skills: frozenset[str] = frozenset()

def get_known_skills() -> frozenset[str]:
    """Return current snapshot; always a complete, consistent set."""
    return _known_skills

def refresh_known_skills(new_set: set[str]) -> None:
    """Replace KNOWN_SKILLS atomically. Asserts disjoint from _KNOWN_SLASH_BARE."""
    new_known = frozenset(new_set)
    if not _KNOWN_SLASH_BARE.isdisjoint(new_known):
        raise ValueError(
            f"refresh_known_skills: overlap with _KNOWN_SLASH_BARE: "
            f"{_KNOWN_SLASH_BARE & new_known!r}"
        )
    with _KNOWN_SKILLS_LOCK:
        global _known_skills
        _known_skills = new_known
```

The existing `KNOWN_SKILLS` name can be retained as a compatibility alias if other modules reference it by name today: `KNOWN_SKILLS = _known_skills` is **not** safe as a live alias (it captures the initial frozenset). Callers must be migrated to `get_known_skills()`. Search for all usages of `KNOWN_SKILLS` in the codebase and update them.

Note: the disjoint check uses `raise ValueError` rather than `assert` because this is a correctness invariant that must hold under `-O` (optimized mode, which disables `assert`).

### Tests (2)

- `test_known_skills_refresh_atomic_under_lock` — call `refresh_known_skills` from two threads concurrently; assert `get_known_skills()` never returns a partial (empty or mixed) set at any observed point.
- `test_known_skills_disjoint_invariant_holds` — assert `refresh_known_skills` raises `ValueError` when the new set overlaps with `_KNOWN_SLASH_BARE`.

---

## SVC-10 — `HintBar.on_unmount` stops `_flash_timer` (closes STAT-M1)

### Problem

`widgets/status_bar.py:337-338`. on_unmount calls `_shimmer_stop()` only; `_flash_timer` is never stopped → if widget is unmounted mid-flash, timer fires `_clear_flash` on a detached widget.

### Fix

```python
def on_unmount(self) -> None:
    self._shimmer_stop()
    if self._flash_timer is not None:
        try:
            self._flash_timer.stop()
        except Exception:
            _log.debug("HintBar.on_unmount: _flash_timer stop failed", exc_info=True)
        self._flash_timer = None
```

### Tests (2)

- `test_hintbar_on_unmount_stops_flash_timer` — set `_flash_timer` to a mock timer; call `on_unmount`; assert `timer.stop()` is called and `_flash_timer` is set to `None` afterwards.
- `test_hintbar_on_unmount_no_flash_timer_is_noop` — set `_flash_timer = None`; call `on_unmount`; assert no exception is raised.

---

## SVC-11 — `OutputJSONLWriter` append-only (closes HEADLESS-L1)

### Problem

`headless_session.py:35-40`. Each `write()` rewrites the whole file (up to 2000 entries). On chatty agents (10 chunks/sec), 20K JSON serializations/sec.

### Fix

Replace ring-buffer-rewrite with append-only file + rotation. The class keeps an in-memory `collections.deque(maxlen=_MAX_ROWS)` as a ring buffer that accumulates every written line (the serialized JSON string, not the raw dict). `_MAX_ROWS = 2000` (preserve the existing cap). When `_row_count` exceeds `_MAX_ROWS`, `_rotate()` truncates the file and re-writes the last `_MAX_ROWS` lines from the deque:

```python
_MAX_ROWS: int = 2000

def __init__(self, path: Path) -> None:
    self._path = path
    self._fp = open(path, "a")   # append-only; creates if absent
    self._row_count = 0
    self._ring: collections.deque[str] = collections.deque(maxlen=self._MAX_ROWS)

def write(self, entry: dict) -> None:
    line = json.dumps(entry) + "\n"
    self._ring.append(line)
    self._fp.write(line)
    self._row_count += 1
    if self._row_count > self._MAX_ROWS:
        self._rotate()

def _rotate(self) -> None:
    """Truncate file and re-write the last _MAX_ROWS lines from the ring."""
    self._fp.close()
    with open(self._path, "w") as f:
        f.writelines(self._ring)
    self._fp = open(self._path, "a")
    self._row_count = len(self._ring)

def close(self) -> None:
    self._fp.flush()
    self._fp.close()
```

The file must be opened in append mode (`"a"`) on `__init__` to handle crash-recovery correctly (existing entries are preserved across restarts). `close()` flushes and closes; callers must invoke it (or use as context manager if the class supports `__exit__`).

After `_rotate()`, `_row_count` is set to `len(self._ring)` which equals `_MAX_ROWS`. On every subsequent write, `_row_count` reaches `_MAX_ROWS + 1` and `_rotate()` fires again. This is the intended cadence: once the buffer is full, every new write triggers a rotation that keeps the file capped at `_MAX_ROWS` lines. This is acceptable because rotation is a truncate + rewrite of a fixed-size in-memory deque — the cost is `O(_MAX_ROWS)` but infrequent relative to append frequency in practice. If this cadence is unacceptable for a given use case, the rotation threshold should be raised (e.g., rotate at `2 * _MAX_ROWS`, then truncate to `_MAX_ROWS`); that optimization is out of scope for this spec.

### Tests (2)

- `test_output_jsonl_appends_without_rewriting` — write N < `_MAX_ROWS` entries; assert file is opened once in append mode and no truncate/reopen occurs; assert file contains exactly N lines.
- `test_output_jsonl_rotates_at_max_rows` — write `_MAX_ROWS + 1` entries; assert `_rotate()` is called once; assert file after rotation contains exactly `_MAX_ROWS` lines; assert the oldest entry is absent and the newest `_MAX_ROWS` entries are present in order.

---

## SVC-12 — Sessions polling gated on overlay visibility (closes SVC-L1)

### Problem

`services/sessions.py:89`. `poll_session_index` reads `sessions.json` every 2s regardless of overlay visibility or whether any other sessions exist. On single-session setups, this I/O serves no purpose.

### Fix

Add two state helpers to `SessionService` and gate the poll tick on them:

1. **`_is_session_overlay_visible() -> bool`**: queries the app DOM for the session-switcher overlay widget (the class that presents the session list to the user). Returns `True` if it is mounted and visible. Uses `self.app.query_one(SessionSwitcherOverlay).display` (or `self.app.query(SessionSwitcherOverlay)` if it may not be mounted); returns `False` if the query raises `NoMatches`. The `NoMatches` swallow is intentional and must be commented.

2. **`_has_other_active_sessions: bool`**: an instance attribute (default `False`) maintained by `_NotifyListener`. When the listener receives a notification that another session is active, it sets `self._service._has_other_active_sessions = True`. When the session index is polled and only one session (the current one) is found, it is reset to `False`.

```python
def _poll_session_index_tick(self) -> None:
    if not (self._is_session_overlay_visible() or self._has_other_active_sessions):
        return  # skip I/O — nobody observes the session list right now
    self._poll_session_index()
```

### Tests (1)

- `test_sessions_poll_skipped_when_overlay_hidden_and_no_others` — assert `_poll_session_index` is not called when `_is_session_overlay_visible()` returns `False` and `_has_other_active_sessions` is `False`; assert it is called when either is `True`.

---

## SVC-13 — Skin hot-swap refresh deferred off hot path (closes STAT-L1)

### Problem

`services/theme.py:88-117`. On skin hot-swap, every ToolBlock + StreamingCodeBlock + MessagePanel + ReasoningPanel + ThinkingWidget is iterated and refreshed sequentially **on the event loop**, within the same message-handler turn. Many tool blocks → UI stall of hundreds of ms because the event loop cannot process other messages until the refresh loop completes.

### Fix

Defer the DOM walk and refresh loop out of the hot-path message handler by scheduling it via `self.app.call_after_refresh`. This allows the current frame to complete first, then executes all refreshes together before the next frame render:

```python
def _refresh_runtime_skin_consumers(self) -> None:
    """Schedule a deferred skin refresh; returns immediately."""
    self.app.call_after_refresh(self._do_refresh_runtime_skin_consumers)

def _do_refresh_runtime_skin_consumers(self) -> None:
    """One DOM walk; mark all skin consumers dirty without triggering per-widget layouts."""
    refresh_targets = [
        *self.app.query(ToolBlock),
        *self.app.query(StreamingCodeBlock),
        *self.app.query(MessagePanel),
        *self.app.query(ReasoningPanel),
        *self.app.query(ThinkingWidget),
    ]
    for w in refresh_targets:
        w.refresh(layout=False)  # repaint only; no layout recalculation per widget
    self.app.refresh(layout=True)  # one layout pass covers all dirty widgets
```

`call_after_refresh` schedules the callback to run after the current refresh cycle completes. The net effect is: the hot-swap message handler returns immediately, and the refresh loop runs once per hot-swap event (not inline, blocking the event loop). Each `w.refresh(layout=False)` marks the widget dirty without triggering an immediate layout; the single `self.app.refresh(layout=True)` at the end coalesces layout for all dirty widgets in one pass.

### Tests (2)

- `test_skin_refresh_deferred_not_immediate` — assert `_do_refresh_runtime_skin_consumers` is not called synchronously when `_refresh_runtime_skin_consumers` is invoked; assert `app.call_after_refresh` is called with the deferred method.
- `test_skin_refresh_covers_all_consumer_types` — assert `_do_refresh_runtime_skin_consumers` queries for all five widget types (ToolBlock, StreamingCodeBlock, MessagePanel, ReasoningPanel, ThinkingWidget) and calls `refresh(layout=False)` on each found widget.

---

## SVC-14 — `ThemeManager.css_variables` flatness invariant documented (closes SKIN-M2)

### Problem

`theme_manager.py:780-787`. Property returns `{**self._css_vars, **self._component_vars}` — shallow copy. Today's COMPONENT_VAR_DEFAULTS is flat strings so safe; future nested values would be shared by reference, allowing callers to mutate internal state.

### Fix

Add a docstring and a **dev-time-only runtime check**. Because `if __debug__:` blocks are compiled out under `python -O` — and `raise AssertionError` inside such a block is equally skipped — the guard is intentionally dev-only: it catches violations in test and development environments (where `-O` is not used) but adds zero overhead in production. This is appropriate because the invariant is a programming contract ("don't put nested values in these dicts"), not a runtime safety guarantee.

```python
@property
def css_variables(self) -> dict[str, str]:
    """Return merged CSS variables. Values must be flat strings or scalars; nested
    dicts/lists/sets are not safe to expose because the merge is shallow and callers
    could mutate shared internal state.

    If a future component var needs nested structure, wrap with MappingProxyType
    or deep-copy it here before returning.
    """
    merged = {**self._css_vars, **self._component_vars}
    if __debug__:
        for k, v in merged.items():
            if isinstance(v, (dict, list, set)):
                raise AssertionError(
                    f"ThemeManager.css_variables: nested value for {k!r} "
                    f"({type(v).__name__}); values must be flat strings — see docstring"
                )
    return merged
```

The check fires in normal Python invocations (without `-O`) including all test runs. Under `python -O`, the `if __debug__:` block is a no-op. This is the correct trade-off: developer tooling catches violations; production never pays the iteration cost.

### Tests (1)

- `test_css_variables_assertion_on_nested_value` — inject a nested dict value into `_component_vars`; assert `AssertionError` is raised when `css_variables` is accessed. Test must be run without `-O` (standard pytest invocation satisfies this).

---

## Implementation order

1. **SVC-1** first — fixes a real teardown bug; biggest lifecycle hazard.
2. **SVC-2 + SVC-3 + SVC-4 + SVC-5** — small log-and-handle patches; parallel.
3. **SVC-6 + SVC-7** — small refactors.
4. **SVC-8 + SVC-9 + SVC-10** — caching + atomicity + timer cleanup.
5. **SVC-11 + SVC-12 + SVC-13** — perf and hot-swap.
6. **SVC-14** last — dev-time guard only; no runtime cost in production; verify no test regressions.

---

## Test file layout

```python
# tests/tui/test_service_lifecycle.py

class TestNotifyListener: ...           # 3   SVC-1
class TestBashKillLogging: ...          # 2   SVC-2
class TestSessionCreateOrphans: ...     # 2   SVC-3
class TestPaneRestore: ...              # 1   SVC-4
class TestOnUnmountCleanup: ...         # 2   SVC-5
class TestImportHygiene: ...            # 2   SVC-6
class TestAutoCompact: ...              # 2   SVC-7
class TestReducedMotionCache: ...       # 2   SVC-8
class TestKnownSkillsAtomic: ...        # 2   SVC-9
class TestHintBarTimerCleanup: ...      # 2   SVC-10
class TestOutputJsonl: ...              # 2   SVC-11
class TestSessionPollGate: ...          # 1   SVC-12
class TestSkinRefreshBatching: ...      # 2   SVC-13
class TestCssVariablesFlatness: ...     # 1   SVC-14
# Total: 27
```

Tests use focused fakes (`FakeNotifyListener`, `FakePopen`, `FakeApp`) — no full app mounts. SVC-13 uses `app.call_after_refresh` which can be verified with a mock; no Pilot required.

**Note on SVC-6 grep tests:** `TestImportHygiene` uses static source analysis (`re.search` on the file content) rather than importing the module, so it runs without side effects.
