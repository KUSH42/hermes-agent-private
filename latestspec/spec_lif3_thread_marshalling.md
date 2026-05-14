# Thread Marshalling & Lifecycle V3 (SPEC-LIF3)

**Status:** APPROVED
**Date:** 2026-05-14
**Branch base:** `feat/textual-migration`
**Addresses:** LIF-H1, LIF-H2, LIF-H3, LIF-H4 (HIGH), LIF-M1..M6 (MED)
**Test file:** `tests/tui/test_thread_marshalling_v3.py`
**Estimated tests:** ~18
**Audit:** `/home/xush/.hermes/tui_deep_audit_2026-05-14.md`

---

## Goal

Unify the three parallel timer-tracking systems and the two `call_from_thread` marshalling patterns into a single canonical path, close the LifecycleService teardown bypass, and add main-thread-discipline asserts to the remaining unguarded mutation sites.

---

## LIF3-1 — Add `_svc_lifecycle` to the service teardown loop

### Problem

`hermes_cli/tui/app.py:1134, 1139-1142`. The service teardown loop iterates 12 services but omits `_svc_lifecycle`. The hooks shutdown is called directly at L1134, so `LifecycleService.teardown()` is dead. Any future cleanup added there is silently dropped — exactly the regression class SPEC-LIFE-V2 was written to prevent.

### Fix

Append `"_svc_lifecycle"` to the tuple at L1139 and delete the direct `self.hooks.shutdown()` at L1134. `LifecycleService.teardown()` should call `self.hooks.shutdown()`.

Tests: `test_lifecycle_service_teardown_called_via_loop`, `test_no_direct_hooks_shutdown_in_on_unmount`.

---

## LIF3-2 — `io_boundary._safe_callback` must use `safe_call_from_thread`

### Problem

`hermes_cli/tui/io_boundary.py:230-244`. `_safe_callback` re-raises `RuntimeError` to "surface the programming bug of calling from the event loop" — but the same exception class is what `safe_call_from_thread` (THR2-12) was built to silence on shutdown. Every clean shutdown of an in-flight io worker emits a phantom `_log.exception` trace.

### Fix

Delegate to `safe_call_from_thread(self._app, callback, *args)`. If the "called from event loop" sanity check is still desired, add it as an explicit `threading.current_thread() is threading.main_thread()` assert with a distinct message (separate from shutdown RuntimeError handling).

Tests: `test_io_boundary_safe_callback_no_log_exception_on_shutdown`, `test_io_boundary_safe_callback_main_thread_assert_unaffected_path`.

---

## LIF3-3 — `_do_swap_from_thread` actually call `safe_call_from_thread`

### Problem

`hermes_cli/tui/tool_panel/_footer.py:432-451`. Comment at L435 claims THR2-5 wiring, but code hand-rolls a `RuntimeError + Exception` pair around `app.call_from_thread`. Doc/code drift.

### Fix

```python
def _do_swap_from_thread(self, app, widget) -> None:
    if not getattr(self, "is_mounted", False):
        return
    safe_call_from_thread(app, self._swap_in_real_widget, widget)
    # _slow_worker_active reset happens in _swap_in_real_widget. If shutdown
    # caused safe_call_from_thread to drop, manually reset here.
    if not getattr(app, "_is_running", True):
        self._slow_worker_active = False
```

Tests: `test_footer_swap_uses_safe_call_from_thread`, `test_footer_swap_resets_flag_on_shutdown_drop`.

---

## LIF3-4 — Main-thread asserts on `_app_timers` and `MotionService` mutation

### Problem

`hermes_cli/tui/app.py:1299` (`_track_timer`), `hermes_cli/tui/_timer_handle.py:35,54` (TimerHandle `one_shot`/`interval` factories), `hermes_cli/tui/services/motion.py:104,114` (`MotionService.register`/`unregister`) all mutate shared state without the `threading.current_thread() is threading.main_thread()` assert that `_inc_active_media` has (`app.py:1285`). `_dec_active_media` (`app.py:1292`) must also receive the assert.

### Fix

