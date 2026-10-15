# TUI Spec 24 — App / services / threading III: timer registry + thread discipline

**Date:** 2026-05-14
**Status:** IMPLEMENTED (2026-05-14)
**Priority:** P1
**Branch base:** `feat/textual-migration`
**Depends on:** Spec 15 (THR2 timer registry + `safe_call_from_thread`), Spec 19 (EXC2 exception discipline), Spec 14 (ARC2 module renames)
**Parent audit:** `/home/xush/.hermes/2026-05-14-tui-deep-audit-v3.md` (SVC3-1..18)
**Severity:** HIGH (SVC3-1..4); MED (SVC3-5..12); LOW (SVC3-13..18)
**Test file:** `tests/tui/test_app_services_iii.py`
**Estimated tests:** 31

---

## Summary

Three architectural primitives landed in Specs 15/19 are not actually used:

1. **`app._app_timers` has no producers** (SVC3-3). The list is initialized and the unmount sweep iterates it, but nothing ever appends. Every service-level `set_timer` is still untracked.
2. **`safe_call_from_thread` is bypassed by 30+ direct call sites** (SVC3-2). Spec 15 introduced the helper and `BashService` adopted it; `services/sessions.py` (12 worker bodies), `app.py` workspace workers, and `media_player.py` still call `self.app.call_from_thread(...)` raw inside `@work(thread=True)` bodies.
3. **`SessionIndex._pending_write_timer` debounce has no cancel-on-teardown** (SVC3-4). The 200 ms timer added by PRF2-2 is not stopped when the app unmounts; data is read on the loop without holding `_thread_lock`.

Plus a `_log` NameError gauntlet in `app.py` (SVC3-1): four sites use `_log.warning/.debug/.exception` but the module only binds `logger`. The NameError fires inside the very `except Exception:` handlers meant to surface failures, so the failure signal is replaced by a worse failure.

This spec converts the primitives from optional to mandatory:
- A `ManagedTimer` helper (`app._track_timer(delay, cb) -> Timer`) is the canonical entry point for every app-level timer. Every existing `app.set_timer(...)` migrates.
- The ILCFT-1 gate from Spec 15 widens to forbid bare `*.call_from_thread(...)` anywhere in `hermes_cli/tui/**`, not just inside `@work(thread=True)` bodies — covering listener threads, polling threads, and `media_player.py`.
- A new ILTIMER-1 AST gate scans for `set_timer(` / `set_interval(` outside the canonical helpers; violations require an `il-timer-exempt: <reason>` comment.

The 30+ `call_from_thread` migration sites and the 7 `set_timer` migration sites are tracked in tabular checklists — one row per file:line — rather than 30 individual subsections.

---

## Goals

1. Every `_log.<method>` reference in `hermes_cli/tui/app.py` resolves without NameError (IL_LOG_ALIAS-1 gate passes).
2. Every `call_from_thread` call under `hermes_cli/tui/**` outside `_thread_utils.py` is replaced by `safe_call_from_thread` or carries an explicit exemption tag (widened ILCFT-1 gate passes).
3. Every `set_timer` / `set_interval` call under `hermes_cli/tui/**` outside canonical helpers is replaced by `_track_timer` or carries an exemption tag (new ILTIMER-1 gate passes).
4. `SessionIndex._pending_write_timer` is cancelled in `teardown()`, reads are lock-protected, and re-scheduling is blocked when `_unmounting` is True.
5. `IOBoundary.cancel_all` SIGTERMs live subprocess children on app shutdown.
6. OSC escape sequences are routed through the Textual driver writer thread, not directly via `os.write`.
7. `EnvironmentLatencyProbe`'s soft-over log branch is guarded so it is only reachable when `budget_ms < 50.0`.

## Non-Goals

- No changes to business logic, rendering, or session semantics.
- No refactoring of `services/bash_service.py` beyond the watchdog hygiene fix in SVC3-6.
- `SVC3-16` (`OutputJSONLWriter` buffering) is env-gated behind `HERMES_HEADLESS_BUFFERED_OUTPUT=1`; no default-on change here.
- No migration of Textual driver internals; `_driver._file` / `_driver.write()` usage is limited to the OSC writer helper.

## Files Changed

**Modified:**
- `hermes_cli/tui/app.py` — `_log` alias, `_track_timer` helper, unmount sweep fix, `_unmounting` init flag, workspace-tracker fallback, `_inc_active_media` / `_dec_active_media` helpers
- `hermes_cli/tui/services/_thread_utils.py` — ILCFT-1 gate widening comment/docstring
- `hermes_cli/tui/services/sessions.py` — 21 `call_from_thread` → `safe_call_from_thread` migrations, `init_sessions` socket-path validation
- `hermes_cli/tui/services/bash_service.py` — `_track_timer` migration, `_watchdog_running` is-mounted guard, scheduling gate
- `hermes_cli/tui/services/app_hooks.py` — `_track_timer` migration
- `hermes_cli/tui/services/lifecycle_hooks.py` — `_track_timer` migration (2 sites), `clear_complexity_memo()` call
- `hermes_cli/tui/services/context_menu.py` — `_track_timer` migration
- `hermes_cli/tui/services/theme.py` — `_track_timer` migration
- `hermes_cli/tui/services/io.py` — `_send_flush` 3-retry + head-drop sentinel rescue
- `hermes_cli/tui/media_player.py` — 2 `call_from_thread` → `safe_call_from_thread` migrations
- `hermes_cli/tui/session_manager.py` — `SessionIndex` teardown cancel + lock-protected flush + unmount guard; `_NotifyListener` bind-before-assign reorder + UI surface via `safe_call_from_thread`
- `hermes_cli/tui/io_boundary.py` — `_live_child_pids` set, `safe_run` → `subprocess.Popen` migration, `cancel_all` SIGTERM sweep, `safe_read_file` / `safe_write_file` cancellation checks
- `hermes_cli/tui/workspace_tracker.py` — `clear_complexity_memo()` public function, `lru_cache` conversion for `_analyze_complexity_cached`
- `hermes_cli/tui/perf.py` — soft-over branch guard (`budget_ms < 50.0`)
- `hermes_cli/tui/osc52.py` — route through `write_osc` helper
- `hermes_cli/tui/osc_progress.py` — route through `write_osc` helper, tmux DCS passthrough
- `hermes_cli/tui/osc8.py` — `_osc8_supported()` tmux guard, tmux passthrough when override set
- `hermes_cli/tui/desktop_notify.py` — sweep gate on `len(_last_fired) >= 32`
- `hermes_cli/tui/headless_session.py` — `OutputJSONLWriter` in-memory buffer + env-gated rotation thread
- `hermes_cli/tui/services/commands.py` — add `# il-timer-exempt: service handle stored in _revert_timers` comments at the two `set_timer` call sites (rows 7–8 of the SVC3-3 checklist) to satisfy ILTIMER-1; no logic change

