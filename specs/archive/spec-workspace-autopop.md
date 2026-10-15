# Workspace Overlay — Auto-Popup with ESC Suppression

**Status:** IMPLEMENTED
**Date:** 2026-05-03
**Branch base:** `feat/textual-migration`
**Addresses:** auto-show overlay on run end, suppress re-open after ESC dismiss
**Test file:** `tests/tui/test_workspace_autopop.py`
**Estimated tests:** 9

---

## Summary

The workspace overlay is currently manual-only (`w` / `f4`). This spec adds
auto-show behaviour: after an agent run ends with file writes, the overlay opens
once. If the user closes it via Esc (or `w`/`f4`), a per-run suppression flag
prevents it from reopening during the same run. The flag resets at the start of
each new run. The `w`/`f4` keybinding always works as a manual toggle regardless
of suppression state.

---

## WSO-AUTO-1 — Suppression flag on HermesApp

### Problem

No suppression state exists. Adding auto-popup without a gate would cause the
overlay to reopen on every git-poll cycle after the run ends, creating an
annoying pop-loop if the user tries to dismiss it.

### Fix

Add one new instance variable near `_workspace_hint_shown` (`app.py:592`):

```python
self._workspace_auto_suppressed: bool = False
```

No other logic change in this step; the flag is consumed in WSO-AUTO-2 and
set in WSO-AUTO-3.

### Tests (1)

- `test_suppression_flag_initialised_false` — newly-constructed `HermesApp` (or stub)
  has `_workspace_auto_suppressed == False`

---

## WSO-AUTO-2 — Auto-show overlay when run ends with file writes

### Problem

`watch_agent_running` (`app.py:1555`) handles the `False` (run-complete) transition
but does not open the workspace overlay. Users must discover file changes manually.

### Fix

At the very end of `watch_agent_running` (`app.py:1731–1733`), after the
existing `if not value: self._svc_spinner.set_hint_phase(...)` call, append
a new block:

```python
if not value:
    tracker = getattr(self, "_workspace_tracker", None)
    if (
        tracker is not None
        and tracker.entries()
        and not self._workspace_auto_suppressed
        and not self._focus_blocking_overlay_visible()
    ):
        try:
            ov = self.query_one(WorkspaceOverlay)
            if not ov.has_class("--visible"):
                ov.refresh_data(tracker, self._last_git_snapshot)
                ov.show_overlay()
                self._sync_workspace_polling_state()
        except NoMatches:
            pass  # WorkspaceOverlay not yet in DOM — skip auto-show
```

Guard logic:
- `tracker.entries()` — only open if something actually changed (non-empty entry list)
- `not self._workspace_auto_suppressed` — respect ESC dismiss within this run
- `not self._focus_blocking_overlay_visible()` — don't stack on top of focus-trapping
  overlays (AnimConfigPanel, ConfigOverlay, etc.) — same guard used by
  `action_toggle_workspace` at `app.py:1337`
- `not ov.has_class("--visible")` — already open, no-op

### Behavior table

| Condition | Auto-opens? |
|---|---|
| Run ends, entries exist, suppressed=False, no blocker | Yes |
| Run ends, entries exist, suppressed=True | No |
| Run ends, no entries | No |
| Focus-blocking overlay visible | No |
| Overlay already visible | No (no-op) |
| Tracker not yet initialised (`None`) | No |

### Tests (5)

- `test_auto_show_fires_on_run_end_with_entries` — `watch_agent_running(False)` with entries, `suppressed=False` → `show_overlay()` called
- `test_auto_show_skipped_when_suppressed` — `suppressed=True` → `show_overlay()` not called
- `test_auto_show_skipped_when_no_entries` — empty `tracker.entries()` → no show
- `test_auto_show_skipped_when_focus_blocking` — `_focus_blocking_overlay_visible()=True` → no show
- `test_auto_show_skipped_when_already_visible` — overlay has `--visible` class → `show_overlay()` not called

---

## WSO-AUTO-3 — ESC dismiss sets suppression; run start clears it

### Problem

`WorkspaceOverlay.action_dismiss()` (`overlays/reference.py:688-693`) currently
calls `app._sync_workspace_polling_state()` but does not signal that the user
deliberately closed the overlay this run.

`watch_agent_running(True)` does not clear any suppression flag.

### Fix

**`action_dismiss()` — set suppression on close:**

