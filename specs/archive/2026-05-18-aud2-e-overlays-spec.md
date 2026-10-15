# Overlays — AUD2-OV Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** H-OV-1..4, M-OV-1, M-OV-3..6, L-OV-1..4 (13 issues; M-OV-2 is a false positive — dropped)
**Test file:** `tests/tui/test_aud2_ov_overlays.py`
**Estimated tests:** 16

---

## Summary

Closes 13 overlay-stack issues (M-OV-2 dropped as false positive). Highs all relate to modal push/pop
hygiene: InterruptOverlay double-push on replace/preempt paths,
dismiss without registration check on no-payload branch, ContextMenu
orphan push on loser coroutine abort, and ContextMenu focus-restore
guarded by a post-remove condition that is always False.

No new overlay classes; no concept changes.

---

## H-OV-1 — InterruptOverlay double-push on replace/preempt path

### Problem
`overlays/interrupt.py:274-275` (replace path) and `291-292` (preempt
path) each call `self.app.push_modal(self)` synchronously, then schedule
`call_after_refresh(self._activate, payload)`.  `_activate` at line 435
calls `push_modal(self)` again unconditionally and sets
`_modal_registered = True` (line 436).  Result: two pushes, one pop on
teardown — stale stack entry.

### Fix
Two-part fix.

**Part A — set `_modal_registered = True` after each pre-push** (lines 275, 292):

```python
# overlays/interrupt.py, replace/preempt pre-push blocks (~lines 274-282 and 291-299)
try:
    self.app.push_modal(self)  # type: ignore[attr-defined]
    self._modal_registered = True  # ← add this line after push_modal succeeds
except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
    _log.debug("InterruptOverlay.present: pre-push for replace failed", exc_info=True)
```

Apply the same `self._modal_registered = True` assignment after the preempt
pre-push at line 292.

**Part B — guard the push inside `_activate`** so it is skipped when Part A
already registered the slot:

```python
# overlays/interrupt.py, in _activate(), around line 434-436
if not self._modal_registered:
    try:
        self.app.push_modal(self)  # type: ignore[attr-defined]
        self._modal_registered = True
    except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
        _log.debug("InterruptOverlay._activate: push_modal failed", exc_info=True)
```

**Why both parts are needed:** `_teardown_current` clears `_modal_registered = False`
(line 534 of `_teardown_current`). Then the pre-push at lines 275/292 runs —
but without Part A, it does not re-set the flag. When `_activate` runs later,
`_modal_registered` is still `False`, so Part B's guard fires and pushes a
second time. Part A ensures the flag tracks the pre-push; Part B ensures
`_activate` never double-pushes.

### Tests (2)
- `test_h_ov_1_replace_does_not_double_push` — patches `app.push_modal`
  as a counter; calls `present(replace=True)` when a payload is active;
  asserts push was called exactly once across the entire
  replace+activate cycle (not twice).
- `test_h_ov_1_preempt_does_not_double_push` — same setup with
  `present(preempt=True)`; asserts push count == 1.

---

## H-OV-2 — `dismiss_overlay` pops without `_modal_registered` check on no-payload branch

### Problem
`overlays/interrupt.py:362`. Inside `dismiss_overlay`, the else-branch
(entered when `_current_payload is None`) calls `self.app.pop_modal(self)`
unconditionally.  If the overlay was never activated (or was already popped
via `_teardown_current`), this pops a stale slot, corrupting the modal stack.

### Fix
Replace the unconditional pop at line 362 with a `_modal_registered` guard:

```python
# overlays/interrupt.py, in dismiss_overlay(), else-branch (~line 356-364)
if self._modal_registered:
    try:
        self.app.pop_modal(self)  # type: ignore[attr-defined]
        self._modal_registered = False
    except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
        _log.debug("InterruptOverlay.dismiss_overlay: pop_modal failed", exc_info=True)
else:
    _log.debug(
        "InterruptOverlay.dismiss_overlay: no payload and not registered — "
        "unexpected route"
    )
```

Remove the now-redundant `on_stack` introspection (lines 349-356) since
`_modal_registered` is the authoritative source of truth.

### Tests (2)
- `test_h_ov_2_dismiss_no_payload_no_push_does_nothing` — creates an
  `InterruptOverlay` with `_modal_registered = False` and `_current_payload = None`;
  patches `app.pop_modal`; calls `dismiss_overlay()`; asserts `pop_modal`
  was never called (no spurious pop on empty stack).
