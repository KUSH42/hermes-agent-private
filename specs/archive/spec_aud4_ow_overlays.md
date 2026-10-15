# Overlays / Modals / Popups — AUD4-OW Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** H-OV2-1..3, M-OV2-1..12, L-OV2-1..10 (see
`/home/xush/.hermes/audit_2026_05_18_v2/partial_overlays.md`)
**Test file:** `tests/tui/test_aud4_ow_fixes.py`
**Estimated tests:** 27 (+ 1 invariant gate in `tests/tui/test_invariants.py`)

---

## Summary

Close 25 overlay/modal lifecycle issues against HEAD `fc7975c38`. Three
HIGHs are concrete lifecycle bugs: `MinSizeBackdrop` leaks into the modal
stack permanently (registration flag never set after manual `push_modal`);
`BrowseMinimap` permanently disappears after session-resume (DOM purge does
not reset the `app._browse_minimap` cache flag, blocking auto-remount);
`TooltipMixin._show_tooltip` mid-mount loses dismiss intent if the user
leaves the host widget between timer fire and mount completion. 12 MEDs
fix focus-caller loss on preempt resume, dead `_workspace_auto_suppressed`
flag, ToolsScreen task-cancel without await, PreviewPanel worker leak,
`dismiss_all_info_overlays` partial-failure misdiagnosis, SkillPickerOverlay
missing `dismiss()` public alias, BrowseMinimap config-flag staleness,
ConfigOverlay tab-switch on re-entry, InterruptOverlay replace-flash race,
KeymapOverlay redundant resize write, ToolsScreen post-pop closure capture.
10 LOWs are mostly hygiene (dead BINDINGS attribute, doc-only items, super-
chain getattr pattern on `BrowseMinimap.on_unmount`, defensive
`can_focus=False` on `Tooltip`, etc.). Also adds the cross-cutting G2
invariant gate that every `push_modal()` call site sets `_modal_registered
= True` so future modal-stack drift is caught at CI.

---

## H-OV2-1 — MinSizeBackdrop never pops from modal stack

### Problem

`hermes_cli/tui/app.py:1192-1200` mounts a `MinSizeBackdrop` then calls
`self.push_modal(backdrop)` directly. `MinSizeBackdrop` sets
`_push_modal_on_mount = False` (`min_size_overlay.py:80`), so
`ModalOverlayMixin.on_mount` skips the `_modal_registered = True`
assignment at `_modal_mixin.py:106`. When the terminal grows past the
threshold, `bd.remove()` triggers `ModalOverlayMixin.on_unmount`
(`_modal_mixin.py:115`); the `if self._modal_registered:` guard at line
125 is `False`, so `pop_modal` is never called. The backdrop instance
remains in `app._modal_stack` forever and continues to receive
`--modal-suppressed` toggles on subsequent push/pop. The contract comment
at `app.py:1200` ("ModalOverlayMixin.on_unmount handles pop_modal") is
wrong for this code path.

```python
# app.py:1192-1200 (current)
if too_small and not existing:
    backdrop = MinSizeBackdrop(w, h)
    self.screen.mount(backdrop)
    self.push_modal(backdrop)            # <-- pushes
elif not too_small and existing:
    bd = existing.first(MinSizeBackdrop)
    bd.remove()  # ModalOverlayMixin.on_unmount handles pop_modal  # <-- WRONG: guard is False
```

### Fix

Set `_modal_registered = True` immediately after the manual `push_modal`
call. This is the minimum-diff fix that keeps the
`_push_modal_on_mount = False` design intact (permanent-style widget that
opts out of mount-time auto-push but uses the same teardown machinery).

```python
# app.py:1192-1195 (replacement)
if too_small and not existing:
    backdrop = MinSizeBackdrop(w, h)
    self.screen.mount(backdrop)   # M-OV-1: mount first so widget is in DOM before modal stack push
    self.push_modal(backdrop)
    backdrop._modal_registered = True  # H-OV2-1: pair push_modal with the flag so on_unmount pops
```

### Tests (2)

- `test_min_size_backdrop_pops_on_resize_grow` — mount on a 30×10 fake
  terminal, assert `len(app._modal_stack) == 1` and
  `backdrop._modal_registered is True`; trigger `_apply_min_size_overlay(120, 40)`
  (above threshold); assert `app._modal_stack == []`.
- `test_min_size_backdrop_flag_set_after_manual_push` — call
  `_apply_min_size_overlay(30, 10)`; query the `MinSizeBackdrop`; assert
  `_modal_registered is True` immediately after the mount path
  completes (regression for the contract violation).

---

## H-OV2-2 — BrowseMinimap stranded after session-resume; minimap permanently disappears

### Problem

`hermes_cli/tui/app.py:2295-2308` (`handle_session_resume`) calls
`panel.remove_children()` on `OutputPanel` at line 2301, which removes the
docked `BrowseMinimap` along with all turn widgets. `app._browse_minimap`
(initialised at `app.py:516` and set to `True` by `BrowseService._mount_minimap`
at `services/browse.py:102`) is never reset. On the next browse-mode entry,
`on_browse_mode(True)` (`services/browse.py:52-62`) gates the auto-remount
on:

```python
if getattr(app, "_browse_minimap_default", False) and getattr(app, "_browse_minimap", False) is not True:
    app.call_after_refresh(self._mount_minimap)
```

Because the flag is still `True`, `_mount_minimap` is skipped. The minimap
stays gone until app restart.

### Fix

Reset the flag in `BrowseService.reset_for_session_resume`
(`services/browse.py:45-48`), which is the canonical session-resume
chokepoint already called by `handle_session_resume` at app.py:2307. This
keeps the reset logic with the rest of the per-session reset and avoids a
second call site in `app.py`.