```python
def action_dismiss(self) -> None:
    try:
        app = self.app
        app._workspace_auto_suppressed = True
        app._sync_workspace_polling_state()
    except Exception:
        _log.debug("action_dismiss: app sync failed", exc_info=True)
    self.dismiss_overlay()
```

Both ESC and `w`/`f4`-close reach `action_dismiss()`:
- ESC → `BINDINGS` fires `action_dismiss` directly
- `w`/`f4` close → `action_toggle_workspace` calls `ov.action_dismiss()` when visible

Both should set suppression: if the user actively closes the overlay by any means,
auto-re-open during the same run is unwanted.

**`watch_agent_running(True)` — clear suppression on run start:**

At the top of the `value == True` branch:

```python
self._workspace_auto_suppressed = False
```

This resets per-run suppression so the overlay can auto-show once for each new run.

### Tests (3)

- `test_esc_dismiss_sets_suppressed` — calling `action_dismiss()` sets `app._workspace_auto_suppressed = True`
- `test_suppressed_clears_on_run_start` — `watch_agent_running(True)` sets `_workspace_auto_suppressed = False`
- `test_toggle_close_sets_suppressed` — `action_toggle_workspace()` when overlay visible calls `action_dismiss()` → suppression set

---

## Implementation order

1. WSO-AUTO-1 — add flag (no behaviour yet)
2. WSO-AUTO-3 — wire dismiss + run-start (flag is readable before auto-show exists)
3. WSO-AUTO-2 — add auto-show (consumes all wired state)

---

## Test file layout

```python
# tests/tui/test_workspace_autopop.py

class TestSuppressionFlag:   # 1 test  — WSO-AUTO-1
class TestAutoShow:          # 5 tests — WSO-AUTO-2
class TestDismissLifecycle:  # 3 tests — WSO-AUTO-3
# Total: 9 tests
```

**Test approach — DOM mount required for most tests.**

`watch_agent_running` accesses `self.status_phase`, `self._svc_spinner`,
`self._svc_commands`, `self.hooks`, `self.query_one(OutputPanel)`, and other
app-bound service attributes that are only set up during a full `on_mount`.
Likewise, `action_toggle_workspace` calls `self.query_one(WorkspaceOverlay)`.
Neither method can be safely exercised on a plain `SimpleNamespace` stub.

All tests in `TestAutoShow`, `TestDismissLifecycle.test_toggle_close_sets_suppressed`,
and `TestDismissLifecycle.test_suppressed_clears_on_run_start` must use
`app.run_test(size=(80, 30))` and `await pilot.pause()`, following the same
pattern established in `tests/tui/test_workspace_overlay.py`.

Since `watch_agent_running` is the Textual reactive watcher for the `agent_running`
reactive (declared `reactive[bool]` at `app.py:314`), tests trigger it by assigning
`app.agent_running = <value>` inside the pilot context, then calling
`await pilot.pause()` to let the event loop dispatch the watcher. Do not call
`watch_agent_running()` directly — that bypasses the reactive dispatch and may
leave `app.agent_running` out of sync.

**Exceptions — no DOM mount needed:**

- `TestSuppressionFlag.test_suppression_flag_initialised_false` — reads
  `app._workspace_auto_suppressed` immediately after constructing `HermesApp`
  (before `run_test`); the flag is set in `__init__` so no mount is required.

- `TestDismissLifecycle.test_esc_dismiss_sets_suppressed` — tests
  `WorkspaceOverlay.action_dismiss()` in isolation. Use a subclass that overrides
  the `app` property to return a `MagicMock`:

  ```python
  class _StubOverlay(WorkspaceOverlay):
      def __init__(self):
          self._mock_app = MagicMock()
          self.dismiss_overlay = MagicMock()

      @property
      def app(self):
          return self._mock_app

  ov = _StubOverlay()
  ov.action_dismiss()
  assert ov._mock_app._workspace_auto_suppressed is True
  ov._mock_app._sync_workspace_polling_state.assert_called_once()
  ov.dismiss_overlay.assert_called_once()
  ```

  This avoids a DOM mount because `action_dismiss` only accesses `self.app`
  (via the overridden property) and `self.dismiss_overlay`; it does not query
  the DOM. `WorkspaceOverlay.__init__` is bypassed via the subclass constructor
  to avoid Textual widget initialisation.