- `test_h_ov_2_dismiss_clears_flag` — sets `_modal_registered = True`,
  `_current_payload = None`; patches `app.pop_modal`; calls `dismiss_overlay()`;
  asserts `pop_modal` called once and `_modal_registered` is `False` afterward.

---

## H-OV-3 — ContextMenu loser-coroutine orphan push

### Problem
`context_menu.py:249-292`. `show()` claims the modal slot synchronously at
lines 257-261 (pop old slot if `--modal` in classes, push, add `--modal`)
before any `await`.  Two concurrent rapid right-clicks therefore serialize
correctly at the push: the second call pops the first slot and pushes a new
one.  However, when a loser coroutine is aborted at the early-return guards
(line 269: `if self._show_token != my_token: return`, line 291: same check),
it returns WITHOUT calling `pop_modal`.  The winner already pushed a new slot
on its way in, so the loser's orphan slot remains on the stack — one extra
entry that is never popped.

### Fix
Add an explicit `pop_modal(self)` on each early-return path:

```python
# context_menu.py, in show(), at line 269-270
if self._show_token != my_token:
    try:
        self.app.pop_modal(self)
    except AttributeError:  # il-ex-1-exempt: swallow
        pass
    return

# context_menu.py, in show(), at line 291-292
if self._show_token != my_token:
    try:
        self.app.pop_modal(self)
    except AttributeError:  # il-ex-1-exempt: swallow
        pass
    return
```

### Tests (2)
- `test_h_ov_3_concurrent_show_clears_loser_push` — patches
  `app.push_modal` and `app.pop_modal` as counters; simulates two
  concurrent `show()` calls where the second increments `_show_token`
  before the first's first await returns; drives the first coroutine to
  its early-return path; asserts `pop_modal` call count equals
  `push_modal` call count (balanced stack; no orphan entry).
- `test_h_ov_3_normal_show_unchanged` — single `show()` call with no
  concurrency; asserts `pop_modal` is NOT called during the show path
  (normal flow does not pop its own slot).

---

## H-OV-4 — ContextMenu focus restore guarded by post-remove condition that is always False

### Problem
`context_menu.py:332-343`.  `dismiss_overlay` calls `remove_class("--visible")`
at line 332, then `pop_modal` at line 335, then at line 338 checks
`self.app.focused is self` before calling `target.focus()`.  Removing
`--visible` causes Textual to move focus off `ContextMenu` synchronously,
so the guard at line 338 is always `False` by the time it is evaluated —
focus restore is silently skipped every time.

### Fix
Restore focus BEFORE `remove_class("--visible")` and drop the stale
`self.app.focused is self` precondition.  Use the existing
`_restore_focus_to()` method (already defined at line 303) to obtain the
target:

```python
# context_menu.py, dismiss_overlay(), replacing lines 332-343
target = self._restore_focus_to()  # capture before any state mutation (already line 325)
# W-8 / R-2: browse-focused restore (already lines 327-331 — no change)
...
# Restore focus FIRST, then hide
if target is not None:
    try:
        if target.is_mounted:
            target.focus()
    except Exception:
        logger.debug("ContextMenu.dismiss_overlay: focus restore failed", exc_info=True)
self.remove_class("--visible")
self.remove_class("--modal")
try:
    self.app.pop_modal(self)
except AttributeError:  # il-ex-1-exempt: swallow
    pass
# Remove the old `if target is not None and self.app.focused is self:` block entirely.
```

Note: `_restore_focus_to()` is the correct method name (defined at line
303); do NOT introduce a new `_prev_focus_or_fallback()` method.

### Tests (2)
- `test_h_ov_4_focus_restored_after_dismiss` — mounts a stub widget as
  `_prev_focus`; calls `dismiss_overlay()`; asserts the stub's `focus()`
  was called AND `--visible` was removed (focus happened before hide, so
  the call is not suppressed by the old guard).
- `test_h_ov_4_no_target_no_crash` — sets `_prev_focus = None` and
  `super()._restore_focus_to()` returns `None`; calls `dismiss_overlay()`;
  asserts no exception raised and `--visible` removed.

---

## M-OV-1..6

### M-OV-1 — MinSizeBackdrop push_modal order in app.py

**File:line:** `app.py:1173-1176`

**Problem:** `_evaluate_min_size_overlay` calls `self.push_modal(backdrop)`
at line 1175 BEFORE `self.screen.mount(backdrop)` at line 1176.  Pushing a
widget onto the modal stack before it is mounted means Textual's focus
arbitration fires for an unmounted widget — this can cause a
`NoMatches`/`NodeError` during focus resolution.  The correct order is:
mount first, then push.