```python
# services/browse.py:45-48 (replacement)
def reset_for_session_resume(self) -> None:
    """D3 / H-OV2-2: clear anchor list, cursor, and minimap flag so the next
    browse-mode entry remounts a fresh BrowseMinimap inside the rebuilt OutputPanel."""
    self._browse_anchors = []
    self._browse_cursor = 0
    self.app._browse_minimap = False  # H-OV2-2: paired with panel.remove_children() in handle_session_resume
```

### Tests (2)

- `test_minimap_remounts_after_resume` — mount HermesApp on pilot; enter
  browse mode → assert `BrowseMinimap` is in DOM and `app._browse_minimap is True`;
  trigger `handle_session_resume("sid", "title", 0)`; re-enter browse;
  await `call_after_refresh`; assert `app.query_one(BrowseMinimap)` succeeds.
- `test_reset_for_session_resume_clears_minimap_flag` — set
  `app._browse_minimap = True`; call `svc.reset_for_session_resume()`;
  assert `app._browse_minimap is False` (unit test, no DOM).

---

## H-OV2-3 — TooltipMixin race: leave-during-show leaks an orphan tooltip

### Problem

`hermes_cli/tui/tooltip.py:73-141`. Sequence:

1. Timer fires `_show_tooltip` (line 97); sets `_tooltip_timer = None`
   (line 98) and `_tooltip_inflight = True` (line 104).
2. **Before `self.app.screen.mount(t)` runs** (line 120), the user's mouse
   leaves the host. `on_mouse_leave` (line 87) clears the (already-`None`)
   timer and calls `_dismiss_tooltip` — `_tooltip_widget` is still `None`
   at that point because the mount hasn't run, so `_dismiss_tooltip` is a
   no-op.
3. `_show_tooltip` resumes, runs `screen.mount(t)`, and stores
   `_tooltip_widget = t`. The tooltip is now mounted with **no pending
   dismiss**. There is no hover-loss callback because the leave event
   already fired.

The widget stays visible until the next mouse-enter on the same host
(which dismisses it via line 103) or until host unmount. Real-world: rapid
hover on `_CopyBtn`, `SeekBar`, `InlineThumbnail` leaves sticky tooltips.

### Fix

Add a `_tooltip_dismiss_pending` flag. `on_mouse_leave` sets it if a mount
is in flight; the `finally` block in `_show_tooltip` checks the flag and
dismisses if set, then clears it. The flag must be initialised in both
`__init__` and `_ensure_tooltip_state` to match the existing per-instance
init contract (CMO4-15).

```python
# tooltip.py:54-61, 63-71 (additions)
def __init__(self, *args, **kwargs) -> None:
    super().__init__(*args, **kwargs)
    self._tooltip_timer: Any = None
    self._tooltip_widget: "Tooltip | None" = None
    self._tooltip_inflight: bool = False
    self._tooltip_dismiss_pending: bool = False  # H-OV2-3: leave during mid-mount

def _ensure_tooltip_state(self) -> None:
    if "_tooltip_timer" not in self.__dict__: ...
    if "_tooltip_widget" not in self.__dict__: ...
    if "_tooltip_inflight" not in self.__dict__: ...
    if "_tooltip_dismiss_pending" not in self.__dict__:
        self._tooltip_dismiss_pending = False  # H-OV2-3
```

```python
# tooltip.py:87-95 (replacement)
def on_mouse_leave(self, _event: Any) -> None:
    self._ensure_tooltip_state()
    if self._tooltip_timer is not None:
        try:
            self._tooltip_timer.stop()
        except Exception:
            _log.debug("tooltip timer already stopped (leave)", exc_info=True)
        self._tooltip_timer = None
    if self._tooltip_inflight:
        # H-OV2-3: mount is mid-flight; defer dismiss to the finally block
        self._tooltip_dismiss_pending = True
        return
    self._dismiss_tooltip()
```

```python
# tooltip.py:130-133 (replacement)
        except Exception:
            _log.debug("TooltipMixin._show_tooltip: tooltip mount failed", exc_info=True)
        finally:
            self._tooltip_inflight = False
            if self._tooltip_dismiss_pending:
                # H-OV2-3: leave fired during mount; resolve queued dismiss now
                self._tooltip_dismiss_pending = False
                self._dismiss_tooltip()
```

### Tests (2)