Add the assert to all 7 sites (`_track_timer`, `one_shot`, `interval`, `register`, `unregister`, `_dec_active_media` — plus document that `_inc_active_media` already has it). Pattern:

```python
assert threading.current_thread() is threading.main_thread(), \
    "_track_timer must be called from the event loop thread"
```

Document the discipline once in each module's docstring.

Tests: `test_track_timer_asserts_main_thread`, `test_motion_register_asserts_main_thread`, `test_timer_handle_factory_asserts_main_thread`.

---

## LIF3-5 (MED) — `_track_timer` delegates to `TimerHandle.one_shot`

`hermes_cli/tui/app.py:1299-1308`. Naturally-firing one-shots are never removed from `_app_timers` after they fire. `TimerHandle.one_shot` (`_timer_handle.py:35`) already self-deregisters; use it.

```python
def _track_timer(self, delay, callback, *, name=None):
    handle = TimerHandle.one_shot(self, delay, callback, name=name or "tracked")
    return handle._timer  # preserve API shape
```

Tests: `test_track_timer_self_deregisters_on_fire`.

---

## LIF3-6 (MED) — `BashService.teardown` exists; remove direct `kill()` call

`hermes_cli/tui/app.py:1137`. Add `def teardown(self): self.kill()` to `BashService`. Delete the direct call at L1137. The ordering rationale (kill before downstream services that watch bash state) must be re-established by placing `_svc_bash` earlier in the teardown tuple.

Tests: `test_bash_service_teardown_kills`, `test_bash_kill_runs_before_dependent_services`.

---

## LIF3-7 (MED) — Watcher delegators guard `_unmounting`

`hermes_cli/tui/app.py:2516+` (watcher delegator section). Add a `_unmounting` short-circuit helper:

```python
def _w(self, fn, *args):
    if self._unmounting:
        return
    fn(*args)
```

Or inline `if self._unmounting: return` at the top of each watch_* delegator. Test: spin up app, set `_unmounting=True`, fire each reactive watcher, assert no AttributeError.

Tests: `test_watcher_delegators_noop_when_unmounting`.

---

## LIF3-8 (MED) — Wire or delete `TextualClipboardService`

`hermes_cli/tui/services/clipboard.py:110-121`. The class exists but is **not wired**: it is not instantiated in `app.py.__init__`, not present in the teardown tuple, and uses raw `app.call_from_thread` (not `safe_call_from_thread`). Decision: prefer wiring it via `app.py.__init__` to replace ad-hoc `has_clipboard_image()` probes elsewhere; update to `safe_call_from_thread`; add to teardown tuple. If product owner declines, delete the file.

Tests (if wired): `test_clipboard_service_instantiated`, `test_clipboard_service_in_teardown_tuple`, `test_clipboard_service_uses_safe_call_from_thread`.

---

## LIF3-9 (MED) — `_app_timers` cleanup with `list(...) + clear()` not `while pop()`

`hermes_cli/tui/app.py:1161-1166`. Switch to:

```python
timers = list(self._app_timers)
self._app_timers.clear()
for t in timers:
    try:
        t.stop()
    except Exception:  # il-ex-1-swallow: timer already stopped during shutdown
        _log.debug("timer stop during cleanup raised", exc_info=True)
```

Eliminates the `TimerHandle.stop()` → `list.remove(ValueError)` swallow path.

Tests: `test_app_timers_cleanup_no_value_error_swallow`.

---

## LIF3-10 (MED) — `LIF-M4` watcher AttributeError regression test

Add a smoke test: app boot → `agent_running=True` → simulate Ctrl-C → no AttributeError logged from any `watch_*` method during teardown. This is a regression test for TAUD-2; failure here means LIF3-7 is incomplete.

---

## Convergence

After landing:
- `ILCFT-1` invariant gate scope expands to cover `tool_panel/_footer.py`.
- New invariant `ILTHRMAIN-1`: AST sweep asserting every mutation site of `_app_timers`, `MotionService._active`, `_active_media_count` has the main-thread assert.

Stop criterion: ≤1 MED remaining across the lifecycle surface; 0 HIGH.