**Fix:**
```python
# app.py, _evaluate_min_size_overlay(), lines 1173-1176
if too_small and not existing:
    backdrop = MinSizeBackdrop(w, h)
    self.screen.mount(backdrop)   # mount first
    self.push_modal(backdrop)     # then register with modal stack
```

**Test (1):**
- `test_m_ov_1_minsizebackdrop_mount_before_push` — patches
  `screen.mount` and `app.push_modal` to record call order; triggers
  `_evaluate_min_size_overlay` with a too-small size; asserts
  `screen.mount` was called before `push_modal` (not after).

### M-OV-2 — MinSizeBackdrop dismiss_overlay pass-through is correct; helper not needed

**Resolution:** `MinSizeBackdrop.dismiss_overlay` intentionally does
`pass` (line 99-100) because removal is controlled exclusively by
`_evaluate_min_size_overlay` via `bd.remove()`, which triggers
`ModalOverlayMixin.on_unmount` → `pop_modal`.  No `_modal_registered`
helper is needed here.  M-OV-2 as originally drafted is a false positive
— drop it.

_(M-OV-2 is removed from the issue list; total issues adjusted to 13.)_

### M-OV-3 — Deferred focus call in InterruptOverlay._activate not guarded

**File:line:** `overlays/interrupt.py:461`

**Problem:** `call_after_refresh(self.focus)` defers a focus call.  If
the overlay is torn down before the refresh fires (e.g. rapid present +
dismiss), `self.focus()` executes on an unmounted or invisible widget,
raising a Textual error.

**Fix:**
```python
# overlays/interrupt.py, in _activate(), around line 461
def _safe_focus():
    if self.is_mounted and self.display:
        try:
            self.focus()
        except Exception:  # il-ex-1-exempt: non-critical focus call; failure is safe to ignore
            _log.debug("InterruptOverlay._activate: deferred focus failed", exc_info=True)
try:
    self.call_after_refresh(_safe_focus)
except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
    _safe_focus()
```

**Test (1):**
- `test_m_ov_3_deferred_focus_skipped_when_unmounted` — patches
  `self.is_mounted = False`; triggers `_activate` with a dummy payload;
  runs the deferred callback; asserts `self.focus` was NOT called.

### M-OV-4 — SkillPickerOverlay._dispatch_selected stash/restore not in try/finally

**File:line:** `overlays/skill_picker.py:368-372`

**Problem:** `_stash_draft_before_dispatch` at line 368 runs before
`inp.action_submit()` at line 371.  If `action_submit` raises, the bare
`except Exception` at line 373 only logs — `_restore_draft_after_dispatch`
at line 372 is never reached, leaving the composer stash in a corrupt
state.

**Fix:**
```python
# overlays/skill_picker.py, in _dispatch_selected()
try:
    self._stash_draft_before_dispatch(inp)
    inp.focus()
    inp.value = f"${candidate.name}"
    inp.action_submit()
finally:
    self._restore_draft_after_dispatch(inp)
```

Remove the old `except Exception` block (the `finally` handles cleanup
regardless of success or failure; callers of `_dispatch_selected` should
see the original exception propagate if unexpected).

**Test (1):**
- `test_m_ov_4_restore_draft_fires_on_submit_exception` — stubs
  `inp.action_submit` to raise; calls `_dispatch_selected`; asserts
  `_restore_draft_after_dispatch` was called exactly once even though
  `action_submit` raised (draft always restored).

### M-OV-5 — ContextMenu dismiss_overlay double-fire on on_blur + Esc

**File:line:** `context_menu.py:321-324`

**Problem:** `on_blur` calls `dismiss_overlay()` (line 350). The concern
is that `dismiss_overlay` might bump `_show_token` before the `has_class("--visible")`
guard, invalidating an in-flight `show()` coroutine when `on_blur` fires on an
already-hidden menu.

**Verified status — already resolved in HEAD:** Inspecting current source shows:
- Line 321: `if not self.has_class("--visible"): return`
- Line 324: `self._show_token += 1`

The `_show_token` increment is already AFTER the early-return guard. An
`on_blur` on a hidden menu hits the `return` at line 321 and never reaches
line 324. This issue is resolved; no code change needed.

**Test (1):**
- `test_m_ov_5_on_blur_after_dismiss_does_not_bump_token` — dismisses the
  menu (removes `--visible`); records `_show_token`; fires `on_blur()`
  again; asserts `_show_token` did NOT change (regression guard: confirms the
  `_show_token` bump stays guarded if code is refactored in the future).

