# Workspace tracker → services/watchers migration Spec

**Status:** APPROVED
**Date:** 2026-05-16
**Branch base:** `feat/textual-migration`
**Addresses:** TUI audit T5; app+widgets H1, M1, M2
**Test file:** `tests/tui/test_workspace_service_migration.py`
**Estimated tests:** 9

---

## Summary

`hermes_cli/tui/app.py:1284-1317` `_init_workspace_tracker` is a `@work(thread=True)` worker that constructs `WorkspaceTracker` + `GitPoller` and mutates app attrs from the loop side via `_set_workspace_tracker`. Comment APP-M1 (line 1278) admits this belongs in `services/watchers.py`. The migration is the first concrete step of the `_app_*` mixin-split flagged at app.py:2343-2362. This spec moves the worker + 7 helper methods + 5 state fields (`_workspace_tracker`, `_git_poller`, `_git_poll_h`, `_git_poll_in_flight`, `_git_poll_retrigger`) into the existing `WatchersService`, leaving `HermesApp` thinner and the worker testable in isolation. `_last_git_snapshot` remains on HermesApp (consumed by `on_workspace_updated`).

This is a **single-subsystem migration** (touches `app.py` + `services/watchers.py` + `services/workspace.py` only). No behavior change visible to users.

---

## WS-1 — Move `_init_workspace_tracker` worker into `WatchersService`

### Problem
`hermes_cli/tui/app.py:1284-1317`. Worker body creates `WorkspaceTracker` and `GitPoller`, then assigns `self._workspace_tracker` and `self._git_poller`. State + worker logic mixed into the god object. `_set_workspace_tracker` (line 1381) also writes `app._last_git_snapshot` as a side-effect — the migration plan must preserve this write-back.

### Fix
1. Add `WatchersService.start_workspace_tracker(app)` returning the configured tracker. Move the constructor body verbatim.
2. Store `tracker` and `poller` on the service: `self._workspace_tracker`, `self._git_poller`.
3. The worker body already uses lazy-import aliases: `from hermes_cli.tui.services._thread_utils import safe_call_from_thread as _scft` (happy path, line 1301) and `as _scft2` (fallback path, line 1311). Move the worker body verbatim — no rename required. After the move, `self` in the worker body refers to the service instance. Rewrite `_scft(self, self._set_workspace_tracker, tracker, poller)` → `_scft(self.app, self.app._set_workspace_tracker, tracker, poller)`. In the fallback path rewrite all `_scft2` calls: `_scft2(self, self._set_workspace_tracker, fallback, ...)` → `_scft2(self.app, self.app._set_workspace_tracker, fallback, ...)` and `_scft2(self, self._flash_hint, ...)` → `_scft2(self.app, self.app._flash_hint, ...)`. (`_flash_hint` stays on `HermesApp`; accessing it as `self._flash_hint` on the service would raise `AttributeError`.)
4. `_init_workspace_tracker` carries `@work(thread=True)` (line 1283). It is invoked at `app.py:1033` inside `on_mount` as `self._init_workspace_tracker()` — Textual's `@work` machinery spawns the background thread automatically on that call. After moving the body into `WatchersService.start_workspace_tracker()`, delete `_init_workspace_tracker` from `app.py` entirely (both the `@work` decorator and the method). Replace the call at line 1033 with `self.run_worker(lambda: self._svc_watchers.start_workspace_tracker(), thread=True)` — `run_worker` is the equivalent non-decorator API and preserves the same background-thread semantics.
5. Update the APP-M1 comment at line 1278: explain that the write-back path still uses `_set_workspace_tracker` on HermesApp (the blocker was worker→app attribute mutation; the service now owns the worker thread but still calls `_set_workspace_tracker` on the event loop via `safe_call_from_thread`). Add this APP-M1 comment update to WS-5 as well.

### Tests
- `test_start_workspace_tracker_creates_tracker` — patch `WorkspaceTracker`; assert called with cwd.
- `test_start_workspace_tracker_calls_set_workspace_tracker` — patch `hermes_cli.tui.services._thread_utils.safe_call_from_thread`; assert it is called with `app`, `app._set_workspace_tracker`, tracker, and poller instances (the alias `_scft` is a lazy import inside the worker body; patching at the source module is correct).
- `test_worker_exception_logged` — force `WorkspaceTracker` raise; assert `_log.exception` called.

