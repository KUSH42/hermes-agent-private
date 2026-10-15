# Spec TDB-I: Widget Lifecycle Fixes
**Status:** IMPLEMENTED  
**Refs:** tui_audit_report.md §H-WO-1..H-WO-12, M-WO-4, M-WO-7

---

## Problem

Widget and overlay lifecycle/exception-discipline gaps. After fresh-reviewer pass:

- I-2 is subsumed by spec TDB-E E-7 (same file/lines; E-7 already includes the `_log.debug(..., exc_info=True)` on remove failure). Marked DONE-BY-E7 below.
- I-9 was based on an inaccurate diagnosis; the fix is already in the code (super().on_unmount() is the last line of ThinkingWidget.on_unmount). REMOVED from this spec.
- I-10 was based on an inaccurate diagnosis; all three TGP-cleanup sites already pass `exc_info=True`. REMOVED from this spec.

Remaining issues:

1. **H-WO-1** — `ThinkingWidget._schedule_awaitable`: all exceptions from `asyncio.ensure_future` swallowed; mount failure leaves widget half-constructed.
2. **H-WO-3** — `AttachmentBar._highlight_existing`/`_sync_oldness_chip` defined only on `InlineImageBar`; bare `AttachmentBar` with `direction="inbound"` raises `AttributeError`.
3. **H-WO-4** — `ProseWidget._prerender_halfblock` worker-dispatch exception swallowed silently.
4. **H-WO-5** — `AssistantNameplate.watch()` registration failure swallowed; nameplate freezes at initial phase.
5. **H-WO-6** — `AssistantNameplate.hooks.register` failures swallowed; error styling never shows.
6. **H-WO-7** — `AssistantNameplate.on_unmount`: `hooks.unregister_owner` failure swallowed; hook leak, callbacks fire on dead widget.
7. **H-WO-9** — `MessagePanel.on_mount`: `OutputPanel` badge increment catches all exceptions, not just `NoMatches`.
8. **H-WO-12** — `StreamingCodeBlock.complete`: CSS class-removal `set_timer` failure swallowed silently.
9. **M-WO-4** — `_PlanEntry.on_key` escape stops the event only on successful focus restore; on failure the event leaks to the modal layer.
10. **M-WO-7** — `CopyableBlock.on_click`: clipboard exception swallowed silently; user pressing copy gets no feedback.

---

## Success Criteria

- `_schedule_awaitable` logs at `_log.exception` for non-`RuntimeError` failures.
- `AttachmentBar.add_image` does not raise `AttributeError` when called on the base class with `direction="inbound"`.
- Worker-dispatch failure in `_prerender_halfblock` logs at `_log.debug` with `exc_info=True`.
- `watch()` registration failure in nameplate logs at `_log.warning`.
- Nameplate `hooks.register` failures log at `_log.warning` per hook independently.
- `hooks.unregister_owner` failure in `on_unmount` logs at `_log.warning`; the hook leak is visible.
- `MessagePanel.on_mount` badge increment narrows `except` to `NoMatches`; other exceptions are logged.
- `StreamingCodeBlock.complete` set_timer failure logs at `_log.debug` and falls back to immediate `remove_class`.
- `_PlanEntry` escape calls `event.stop()` unconditionally (before the focus-restore try).
- `CopyableBlock.on_click` clipboard failure logs at `_log.warning` and shows a user-visible hint.
- `test_invariants.py`, `test_image_bar.py`, `test_tool_blocks.py`, `test_kb_layout_parity.py` green on affected files.

---

## Issues Catalogue