### M-OV-6 — TooltipMixin stale `_tooltip_widget` when mount raises

**File:line:** `tooltip.py:113-117`

**Problem:** `_show_tooltip` (lines 100-119) stores `self._tooltip_widget = t`
at line 112 before calling `self.app.screen.mount(t)` at line 114.  The inner
`except` at line 115-117 clears `_tooltip_widget` when `mount` raises.  But the
outer `except` at line 118-119 only logs — if `mount` succeeds but subsequent
Textual DOM work unmounts `t` immediately (a race), `_tooltip_widget` holds a
reference to a detached widget that `_dismiss_tooltip` will try to `.remove()`,
raising again.

**Fix:**
After the inner `except` block, add a post-mount check that nulls
`_tooltip_widget` when the widget is not (or no longer) mounted after a
nominally successful `screen.mount` call.  Also add an explicit `return` in
the except block so the outer try does not fall through to the stale-ref
state:

```python
# tooltip.py, inside _show_tooltip(), inner try block (lines 113-117)
try:
    self.app.screen.mount(t)  # type: ignore[attr-defined]
except Exception:  # il-ex-1-exempt: DuplicateIds or other mount failure; widget reference already stored
    _log.debug("TooltipMixin._show_tooltip: screen.mount failed", exc_info=True)
    self._tooltip_widget = None
    return  # don't fall through to stale-ref state
# After successful mount, verify widget is actually in the DOM
if not t.is_mounted:
    _log.debug("TooltipMixin._show_tooltip: tooltip detached immediately after mount")
    self._tooltip_widget = None
```

**Test (1):**
- `test_m_ov_6_stale_tooltip_widget_cleared` — stubs `screen.mount` to
  succeed but sets `t.is_mounted = False`; calls `_show_tooltip()`; asserts
  `_tooltip_widget` is `None` (stale reference cleared, not retained).

---

## L-OV-1..4

### L-OV-1 — KeymapOverlay on_resize skips visibility check

**File:line:** `widgets/overlays.py:425-433`

**Problem:** `KeymapOverlay.on_resize` recomputes layout on every resize
event regardless of whether the overlay is visible, wasting CPU when hidden.

**Fix:** Add early-return at the top of `on_resize`:
```python
if not self.has_class("--visible"):
    return
```

**Test (1):**
- `test_l_ov_1_keymap_resize_skipped_when_hidden` — removes `--visible`
  from `KeymapOverlay`; fires `on_resize`; asserts `_update_content` was
  NOT called.

### L-OV-2 — HistorySearchOverlay on_resize needs resize throttle

**File:line:** `widgets/overlays.py:909-924`

**Problem:** `HistorySearchOverlay.on_resize` already returns early when
not visible (line 910) and deduplicates on `_last_render_w` (line 917-918).
However it calls `_render_results` (an O(n) re-render) synchronously on every
pixel-width change, causing jank during terminal resize drags.

**Fix:** Throttle via a debounce timer — cancel any pending timer, start a
100 ms one-shot that calls `_render_results`:

```python
# widgets/overlays.py, HistorySearchOverlay.on_resize
def on_resize(self) -> None:
    if not self.has_class("--visible"):
        return
    try:
        new_w = self.app.size.width
    except Exception:
        _log.debug("HistorySearchOverlay.on_resize: app size unavailable", exc_info=True)
        return
    if new_w == self._last_render_w:
        return
    self._last_render_w = new_w
    if getattr(self, "_resize_debounce", None) is not None:
        try:
            self._resize_debounce.stop()
        except Exception:
            pass
    try:
        query = self.query_one("#history-search-input", Input).value
    except NoMatches:  # il-ex-1-exempt: swallow
        query = ""
    self._resize_debounce = self.set_timer(  # il-timer-exempt: stored in handle; stopped on next resize or unmount
        0.1, lambda: self._render_results(query)
    )
```

Add `self._resize_debounce: object = None` to `__init__`.

**Test (1):**
- `test_l_ov_2_history_search_resize_debounced` — fires `on_resize` three
  times in quick succession with different widths; asserts `_render_results`
  was called at most once (debounce timer collapsed repeated calls into one).

### L-OV-3 — tools_overlay action_dismiss_overlay missing re-entry guard

**File:line:** `tools_overlay.py:665-685`

**Problem:** `action_dismiss_overlay` is `async`; if triggered twice
rapidly (e.g. Esc key repeat), two coroutines can run concurrently through
the state-save and `dismiss_overlay()` call.