---

## WS-2 — Migrate workspace methods to service

### Problem
The following workspace methods currently live on `HermesApp`. Actual method inventory (verified by grep):

| Method | Line | Notes |
|--------|------|-------|
| `_set_workspace_tracker` | 1381 | Writes `_workspace_tracker`, `_git_poller`, `_last_git_snapshot`. Called from worker via `safe_call_from_thread`. |
| `_trigger_git_poll` | 1399 | Guards in-flight flag, fires `_run_git_poll`. |
| `_run_git_poll` | 1410 | `@work(thread=True, group="git-poll")` — posts `WorkspaceUpdated`. |
| `_workspace_polling_desired` | 1425 | Reads overlay visibility + `agent_running`. |
| `_sync_workspace_polling_state` | 1436 | Starts/stops `_git_poll_h` interval timer. |
| `_analyze_complexity` | 1447 | `@work(thread=True, group="complexity")` — calls `analyze_complexity`, then `_scft` to update tracker + overlay. |
| `_refresh_workspace_overlay` | 1459 | Event-loop-side: refreshes `WorkspaceOverlay` if visible. |
| `on_workspace_updated` | 1471 | Message handler (79 lines): updates `_last_git_snapshot`, calls `tracker.apply_snapshot`, refreshes overlay, fires hint, handles retrigger. |
| `action_toggle_workspace` | 1535 | Action binding — show/hide `WorkspaceOverlay`. |

**Decision on `on_workspace_updated`:** Message handlers dispatch to the widget that *received* the message; `WorkspaceUpdated` is posted to the app via `self.post_message(...)` in `_run_git_poll`. Moving the handler to `WatchersService` requires either (a) the service subscribing as a message receiver or (b) routing through the app. This is a separate routing concern — **`on_workspace_updated` stays on `HermesApp`** for this spec. Its internal calls to `_refresh_workspace_overlay` and `_trigger_git_poll` will forward to the service after those methods move.

**Decision on `action_toggle_workspace`:** Bound by name in BINDINGS. Stays on HermesApp as a thin shim that delegates to the service. No separate shim infrastructure — a one-line body `self._svc_watchers.toggle_workspace()` is sufficient.

### Fix
Move to `WatchersService` (no shim on `HermesApp` — `_trigger_git_poll` is not a BINDINGS action and has no external callers outside the class; after the move all call sites are on `self` (in the service) or `self._svc_watchers._trigger_git_poll()` in `on_workspace_updated` and any remaining app-level callers):
- `_set_workspace_tracker` (line 1381)
- `_trigger_git_poll` (line 1399)
- `_workspace_polling_desired` (line 1425)
- `_sync_workspace_polling_state` (line 1436)
- `_refresh_workspace_overlay` (line 1459)

**Worker pattern — `_run_git_poll` and `_analyze_complexity`:** `WatchersService` extends `AppService`, a plain Python class (not `DOMNode`). Textual's `@work` decorator asserts `isinstance(self, DOMNode)` at call time; using `@work` on a service method crashes. These two methods **cannot** be moved verbatim.

Correct pattern:
- `HermesApp` keeps thin `@work` stubs:
  ```python
  @work(thread=True, group="git-poll")
  def _run_git_poll(self) -> None:
      self._svc_watchers._run_git_poll_body()

  @work(thread=True, group="complexity")
  def _analyze_complexity(self, path: str) -> None:
      self._svc_watchers._analyze_complexity_body(path)
  ```
- `WatchersService` receives the renamed body methods `_run_git_poll_body` and `_analyze_complexity_body` (verbatim body, no `@work` decorator). The rename distinguishes service body from app stub.
- `_trigger_git_poll` (already moving to service) calls `self.app._run_git_poll()` (the app stub) so the `@work` group and thread semantics are preserved unchanged.

**`_sync_workspace_polling_state` — App-only API rewrite:** `set_interval` is an `App`-only method. After move to `WatchersService`, rewrite `self.set_interval(...)` → `self.app.set_interval(...)`.

**`_workspace_polling_desired` — App-only reads rewrite:** After move to `WatchersService`, rewrite `self.query_one(WorkspaceOverlay)` → `self.app.query_one(WorkspaceOverlay)` and `self.agent_running` → `self.app.agent_running`.