**New:**
- `hermes_cli/tui/_osc_writer.py` — `write_osc(seq, *, app=None)` helper routing OSC bytes through `app._driver.write()` with `os.write` fallback
- `tests/tui/test_app_services_iii.py` — all 31 tests for SVC3-1..18

**Invariant gate additions (in `tests/tui/test_invariants.py`):**
- IL_LOG_ALIAS-1 (new AST gate)
- ILCFT-1 (widened scope from Spec 15)
- ILTIMER-1 (new AST gate)

---

## SVC3-1 [HIGH] `_log` is undefined — 4 NameError sites in `app.py`

### Problem

`hermes_cli/tui/app.py` binds `logger = logging.getLogger(__name__)` at module scope but never aliases `_log = logger`. Four call sites use `_log.<method>`:

| Site (audit line) | Context | Severity of NameError reach |
|---|---|---|
| `app.py:991` | v2 layout `ImportError` for missing `plan_panel_stub` (ARC2-1) | Fires whenever v2 layout is selected; user sees `NameError` instead of the intended fall-through |
| `app.py:993` | generic `except` in same block | Same as above |
| `app.py:1463` | `_mount_inline_media_widget` failure path | Inline-media mount failures show NameError instead of suppressed log |
| `app.py:1815` | `watch_turn_tokens_out` banner crash path | Inside the `try/except Exception:` of a hot reactive watcher; the diagnostic that would surface talking-while-dead becomes a silent traceback |

The canonical pattern is already established in `services/io.py:23` (`_log = logger`).

### Fix

In `hermes_cli/tui/app.py`, immediately after the existing `logger = logging.getLogger(__name__)` binding (audit line 174), add:

```python
_log = logger
```

Do not change the four use sites — they already use the correct alias name; only the binding is missing.

### Invariant gate: IL_LOG_ALIAS-1 (new)

In `tests/tui/test_invariants.py`, add an AST gate: for every Python module under `hermes_cli/tui/`, walk `ast.Attribute(value=ast.Name(id="_log"))` references. If any are found, assert the module has at least one top-level `ast.Assign` whose targets include `_log`. Exemption tag: `# il-log-alias-exempt: <reason>` on the module's first line.

### Tests (2)

- `test_app_log_alias_bound` — import `hermes_cli.tui.app`; assert `app._log is app.logger`.
- `test_il_log_alias_1_gate_app_py` — AST-parse `app.py`; collect all `_log.X` attribute reads; assert `_log` is bound at module scope. Synthetic negative: a temp module with `_log.warning(...)` but no `_log = ...` binding fails the gate.

---

## SVC3-2 [HIGH] 30+ direct `app.call_from_thread` sites bypass `safe_call_from_thread`

### Problem

Spec 15 introduced `safe_call_from_thread` in `services/_thread_utils.py` and the ILCFT-1 gate. `BashService` migrated; `services/sessions.py`, `app.py` workspace workers, `media_player.py`, and the listener threads in `session_manager.py` did not. Each surviving site sits inside a giant outer `try/except Exception: _log.exception(...)` so the worker itself survives, but on app shutdown — exactly the race the helper is meant to absorb — the bare `call_from_thread` raises `RuntimeError`, logs a confusing exception, and abandons cleanup steps further down in the worker body.

### Fix

**Mechanical sweep.** Replace every `self.app.call_from_thread(fn, ...)` (or `app.call_from_thread(fn, ...)`) inside an `@work(thread=True)` body OR inside a thread-target function with:

```python
from hermes_cli.tui.services._thread_utils import safe_call_from_thread
safe_call_from_thread(self.app, fn, ...)
```

The helper already handles `app is None` and the shutdown `RuntimeError`. The outer `try/except Exception:` blocks that currently wrap these calls can remain — they catch business-logic exceptions inside `fn`, which the helper does NOT swallow.

**Call-site checklist** (file:line ranges are from the audit; verify exact lines at implementation time):

| # | File:line | Context | Replacement |
|---|---|---|---|
| 1 | `services/sessions.py:224` | sessions list worker | `safe_call_from_thread(self.app, ...)` |
| 2 | `services/sessions.py:243` | sessions list worker | same |
| 3 | `services/sessions.py:251` | sessions list worker | same |
| 4 | `services/sessions.py:264` | session-attach worker | same |
| 5 | `services/sessions.py:275` | session-attach worker | same |
| 6 | `services/sessions.py:281` | session-attach worker | same |
| 7 | `services/sessions.py:296` | session-create worker | same |
| 8 | `services/sessions.py:314` | session-create worker | same |
| 9 | `services/sessions.py:324` | session-create worker | same |
| 10 | `services/sessions.py:343` | session-create worker | same |
| 11 | `services/sessions.py:367` | session-remove worker | same |
| 12 | `services/sessions.py:397` | session-remove worker | same |
| 13 | `services/sessions.py:412` | session-update worker | same |
| 14 | `services/sessions.py:417` | session-update worker | same |
| 15 | `services/sessions.py:432` | session-update worker | same |
| 16 | `services/sessions.py:433` | session-update worker | same |
| 17 | `services/sessions.py:462` | resume worker | same |
| 18 | `services/sessions.py:487` | resume worker | same |
| 19 | `services/sessions.py:509` | switch worker | same |
| 20 | `services/sessions.py:515` | switch worker | same |
| 21 | `app.py:1239` | `_init_workspace_tracker` worker | `safe_call_from_thread(self, ...)` (self is the app) |
| 22 | `app.py:1314` | git-poll worker callback | same |
| 23 | `app.py:1315` | git-poll worker callback | same |
| 24 | `media_player.py:245` | MpvPoller callback dispatch | `safe_call_from_thread(self._app, ...)` |
| 25 | `media_player.py:250` | MpvPoller callback dispatch | same |
| 26 | `session_manager.py:_NotifyListener._run` | listener thread → loop (per SVC3-10 below; this row covers the migration) | same |