### I-1 (HIGH) — _schedule_awaitable swallows all exceptions
**File:** `hermes_cli/tui/widgets/thinking.py:38-44` (logger name in this file is `_log`, aliased to `logger`). `_schedule_awaitable` is a **module-level function** with signature `(value: object) -> None` — NOT a method. Preserve signature; do not add `self`.  
**Fix:**
```python
def _schedule_awaitable(value: object) -> None:
    if hasattr(value, "__await__"):
        try:
            asyncio.ensure_future(value)  # type: ignore[arg-type]
        except RuntimeError:
            _log.debug("_schedule_awaitable: no running event loop; awaitable dropped", exc_info=True)
        except Exception:
            _log.exception("_schedule_awaitable: unexpected failure; widget may be incomplete")
```
**Test:** `test_schedule_awaitable_logs_on_failure` — mock `asyncio.ensure_future` to raise `ValueError`; assert `_log.exception` called with a message mentioning `_schedule_awaitable`. Why: silent mount-time failure is the worst kind because the widget appears to work but is missing state.

### I-2 (DONE-BY-E7) — evict_old_turns silent remove failure
**Status:** Implemented by spec TDB-E E-7. No work in this spec. Verify post-merge that `widgets/output_panel.py::evict_old_turns` contains the `_log.debug("evict_old_turns: remove failed", exc_info=True)` line; if so, this issue closes.

