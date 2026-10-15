# RX4 — Agent-State Lifecycle Hook Registry

**Date:** 2026-04-22
**Status:** IMPLEMENTED
**Parent:** `/home/xush/.hermes/2026-04-22-tui-redesign-v2.md` (RX strategic additions)
**Relationship to R4:** `AgentLifecycleHooks` lives at `hermes_cli/tui/services/lifecycle_hooks.py`. Instantiated as `self.hooks` on `HermesApp` before R4 services. Other services register their own callbacks via `owner=self`.
**Non-goal:** not changing *when* agent-state transitions occur, not redesigning reactive state shape, not replacing Textual's reactive machinery.

---

## 1. Problem

Every audit pass catches another "forgot to reset X when Y happened" bug. Six concrete recent examples:

| Ref | Bug |
|---|---|
| full2 **E3** | `osc_progress_end()` not called on agent interrupt — terminal progress indicator stuck until next turn. |
| full2 **D1** | `status_output_dropped` chip not cleared on new turn start — only cleared when next agent start fires `watch_agent_running(True)`. Chip lingers across idle period. |
| full2 **D2** | `context_pct` shows stale value after `/compact` completes — reset lives inside `watch_status_compaction_progress(0.0)` but that branch missed the path where the compaction finishes via streaming completion rather than progress-to-zero. |
| full **A4** | Input placeholder not restored when agent finishes with error — error path in `watch_agent_running(False)` overwrote placeholder with error snippet but never restored the idle placeholder when the error was cleared. |
| full **E1** | `status_error` persists indefinitely with no auto-clear — the 10s timer works if nothing else happens, but a new turn starting while the timer is live leaves stale error text in multiple places. |
| full **A4, E1, D1, D2, E3** (pattern) | All cleanup-on-transition logic lives inline inside `watch_agent_running`, `watch_status_compaction_progress`, `watch_status_error`, `_consume_output` edge cases. Each watcher is 100–200 lines. Each bug is "the cleanup branch for case N forgot about side-effect M". |

**Pattern diagnosis.** There is no registry of *"on transition Z, reset these N things"*. Cleanup is open-coded in whichever watcher happens to observe the transition. New side effects accumulate next to existing branches without an enforced checklist. `watch_agent_running` in `app.py` was already 175 lines and growing.

**Cost.** Each additional reactive demands another cleanup branch in the right watcher. Authors routinely miss branches because the correct watcher isn't obvious. Reviewers can't enforce completeness — there's no list.

---

## 2. Goal

Introduce a small service — `AgentLifecycleHooks` — that lets cleanup logic register itself *against the transition it cares about*, instead of hiding inside whichever reactive watcher happens to observe the state flip. One canonical entry point for firing each transition; ordered, error-isolated callbacks; owner-scoped auto-deregistration.

This is **not** a replacement for reactives. Reactives continue to drive rendering. Hooks drive *cleanup*.

---

## 3. Current-state enumeration

### 3.1 Reactives on `HermesApp` (from `app.py` lines 310–396)

Behavioral / lifecycle reactives whose transitions trigger cleanup today:

| Reactive | Type | Transition that triggers cleanup |
|---|---|---|
| `agent_running` | bool | True→False (turn end); False→True (turn start) |
| `command_running` | bool | True→False (slash command done) |
| `voice_mode` | bool | True→False (voice mode exit) |
| `voice_recording` | bool | True→False (stop REC) |
| `status_error` | str | "" → non-empty (error start); non-empty → "" (auto-clear or manual Esc) |
| `status_compaction_progress` | float | >0 → 0.0 (compaction done) |
| `status_output_dropped` | bool | True → False (drop cleared) |
| `compact` | bool | density toggle |
| `browse_mode` | bool | enter/exit browse |
| `attached_images` | list | clear on submit |
| `clarify_state` / `approval_state` / `sudo_state` / `secret_state` / `undo_state` | state | None→payload (prompt) / payload→None (resolved or cancelled) |
| `context_pct` | float | 1.0 → 0.0 (post-compact) |
| `spinner_label` / `status_active_file` | str | non-empty → "" (turn end) |

### 3.2 Non-reactive turn-scoped bookkeeping reset in `watch_agent_running`

