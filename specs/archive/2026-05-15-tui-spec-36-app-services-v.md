# TUI Spec 36 — App/services V: service registry + canonical teardown enumeration + osc52 driver routing

**Date:** 2026-05-15
**Status:** IMPLEMENTED (2026-05-15)
**Branch base:** `feat/textual-migration`
**Parent audit:** `/home/xush/.hermes/2026-05-15-tui-deep-audit-v5.md` (app/services slice SVC5-1..16; cross-slice theme 4)
**Slice findings:** `/home/xush/.hermes/audit-v5-2026-05-15/app_services.md`
**Severity:** HIGH (SVC5-1..5); MED (SVC5-6..12); LOW (SVC5-13..16)
**Test file:** `tests/tui/test_app_services_v.py`
**Estimated tests:** ~27 + 1 new invariant class (ILSERVICE-1)

---

## Summary

Spec 30 added the hardcoded `_svc_*` teardown loop. Services attached under non-`_svc_*` names escape it:

- `app.feedback` (FeedbackService) — never torn down (SVC5-3); `shutdown()` defined but unreachable.
- `app._session_mgr.index` (SessionIndex) — never torn down (SVC5-4); debounced writes drop on Ctrl+C-during-session-switch.

Plus a crash path on context-menu paste fallback (SVC5-1: calls non-existent `app._clipboard_svc.read_text`) and an osc52 write that bypasses the driver layer (SVC5-5).

This spec lands a **service registry** with `register_service(name, instance)` chokepoint and **ILSERVICE-1** asserting every `services/*Service` class is reachable from the registry, and that teardown enumerates from the registry, not a hand-curated list.

---

## SVC5-1 [HIGH] `ContextMenuService.paste_into_input` calls non-existent `app._clipboard_svc.read_text`

### Problem

```python
text = self.app._clipboard_svc.read_text(timeout=0.5)  # AttributeError
```

The attribute is named `_svc_clipboard` (not `_clipboard_svc`), and `ClipboardService` has no `read_text` method. OS-fallback paste raises `AttributeError` on every invocation.

### Fix

`ClipboardService` has no synchronous read method — it exposes only `probe(on_done, timeout)` and `extract(dest, on_done, timeout)`. Fix:

1. Add `ClipboardService.read_text(callback: Callable[[str], None], timeout: float = 8.0) -> None` to `clipboard.py`. Implementation: run `pyperclip.paste()` in a thread executor, dispatch result via `safe_call_from_thread(self._app, callback, text)`.
2. Fix the call in `context_menu.py:paste_into_input`: `self.app._svc_clipboard.read_text(self._paste_text_into_input)` (correct attribute `_svc_clipboard` and new method `read_text`).

### Tests (3)

---

## SVC5-2 [HIGH] `ThemeService.set_status_error` untracked auto-clear timer

### Problem

`ThemeService.set_status_error(...)` calls `self.app._track_timer(auto_clear_s, ...)` for auto-clear and discards the returned `_TimerHandle`. Lifecycle-hooks `_status_error_timer` is a separate timer for the same purpose. Two handles race; a newer error can be cleared by the older callback.

### Fix

Cancel any existing auto-clear before scheduling a new one:

```python
if self._auto_clear_token is not None:
    self._auto_clear_token.stop()
self._auto_clear_token = self.app._track_timer(
    auto_clear_s,
    lambda: setattr(app, "status_error", ""),
    name="theme.status_error_autoclear",
)
```

`_auto_clear_token: _TimerHandle | None = None` added to `ThemeService.__init__`. `_track_timer`'s first arg is `delay: float`; `name=` is keyword-only.

### Tests (3)

---

## SVC5-3 [HIGH] `app.feedback` never torn down

### Problem

`FeedbackService.shutdown()` defined but unreachable. Service registered as `self.feedback` (not `_svc_feedback`); the teardown loop walks `_svc_*` attributes only. on_expire callbacks leak past unmount.

### Fix

See **ILSERVICE-1** below. Short term: add `self.feedback.shutdown()` to the teardown loop explicitly.

### Tests (2)

---