Keep on `HermesApp` with delegation:
- `on_workspace_updated` (line 1471) — stays as message handler; update internal calls to forward to service.
- `action_toggle_workspace` (line 1535) — thin shim: `self._svc_watchers.toggle_workspace()`.

No shim infrastructure beyond `action_toggle_workspace` is needed. No `action_refresh_workspace` method exists; do not create one.

**`WatchersService.toggle_workspace()` body:** The full body of the existing `action_toggle_workspace` (lines 1535-1554) moves verbatim into the service method. Specifically:
- Query `WorkspaceOverlay` from `self.app` via `self.app.query_one(WorkspaceOverlay)`. The `NoMatches` guard (`except NoMatches: return`) is a best-effort DOM query — annotate with `# il-ex-1-exempt: best-effort DOM query; widget may not be mounted`.
- All reads of `self._focus_blocking_overlay_visible()`, `self._dismiss_all_info_overlays()`, `self._workspace_tracker`, `self._last_git_snapshot`, `self._sync_workspace_polling_state()`, `self._trigger_git_poll()` become reads on `self` (the service) after those methods and fields move in WS-2/WS-3. `_last_git_snapshot` remains `self.app._last_git_snapshot` (it stays on HermesApp). `_focus_blocking_overlay_visible` is not in the WS-2 move list — call it as `self.app._focus_blocking_overlay_visible()`. `_dismiss_all_info_overlays` does NOT exist as a method on `HermesApp` (it is a pre-existing misnaming; only `ContextMenuService.dismiss_all_info_overlays` exists). Call it as `self.app._svc_context.dismiss_all_info_overlays()` instead.

### Tests
- `test_trigger_git_poll_calls_run_git_poll` — call `WatchersService._trigger_git_poll()` with mocked app; patch `self.app._run_git_poll`; assert `app._run_git_poll()` is called when `_git_poll_in_flight` is `False`. (`_trigger_git_poll` is fully deleted from `HermesApp` — no shim exists; callers inside `on_workspace_updated` call `self._svc_watchers._trigger_git_poll()`.)
- `test_workspace_service_refresh_overlay` — call `WatchersService._refresh_workspace_overlay` with mocked app; assert `query_one(WorkspaceOverlay).refresh_data` called when overlay has `--visible`.

---

## WS-2b — Update `WorkspaceService` forwarders

### Problem
`hermes_cli/tui/services/workspace.py` is a forwarder shim registered as `_svc_workspace` (app.py:668-670). Its forwarder methods delegate to `app._init_workspace_tracker()`, `app._run_git_poll()`, `app._analyze_complexity()`, `app._workspace_polling_desired()`, `app._sync_workspace_polling_state()`, and `app._refresh_workspace_overlay()`. After WS-1/WS-2 delete or move those app-level methods, any caller that reaches `WorkspaceService` will crash.

Caller audit (verified by grep):

```
grep -rn "WorkspaceService\|_svc_workspace" /home/xush/.hermes/hermes-agent/hermes_cli/tui/
```

Result: `_svc_workspace` is registered in `app.py` but never referenced elsewhere in the TUI. No external callers invoke `WorkspaceService` methods directly.

### Fix
Because there are no external callers, `WorkspaceService` is a deprecated shim. **Do not update its forwarder bodies.** Instead, add a class-level deprecation notice:

```python
# DEPRECATED SHIM: All state and logic has been extracted to WatchersService
# (via the WS-1/WS-2 migration spec, 2026-05-16). This class remains registered
# as _svc_workspace for backward compatibility but its forwarding methods are
# inoperative after the migration — the app-level methods they delegate to no
# longer exist. Remove this class once confirmed no external callers remain.
```

Also remove or no-op the forwarder bodies so they fail loudly if accidentally called:

```python
def init_tracker(self) -> None:
    raise NotImplementedError("WorkspaceService is a deprecated shim; use app._svc_watchers")
```

Apply the same `NotImplementedError` pattern to `run_git_poll`, `analyze_complexity`, `sync_polling_state`, `refresh_overlay`, and the `polling_desired` property.

### Tests
- None (no callers; shim is unreachable at runtime after WS-1/WS-2).

---

## WS-3 — Move `_workspace_*` fields off `HermesApp` `__init__`