These are *instance attributes* (not reactives) that also get reset on transitions today:

- `_response_metrics_active`, `_response_wall_start_time`, `_response_segment_start_time`, `_response_token_window`
- `_turn_tool_calls`, `_agent_stack`, `_turn_start_monotonic`, `_current_turn_tool_count`
- `_turn_start_time`, `_active_streaming_blocks`
- `_auto_title_done` guard, `_compaction_warned`, `_compaction_warn_99`
- `_pending_gen_queue`, `_pending_edit_snapshots`
- `_flash_hint_expires` (implicit — `_flash_hint` interacts with HintBar clear logic)
- `_response_engine._pending` / `_partial` (stolen across message-panel boundaries)

### 3.3 Side-effect calls embedded in transition handlers

`watch_agent_running(False)` before RX4 invoked 17+ side effects in source-line order. After phases a–c, the watcher retains only rendering state (nameplate, drawille, chevron, hints, OutputPanel flush) and calls `hooks.fire(...)` for cleanup.

---

## 4. Transition taxonomy

Canonical transitions, **named by intent not by reactive**:

| Transition | When fired | Firing point |
|---|---|---|
| `on_turn_start` | Just after `agent_running` flips False → True | `watch_agent_running(True)` in `app.py` |
| `on_turn_end_success` | Agent stops with no error; `agent_running` True → False | `watch_agent_running(False)` in `app.py` |
| `on_turn_end_error` | Agent stops with error set | `watch_agent_running(False)` in `app.py` |
| `on_turn_end_any` | Always on turn end regardless of outcome | `watch_agent_running(False)` in `app.py` — fires first, then success/error |
| `on_interrupt` | User pressed ESC, ctrl+shift+c, or submitted while agent running | `watch_agent_running(False)` when `_interrupt_source` is set |
| `on_compact_start` | `/compact` slash command dispatched | Not yet wired |
| `on_compact_complete` | Compaction finishes (progress → 0 *or* stream completion) | `WatchersService.on_status_compaction_progress(0.0)` |
| `on_session_switch` | User switches to a background session | `SessionsService.switch_to_session()` — fires **before** `app.exit()` |
| `on_session_resume` | Session loads from saved state on startup or resume | `app.handle_session_resume()` — fires at end of method |
| `on_streaming_start` | First token of agent response | `IOService.consume_output` (first non-None chunk) |
| `on_streaming_end` | Last token of an assistant message | `IOService.consume_output` (None sentinel flush) |
| `on_error_set` | `status_error` "" → non-empty | `WatchersService.on_status_error` |
| `on_error_clear` | `status_error` non-empty → "" | `WatchersService.on_status_error` |
| `on_overlay_open` / `on_overlay_close` | Deferred to R3 overlay consolidation | — |

### 4.1 Mapping current cleanups to transitions

| Current branch | New transition | Callback name |
|---|---|---|
| `watch_agent_running(False)` → `status_output_dropped = False` | `on_turn_end_any` | `clear_output_dropped_flag` |
| `watch_agent_running(False)` → `spinner_label = ""` | `on_turn_end_any` | `clear_spinner_label` |
| `watch_agent_running(False)` → `status_active_file = ""` | `on_turn_end_any` | `clear_active_file` |
| `watch_agent_running(False)` → response metrics reset | `on_turn_end_any` | `reset_response_metrics` |
| `watch_agent_running(False)` → `_osc_progress_update(False)` | `on_turn_end_any` + `on_interrupt` | `osc_progress_end` |
| `watch_agent_running(False)` → chevron `--phase-done` + 400 ms clear | `on_turn_end_success` | `chevron_done_pulse` |
| `watch_agent_running(False)` → placeholder restore | `on_turn_end_any` (late priority) | `restore_input_placeholder` |
| `watch_agent_running(False)` → `_active_streaming_blocks.clear()` | `on_turn_end_any` | `clear_streaming_blocks` |
| `watch_agent_running(False)` → `_pending_gen_queue` drain | `on_turn_end_any` | `drain_gen_queue` |
| `watch_agent_running(False)` → `_maybe_notify()` | `on_turn_end_any` | `desktop_notify` |
| `watch_agent_running(False)` → `_try_auto_title()` | `on_turn_end_success` | `auto_title_first_turn` |
| `watch_agent_running(True)` → `_turn_tool_calls = {}` + `_agent_stack = []` | `on_turn_start` | `reset_turn_state` (folded) |
| `watch_agent_running(True)` → `_dismiss_all_info_overlays()` | `on_turn_start` | `dismiss_info_overlays` |
| `watch_agent_running(True)` → `_osc_progress_update(True)` | `on_turn_start` | `osc_progress_start` |
| `watch_status_compaction_progress(0.0)` → `context_pct = 0.0` + flags | `on_compact_complete` | `reset_compaction_warn_flags` |
| `watch_status_error("")` → cancel 10 s timer | `on_error_clear` | `cancel_status_error_timer` |
| `watch_status_error(non-empty)` → schedule timer | `on_error_set` | `schedule_status_error_autoclear` |
| session switch → release blocking queues, interrupt agent | `on_session_switch` | `session_switch_cleanup` |
| session resume → cancel error timer, clear status_error | `on_session_resume` | `session_resume_reset` |