Add the `_thread_utils` import at the top of each file that does not already have it. Use a single per-file import line, not per-call-site.

**SVC3-2 also requires a complete fix for SVC3-10** (notify listener race): that fix uses `safe_call_from_thread` to surface bind failures to the UI — see SVC3-10 below.

### Invariant gate: ILCFT-1 (widened from Spec 15)

Spec 15's `ILCFT-1` only scanned inside `@work(thread=True)` bodies. Widen the gate in `tests/tui/test_invariants.py`:

1. Walk every module under `hermes_cli/tui/`.
2. For each `ast.Call` whose `.func` matches `<expr>.call_from_thread`, flag it.
3. Exempt sites:
   - Inside `services/_thread_utils.py` itself.
   - Tagged with `# il-cft-exempt: <reason ≥ 8 chars>` on the call line.
4. The gate fires regardless of whether the call is inside a `@work(thread=True)` body — listener threads, polling threads, and `media_player.MpvPoller` are not decorated with `@work` but still cross the boundary.

### Tests (3)

- `test_no_bare_call_from_thread_in_sessions_py` — AST-parse `services/sessions.py`; assert zero `call_from_thread` calls not routed through `safe_call_from_thread`. Synthetic negative: a temp module with one bare call fails.
- `test_no_bare_call_from_thread_app_workers` — AST-parse `app.py`; same assertion scoped to functions decorated with `@work`.
- `test_safe_call_from_thread_swallows_runtimeerror_at_shutdown` — mock `app.call_from_thread` to raise `RuntimeError("app is shut down")`; call `safe_call_from_thread(app, fn)`; assert no exception escapes and `_log.debug` is called once.

---

## SVC3-3 [HIGH] `app._app_timers` registry is write-only — most timers never register

### Problem

Spec 15 THR2-14 added `_app_timers: list[Timer]` and a sweep loop in `on_unmount` (`app.py:1133-1138`). Grep confirms **zero** `_app_timers.append(...)` sites. Every service-level `set_timer` since then is still leaked past unmount:

- `services/bash_service.py:51` — watchdog (EXC2-10)
- `services/app_hooks.py:94` — agent-ready flash
- `services/lifecycle_hooks.py:262` — turn-end delayed
- `services/lifecycle_hooks.py:287` — turn-end delayed
- `services/context_menu.py:364` — auto-dismiss
- `services/theme.py:335` — status_error auto-clear
- `session_manager.py:86` — `SessionIndex._pending_write_timer` (also SVC3-4)

The named-attribute sweep at `app.py:1123-1125` only covers eight specific names (`_anim_clock_h`, `_spinner_h`, etc.). Every fire-and-forget `set_timer` from a service is a leak.

### Fix

**Part 1 — `app._track_timer` helper.**  In `hermes_cli/tui/app.py`, add a method to `HermesApp`:

```python
def _track_timer(self, delay: float, callback, *, name: str | None = None) -> Timer:
    """Schedule a timer AND register it for unmount sweep.

    Canonical entry point for any timer owned by app-level state or by a
    service that does not have its own teardown discipline. Returns the
    Timer handle for callers that need to cancel it early.
    """
    timer = self.set_timer(delay, callback, name=name)
    self._app_timers.append(timer)
    return timer
```

The existing unmount sweep at `app.py:1133-1138` already iterates `_app_timers` and calls `.stop()` — no change needed there. The sweep should `pop()` rather than iterate-and-leave to avoid double-stop on re-entry; concretely, replace the body with:

```python
while self._app_timers:
    t = self._app_timers.pop()
    try:
        t.stop()
    except Exception:  # il-ex-1-swallow: timer already stopped or app loop gone
        pass
```

**Part 2 — migrate the 7 service call sites.**  Each site changes from `app.set_timer(delay, cb)` to `app._track_timer(delay, cb)`:

| # | File:line | Current call | Replacement |
|---|---|---|---|
| 1 | `services/bash_service.py:51` | `self.app.set_timer(1.5, self._watchdog_running)` | `self.app._track_timer(1.5, self._watchdog_running)` |
| 2 | `services/app_hooks.py:94` | `app.set_timer(...)` | `app._track_timer(...)` |
| 3 | `services/lifecycle_hooks.py:262` | `app.set_timer(...)` | `app._track_timer(...)` |
| 4 | `services/lifecycle_hooks.py:287` | `app.set_timer(...)` | `app._track_timer(...)` |
| 5 | `services/context_menu.py:364` | `app.set_timer(...)` | `app._track_timer(...)` |
| 6 | `services/theme.py:335` | `app.set_timer(auto_clear_s, lambda: ...)` | `app._track_timer(auto_clear_s, lambda: ...)` |
| 7 | `services/commands.py:478` | `self._revert_timers.append(app.set_timer(10.0, _revert_sdf))` | **Leave alone.** Verified: handle is stored in `self._revert_timers` (service-owned list) and cancelled in `teardown()`. Add `# il-timer-exempt: service handle stored in _revert_timers` to satisfy ILTIMER-1. |
| 8 | `services/commands.py:705` | `self._revert_timers.append(app.set_timer(preview_dur, _revert_engine))` | Same as row 7 — leave alone, add exemption tag. |