### Problem
`app.py:584-587` defines four workspace-related fields. After WS-1/WS-2, three are owned by `WatchersService` but WS-3 previously only named `_workspace_tracker` and `_git_poller`. Without explicit instructions for the remaining four fields, `service._git_poll_h` / `service._git_poll_in_flight` / `service._git_poll_retrigger` reference `self._git_poll_h` etc. which no longer exist after the move, causing `AttributeError` at runtime.

`_workspace_cwd` and `_workspace_label` do **not** exist in `HermesApp.__init__` — do not attempt to remove them. `_last_git_snapshot` (line 581) remains on `HermesApp` because `_set_workspace_tracker` writes to it and `on_workspace_updated` reads it; it is **not** moved in this spec. `_publish_workspace_to_app` does not exist — remove it from all references.

### Fix

**Field disposition table:**

| Field | app.py line | Action |
|---|---|---|
| `_workspace_tracker` | 584 | Delete from `HermesApp.__init__`; add to `WatchersService.__init__` |
| `_git_poller` | 585 | Delete from `HermesApp.__init__`; add to `WatchersService.__init__` |
| `_git_poll_h` | 582 | Delete from `HermesApp.__init__`; add to `WatchersService.__init__` (typed `object \| None = None`) |
| `_git_poll_in_flight` | 586 | Delete from `HermesApp.__init__`; add to `WatchersService.__init__` (typed `bool = False`) |
| `_git_poll_retrigger` | 587 | Delete from `HermesApp.__init__`; add to `WatchersService.__init__` (typed `bool = False`) |
| `_workspace_hint_shown` | 583 | **Stays on `HermesApp.__init__`** — only used by `on_workspace_updated` which stays on `HermesApp` |
| `_last_git_snapshot` | 581 | **Stays on `HermesApp.__init__`** — written by `_set_workspace_tracker`; read by `on_workspace_updated` |

Delete lines 582, 584, 585, 586, 587 from `HermesApp.__init__`. Leave lines 581 (`_last_git_snapshot`) and 583 (`_workspace_hint_shown`) in place.

**Timer teardown — `_git_poll_h` leak fix:** After WS-3, `app.on_unmount` at line 1184 has a hardcoded teardown sweep that includes `"_git_poll_h"`. Once that field lives on `WatchersService`, `getattr(self, "_git_poll_h", None)` on the app returns `None` and the timer is never stopped on shutdown.

Two required changes:
1. Remove `"_git_poll_h"` from the tuple at `app.py:1184` (the teardown sweep).
2. Add a `WatchersService.teardown()` override:
   ```python
   def teardown(self) -> None:
       if self._git_poll_h is not None:
           try:
               self._git_poll_h.stop()
           except Exception:  # il-ex-1-exempt: non-critical teardown; failure is safe to ignore
               pass
           self._git_poll_h = None
   ```
   `AppService.teardown()` is called by `shutdown_services()` during `on_unmount` (before the hardcoded sweep), so this fires at the correct shutdown point.

Add to `WatchersService.__init__`:
```python
self._workspace_tracker = None
self._git_poller = None
self._git_poll_h: object | None = None  # textual.timer.Timer
self._git_poll_in_flight: bool = False
self._git_poll_retrigger: bool = False
```

**`on_workspace_updated` cross-service read:** After WS-2, `on_workspace_updated` stays on `HermesApp` but calls `_trigger_git_poll` and reads retrigger state. The handler's retrigger check at lines 1502-1506 reads `self._git_poll_retrigger` — update these reads to `self._svc_watchers._git_poll_retrigger` and the write to `self._svc_watchers._git_poll_retrigger = False`. Also update line 1504: `self._trigger_git_poll()` → `self._svc_watchers._trigger_git_poll()` (the method has moved to the service).

No property shim is needed — no consumer reads `workspace_label` from `HermesApp` (grep finds no `workspace_label` references in `widgets/status_bar.py`).

### Tests
- `test_workspace_fields_absent_from_app_init` — import `HermesApp`; instantiate with required mocks; assert `"_workspace_tracker" not in app.__dict__` and `"_git_poller" not in app.__dict__` and `"_git_poll_h" not in app.__dict__` (fields live on service, not app `__dict__`).
- `test_last_git_snapshot_remains_on_app` — assert `hasattr(app, "_last_git_snapshot")` and `hasattr(app, "_workspace_hint_shown")` after init (neither is removed).