After full migration, **`watch_agent_running` is ~130 lines**: retains rendering state (drawille signal, chevron, hints, OutputPanel flush, nameplate, undo safety guard, input widget state, new MessagePanel creation with stolen-pending logic) + `hooks.fire(...)` calls. The rendering/engine mechanics are legitimately not extractable to hooks.

---

## 5. `AgentLifecycleHooks` service

### 5.1 Shape

Pure Python class, no Textual imports. Lives at `hermes_cli/tui/services/lifecycle_hooks.py`. Module docstring enumerates all transition names and priority ranges — single source of truth for contributors.

- Constructor takes an optional `app` reference for `call_later` / `set_timer` access.
- State: `dict[str, list[_Registration]]` sorted by `(priority, reg_order)`.
- No reactive dependency — hooks are *fired* by code that already observes the transition.

### 5.2 API

```python
register(transition, callback, *, owner=None, priority=100, name=None) -> RegistrationHandle
unregister(handle) -> None
unregister_owner(owner) -> None
fire(transition, **ctx) -> None
drain_deferred() -> None          # called from app.on_mount()
shutdown() -> None                 # called from app.on_unmount()
snapshot() -> dict[str, list[str]] # debug introspection
```

- `register`: Uses `weakref.WeakMethod` for bound methods. Owner GC → silent prune on next `fire`.
- `fire`: Snapshots registration list at entry (mutations during fire don't affect current fire). Exceptions caught+logged per callback. `SystemExit`/`KeyboardInterrupt` propagate.
- `fire` before `app.is_running`: defers to `_deferred` deque; drained by `drain_deferred()` from `on_mount`.
- `shutdown`: sets `_shutdown` flag, clears all registrations. Early-exits on subsequent `fire`.

### 5.3 Ownership model

- Each service / widget / mixin that registers a callback passes `owner=self`.
- `on_unmount` calls `hooks.unregister_owner(self)`.
- Register in `on_mount`, not `__init__`, so unmount reliably clears registrations.
- App itself uses `_register_lifecycle_hooks()` called from `on_mount`.

### 5.4 Firing points (as wired in phases a–c)

```
watch_agent_running(True)       → hooks.fire("on_turn_start")
watch_agent_running(False)      → hooks.fire("on_turn_end_any")
                                   hooks.fire("on_turn_end_success") or ("on_turn_end_error")
                                   hooks.fire("on_interrupt", source=_interrupt_source)  # if set
WatchersService.on_status_compaction_progress(0.0) → hooks.fire("on_compact_complete")
WatchersService.on_status_error("...")  → hooks.fire("on_error_set", error=value)
WatchersService.on_status_error("")    → hooks.fire("on_error_clear")
IOService.consume_output (first chunk) → hooks.fire("on_streaming_start")
IOService.consume_output (None flush)  → hooks.fire("on_streaming_end")
SessionsService.switch_to_session()    → hooks.fire("on_session_switch", target_id=session_id)
app.handle_session_resume()            → hooks.fire("on_session_resume", session_id=..., turn_count=...)
```

### 5.5 Interrupt detection

`on_interrupt` requires an explicit signal beyond `agent_running` False:

- **ESC path** (`services/keys.py:dispatch_key`): sets `self.app._interrupt_source = "esc"` immediately before `cli.agent.interrupt()`.
- **ctrl+shift+c path** (`services/keys.py:dispatch_key`): sets `self.app._interrupt_source = "ctrl+shift+c"` before `cli.agent.interrupt()`.
- **Resubmit path** (`services/keys.py:dispatch_input_submitted`): sets `self.app._interrupt_source = "resubmit"` before `cli.agent.interrupt()`.
- `watch_agent_running(False)` reads and clears `_interrupt_source`; fires `on_interrupt` if set.

**Critical:** the `_interrupt_source` assignment must precede `agent.interrupt()` in source order within each branch. Tests in `test_lifecycle_hooks_phase_c.py` assert this via source inspection.

---

## 6. Interaction with Textual reactives

**Hooks do NOT replace reactives.** The division of labour is:

- **Reactive watcher:** (a) updates rendering state (`.display`, CSS classes, widget properties), (b) at the end, calls `hooks.fire(...)` for the transition the watcher represents.
- **Hook callback:** performs *cleanup* — clearing instance attributes, resetting timers, emitting OSC sequences, notifying external subsystems.

The test is: *does this action affect what the user sees right now, or is it housekeeping?* Rendering stays in the watcher. Housekeeping moves to hooks.

---

## 7. Integration with R4 (services refactor)

**Done.** `AgentLifecycleHooks` lives at `hermes_cli/tui/services/lifecycle_hooks.py`. Instantiated as `self.hooks` on `HermesApp.__init__` before all R4 services. Registered callbacks use `owner=self` on the App; `app.on_unmount` calls `hooks.shutdown()`.

Service init order in `__init__` (load-bearing):
```python
self.hooks (RX4)  ← first, before R4 services
self._svc_theme → _svc_spinner → _svc_io → _svc_tools → _svc_browse
→ _svc_sessions → _svc_context → _svc_commands → _svc_bash
→ _svc_watchers → _svc_keys
```

---

## 8. Integration with RX1 (FeedbackService)

RX1's `FeedbackService` is the correct owner of hint-flash lifecycle. Hook callbacks that need to flash hints call `self.feedback.flash(...)` or `self._flash_hint(...)` — not a raw hint assignment. The `expires_on` extension described in the original spec draft is not yet implemented; RX1 currently manages its own timer cancellation via `on_agent_idle()`.

---

## 9. Registered callbacks (Phase a + b + c snapshot)

```
on_turn_start:
  priority 10:  osc_progress_start
  priority 50:  dismiss_info_overlays
  priority 100: reset_turn_state

on_turn_end_any:
  priority 10:  osc_progress_end, desktop_notify
  priority 100: clear_output_dropped_flag, clear_spinner_label, clear_active_file,
                reset_response_metrics, clear_streaming_blocks, drain_gen_queue
  priority 900: restore_input_placeholder

on_turn_end_success:
  priority 100: auto_title_first_turn
  priority 500: chevron_done_pulse

on_interrupt:
  priority 10:  osc_progress_end_interrupt

on_compact_complete:
  priority 100: reset_compaction_warn_flags

on_error_set:
  priority 100: schedule_status_error_autoclear

on_error_clear:
  priority 100: cancel_status_error_timer

on_session_switch:
  priority 100: session_switch_cleanup

on_session_resume:
  priority 100: session_resume_reset
```

Verifiable at runtime via `F12` → `action_debug_hooks_snapshot` (logs to Textual log + flashes hint). Also via `app.hooks.snapshot()` in tests.

---

## 10. Test targets

```
tests/tui/services/test_lifecycle_hooks.py         # 19 — core registry behavior
tests/tui/services/test_lifecycle_hooks_phase_b.py # 33 — Phase b: compaction/error/streaming
tests/tui/services/test_lifecycle_hooks_phase_c.py # 28 — Phase c: interrupt source, session hooks
```

**Never run `tests/tui/` in full.** Run only these three files for RX4 work.

---

## 11. Migration phases

### Phase a — Scaffold + `on_turn_start` / `on_turn_end_*` ✅ DONE

- Landed `AgentLifecycleHooks` service + 19 core tests.
- Wired `hooks.fire` into `watch_agent_running(True/False)`.
- Migrated 9 turn-end callbacks + 3 turn-start callbacks.

### Phase b — Compaction + error + streaming ✅ DONE

- Migrated `on_compact_complete`, `on_error_set/clear`, `on_streaming_start/end`.
- D2 fix: `IOService.consume_output` zeros `status_compaction_progress` at stream end.
- 33 tests in `test_lifecycle_hooks_phase_b.py`.

### Phase c — Interrupt + session switch / resume ✅ DONE

- Wired `_interrupt_source` at all 3 interrupt call sites in `services/keys.py`.
- Wired `on_session_switch` from `SessionsService.switch_to_session()` (fires before `app.exit()`).
- Wired `on_session_resume` from `app.handle_session_resume()`.
- Registered `session_switch_cleanup` (releases blocking queues, interrupts agent if running).
- Registered `session_resume_reset` (cancels error timer, clears `status_error`).
- Added `dismiss_info_overlays` hook (was missing from Phase a — still inline; corrected).
- Added F12 debug binding → `action_debug_hooks_snapshot`.
- 27 tests in `test_lifecycle_hooks_phase_c.py`.

**Phase c acceptance:** E3 fix verified (osc_progress_end fires on interrupt); session switch releases queues so agent threads don't hang on `execvp`; `dismiss_info_overlays` no longer inline.

### Phase d — Enforce ✅ DONE

- Add AST-based pytest guard in `tests/tui/services/test_lifecycle_hooks_phase_c.py` (already has
  `test_watch_agent_running_no_inline_reactive_cleanups` and
  `test_watchers_service_no_deep_inline_cleanup` as the Phase d enforcement stubs).
- Snapshot test: assert `app.hooks.snapshot()` for a fully-mounted app matches the §9 table. Changes to the snapshot require spec update — provides a reviewable, change-detecting artifact.
- Update TUI skill doc with lifecycle-hook registration pattern and cross-ref this spec.

**Phase d targets (corrected from original spec):**
- AST guard checks `hermes_cli/tui/app.py` and `hermes_cli/tui/services/watchers.py` — NOT `_app_watchers.py` (deleted in R4).
- Watcher line-count enforcement: `watch_agent_running` retains ~130 lines of legitimate rendering/engine mechanics (stolen-pending logic alone is ~30 lines). Enforcement targets the **specific banned patterns** (reactive cleanups that belong in hooks), not raw line count.
- Snapshot test: extend `test_lifecycle_hooks_phase_c.py::TestPhaseD.test_registered_transitions_documented`.

---

## 12. Gotchas

**Reactive watchers fire during `_initialize_reactive`.** `hooks.fire` checks `app.is_running`. If False, enqueues to `_deferred`; `drain_deferred()` fires on `on_mount`.

**`call_later` has no delay parameter.** For timed callbacks (chevron 400 ms pulse), use `app.set_timer(delay, callback)` from inside the hook callback.

**Unmounted widget callbacks.** `hooks.fire` catches exceptions per-callback. Individual callbacks still need DOM-access guards (`NoMatches` etc.) since `is_running` True does not guarantee a specific widget is mounted.

**Firing-order sensitivity.** Priorities encode the invariants:
- 10 — terminal state (OSC, notify scheduling). Must run before visual chrome.
- 50 — buffer flush.
- 100 — default / generic cleanups.
- 500 — visual chrome (chevron pulses).
- 900 — input refocus / placeholder restore (runs last).

**Nested fires.** `fire` snapshots the registration list at entry — mid-fire register/unregister is safe. A callback can call `fire` for a different transition; that inner fire also snapshots.

**Weak references to bound methods.** Use `weakref.WeakMethod` not `weakref.ref` for bound methods — plain `ref` on a bound method dies immediately (temporary object).

**Reactive watcher during shutdown.** On app quit, reactives may flip. `HermesApp.on_unmount` calls `hooks.shutdown()` first; subsequent `fire` is a no-op.

**`_interrupt_source` assignment order.** Must be assigned BEFORE `cli.agent.interrupt()` in each branch. Source inspection tests in phase c enforce this. The flag is read and cleared by `watch_agent_running(False)` — never leave it set.

**Do not set the reactive that owns the transition.** A callback on `on_turn_end_any` that sets `agent_running = True` re-enters immediately. Callbacks must not set the reactive whose transition they're responding to.

**`session_switch_cleanup` fires before `app.exit()`.** Callbacks run on the event loop with the current app state fully accessible. After `exit()` the process is replaced via `os.execvp` — state modifications after `app.exit()` are lost.

**`on_session_resume` is plumbing ahead of its consumers.** The `session_resume_reset` callback only clears error state. The hook is wired correctly and ready for `SessionsService` or other services to register additional per-session cleanup when they gain their own `on_mount`/`on_unmount`.

---

## 13. Risks

- **Ordering regressions.** Mitigated by explicit priority per callback + snapshot test that records expected order for `on_turn_end_any`.
- **Hidden side effects in callbacks.** Some callbacks inspect other reactives (`if self.status_error: ...`). Documented in skill: callbacks read app state, not just `ctx`.
- **Test churn.** Tests patching `watch_agent_running` directly needed ~30 updates in Phase a (expected and planned).
- **Debug surface.** `hooks.snapshot()` exposed via `F12` binding → `action_debug_hooks_snapshot`. Logs to Textual log + flashes hint bar.
- **Over-registration.** Guidance in skill: each callback should own a *coherent piece of cleanup*, not a single attribute assignment unless thematically isolated.
- **Reactive deadlocks.** Callbacks must not set the reactive that owns their transition. Guard assertion recommended in debug builds.

---

## 14. Non-goals

- **Not changing when transitions occur.** Agent-state semantics unchanged.
- **Not redesigning reactive state shape.** `agent_running`, `status_error`, etc. remain Textual reactives.
- **Not adding a visual debug inspector.** `hooks.snapshot()` returns a dict; overlay visualization is a follow-up.
- **Not replacing `FeedbackService`.** RX4 provides the primitive RX1 consumes.
- **Not touching overlay open/close semantics.** `on_overlay_open/close` deferred to R3 Phase D.
- **Not changing `os.execvp` session-switch contract.** `on_session_switch` fires; the execvp itself is unchanged.

---

## 15. Worked example — OSC progress end on interrupt (full2 E3 — FIXED)

**Before RX4:**
User pressed ESC → `_app_key_handler` interrupted the agent → `watch_agent_running(False)` ran → `_osc_progress_update(False)` fired at line ~30 of the branch — BUT a pending tool result flushed during `flush_live()` called `_osc_progress_update(True)` from the tool-rendering mixin *after* the watcher completed. OSC progress stuck ON.

**After RX4:**
- `IOService` registers `osc_progress_end` at priority 10 on both `on_turn_end_any` and `on_interrupt`.
- ESC path in `services/keys.py` sets `app._interrupt_source = "esc"` before `agent.interrupt()`.
- `watch_agent_running(False)` fires `on_turn_end_any` (→ `osc_progress_end`) then `on_interrupt` (→ `osc_progress_end_interrupt`). Both run after `flush_live()` — the problematic re-entry is now a no-op because `agent_running` is already False when `close_streaming_tool_block` fires (guard added in Phase b).

---

## 16. Documentation deliverables

- ✅ `~/.claude/skills/tui-development/SKILL.md` — Lifecycle Hooks section added.
- ✅ `hermes_cli/tui/services/lifecycle_hooks.py` module docstring — enumerates all transitions and priority ranges.
- Phase d: snapshot test as living documentation of registered callbacks.
- Phase d: update TUI skill with Phase d enforcement patterns.

---

## 17. Open questions (carried forward)

1. **`expires_on` for FeedbackService.** RX1 spec §8 documents `flash(..., expires_on=[transition])`. Not yet implemented — RX1 manages its own timer cancellation via `on_agent_idle()`. Implement when a concrete flash-on-turn-end use case arises.
2. **`on_command_start` / `on_command_end` for slash commands.** Currently not covered. Recommendation: separate transitions; share callbacks via `owner` if cleanup is shared.
3. **`on_compact_start`.** Defined in taxonomy but not wired. Wire when a caller needs pre-compaction cleanup.
4. **Async callbacks.** Require sync callbacks; async work posts a worker from inside the sync callback. No change.