Rows 7–8 use the per-service handle pattern from Spec 15 THR2-7: the Timer is stored in `self._revert_timers` and cancelled in `commands.py`'s `teardown()`. No migration to `_track_timer` is needed. Add `# il-timer-exempt: service handle stored in _revert_timers` inline comments at each call to satisfy the ILTIMER-1 gate.

**`SessionIndex._pending_write_timer` is handled separately** by SVC3-4 (it needs cancel-on-teardown discipline beyond what `_track_timer` provides).

### Invariant gate: ILTIMER-1 (new)

In `tests/tui/test_invariants.py`, add an AST gate:

1. Walk every module under `hermes_cli/tui/`.
2. For each `ast.Call` whose `.func` matches `set_timer` or `set_interval`, flag it.
3. Exempt sites:
   - Inside `hermes_cli/tui/widgets/_managed_timer_mixin.py` (the canonical widget mixin from Spec 06).
   - Inside `HermesApp._track_timer` itself (the canonical app helper).
   - Inside Spec 06 `_register_timer` widget helpers (existing call sites under widget mixins).
   - Tagged with `# il-timer-exempt: <reason ≥ 8 chars>` on the call line. Use this for service teardown handles where the handle is stored on the service.
4. The gate fires regardless of whether the call result is assigned to a variable; storing the handle is necessary but not sufficient — the call site must either be inside a canonical helper or carry an exemption tag.

### Tests (4)

- `test_track_timer_registers_handle` — instantiate `HermesApp` (test mode); call `app._track_timer(0.1, lambda: None)`; assert the returned Timer is in `app._app_timers`.
- `test_unmount_drains_app_timers` — push 3 timers onto `app._app_timers`; call the unmount sweep; assert `app._app_timers == []` and each timer's `.stop()` was called once.
- `test_iltimer_1_clean_in_services` — AST-scan `services/*.py`; assert every `set_timer` call is either inside an exempt module or carries `il-timer-exempt`.
- `test_iltimer_1_synthetic_violation` — write a temp `services/foo.py` containing `app.set_timer(1.0, cb)` with no exemption tag; assert the gate flags it.

---

## SVC3-4 [HIGH] `SessionIndex._pending_write_timer` racy debounce

### Problem

PRF2-2 (Spec 19) added a 200 ms debounced flush in `session_manager.py:74-109`:

1. **No cancel on teardown.** `teardown()` synchronously calls `_flush_index()` but does not `self._pending_write_timer.stop()`. The timer fires later, runs against `_pending_data = None`, and at best is a no-op; at worst (combined with SVC3-3 keeping the loop alive) extends the post-unmount tail.
2. **Lock-free read of `_pending_data` from the event loop.** `add_session` / `remove_session` mutate `_pending_data` under `_thread_lock`. `_flush_index` reads it on the event loop without acquiring the lock — torn read in the worst case, observably-stale data in the typical case.
3. **No guard against re-scheduling after unmount.** `write()` calls `app.set_timer(...)` without checking whether the app is still mounted. A worker that calls `write()` mid-shutdown schedules a timer that fires post-unmount.

### Fix

In `hermes_cli/tui/session_manager.py`:

**Part 1 — cancel on teardown.**  Update `SessionIndex.teardown()`:

```python
def teardown(self) -> None:
    """Synchronously flush and cancel the debounce timer."""
    timer = self._pending_write_timer
    self._pending_write_timer = None
    if timer is not None:
        try:
            timer.stop()
        except Exception:  # il-ex-1-swallow: timer already stopped at shutdown
            pass
    # Existing synchronous flush path:
    with self._thread_lock:
        data = self._pending_data
        self._pending_data = None
        self._dirty = False
    if data is not None:
        self._write_sync(data)
```

**Part 2 — lock-protected read in `_flush_index`.**  Update `_flush_index`:

```python
def _flush_index(self) -> None:
    """Timer callback: flush pending data under the thread lock."""
    with self._thread_lock:
        data = self._pending_data
        self._pending_data = None
        self._dirty = False
        self._pending_write_timer = None
    if data is not None:
        self._write_sync(data)
```

The lock is held only for the snapshot+clear, not for the disk write — keeps disk I/O off the lock.

**Part 3 — guard re-schedule against unmount.**  In `write()`:

```python
def write(self, data: dict) -> None:
    with self._thread_lock:
        self._pending_data = data
        self._dirty = True
        already_scheduled = self._pending_write_timer is not None
    if already_scheduled:
        return
    app = self._app  # captured in __init__ per PRF2-2
    if app is None or getattr(app, "_unmounting", False):
        # Headless or shutting down — flush synchronously
        self._flush_index()
        return
    self._pending_write_timer = app._track_timer(0.2, self._flush_index)
```

Note the use of `app._track_timer` (from SVC3-3) — keeps `SessionIndex` consistent with the new discipline. The Spec 15 unmount sweep then stops the timer if `teardown()` is racing with unmount.

`_unmounting` is already used in `app.py` via `getattr(self, "_unmounting", False)` (guarded read) and set to `True` in `on_unmount`. Verify at implementation time that `self._unmounting: bool = False` is declared in `__init__` (not just via `getattr` fallback); if missing, add the declaration. The `on_unmount` assignment already exists and does not need to change.

### Tests (3)

- `test_session_index_teardown_stops_timer` — construct `SessionIndex` with a mock `app`; call `write({})` to schedule the timer; capture the returned Timer mock; call `teardown()`; assert `timer.stop.called`.
- `test_session_index_flush_holds_lock` — patch `_write_sync` to assert `self._thread_lock` is NOT held (so the disk write runs outside the lock); call `_flush_index`; assert no exception and the patched check passed.
- `test_session_index_write_synchronous_during_unmount` — construct `SessionIndex` with mock app where `app._unmounting = True`; call `write({})`; assert `_write_sync` was called synchronously and `_track_timer` was NOT called.

---

## SVC3-5 [MED] `io_boundary.cancel_all` doesn't actually stop subprocess children

### Problem