## SVC5-4 [HIGH] `SessionIndex.teardown()` unreachable

### Problem

`SessionManager.on_unmount` doesn't call `_session_mgr.index.teardown()`. Pending debounced writes drop on Ctrl+C-during-session-switch.

### Fix

Wire `self.app._session_mgr.index.teardown()` into `SessionsService.teardown()` (line ~102). `SessionsService` has `teardown()` not `on_unmount`; the `SessionManager` object is held at `app._session_mgr`; `SessionIndex.teardown()` exists in `session_manager.py` and flushes pending debounced writes. Once ILSERVICE-1 lands and `SessionsService` is registered via `register_service`, `shutdown_services()` automatically calls its `teardown()` — this fix only needs to wire `index.teardown()` inside that `teardown()` method.

### Tests (3)

---

## SVC5-5 [HIGH] `osc52.write` bypasses `_osc_writer.write_osc`

### Problem

`osc52.write` does direct `os.write(sys.stdout.fileno(), payload)`. Textual's WriterThread is also writing to the same fd. Race on every clipboard copy.

### Fix

`_osc_writer` does not currently exist. Fix:
1. Add `self._osc_lock: threading.Lock = threading.Lock()` to `HermesApp.__init__`.
2. Add `app._write_osc(text: str) -> CopyResult` that acquires `_osc_lock` and inlines the osc52 encoding + `os.write` call directly (no separate `write_locked` helper). Return a `CopyResult`.
3. Replace `_osc52.write(text)` in `ThemeService.copy_text_with_hint` with `self.app._write_osc(text)`.

This serializes all OSC 52 writes against other direct `os.write` callers without modifying the `osc52` module's public API.

### Tests (2)

---

## ILSERVICE-1 — service registry + teardown enumeration

### Design

```python
# app.py
self._service_registry: dict[str, Any] = {}

def register_service(self, name: str, instance: Any) -> None:
    self._service_registry[name] = instance
    setattr(self, name, instance)  # convenience alias

def shutdown_services(self) -> None:
    for name, svc in list(self._service_registry.items()):
        try:
            if hasattr(svc, "shutdown"):
                svc.shutdown()
            elif hasattr(svc, "teardown"):
                svc.teardown()
        except Exception:
            self._log.warning("service shutdown failed", extra={"name": name}, exc_info=True)
        self._service_registry.pop(name, None)
```

**Exclusivity rule:** after this spec lands, direct attribute assignment to service-owning names (`self._svc_*`, `self.feedback`, `self._session_mgr`) is forbidden. `register_service` is the sole assignment path. Any direct assignment that bypasses the registry is a gate violation. Existing assignments are replaced, not duplicated.

Every existing service-creation site (`self._svc_bash = BashService(self)`, `self.feedback = FeedbackService(self)`, `self._session_mgr = SessionManager(self)`) becomes:

```python
self.register_service("_svc_bash", BashService(self))
self.register_service("feedback", FeedbackService(self))
self.register_service("_session_mgr", SessionManager(self))
```

### Invariant gate