- `test_leave_during_show_dismisses_orphan` — construct
  `TooltipMixin`-using fake widget; patch `app.screen.mount` to be a slow
  callable (use a `threading.Event` or invoke `on_mouse_leave` inside the
  mock's side_effect); call `_show_tooltip`; assert `_tooltip_widget is
  None` and the tooltip is not in `app.screen.children` after the
  function returns.
- `test_leave_after_show_complete_dismisses_normally` — call
  `_show_tooltip` to completion; call `on_mouse_leave`; assert
  `_tooltip_widget is None` (regression: the new dismiss-pending path must
  not break the synchronous path).

---

## M-OV2-1 — InterruptOverlay preempt resume loses original focus caller

### Problem

`hermes_cli/tui/overlays/interrupt.py:387-407, 495-557`. On `present(preempt=True)`:
`_teardown_current` is called at line 289; line 537-538 read
`self._focus_caller` into `restore_target` and then `self._focus_caller = None`.
The prior payload is queued at line 290. When the prior payload is later
re-activated via `_activate`, `_capture_focus_caller()` at line 407 reads
`self.app.focused` — which is **whatever the teardown's focus restore moved
focus to** (HermesInput or stale target), not the widget that originally
held focus before the first interrupt. After the resumed payload resolves,
focus returns to the wrong widget.

### Fix

Store the original caller on the payload before clearing it; `_activate`
restores it onto `self._focus_caller` when present.

```python
# interrupt.py: ~line 285-290 (preempt branch)
if replace or preempt:
    prior = self._current_payload
    prior._remaining_on_preempt = max(0, prior.remaining)
    prior.deadline = 0
    # M-OV2-1: preserve original focus caller across preempt re-queue
    prior._focus_caller_on_first_show = getattr(prior, "_focus_caller_on_first_show", None) or self._focus_caller
    self._teardown_current(resolve=False, value=None)
    self._queue.insert(0, prior)
    ...
```

```python
# interrupt.py:_activate, after the existing _capture_focus_caller() call
preserved = getattr(payload, "_focus_caller_on_first_show", None)
if preserved is not None:
    try:
        if preserved.is_mounted:
            self._focus_caller = preserved
    except Exception:  # il-ex-1-exempt: caller widget may be detached — fall back to fresh capture
        _log.debug("InterruptOverlay._activate: preserved focus caller stale", exc_info=True)
```

Add to `InterruptPayload` dataclass (`interrupt.py:102-131`):

```python
# interrupt.py: add field to InterruptPayload (after deadline field ~line 123)
_focus_caller_on_first_show: "Widget | None" = field(default=None, init=False, repr=False)
```

### Tests (1)

- `test_preempted_payload_resumes_original_caller` — mount input A,
  present clarify payload from A, preempt with sudo, resolve sudo, resolve
  clarify, assert `app.focused is A` (not HermesInput).

---

## M-OV2-2 — `_workspace_auto_suppressed` flag set but never read

### Problem

`hermes_cli/tui/overlays/reference.py:686-692`. `WorkspaceOverlay.action_dismiss`
sets `app._workspace_auto_suppressed = True` and calls
`app._sync_workspace_polling_state()`. Repo-wide grep confirms zero
readers — the flag is dead. Either suppression is silently broken (polling
never honours the dismiss) or this is dead code that misleads future
readers.

### Fix

Decide and document: per project rule "surface conflicts, don't average
them", the simplest live behaviour is to **delete the dead assignment**
and route through `_sync_workspace_polling_state` only (it can read
`overlay.has_class("--visible")` if it needs to gate polling). Replace the
`action_dismiss` body with:

```python
# reference.py:685-692 (replacement)
def action_dismiss(self) -> None:
    # M-OV2-2: prior `_workspace_auto_suppressed` flag had zero readers; removed.
    # WatchersService gates polling on overlay visibility CSS state.
    try:
        self.app._sync_workspace_polling_state()
    except Exception:
        _log.debug("action_dismiss: _sync_workspace_polling_state failed", exc_info=True)
    self.dismiss_overlay()
```

### Tests (1)

- `test_workspace_dismiss_does_not_set_dead_flag` — call
  `WorkspaceOverlay.action_dismiss()`; assert
  `not hasattr(app, "_workspace_auto_suppressed")` OR (if the attr exists
  pre-test) that the call did not write to it. Asserts the flag is dead
  and intentionally removed.

---

## M-OV2-3 — ToolsScreen `on_unmount` cancels tasks without awaiting

### Problem

`hermes_cli/tui/tools_overlay.py:447-461`. `on_unmount` calls
`task.cancel()` on `_rebuild_task` and `_filter_task` but never awaits
cancellation. Pending `listview.append()` / `query_one(...)` calls fire on
a Screen mid-unmount; Textual swallows late DOM mutations but produces
visible "(no matching tool calls)" flickers on rapid open/close.

### Fix

Convert `on_unmount` to `async def` and await cancellation. Match the
exception-handling rule: await both `CancelledError` (expected) and other
exceptions (log; do not re-raise during teardown).

```python
# tools_overlay.py:447-461 (replacement)
async def on_unmount(self) -> None:
    for task in (self._rebuild_task, self._filter_task):
        if task and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass  # expected
            except Exception:  # il-ex-1-exempt: teardown — log and continue
                _log.exception("ToolsScreen.on_unmount: task await raised")
    if self._stale_timer is not None:
        self._stale_timer.stop()
        self._stale_timer = None
    if self._refresh_timer is not None:
        self._refresh_timer.stop()
        self._refresh_timer = None
    parent_fn = getattr(super(), "on_unmount", None)
    if callable(parent_fn):
        result = parent_fn()
        if asyncio.iscoroutine(result):
            await result
```

### Tests (1)

- `test_open_close_no_task_leak` — push `ToolsScreen`; pop immediately;
  run one event-loop tick; assert no asyncio task whose
  `_coro.__qualname__` references `tools_overlay` is in
  `asyncio.all_tasks()`.

---

## M-OV2-4 — PreviewPanel `watch_candidate(None)` does not cancel in-flight worker

### Problem

`hermes_cli/tui/preview_panel.py:108-114`. `_load_preview` is decorated
`@work(thread=True, exclusive=True, group="preview")`. When `candidate` is
set to None, `watch_candidate` clears cached state but does not trigger a
new worker invocation, so the existing in-flight worker keeps reading
from disk. Messages it later posts are filtered out by `_candidate_matches`
(line 121-123), but the I/O bandwidth is wasted. On slow disks, rapid
arrow-key navigation creates lingering syscalls.

### Fix

Cancel the exclusive worker group explicitly when clearing the candidate.

```python
# preview_panel.py:108-114 (replacement)
def watch_candidate(self, candidate: PathCandidate | None) -> None:
    if candidate is None:
        # M-OV2-4: cancel the in-flight worker so it stops reading from disk
        try:
            self.workers.cancel_group(self, "preview")
        except Exception:  # il-ex-1-exempt: cancel_group is best-effort — no preview workers running is OK
            _log.debug("PreviewPanel.watch_candidate: cancel_group failed", exc_info=True)
        self._clear_cached_state()
        self.clear()
        return
    self._load_preview(candidate.abs_path)
```

### Tests (1)

- `test_clearing_candidate_cancels_worker` — set `candidate` to a real
  path; capture the active worker via `panel.workers`; set
  `candidate = None`; assert the captured worker's `is_cancelled` is True
  (or `workers.cancel_group` was called with `"preview"`).

---

## M-OV2-5 — InterruptOverlay `dismiss_overlay` with no payload + registered slot: no focus restore

### Problem

`hermes_cli/tui/overlays/interrupt.py:338-364`. When `_current_payload is None`
but `_modal_registered is True` (edge: external force-push without
payload, or `_activate` raised before payload assignment), `dismiss_overlay`
pops the modal but never calls `_restore_focus_to()`. Focus stays on
whatever suppressed sibling held it under the slot.

### Fix

In the `_modal_registered` branch after `pop_modal`, restore focus.

```python
# interrupt.py:354-364 (replacement)
if self._modal_registered:
    try:
        self.app.pop_modal(self)
        self._modal_registered = False
    except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
        _log.debug("InterruptOverlay.dismiss_overlay: pop_modal failed", exc_info=True)
    # M-OV2-5: no payload but slot was registered — still owe a focus restore
    target = self._restore_focus_to()
    if target is not None:
        try:
            if target.is_mounted:
                target.focus()
        except Exception:  # il-ex-1-exempt: best-effort focus restore on edge dismiss path
            _log.debug("InterruptOverlay.dismiss_overlay: focus restore failed", exc_info=True)
else:
    _log.debug(
        "InterruptOverlay.dismiss_overlay: no payload and not registered — unexpected route"
    )
```

### Tests (1)

- `test_dismiss_restores_focus_no_payload` — mount overlay; force
  `_current_payload = None` and `_modal_registered = True`; set
  `_focus_caller = widget_a`; call `dismiss_overlay()`; assert
  `widget_a.focus` was invoked.

---

## M-OV2-6 — `dismiss_all_info_overlays` loop structure prevents double-dismiss (doc clarification only)

### Problem

`hermes_cli/tui/services/context_menu.py:437-470`. The loop iterates once
per `widget` in `app.query(cls)`, and each widget appears in the query
result exactly once. The `if widget.has_class("--visible"):` branch
dismisses the overlay; the `elif widget.has_class("--modal"):` branch
handles stale entries that are registered but never reached `--visible`
(residue from older bugs). Because each widget is visited once per class
query, the elif branch **cannot** run for widgets we dismissed in the if
branch — it only catches stale entries that were never visible. Audit
finding was overstated; the code is correct but unintuitive.

### Fix

Add clarifying comment at line 437 explaining the one-pass loop structure:

```python
# context_menu.py:437 (added comment)
for widget in app.query(cls):
    # M-OV2-6: each widget is visited once per class; the elif branch below
    # catches stale entries (registered but never visible); it does NOT run
    # for widgets we just dismissed in the if-branch.
    if widget.has_class("--visible"):
        ...
```

No behavioural change. Test asserts the false-heal cannot fire.

### Tests (1)

- `test_dismiss_raise_does_not_trigger_heal` — patch one overlay's
  `dismiss_overlay` to raise `RuntimeError`; call
  `dismiss_all_info_overlays`; assert `_log.warning` was NOT called with
  "healing modal stack" for that widget (only the dismiss-failure debug
  log fires).

---

## M-OV2-7 — SkillPickerOverlay BINDINGS missing `dismiss` public alias

### Problem

`hermes_cli/tui/overlays/skill_picker.py:102-107, 431-433`. SkillPickerOverlay
defines `Binding("escape", "dismiss_picker", ...)` and
`action_dismiss_picker` but no `dismiss()` public method. Other overlays
(`ReferenceModal.dismiss` at reference.py:133, `ConfigOverlay.dismiss` not
present but `KeymapOverlay.dismiss` analogue exists) expose `dismiss()` as
the public verb. External callers (slash command dispatch, tests) hitting
`picker.dismiss()` get `AttributeError`.

### Fix

Add a `dismiss` alias method.

```python
# skill_picker.py: after action_dismiss_picker (around line 433)
def dismiss(self) -> None:
    """M-OV2-7: public alias matching the convention used by other overlays."""
    self.action_dismiss_picker()
```

### Tests (1)

- `test_dismiss_public_method_exists` — `assert callable(SkillPickerOverlay.dismiss)`;
  construct overlay instance; mock `action_dismiss_picker`; call
  `dismiss()`; assert `action_dismiss_picker` was called once.

---

## M-OV2-8 — BrowseMinimap `_viewport_rect_enabled` read once at mount, never refreshed

### Problem

`hermes_cli/tui/browse_minimap.py:56-58, 122-145`. The flag is read into
`self._viewport_rect_enabled` at mount; subsequent config changes
(`/config` toggles) don't update it. The minimap renders with the stale
value until widget remount.

### Fix

Re-read on every `render_line`. The lookup is a cheap `getattr` and runs
only per visible row.

```python
# browse_minimap.py:122-123 (replacement)
def render_line(self, y: int) -> Strip:
    ...
    # M-OV2-8: re-read every render so /config toggle takes effect without remount
    viewport_rect_enabled = bool(getattr(self.app, "_browse_minimap_viewport_rect", False))
    ...
```

(Remove the `self._viewport_rect_enabled` instance flag use in
`render_line`; keep the `on_mount` initialisation only as a backwards-
compatible default for tests that read the attr directly.)

### Tests (1)

- `test_viewport_rect_toggle_visible_immediately` — mount minimap with
  `app._browse_minimap_viewport_rect = True`; call `render_line(0)` and
  capture rect rendering; flip `app._browse_minimap_viewport_rect = False`;
  call `render_line(0)` again; assert the second strip does not contain
  the viewport rect glyph.

---

## M-OV2-9 — ConfigOverlay `show_overlay` re-entry does not refocus / switch tab

### Problem

`hermes_cli/tui/overlays/config.py:222-241`. Line 224 returns early if
already visible — `tab=` argument is silently dropped. Slash commands
`/skin` after `/model` leave the user on the wrong tab.

### Fix

Allow tab change on re-entry.

```python
# config.py:222-241 (replacement preamble)
def show_overlay(self, tab: str = "model") -> None:
    """Open ConfigOverlay focused on the given tab."""
    if tab not in _TAB_KEYS:
        tab = "model"
    if self.has_class("--visible"):
        # M-OV2-9: already open — honour the tab argument and refocus
        if tab != self.active_tab:
            self.active_tab = tab
            self._refresh_active_tab()
        self.call_after_refresh(self._focus_active_tab)
        return
    self.active_tab = tab
    ...  # rest unchanged
```

### Tests (1)

- `test_reopen_switches_tab` — show overlay with `tab="model"`; assert
  `active_tab == "model"`; show again with `tab="skin"`; assert
  `active_tab == "skin"` and `_refresh_active_tab` was called.

---

## M-OV2-10 — InterruptOverlay `present(replace=True)` border-flash races teardown

### Problem

`hermes_cli/tui/overlays/interrupt.py:267-283`. `_teardown_current` sets
`display = False` (line 540) and removes `--visible` (line 530). Line 272
then calls `_flash_replace_border()` which adds `--flash-replace` and
starts a 0.3s timer. The flash is invisible while `display=False`; by the
time `call_after_refresh(_activate, payload)` re-shows the overlay, the
0.3s timer may already have removed `--flash-replace`.

### Fix

Move `_flash_replace_border()` into the post-`call_after_refresh` chain,
so the flash starts after `_activate` re-shows the overlay.

```python
# interrupt.py:267-283 (replacement for the replace branch)
if replace and self._current_payload.kind == payload.kind:
    self._teardown_current(resolve=False, value=None)
    payload.selected = 0
    self._enter_blocked_until = _time.monotonic() + 0.25
    try:
        self.app.push_modal(self)
        self._modal_registered = True
    except Exception:
        _log.debug("InterruptOverlay.present: pre-push for replace failed", exc_info=True)
    def _activate_then_flash() -> None:
        self._activate(payload)
        self._flash_replace_border()  # M-OV2-10: flash AFTER re-show so the border class is visible
    try:
        self.call_after_refresh(_activate_then_flash)
    except Exception:
        _activate_then_flash()
    return
```

### Tests (1)

- `test_flash_visible_after_replace` — present payload A; present
  `(payload_b, replace=True)`; spy on `_flash_replace_border`; advance
  event loop once; assert `_flash_replace_border` was called **after**
  `_activate(payload_b)` (call order check via `mock.mock_calls`).

---

## M-OV2-11 — KeymapOverlay `on_resize` redundant width write

### Problem

`hermes_cli/tui/widgets/overlays.py:425-436`. `self._last_resize_w = w` is
written unconditionally even when `w == self._last_resize_w`. Hot path
because Textual posts per-cell `Resize` events.

### Fix

Early-return when width is unchanged.

```python
# widgets/overlays.py:425-436 (replacement)
def on_resize(self) -> None:
    if not self.has_class("--visible"):
        return
    try:
        w = self.app.size.width
    except Exception:
        _log.debug("KeymapOverlay.on_resize: app size unavailable", exc_info=True)
        return
    if w == self._last_resize_w:
        return  # M-OV2-11: skip redundant work when width is unchanged
    if crosses_threshold(self._last_resize_w, w, 80):
        self._update_content()
    self._last_resize_w = w
```

### Tests (1)

- `test_on_resize_skips_when_width_unchanged` — set
  `_last_resize_w = 100`, mock `app.size.width = 100`, spy on
  `_update_content`; call `on_resize()`; assert `_update_content` was not
  called.

---

## M-OV2-12 — ToolsScreen `action_jump_to_panel` post-pop closure captures `self.app`

### Problem

`hermes_cli/tui/tools_overlay.py:727-771`. Line 732 calls
`self.dismiss_overlay()` (which pops the screen). Line 771 schedules
`self.app.call_later(_after_pop)`. The closure captures `self.app`; by the
time it runs, `self.parent` is None and `self.app` accesses inside the
closure can raise `NoActiveAppError`. The outer except at line 768 catches
the failure but **does not log**, so the user sees no jump and no error.

### Fix

Capture `app` locally before dismiss; use `app` inside the closure; log on
the outer except.

```python
# tools_overlay.py:727-771 (replacement)
async def action_jump_to_panel(self) -> None:
    if not self._filtered:
        return
    entry = self._filtered[self._cursor]
    panel_id = f"tool-{entry['tool_call_id']}"
    app = self.app  # M-OV2-12: capture before dismiss; self.app is invalid post-pop
    self.dismiss_overlay()

    def _after_pop() -> None:
        try:
            from textual.css.query import NoMatches
            try:
                panel = app.query_one(f"#{panel_id}")
            except NoMatches:
                app._flash_hint("⚠  panel not found", 2.0)
                return
            # ... (rest of body unchanged, but replace every self.app with app)
        except Exception:  # il-ex-1-exempt: post-pop best-effort jump — overlay already closed
            _log.warning("ToolsScreen.action_jump_to_panel: post-pop jump failed", exc_info=True)

    app.call_later(_after_pop)
```

### Tests (1)

- `test_jump_after_dismiss_logs_on_error` — mount overlay; mock
  `app.query_one` to raise an unrelated `RuntimeError`; call
  `action_jump_to_panel`; flush event loop once; assert `_log.warning`
  was called with a message containing "post-pop jump failed".

---

## G2 invariant gate — `push_modal` paired with `_modal_registered = True`

### Problem

H-OV2-1 demonstrates a class of bug: a site that calls `app.push_modal(w)`
manually but does not set `w._modal_registered = True` leaks the widget
into the modal stack permanently (because `ModalOverlayMixin.on_unmount`
gates `pop_modal` on the flag). Five call sites currently call
`push_modal` outside `ModalOverlayMixin.on_mount`:

| File | Line | Sets flag? |
|------|------|-----------|
| `app.py` (`_apply_min_size_overlay`) | 1195 | NO (H-OV2-1) |
| `interrupt.py` (`present` replace branch) | 275 | YES (line 276) |
| `interrupt.py` (`present` preempt branch) | 293 | YES (line 294) |
| `config.py` (`show_overlay`) | 231 | YES (line 232) |
| `_modal_mixin.py` (`on_mount`) | 105 | YES (line 106) |

After H-OV2-1 lands, all five sites will pair the calls. The gate makes
future drift a CI failure.

### Fix

Add an AST gate to `tests/tui/test_invariants.py` that walks every
production module under `hermes_cli/tui/` and, for each call expression
matching `<x>.push_modal(...)`, asserts one of:

1. The call lives inside `ModalOverlayMixin.on_mount` (where the next
   statement is `self._modal_registered = True`), OR
2. The very next statement in the same `Try`/`Block` is an `Assign` of
   the form `<receiver>._modal_registered = True`, OR
3. The call site is tagged with the comment `# il-g2-exempt: <reason>`.

### Fix (concrete sketch)

```python
# tests/tui/test_invariants.py (new test)
def test_g2_push_modal_paired_with_modal_registered():
    """G2: every push_modal(w) call must set w._modal_registered = True
    in the same Try/block, or carry an il-g2-exempt: comment.

    Rationale: ModalOverlayMixin.on_unmount gates pop_modal on the flag.
    Pushing without setting the flag leaks the widget into _modal_stack
    permanently (see H-OV2-1).
    """
    violations: list[str] = []
    for path in _walk_tui_production_files():
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "push_modal"):
                continue
            # Find enclosing statement and check the next sibling for the flag set.
            if _has_il_g2_exempt_comment(path, node.lineno):
                continue
            if not _next_statement_sets_modal_registered(tree, node):
                violations.append(f"{path}:{node.lineno}: push_modal not paired with _modal_registered=True")
    assert not violations, "\n".join(violations)
```

The helpers `_walk_tui_production_files`, `_has_il_g2_exempt_comment`,
`_next_statement_sets_modal_registered` follow the patterns already used
by other invariant gates in the file (see IL-EX-1 implementation for the
comment-scan helper).

### Tests (1)

- `test_g2_push_modal_paired_with_modal_registered` — added to
  `tests/tui/test_invariants.py` (NOT in
  `tests/tui/test_aud4_ow_fixes.py`). Asserts zero violations against
  HEAD post-H-OV2-1.

---

## L-OV2-1 — `ModalOverlayMixin.BINDINGS` "dead — kept as documentation"

### Problem

`hermes_cli/tui/overlays/_modal_mixin.py:56-58`. A literal `BINDINGS = [...]`
attribute is defined and labelled dead. A future refactor making the mixin
a DOMNode would silently activate it.

### Fix

Delete the attribute; keep only the comment block above it that documents
the contract. The comment at lines 47-55 already says everything the
attribute documented.

```python
# _modal_mixin.py:53-58 (replacement)
# NOTE: BINDINGS on a mixin are invisible to Textual's key dispatcher.
# Each concrete overlay (SessionOverlay, ConfigOverlay, etc.) must declare
# its own Binding("escape", ...) in its BINDINGS class attribute.
# (Previously had a dead BINDINGS attribute here; deleted L-OV2-1 to avoid
# silent activation if the mixin ever becomes a DOMNode subclass.)
```

### Tests (1)

- `test_modal_mixin_no_bindings_attribute` — assert
  `"BINDINGS" not in ModalOverlayMixin.__dict__`.

---

## L-OV2-2 — PreviewPanel `_render_syntax` fallback comment

### Problem

`hermes_cli/tui/preview_panel.py:146-154`. Comment-only verbosity per
audit. No bug.

### Fix

None — documentation-only. **No-op spec entry**; wontfix.

### Tests

None.

---

## L-OV2-3 — `ReferenceModal.dismiss_overlay` eager `is_mounted` fallback

### Problem

`hermes_cli/tui/overlays/reference.py:128`. `getattr(target, "is_attached",
target.is_mounted)` eagerly evaluates the fallback. Cosmetic; both
attributes exist on a mounted widget.

### Fix

Simplify to `target.is_mounted`.

```python
# reference.py:128 (replacement)
if target.is_mounted:
    target.focus()
```

### Tests (1)

- `test_reference_modal_dismiss_uses_is_mounted` — patch `target.is_mounted`
  as a `PropertyMock` returning `True`; call `dismiss_overlay`; assert
  `is_mounted` was accessed and `target.focus` was called.

---

## L-OV2-4 — InterruptOverlay queue depth cap log: silent drop

### Problem

`hermes_cli/tui/overlays/interrupt.py:303-311`. `_log.warning` only; no
user-visible notification when interrupts are silently dropped at the
queue cap.

### Fix

Emit a `_flash_hint` so the user sees the drop. Keep the warning log for
forensics.

```python
# interrupt.py:303-311 (replacement)
if len(self._queue) >= _MAX_QUEUE_DEPTH:
    dropped = self._queue.pop(0)
    if dropped.on_resolve is not None:
        try:
            dropped.on_resolve("__cancel__")
        except Exception:  # il-ex-1-exempt: on_resolve is caller-provided; log and continue
            _log.exception("InterruptOverlay: on_resolve raised for dropped payload")
    _log.warning("InterruptOverlay queue cap hit; dropped %s", dropped.kind)
    # L-OV2-4: surface the drop to the user
    try:
        self.app._flash_hint(f"⚠ interrupt queue full; dropped {dropped.kind}", 3.0)
    except Exception:  # il-ex-1-exempt: best-effort; flash unavailable during teardown is OK
        _log.debug("InterruptOverlay: _flash_hint unavailable", exc_info=True)
```

### Tests (1)

- `test_queue_cap_drop_flashes_hint` — push `_MAX_QUEUE_DEPTH + 1`
  payloads; spy on `app._flash_hint`; assert called once with a message
  containing "dropped".

---

## L-OV2-5 — `BrowseMinimap.on_unmount` plain `super()` call

### Problem

`hermes_cli/tui/browse_minimap.py:77-78`. `super().on_unmount()` raises
`AttributeError` per the established `feedback_super_chain_safe_getattr.md`
pattern. Textual's base `Widget` does not define `on_unmount` as a method;
the call silently fails inside Textual's dispatch.

### Fix

Use the documented `getattr(super(), "on_unmount", None)` pattern, matching
`_modal_mixin.py:137-139`.

```python
# browse_minimap.py:77-86 (replacement)
def on_unmount(self) -> None:
    # L-OV2-5: super-chain-safe getattr; Widget has no on_unmount method
    parent_fn = getattr(super(), "on_unmount", None)
    if callable(parent_fn):
        parent_fn()
    try:
        from hermes_cli.tui.services.theme import unregister_skin_consumer
        unregister_skin_consumer(self._on_skin_changed)
    except Exception:  # il-ex-1-exempt: expected during teardown; skin consumer may already be removed
        _log.debug("BrowseMinimap.on_unmount: skin unregister failed", exc_info=True)
```

### Tests (1)

- `test_browse_minimap_on_unmount_no_attribute_error` — construct a
  `BrowseMinimap`; call `on_unmount()` directly (no app); assert no
  `AttributeError` is raised.

---

## L-OV2-6 — `Tooltip.render()` returns plain str

### Problem

`hermes_cli/tui/tooltip.py:37-38`. `render() -> str` returns plain text;
Rich markup in `_text` is not parsed.

### Fix

Documentation-only. Add a docstring clarifying the contract:

```python
# tooltip.py:37-38 (replacement)
def render(self) -> str:
    """Return plain text. Markup is NOT parsed — callers must pre-render."""
    return self._text
```

### Tests (1)

- `test_tooltip_render_returns_plain_str` — construct `Tooltip("[bold]x")`;
  assert `render() == "[bold]x"` (literal, not rendered).

---

## L-OV2-7 — `_substring_search` per-entry casefold

### Problem

`hermes_cli/tui/widgets/overlays.py:105-127`. `entry.search_text.casefold()`
runs every iteration. Bench-only nit per audit. No test.

### Fix

Per project rule 3 (surgical), skip — but capture as a tracked no-op so
audit closes cleanly.

### Tests

None.

---

## L-OV2-8 — `MinSizeBox.update_size` swallow

### Problem

`hermes_cli/tui/min_size_overlay.py:52-63`. `except Exception:` logged at
debug. Project rule says debug-swallow is fine if explanation comment is
present and the failure leaves only cosmetic inconsistency. Verify comment
is correct.

### Fix

Audit-driven verification only: confirm the comment at the `except`
documents why swallowing is correct and that there is a logger call.
**If** the current code already has a comment + log, this is no-op.

```python
# min_size_overlay.py:52-63 — verify pattern matches:
# except Exception:
#     _log.debug("MinSizeBox.update_size: format error", exc_info=True)
#     # cosmetic — banner shows last good dimensions; next resize retries
```

If the comment is missing, add it. No behaviour change.

### Tests

None (verification only).

---

## L-OV2-9 — ConfigOverlay model-list "loading…" placeholder persists on worker failure

### Problem

`hermes_cli/tui/overlays/config.py:431-447, 505-518`. `_fetch_provider_models`
logs WARNING on failure (line 513) but never updates the model list.
Placeholder stays as `"⟳ loading…"` indefinitely.

### Fix

On worker error, schedule a placeholder replacement.

```python
# config.py:505-518 (replacement)
def _fetch_provider_models(self, provider: str, current_model: str) -> None:
    from hermes_cli.models import provider_model_ids
    from hermes_cli.tui.services._thread_utils import safe_call_from_thread

    try:
        ids = list(provider_model_ids(provider, force_refresh=False))
    except Exception:
        _log.warning("_fetch_provider_models(%r) failed", provider, exc_info=True)
        # L-OV2-9: replace the spinner with an error placeholder so the user knows fetch died
        if self._browsed_provider == provider:
            safe_call_from_thread(
                self.app,
                self._populate_model_list,
                provider,
                current_model,
                ["(error — see log)"],
            )
        return
    safe_call_from_thread(self.app, self._install_model_cache_entry, provider, ids)
    if self._browsed_provider == provider:
        safe_call_from_thread(self.app, self._populate_model_list, provider, current_model)
```

`_populate_model_list` signature must accept an optional `override_models`
list and short-circuit cache/configured-models logic when provided. Update
the signature at line 425:

```python
def _populate_model_list(
    self,
    provider: str,
    current_model: str,
    configured_models: list | None = None,
    override_models: list | None = None,
) -> None:
    if override_models is not None:
        models = list(override_models)
    else:
        models = list(configured_models or [])
        ...
```

### Tests (1)

- `test_placeholder_replaced_on_fetch_failure` — patch
  `provider_model_ids` to raise `RuntimeError`; call
  `_fetch_provider_models("openai", "gpt-4")`; assert
  `safe_call_from_thread` was called with `override_models=["(error — see log)"]`.

---

## L-OV2-10 — `Tooltip` does not set `can_focus=False`

### Problem

`hermes_cli/tui/tooltip.py:17-38`. Textual's `Widget` default is
`can_focus = False`, but explicit declaration is defensive and prevents
silent regression if a future Textual version changes the default.

### Fix

```python
# tooltip.py:17-31 (addition inside class)
class Tooltip(Widget):
    """Ephemeral hover tooltip, mounted on the screen tooltip layer."""

    can_focus = False  # L-OV2-10: ephemeral hover element, never receives focus
    DEFAULT_CSS = """..."""
```

### Tests (1)

- `test_tooltip_cannot_focus` — `assert Tooltip.can_focus is False`.

---

## Implementation order

1. **H-OV2-1** (MinSizeBackdrop modal registration) — single-line fix;
   unblocks the G2 gate addition.
2. **G2 invariant gate** — must be added after H-OV2-1 so it passes on
   landing.
3. **H-OV2-2** (BrowseMinimap session-resume reset) — single-line in
   `reset_for_session_resume`; independent.
4. **H-OV2-3** (TooltipMixin leave-during-show) — adds new
   `_tooltip_dismiss_pending` flag; touches `__init__`,
   `_ensure_tooltip_state`, `on_mouse_leave`, `_show_tooltip` finally.
5. **M-OV2-1** (InterruptOverlay preempt focus caller) — touches dataclass
   field; coordinate with M-OV2-5 (same file) and M-OV2-10 (same file) —
   merge in order 1, 5, 10 to minimise rebase.
6. **M-OV2-5** (InterruptOverlay dismiss no-payload focus restore).
7. **M-OV2-10** (InterruptOverlay replace-flash race).
8. **M-OV2-2** (`_workspace_auto_suppressed` removal) — independent.
9. **M-OV2-3** (ToolsScreen async on_unmount) — coordinate with M-OV2-12
   (same file).
10. **M-OV2-12** (ToolsScreen post-pop closure).
11. **M-OV2-4** (PreviewPanel cancel_group).
12. **M-OV2-6** (context_menu doc-only).
13. **M-OV2-7** (SkillPickerOverlay dismiss alias).
14. **M-OV2-8** (BrowseMinimap viewport flag re-read).
15. **M-OV2-9** (ConfigOverlay tab switch on re-entry).
16. **M-OV2-11** (KeymapOverlay width-unchanged early-return).
17. **L-OV2-1..10** — all independent; implement last in any order.

---

## Test file layout

```python
# tests/tui/test_aud4_ow_fixes.py

class TestHOv2_1_MinSizeBackdropPop:           # 2 tests
    def test_min_size_backdrop_pops_on_resize_grow: ...
    def test_min_size_backdrop_flag_set_after_manual_push: ...

class TestHOv2_2_MinimapSessionResume:         # 2 tests
    def test_minimap_remounts_after_resume: ...
    def test_reset_for_session_resume_clears_minimap_flag: ...

class TestHOv2_3_TooltipLeaveDuringShow:       # 2 tests
    def test_leave_during_show_dismisses_orphan: ...
    def test_leave_after_show_complete_dismisses_normally: ...

class TestMedOv2:                              # 12 tests (1 per M-OV2-1..12)
    def test_preempted_payload_resumes_original_caller: ...
    def test_workspace_dismiss_does_not_set_dead_flag: ...
    def test_open_close_no_task_leak: ...
    def test_clearing_candidate_cancels_worker: ...
    def test_dismiss_restores_focus_no_payload: ...
    def test_dismiss_raise_does_not_trigger_heal: ...
    def test_dismiss_public_method_exists: ...
    def test_viewport_rect_toggle_visible_immediately: ...
    def test_reopen_switches_tab: ...
    def test_flash_visible_after_replace: ...
    def test_on_resize_skips_when_width_unchanged: ...
    def test_jump_after_dismiss_logs_on_error: ...

class TestLowOv2:                              # 8 tests (L-OV2-2,7,8 are no-op)
    def test_modal_mixin_no_bindings_attribute: ...
    def test_reference_modal_dismiss_uses_is_mounted: ...
    def test_queue_cap_drop_flashes_hint: ...
    def test_browse_minimap_on_unmount_no_attribute_error: ...
    def test_tooltip_render_returns_plain_str: ...
    def test_placeholder_replaced_on_fetch_failure: ...
    def test_tooltip_cannot_focus: ...

# Total: 6 + 12 + 8 = 26 tests
```

```python
# tests/tui/test_invariants.py — 1 new gate
def test_g2_push_modal_paired_with_modal_registered(): ...
```

**Grand total: 27 tests** (26 in `test_aud4_ow_fixes.py` + 1 invariant
gate). All tests use `types.SimpleNamespace` / targeted
`unittest.mock.patch` / `MagicMock(spec=...)`. Full app pilot runs only
where browse-mode/session-resume DOM is unavoidable
(`test_minimap_remounts_after_resume`).