`hermes_cli/tui/io_boundary.py:523` (`cancel_all`) is called from `app.on_unmount` but only marks workers cancelled. Workers in `safe_run` poll `is_cancelled` at coarse checkpoints (before spawn, after return, before callback) but never inside `subprocess.run(timeout=N)`. A `safe_run` worker dispatched seconds before quit with `timeout=30` continues running its child for up to 30 s after the app dies.

`safe_read_file` / `safe_write_file` have no `is_cancelled` check at all in the worker body.

### Fix

**Part 1 — cheap cancellation check at top of file workers.**  At the top of the worker body for `safe_read_file` and `safe_write_file` (the function decorated with `@work(thread=True)` inside each), add:

```python
if get_current_worker().is_cancelled:
    return
```

**Part 2 — child PID tracking + SIGTERM on cancel_all.**  In `IOBoundary` (or whichever class owns `cancel_all`):

1. Add `self._live_child_pids: set[int] = set()` to `__init__`. Guard with `self._pids_lock = threading.Lock()`.
2. In `safe_run`, after `proc = subprocess.Popen(...)` (or before `subprocess.run` if we switch to Popen), record `proc.pid` under the lock. Remove the PID under the lock in a `finally` block.
3. In `cancel_all`, after marking workers cancelled, walk `self._live_child_pids` under the lock and send `os.kill(pid, signal.SIGTERM)` to each. Swallow `ProcessLookupError`. Log a single `_log.info("cancel_all: SIGTERM'd N child processes")` line.

`subprocess.run(timeout=...)` does not expose the underlying Popen, so this change requires migrating `safe_run` from `subprocess.run` to `subprocess.Popen(...)` with manual `communicate(timeout=...)`. The behaviour is otherwise identical.

**Scope note:** `safe_run` has two `subprocess.run` call sites (`io_boundary.py` lines ~290 and ~299) with different argument sets (one with `stdin=subprocess.PIPE`, one without). The Popen migration must replicate both paths. This is the most non-trivial edit in Phase 3 — budget extra test time. Do NOT touch the `subprocess.run` at `io_boundary.py:419` (the `safe_edit_cmd` path inside `App.suspend()`; that one is intentionally blocking and exempt).

### Tests (2)

- `test_safe_read_file_short_circuits_on_cancel` — patch `get_current_worker` to return a worker whose `is_cancelled` is True; call the worker body; assert no file read occurred.
- `test_cancel_all_sigterms_child_pids` — add a fake PID to `_live_child_pids`; patch `os.kill` to record calls; call `cancel_all`; assert `os.kill(fake_pid, signal.SIGTERM)` was called.

---

## SVC3-6 [MED] `BashService._watchdog_running` untracked one-shot timer

### Problem

EXC2-10 (Spec 19) added `self.app.set_timer(1.5, self._watchdog_running)` after every `BashService.run()` call. The timer:
- is not registered in `_app_timers` (SVC3-3);
- has no `is_mounted` guard in `_watchdog_running`;
- runs even when the worker has already cleared `_running` synchronously, wasting wake-ups.

### Fix

1. **Use `app._track_timer`** (covered by SVC3-3 row 1 above).
2. **Add `is_mounted` guard** at the top of `_watchdog_running` in `hermes_cli/tui/services/bash_service.py`:

```python
def _watchdog_running(self) -> None:
    if not getattr(self.app, "is_mounted", True):
        return
    if self._running and self._proc is None:
        _log.warning("BashService: watchdog fired — _running=True but no proc after 1.5s; clearing")
        self._running = False
```

3. **Skip scheduling when no worker started.**  In `BashService.run()`, schedule the watchdog only if `self._running` is True after the `_start_bash_worker` call. (If the worker construction raised synchronously and cleared `_running`, the watchdog is unnecessary.) Concretely, gate the `_track_timer` call:

```python
self.app._start_bash_worker(cmd, block)
if self._running:
    self.app._track_timer(1.5, self._watchdog_running)
```

### Tests (1)

- `test_bash_watchdog_skipped_when_not_running` — patch `_start_bash_worker` to clear `_running` synchronously; call `run("true")`; assert `app._track_timer` was NOT called.

---

## SVC3-7 [MED] `analyze_complexity` memo bleeds across worktrees

### Problem

`workspace_tracker.py:444-507` memo keys on `(path, st_mtime_ns)`. Two issues:

1. The memo is module-global and never cleared on `/reload` or session switch. Cross-worktree contamination on long-running parents that swap worktrees.
2. FIFO eviction picks oldest-inserted, not LRU — separate fix in SVC3-14.

### Fix

In `hermes_cli/tui/workspace_tracker.py`:

1. Add a public `clear_complexity_memo()` function at module scope:

```python
def clear_complexity_memo() -> None:
    """Clear the (path, mtime_ns) → ComplexityResult memo. Call on worktree switch."""
    _analyze_complexity_memo.clear()
```

2. Wire it into the lifecycle hook. In `hermes_cli/tui/services/lifecycle_hooks.py`, inside `lc_session_switch_cleanup` (or the canonical worktree-switch cleanup point), add:

```python
from hermes_cli.tui.workspace_tracker import clear_complexity_memo
clear_complexity_memo()
```

Verify the exact hook name by grepping for `_session_switch_cleanup` in `services/lifecycle_hooks.py` at implementation time — the hook scaffold is in place from Spec 04.

### Tests (1)

- `test_clear_complexity_memo_empties_dict` — populate `_analyze_complexity_memo` with a fake entry; call `clear_complexity_memo()`; assert the dict is empty.

---

## SVC3-8 [MED] OSC writes race Textual's writer

### Problem

`osc52.py:89`, `osc_progress.py:46, 56`, `app.py:1157` all call `os.write(sys.stdout.fileno(), seq)` directly. Bypasses Textual's `Driver` writer. Under animation or with TTE active, the OSC sequence can land inside a CSI sequence boundary — rare visual glitch.

Separately, `osc_progress.py` has no tmux DCS passthrough (`osc52.py` does at line 86); tmux users get nothing AND status-line glitches.

### Fix