---

## WS-4 — Lock `_track_timer` thread-safety contract

### Problem
`app.py` `_track_timer` method. It already has an `assert threading.current_thread() is threading.main_thread()` (line 1376), but asserts are disabled in `-O` mode and the method has no docstring calling out the thread constraint. Audit M2.

### Fix
Replace the bare `assert` at line 1376 with a guarded raise:

```python
if threading.current_thread() is not threading.main_thread():
    raise RuntimeError("_track_timer must be called from the event loop thread")
```

Add a one-line docstring: `"""Schedule a tracked timer. MUST be called from the event-loop thread."""`

No `_main_thread_id` attribute is involved — the real check uses `threading.main_thread()` comparison.

The identical bare asserts at lines 1319 (`_inc_active_media`) and 1326 (`_dec_active_media`) are out of scope for this spec; they are candidates for a follow-up hygiene pass.

### Tests
- `test_track_timer_off_thread_raises` — call `_track_timer` from a `threading.Thread`; assert `RuntimeError` with message containing "event loop thread".
- `test_track_timer_main_thread_ok` — mock `_TimerHandle.one_shot` (patch `hermes_cli.tui.app._TimerHandle.one_shot`) to prevent actual timer creation; call `app._track_timer(0.1, lambda: None)` from the main thread and assert no exception is raised.

---

## WS-5 — Document remaining `_app_*` mixin split as follow-up

### Problem
The APP-M1 comment at line 1278 will become stale after WS-1: it says these methods remain because workers mutate app-level attrs directly; after WS-1, the worker lives in the service but still calls `app._set_workspace_tracker` via `safe_call_from_thread`. The mixin-split comment block naming `_app_workspace`, `_app_banner`, `_app_metrics`, `_app_browse`, `_app_session` does not exist anywhere in `app.py` (the only surviving mixin comments are `_app_browse.py` at line 2314 and `_app_sessions.py` at line 2463).

### Fix
1. Skip fix #1 — the mixin-split comment block naming `_app_workspace`, `_app_banner`, `_app_metrics`, `_app_browse`, `_app_session` does not exist anywhere in the current `app.py` (only `_app_browse.py` at line 2314 and `_app_sessions.py` at line 2463 survive). WS-5's only remaining action is fix #2 below.
2. Update APP-M1 comment at line 1278: revise to explain that `_init_workspace_tracker` now lives in `WatchersService`; the remaining `@work` bodies stay because they dispatch messages or mutate `_last_git_snapshot` directly. Remove stale language about "migration needs injection path" once WS-1 delivers that path.

### Tests
- None (comment-only).

---

## Implementation order

1. WS-1 (move worker)
2. WS-2 (move methods; rename `_run_git_poll_body`/`_analyze_complexity_body`; keep `@work` stubs on app)
3. WS-2b (deprecate WorkspaceService forwarders)
4. WS-3 (move fields; add `WatchersService.teardown()`; remove `_git_poll_h` from app teardown sweep)
5. WS-4 (timer thread enforcement)
6. WS-5 (comment update)

After each step, run:
- `tests/tui/test_workspace_service_migration.py`
- `tests/tui/test_app_startup_thread.py`
- `tests/tui/test_app_services_cleanup.py`

## Coordination
- Spec A (OSC writer) must land before this spec so any `_write_osc` ref in workspace path migrates to the canonical writer in one go.

## Test file layout

```python
# tests/tui/test_workspace_service_migration.py
class TestWS1Worker: ...   # 3 tests
#   test_start_workspace_tracker_creates_tracker
#   test_start_workspace_tracker_calls_set_workspace_tracker
#   test_worker_exception_logged

class TestWS2Methods: ...  # 2 tests
#   test_trigger_git_poll_calls_run_git_poll
#   test_workspace_service_refresh_overlay

class TestWS3Fields: ...   # 2 tests
#   test_workspace_fields_absent_from_app_init
#   test_last_git_snapshot_remains_on_app

class TestWS4TimerThread: ... # 2 tests
#   test_track_timer_off_thread_raises
#   test_track_timer_main_thread_ok

# WS-5 = 0 (comment-only)
# Total: 9
# +1 invariant gate: test_workspace_fields_absent_from_app_init already counted in WS3
# Estimated total: 9 (invariant gate is one of the WS3 tests, not additive)
```