AST walk all `hermes_cli/tui/services/*.py`. For every class ending in `Service` or `Manager` (excluding: classes with any `@abstractmethod` on their methods, classes whose names start with `_`, and `AppService` base class itself), assert at least one `register_service(...)` call site exists in `app.py` (or in another service's `__init__`) with that class instantiated.

### Tests (4)

- `test_ilservice_1_all_services_registered`
- `test_ilservice_1_teardown_iterates_registry`
- `test_ilservice_1_shutdown_failure_doesnt_block_next`
- `test_ilservice_1_negative` — add a stub service not registered; gate fails.

---

## SVC5-6..12 [MED]

### SVC5-6 — `_NotifyListener.stop()` executor shutdown before `_run` finishes

Move executor shutdown after `_run` join.

**Tests (1):** assert executor is not shut down before `_run` completes.

### SVC5-7 — `IOService.consume_output` no `_unmounting`/`is_mounted` guard

Add the guard at entry.

**Tests (1):** assert early return when `_unmounting` is set.

### SVC5-8 — `theme_manager._watch_loop` bare `call_from_thread` no `_unmounting` guard

Use `safe_call_from_thread` (HYG5-2/3 widening will catch this once gates widen).

**Tests (1):** assert no call dispatch when app is unmounting.

### SVC5-9, SVC5-11 — `commands.try_auto_title`, `IOService.play_tte`/`stop_tte` bare `app.call_from_thread`

Replace with `safe_call_from_thread`.

**Tests (1):** assert `safe_call_from_thread` used (AST or mock sentinel).

### SVC5-10 — `services/app_hooks.py` 135-line orphan duplicate

Delete the file. Update the test that imports it to import from `lifecycle_hooks.py`.

**Tests (1):** assert `app_hooks.py` no longer exists at that path post-deletion.

### SVC5-12 — `cancel_all` blocks event loop ≥300ms even with zero PIDs

Skip the `time.sleep(0.3)` if `_live_child_pids` is empty (equivalently: if `killed == 0` — no SIGTERM was sent, so no reap delay is needed).

**Tests (1):** assert `cancel_all` with empty pid set completes without sleep.

---

## SVC5-13..16 [LOW]

### SVC5-13 — `TimerHandle.one_shot` bare `assert` for thread-discipline

Convert to explicit `if ... raise RuntimeError(...)`.

**Tests (1):** assert `RuntimeError` (not `AssertionError`) raised when called off main thread.

### SVC5-14 — `BashService.kill` SIGKILL escalation doesn't reset `_running`

Add `self._running = False` after SIGKILL success.

**Tests (1):** assert `_running` is False after SIGKILL path.

### SVC5-15 — `_TimerCancelToken.stop` double-swallow

Audit deregister flow; pick one canonical removal path.

**Tests (1):** assert second `stop()` call is a no-op and does not raise.

### SVC5-16 — `_NotifyListener._handle` 4-worker cap under loop-blocked bursts

Make pool size configurable; or use a queue with a timeout slot.

**Tests (0):** pool-size configuration is not unit-testable without integration harness; defer to manual validation.

---

## Files Changed

**Modified:**
- `hermes_cli/tui/app.py` — `register_service`, `shutdown_services`, `_write_osc` (inlined osc52 encoding), `_osc_lock`, `_service_registry` (ILSERVICE-1, SVC5-3, SVC5-5; no osc52.py change needed)
- `hermes_cli/tui/services/clipboard.py` — add `read_text(callback, timeout)` method (SVC5-1)
- `hermes_cli/tui/services/context_menu.py` — `paste_into_input` attribute + method fix (SVC5-1)
- `hermes_cli/tui/services/theme.py` — `set_status_error` timer handle + `copy_text_with_hint` osc routing (SVC5-2, SVC5-5)
- `hermes_cli/tui/services/sessions.py` — `teardown()` index call (SVC5-4)
- `hermes_cli/tui/services/io.py` — `consume_output` guard (SVC5-7)
- `hermes_cli/tui/services/commands.py` — `try_auto_title` safe_call (SVC5-9)
- `hermes_cli/tui/theme_manager.py` — `_watch_loop` safe_call (SVC5-8)
- `hermes_cli/tui/io_boundary.py` — `cancel_all` sleep skip (SVC5-12)
- `hermes_cli/tui/_timer_handle.py` — `one_shot` assert→RuntimeError (SVC5-13)
- `hermes_cli/tui/services/bash_service.py` — `kill` _running reset (SVC5-14)

**Deleted:**
- `hermes_cli/tui/services/app_hooks.py` (SVC5-10)

**New:**
- `tests/tui/test_app_services_v.py`

---

## Implementation order

1. ILSERVICE-1 + SVC5-3 + SVC5-4 — service registry + canonical teardown FIRST. Foundation.
2. SVC5-1 — quick crash fix.
3. SVC5-2 — timer collision fix.
4. SVC5-5 — driver routing.
5. SVC5-10 — delete orphan duplicate before anything else drifts.
6. SVC5-6..9/11/12 in parallel.
7. SVC5-13..16 polish.

## Convergence criterion

ILSERVICE-1 green. Any new service added without `register_service` call triggers the gate. Teardown loop has zero hardcoded service names.