**Fix:** Add a `_dismissing` flag checked at the top:

```python
# tools_overlay.py, action_dismiss_overlay
async def action_dismiss_overlay(self) -> None:
    if getattr(self, "_dismissing", False):
        return
    self._dismissing = True
    try:
        ...existing body...
    finally:
        self._dismissing = False
```

Add `self._dismissing: bool = False` to `__init__`.

**Test (1):**
- `test_l_ov_3_dismiss_overlay_not_reentrant` — patches `dismiss_overlay`
  to be slow (records calls); fires `action_dismiss_overlay` twice
  concurrently; asserts `dismiss_overlay` called exactly once (second entry
  returned early).

### L-OV-4 — Unused `prev` local in _ContextItem.on_click

**File:line:** `context_menu.py:79-81`

**Problem:** `_ContextItem.on_click` captures `prev = menu._prev_focus` at
line 79 but never uses `prev` — focus restore is handled by
`ContextMenu.dismiss_overlay` via `_restore_focus_to()`.  The unused
capture is dead code and misleads readers into thinking this site performs
focus restore.

**Fix:** Delete lines 77-81 (the `try` block that captures `prev`):

```python
# Remove:
try:
    menu = self.app.query_one(ContextMenu)
    prev = menu._prev_focus
except (NoMatches, AttributeError):  # il-ex-1-exempt: swallow
    prev = None
```

`menu` is not used elsewhere in `on_click`; the entire block is dead.

**Test (1):**
- `test_l_ov_4_on_click_no_prev_capture` — AST-checks `_ContextItem.on_click`
  source; asserts the variable name `prev` does not appear (dead assignment
  removed).

---

## Implementation order

1. **H-OV-1, H-OV-2** — `overlays/interrupt.py` together (share
   `_modal_registered` field; no dependency between them but touch same
   file).
2. **H-OV-3** — `context_menu.py` (loser pop on early-return).
3. **H-OV-4** — `context_menu.py` (focus-restore ordering; must come after
   H-OV-3 so both edits are in the same file pass).
4. **M-OV-1** — `app.py` (mount-before-push order for MinSizeBackdrop).
5. **M-OV-3** — `overlays/interrupt.py` (deferred focus guard; same file
   as H-OV-1/H-OV-2, separate commit).
6. **M-OV-4** — `overlays/skill_picker.py` (independent).
7. **M-OV-5** — No code change (already resolved in HEAD); add regression test only.
8. **M-OV-6** — `tooltip.py` (independent).
9. **L-OV-1, L-OV-2** — `widgets/overlays.py` (same file, batch).
10. **L-OV-3** — `tools_overlay.py` (independent).
11. **L-OV-4** — `context_menu.py` (dead-code removal; independent).

---

## Test file layout

```python
class TestHOV1InterruptDoublePush:        # 2 tests
    test_h_ov_1_replace_does_not_double_push
    test_h_ov_1_preempt_does_not_double_push

class TestHOV2InterruptDismissCheck:      # 2 tests
    test_h_ov_2_dismiss_no_payload_no_push_does_nothing
    test_h_ov_2_dismiss_clears_flag

class TestHOV3ContextMenuRace:            # 2 tests
    test_h_ov_3_concurrent_show_clears_loser_push
    test_h_ov_3_normal_show_unchanged

class TestHOV4ContextMenuFocusOrder:      # 2 tests
    test_h_ov_4_focus_restored_after_dismiss
    test_h_ov_4_no_target_no_crash

class TestMOV1MinSizeMount:               # 1 test
    test_m_ov_1_minsizebackdrop_mount_before_push

class TestMOV3InterruptFocus:             # 1 test
    test_m_ov_3_deferred_focus_skipped_when_unmounted

class TestMOV4SkillDispatch:              # 1 test
    test_m_ov_4_restore_draft_fires_on_submit_exception

class TestMOV5ContextTokenBump:           # 1 test
    test_m_ov_5_on_blur_after_dismiss_does_not_bump_token

class TestMOV6TooltipStale:              # 1 test
    test_m_ov_6_stale_tooltip_widget_cleared

class TestLOVPolish:                      # 4 tests
    test_l_ov_1_keymap_resize_skipped_when_hidden
    test_l_ov_2_history_search_resize_debounced
    test_l_ov_3_dismiss_overlay_not_reentrant
    test_l_ov_4_on_click_no_prev_capture

# Total: 16 tests
```