**Part 1 — route OSC writes through the Textual driver when an app is available.**  In each call site, prefer `app._driver.write(str_seq)` — the driver's public `write()` method routes through the `_writer_thread` for thread safety. Do NOT use `app._driver._file.write(...)` directly: `_file` is `sys.__stderr__` on `LinuxDriver`, and writes to it bypass the thread-serialized writer. Fall back to `os.write` only when no driver is available (headless path / startup before app construction).

Concretely, introduce a helper in `hermes_cli/tui/_osc_writer.py`:

```python
def write_osc(seq: bytes, *, app=None) -> None:
    """Write an OSC sequence, preferring the Textual driver when available.

    Uses app._driver.write() (the thread-safe WriterThread path) rather than
    os.write() or _driver._file.write() directly. Falls back to os.write()
    when no driver is available (headless / pre-startup).
    """
    if app is not None:
        driver = getattr(app, "_driver", None)
        if driver is not None and hasattr(driver, "write"):
            try:
                str_seq = seq.decode("latin-1") if isinstance(seq, bytes) else seq
                driver.write(str_seq)
                return
            except Exception:  # il-ex-1-route: falls back to os.write
                pass
    os.write(sys.stdout.fileno(), seq if isinstance(seq, bytes) else seq.encode("latin-1"))
```

Update the four call sites to import `write_osc` and pass `app=self.app` (or whatever app reference is in scope).

**Part 2 — tmux passthrough in `osc_progress`.**  Mirror the pattern from `osc52.py:86`: detect `$TMUX`, wrap in `\033Ptmux;` ... `\033\\` with embedded `\033` doubled.

### Tests (2)

- `test_write_osc_uses_driver_when_available` — construct a mock app with a `_driver.write` recorder (mock the public `Driver.write()` method, not `_file`); call `write_osc(b"\x1b]52;c;ZGF0YQ==\x1b\\", app=mock_app)`; assert the recorder received the decoded sequence and `os.write` was NOT called.
- `test_osc_progress_tmux_passthrough` — set `os.environ["TMUX"] = "/tmp/tmux-1000/default,1,2"`; call the osc_progress emission; assert the emitted bytes begin with `\x1bPtmux;`.

---

## SVC3-9 [MED] OSC8 has no tmux passthrough

### Problem

`osc8.py:32-33, 78-113`. `_osc8_supported()` checks for VTE / Kitty / iTerm / WezTerm but never checks `$TMUX`. Inside tmux on a supported outer terminal, tmux strips the OSC and links die silently.

### Fix

In `hermes_cli/tui/osc8.py`:

1. Update `_osc8_supported()` to return `False` when `os.environ.get("TMUX")` is set, UNLESS `os.environ.get("HERMES_OSC8") == "1"` (explicit user override). Tmux's `allow-passthrough` setting has no reliable runtime probe; disable-by-default-in-tmux is the safe choice.
2. When the override is on AND `TMUX` is set, wrap the emitted sequence in `\033Ptmux;` passthrough (same pattern as `osc52.write`).

### Tests (2)

- `test_osc8_disabled_in_tmux_by_default` — set `TMUX="/tmp/..."`, unset `HERMES_OSC8`; assert `_osc8_supported()` returns False.
- `test_osc8_tmux_passthrough_when_override` — set `TMUX="/tmp/..."` and `HERMES_OSC8="1"`; call `inject_osc8("text", "https://example.com")`; assert the returned bytes contain `\x1bPtmux;\x1b]8;`.

---

## SVC3-10 [MED] `_NotifyListener` socket assignment race

### Problem

`session_manager.py:319-339`. `_run` does `srv = socket.socket(...)`, `srv.bind`, `srv.listen`, THEN `with self._lock: self._sock = srv`. `stop()` checks `if self._sock` under the lock; if `stop()` fires before the assignment, the listener loop runs for up to 1 s (`accept` timeout) before checking `_stop_event`.

Separately, bind failures log `_log.warning` (per Spec 19 EXC2-4) but never surface to the UI.

### Fix

In `hermes_cli/tui/session_manager.py`:

**Part 1 — assign under lock before listen.**  Reorder `_run`:

```python
srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
try:
    srv.bind(self._socket_path)
    srv.listen(4)
except OSError:  # il-ex-1-swallow: socket bind failed; surfaced via UI hint below
    _log.warning("_NotifyListener: socket bind failed; desktop notifications disabled", exc_info=True)
    if self._app is not None:
        safe_call_from_thread(self._app, self._app._flash_hint, "notifications disabled", 2.0)
    return
with self._lock:
    self._sock = srv
# ... existing accept loop
```

The key change: bind+listen happen first; if they succeed, the assignment under the lock is a fast pointer write. If they fail, the listener exits cleanly without ever publishing `_sock`.

**Part 2 — surface bind failure to the UI.**  As shown above — uses `safe_call_from_thread` (per SVC3-2) to hop to the loop and call `_flash_hint`. Requires `_NotifyListener.__init__` to capture an `app` reference (audit at implementation time; if `_app` is not yet stored, add it).

### Tests (2)

- `test_notify_listener_bind_failure_flashes_hint` — patch `socket.socket.bind` to raise `OSError`; construct `_NotifyListener` with a mock app; call `_run()`; assert `safe_call_from_thread` was called with `_flash_hint` and the disabled message.
- `test_notify_listener_assigns_sock_after_listen` — patch `socket.socket` to record the order of calls; run `_run()` in a thread; immediately call `stop()`; assert the listener exits within 200 ms (well under the 1 s accept timeout).

---

## SVC3-11 [MED] `_init_workspace_tracker` failure leaves UI permanently disabled

### Problem

`app.py:1221-1241`. TAUD-1 wrapped the worker in `try/except`. The outer block catches `WorkspaceTracker(...)` and `GitPoller(...)` construction failures (NULs in repo path, OSError on git config), logs, and returns. `_workspace_tracker` stays `None` forever; `_workspace_polling_desired()` returns False; user never knows.

### Fix

In `hermes_cli/tui/app.py`, inside `_init_workspace_tracker`:

```python
@work(thread=True)
def _init_workspace_tracker(self) -> None:
    try:
        # ... existing git root resolution + WorkspaceTracker(...) + GitPoller(...) ...
    except Exception:
        _log.warning("_init_workspace_tracker: tracker construction failed; falling back to non-git mode", exc_info=True)
        try:
            root = Path.cwd()
            fallback = WorkspaceTracker(root, is_git_repo=False)
            safe_call_from_thread(self, self._set_workspace_tracker, fallback)
            safe_call_from_thread(self, self._flash_hint, "workspace tracker disabled (non-git mode)", 3.0)
        except Exception:
            _log.exception("_init_workspace_tracker: fallback construction also failed")
```

`WorkspaceTracker.__init__` already accepts `is_git_repo: bool` per existing API; verify at implementation time. If not, add the kwarg with a default of `True`.

### Tests (1)

- `test_init_workspace_tracker_fallback_on_failure` — patch `WorkspaceTracker.__init__` to raise on first call, succeed on second; run `_init_workspace_tracker`; assert `_set_workspace_tracker` was called with a tracker whose `is_git_repo` is False AND `_flash_hint` was called with the disabled message.

---

## SVC3-12 [MED] `IOService.flush_output` retry yields once, gives up

### Problem

`services/io.py:185-209`. When the queue is full:

```python
try:
    self._output_queue.put_nowait(None)
except asyncio.QueueFull:
    await asyncio.sleep(0)
    try:
        self._output_queue.put_nowait(None)
    except asyncio.QueueFull:
        _log.warning("_send_flush: sentinel dropped after retry; turn flush will be skipped")
```

`asyncio.sleep(0)` yields one tick — the consumer is the same `_consume_output` coroutine, so unless that coroutine is the one blocked, a single yield doesn't free capacity. End-of-turn flush is silently dropped under load; `ThinkingWidget` never deactivates.

### Fix

In `hermes_cli/tui/services/io.py`, replace the retry block with:

```python
sent = False
for _attempt in range(3):
    try:
        self._output_queue.put_nowait(None)
        sent = True
        break
    except asyncio.QueueFull:
        await asyncio.sleep(0)
if not sent:
    # Drop one queued chunk from the head to make room for the sentinel —
    # turn-end correctness > preserving the oldest queued text.
    try:
        _ = self._output_queue.get_nowait()
        self._output_queue.put_nowait(None)
        _log.warning("_send_flush: dropped 1 chunk to make room for sentinel under load")
    except asyncio.QueueEmpty:
        _log.warning("_send_flush: queue full but empty on retry; sentinel dropped")
```

The head-drop is correct because the sentinel signals end-of-turn; losing the oldest in-flight chunk is preferable to losing the sentinel (which leaves the ThinkingWidget spinning).

### Tests (2)

- `test_flush_output_retries_three_times` — pre-fill queue to maxsize; spy on `put_nowait`; call `_send_flush`; assert `put_nowait` called 3 times before the head-drop branch.
- `test_flush_output_drops_head_when_full` — pre-fill queue with 3 dummy entries; call `_send_flush`; assert one entry was consumed and the sentinel `None` is now in the queue.

---

## SVC3-13 [LOW] `EnvironmentLatencyProbe.tick` soft-over log branch is dead

### Problem

`perf.py:367-381`. `count_threshold_ms = max(budget_ms, 50.0)`. With default `budget_ms=50`, the "soft-over" band (`budget_ms < jitter <= count_threshold_ms`) collapses to an empty interval. The log line "soft-over" never fires in production but appears in tests that override the budget.

### Fix

In `hermes_cli/tui/perf.py`, gate the soft-over branch on `budget_ms < 50.0`:

```python
elif budget_ms < 50.0 and budget_ms < jitter <= count_threshold_ms:
    _log.info("EnvironmentLatencyProbe: interval=%.1fms jitter=%.1fms soft-over", ...)
```

Add a comment immediately above the elif explaining the dead-branch guard.

### Tests (1)

- `test_perf_softover_branch_inactive_at_default_budget` — instantiate `EnvironmentLatencyProbe(budget_ms=50.0)`; tick with jitter = 49 ms (just under budget); assert no `_log.info` call with "soft-over".

---

## SVC3-14 [LOW] `_analyze_complexity_memo` FIFO eviction

### Problem

`workspace_tracker.py:500-505`. `next(iter(_analyze_complexity_memo))` evicts oldest-inserted; hot paths get evicted alongside cold ones.

### Fix

Replace the manual dict with `functools.lru_cache(maxsize=2048)` keyed on `(path_str, st_mtime_ns)`:

1. Convert `_analyze_complexity_memo` from a module-level dict to a `functools.lru_cache`-decorated helper function `_analyze_complexity_cached(path_str: str, mtime_ns: int) -> ComplexityResult`.
2. Update `clear_complexity_memo()` (from SVC3-7) to call `_analyze_complexity_cached.cache_clear()`.

### Tests (1)

- `test_analyze_complexity_lru_eviction_favours_recent_access` — populate the cache with 2048 entries; access entry #0 (makes it MRU); add entry #2049; assert entry #0 is still in the cache (would have been evicted under FIFO).

---

## SVC3-15 [LOW] `desktop_notify._last_fired` sweep guard

### Problem

`desktop_notify.py:65-73`. Spec 19 EXC2-8 made the cutoff sweep run on every insert. For chatty sessions this is O(N) per notify.

### Fix

In `hermes_cli/tui/desktop_notify.py`, gate the cutoff sweep on `len(_last_fired) >= 32`:

```python
if len(_last_fired) >= 32:
    cutoff = now - _DEDUP_WINDOW_S
    for k in [k for k, t in _last_fired.items() if t < cutoff]:
        del _last_fired[k]
```

Keep the hard-cap `_MAX_TRACKED` truncation as a second-line defense.

### Tests (1)

- `test_desktop_notify_sweep_skipped_under_threshold` — add 5 entries; call `notify(...)` with a recorder on `dict.__delitem__`; assert no deletions occurred (sweep was skipped).

---