### I-3 (HIGH) — AttachmentBar subclass method called from base
**File:** `hermes_cli/tui/widgets/inline_media.py` — call sites at lines **594** and **605** (drifted from spec's original 444/507). Subclass methods `_highlight_existing` / `_sync_oldness_chip` are defined only on `InlineImageBar` (around lines 686 / 694).  
**Fix:** Add `hasattr` guards at the call sites in `AttachmentBar.add_image`:
```python
if hasattr(self, "_highlight_existing"):
    self._highlight_existing(key)
...
if hasattr(self, "_sync_oldness_chip"):
    self._sync_oldness_chip(container)  # keep existing container arg from line 605
```
Pick `hasattr` over abstract no-op stubs because the base class is a mixin-shaped composition target and we don't want to silently no-op when a future subclass forgets the method.  
**Test:** `test_attachment_bar_inbound_no_crash` — instantiate bare `AttachmentBar(direction="inbound")`, call `add_image(...)`; assert no `AttributeError`. Why: regression-prone surface — InlineImageBar inherits and the call sites worked there by accident; a direct AttachmentBar mount crashes.

### I-4 (HIGH) — _prerender_halfblock silent worker dispatch failure
**File:** `hermes_cli/tui/widgets/prose.py:444-448`. Method is `_prerender_halfblock` (spec previously named `_prerender_line_images` — wrong).  
**Fix:**
```python
except Exception:
    _log.debug("_prerender_halfblock: worker dispatch failed; image will not render", exc_info=True)
```
**Test:** `test_prerender_image_dispatch_failure_logged` — mock the worker dispatch to raise; assert debug log message. Why: silent dispatch failure means an image never renders and we have no breadcrumb.

### I-5 (HIGH) — AssistantNameplate watch() failure silent
**File:** `hermes_cli/tui/widgets/nameplate.py:205-208`  
**Fix:**
```python
except Exception:
    _log.warning("nameplate: failed to register phase watcher; phase changes will not update nameplate", exc_info=True)
```
**Test:** `test_nameplate_watch_failure_logged` (add to `tests/tui/test_invariants.py` as a new gate, or to a nameplate-specific test file if one exists). Mock `watch()` to raise; assert warning logged.

### I-6 (HIGH) — nameplate hooks.register failures silent
**File:** `hermes_cli/tui/widgets/nameplate.py:210-215`  
**Fix:** Split into two independent try/except blocks so the failure of one hook does not mask the other. Preserve the existing call shape (`self.app.hooks.register(...)`, string keys, full kwargs `priority=100, name=...`):
```python
try:
    self.app.hooks.register("on_error_set", self._on_error_set, owner=self, priority=100, name="nameplate_error_set")
except Exception:
    _log.warning("nameplate: failed to register on_error_set hook", exc_info=True)
try:
    self.app.hooks.register("on_error_clear", self._on_error_clear, owner=self, priority=100, name="nameplate_error_clear")
except Exception:
    _log.warning("nameplate: failed to register on_error_clear hook", exc_info=True)
```
**Test:** `test_nameplate_hook_register_failure_logged` — mock `hooks.register` to raise on first call only; assert warning logged AND second hook still registered.

### I-7 (HIGH) — hooks.unregister_owner failure in on_unmount
**File:** `hermes_cli/tui/widgets/nameplate.py:233-237`  
**Fix:**
```python
except Exception:
    _log.warning("nameplate: hooks.unregister_owner failed; hooks may leak", exc_info=True)
```
**Test:** `test_nameplate_unregister_failure_logged_as_warning` — mock `unregister_owner` to raise; assert warning logged.

### I-8 (HIGH) — MessagePanel badge increment over-broad except
**File:** `hermes_cli/tui/widgets/message_panel.py:441-446` (drifted from spec's original 418-424). `NoMatches` is already imported in this file.  
**Fix:**
```python
try:
    op = self.app.query_one(OutputPanel)
    op._increment_anchored_pending_count()
except NoMatches:
    pass  # il-ex-1-exempt: OutputPanel not yet mounted; safe to skip
except Exception:
    _log.warning("message_panel: badge increment failed", exc_info=True)
```
**Test:** `test_message_panel_badge_increment_non_nomatch_logged` — mock `query_one` to raise `RuntimeError`; assert warning logged.

### I-9 (REMOVED) — stale: super order already correct
**Verification at HEAD:** `widgets/thinking.py:514-526` shows `super().on_unmount()` as the last statement; `_anim_surface = None` precedes it (correct order). Issue does not exist. No spec action.

### I-10 (REMOVED) — stale: exc_info already present
**Verification at HEAD:** All three `InlineImage` TGP cleanup sites in `widgets/inline_media.py` (around lines 222/238 and similar) already pass `exc_info=True` to `_log.debug`. No spec action.

### I-11 (HIGH) — StreamingCodeBlock CSS timer swallowed
**File:** `hermes_cli/tui/widgets/code_blocks.py:340-356`  
**Fix:** Replace the silent `pass` with a logged warning and an immediate fallback. The fallback's inner `except` MUST carry an `il-ex-1-exempt` justification because `_remove_class` itself can fail on detached DOM, and at that point we have nothing left to do.
```python
try:
    self.set_timer(0.6, lambda: self.remove_class("--browse-newly-anchored"))
except Exception:
    _log.debug("StreamingCodeBlock: failed to schedule class-removal timer; removing class immediately", exc_info=True)
    try:
        self.remove_class("--browse-newly-anchored")
    except Exception:  # il-ex-1-exempt: widget detached during fallback; safe to skip
        pass
```
**Test:** `test_streaming_code_block_timer_failure_logged` — mock `set_timer` to raise; assert debug logged AND class is removed immediately.

### I-12 (MED) — _PlanEntry escape doesn't stop event on focus-restore failure
**File:** `hermes_cli/tui/widgets/plan_panel.py:128-133`  
**Current state at HEAD:**
```python
elif event.key == "escape":
    try:
        self.app.query_one("#input-area").focus()
        event.stop()  # WID2-13: stop only on successful focus redirect
    except Exception:
        _log.warning("_PlanEntry escape: could not focus #input-area", exc_info=True)
```
The `_log.warning` is correct (no change needed there). The `event.stop()` is conditional on focus success, which lets the escape propagate to the modal layer on failure — that propagation closes overlays unintentionally.
**Fix:** Hoist `event.stop()` before the try and remove the inner one:
```python
elif event.key == "escape":
    event.stop()  # WID2-13 + TDB-I I-12: unconditional — must not leak to modal layer
    try:
        self.app.query_one("#input-area").focus()
    except Exception:
        _log.warning("_PlanEntry escape: could not focus #input-area", exc_info=True)
```
**Test:** `test_plan_entry_escape_stops_event` — mock `query_one` to raise; fire escape on a `_PlanEntry`; assert `event.stop()` was called (1 call). Why: escape must not surface to the modal layer regardless of whether focus restore succeeded.

### I-13 (MED) — CopyableBlock clipboard failure silent
**File:** `hermes_cli/tui/widgets/renderers.py:480-488`  
**Current state at HEAD:**
```python
try:
    self.app.theming.copy_text_with_hint(text)
except Exception:  # il-ex-1-exempt: swallow, intentional_fire_and_forget
    # widget absent during render update; skip gracefully
    pass
```
The `il-ex-1-exempt` justification is wrong: this is user-initiated (click on copy button); silent failure is a UX bug, not "intentional fire and forget". Replace with a logged warning AND user-visible hint:
**Fix:**
```python
try:
    self.app.theming.copy_text_with_hint(text)
except Exception:
    _log.warning("CopyableBlock: clipboard copy failed", exc_info=True)
    try:
        self.app.theming.flash_hint("Copy failed — check clipboard access", duration=2.0)  # deliberate override of the 1.5s default

    except Exception:  # il-ex-1-exempt: theming unavailable during teardown; nothing left to surface
        pass
```
**Test:** `test_copyable_block_clipboard_failure_shows_hint` — mock `copy_text_with_hint` to raise; click copy; assert `_log.warning` called AND `flash_hint` called with the expected message. Why: silent clipboard failure leaves the user unsure whether the copy worked.

---

## Cross-spec note

I-2 is owned by spec TDB-E E-7. Both modify `widgets/output_panel.py::evict_old_turns`. Implementation order in the combined worktree: E-7 first; I-2 verifies as already-implemented.

---

## Implementation Order

1. I-8 (narrow `except NoMatches`) — one-line edit; do early to reduce surface.
2. I-12 (unconditional `event.stop()`) — small edit.
3. I-11 (CSS timer fallback + log) — small but adds an exempt.
4. I-5, I-6, I-7 (nameplate logging) — adjacent edits in one file.
5. I-1 (schedule_awaitable split) — adjacent to I-9 region in thinking.py.
6. I-4 (prerender log) — single-line debug add.
7. I-3 (AttachmentBar `hasattr` guard) — two-call-site edit.
8. I-13 (clipboard feedback + warning).

(I-2, I-9, I-10 require no work — verify only.)

---

## Tests Required

| Test | File | Key assertion (WHY) |
|---|---|---|
| `test_schedule_awaitable_logs_on_failure` | `tests/tui/test_tool_body_renderer_regression.py` | `_log.exception` called on non-RuntimeError — silent mount failure makes widget look fine while it is missing state |
| `test_attachment_bar_inbound_no_crash` | `tests/tui/test_image_bar.py` | bare AttachmentBar(direction="inbound") + add_image() raises no AttributeError — subclass-method assumption was undocumented |
| `test_prerender_image_dispatch_failure_logged` | `tests/tui/test_tool_body_renderer_regression.py` | debug log on worker-dispatch failure — without it, an image silently never renders |
| `test_nameplate_watch_failure_logged` | `tests/tui/test_invariants.py` (new gate) | warning on watcher failure — silent failure freezes nameplate at initial phase |
| `test_nameplate_hook_register_failure_logged` | `tests/tui/test_invariants.py` (new gate) | warning on register failure AND second hook still registers — split try/except matters |
| `test_nameplate_unregister_failure_logged_as_warning` | `tests/tui/test_invariants.py` (new gate) | warning on unregister failure — hook leak should be visible |
| `test_message_panel_badge_increment_non_nomatch_logged` | `tests/tui/test_tool_blocks.py` | non-NoMatches exception logged as warning — broad swallow hid real failures |
| `test_streaming_code_block_timer_failure_logged` | `tests/tui/test_tool_blocks.py` | debug log + immediate fallback remove_class — class must come off even when timer fails |
| `test_plan_entry_escape_stops_event` | `tests/tui/test_kb_layout_parity.py` | `event.stop()` called even when focus restore raises — escape must not surface to modal |
| `test_copyable_block_clipboard_failure_shows_hint` | `tests/tui/test_tool_blocks.py` | warning logged AND `flash_hint` called — user must learn copy failed |