## SVC3-16 [LOW] `headless_session.OutputJSONLWriter` blocking writes

### Problem

`headless_session.py:32, 46-51`. Synchronous writes on the agent thread; rotation rewrites up to 2000 lines under lock. Slow disks stall the agent every 2000 lines.

### Fix

In `hermes_cli/tui/headless_session.py`:

1. Buffer writes in memory; flush every 64 lines OR every 500 ms (whichever comes first). Track `_buf: list[str]` and `_last_flush: float`.
2. Move rotation to a background thread: when the rotation trigger fires, spawn a `threading.Thread(target=self._rotate_async, daemon=True)`. Protect the rotation under a separate `_rotate_lock`; main path drops new writes onto the next-generation file once rotation begins.

This is a meaningful refactor; gate behind `HERMES_HEADLESS_BUFFERED_OUTPUT=1` initially, with a follow-up spec to make it default after telemetry.

### Tests (1)

- `test_headless_jsonl_buffered_flushes_at_threshold` — write 63 lines; assert no disk write yet; write 64th line; assert one disk write occurred.

---

## SVC3-17 [LOW] `_active_media_count` contract enforcement

### Problem

`app.py:558`. Bare `int`, mutated from the event loop only by contract. Comment says "event-loop only" but no enforcement.

### Fix

In `hermes_cli/tui/app.py`, add an assertion at every mutation site:

```python
def _inc_active_media(self) -> None:
    assert threading.current_thread() is threading.main_thread(), \
        "_active_media_count must only be mutated on the event loop thread"
    self._active_media_count += 1

def _dec_active_media(self) -> None:
    assert threading.current_thread() is threading.main_thread(), \
        "_active_media_count must only be mutated on the event loop thread"
    self._active_media_count = max(0, self._active_media_count - 1)
```

Replace the existing bare `self._active_media_count += 1` / `-= 1` sites with calls to these helpers. Audit the two known mutation sites (`MpvController.stop` and button callbacks) at implementation time; flag any worker-thread mutation as a separate bug.

### Tests (1)

- `test_active_media_mutation_rejects_worker_thread` — call `_inc_active_media` from a `threading.Thread` target; assert `AssertionError` is raised. (Use `pytest.raises(AssertionError)` inside the thread target with result published via a queue.)

---

## SVC3-18 [LOW] `init_sessions` doesn't validate socket path

### Problem

`services/sessions.py:78-89`. `validate_socket_path` is called inside `create_new_session` (L249) but not for the current session at init time. On macOS the unix-socket path cap is 104 chars; a long `--worktree-session-id` causes silent listener bind failure.

### Fix

In `hermes_cli/tui/services/sessions.py`, near the top of `init_sessions`:

```python
try:
    _session_mgr.validate_socket_path(own_session_id)
except ValueError as e:
    _log.warning("init_sessions: socket path validation failed: %s; skipping listener", e)
    if app is not None:
        app._flash_hint("notifications disabled (path too long)", 3.0)
    return  # skip listener construction entirely
```

Place the check BEFORE listener instantiation. Existing listener-construction code continues unchanged for the happy path.

### Tests (1)

- `test_init_sessions_skips_listener_on_long_path` — patch `_session_mgr.validate_socket_path` to raise `ValueError`; call `init_sessions(...)` with a mock app; assert `_flash_hint` was called with the disabled message and the listener was never constructed.

---

## Invariant gates summary

- **IL_LOG_ALIAS-1 (new):** every module that uses `_log.<method>` must bind `_log` at module scope. Exemption: `# il-log-alias-exempt: <reason>` on module first line.
- **ILCFT-1 (widened from Spec 15):** every `*.call_from_thread(...)` call under `hermes_cli/tui/**` must be inside `services/_thread_utils.py` OR carry `# il-cft-exempt: <reason ≥ 8 chars>`. Previously only `@work(thread=True)` bodies were scanned; the widened gate covers listener threads, polling threads, and `media_player.MpvPoller`.
- **ILTIMER-1 (new):** every `set_timer(...)` / `set_interval(...)` call under `hermes_cli/tui/**` must be inside `widgets/_managed_timer_mixin.py`, `HermesApp._track_timer`, a Spec 06 `_register_timer` helper, OR carry `# il-timer-exempt: <reason ≥ 8 chars>`. The exemption tag is used for service teardown handles where the handle is stored on the service for cancellation in `teardown()`.

---

## Implementation order

**Phase 1 (HIGH structural):** SVC3-1 (`_log` alias + IL_LOG_ALIAS-1 gate), SVC3-3 (`_track_timer` helper + ILTIMER-1 gate + 7 service migrations). These two are foundational — every other fix depends on having a working logger and a working timer registry.

**Phase 2 (HIGH discipline):** SVC3-2 (mechanical sweep of 26 call sites + ILCFT-1 widening), SVC3-4 (`SessionIndex` teardown + lock + unmount guard).

**Phase 3 (MED IO/lifecycle):** SVC3-5 (subprocess kill on cancel_all), SVC3-6 (watchdog hygiene), SVC3-10 (notify listener race + UI surface), SVC3-11 (workspace tracker fallback), SVC3-12 (flush retry + head-drop).

**Phase 4 (MED hygiene):** SVC3-7 (complexity memo clear hook), SVC3-8 (OSC driver routing + osc_progress tmux), SVC3-9 (OSC8 tmux gating).

**Phase 5 (LOW):** SVC3-13 (soft-over guard), SVC3-14 (LRU eviction), SVC3-15 (sweep threshold), SVC3-16 (headless buffering, env-gated), SVC3-17 (mutation-thread assertion), SVC3-18 (path validation at init).

---

## Notes on audit line accuracy

Audit line numbers (e.g. `services/sessions.py:224`) reference the audit-v3 working copy at `/home/xush/.hermes/audit-v3-2026-05-14/`. The implementation tree at `hermes_cli/tui/` may have shifted by a few lines since the audit was taken; verify exact line numbers when applying each fix. The categorisation (worker body / callback / etc.) is what matters for the mechanical sweep, not the precise line.
