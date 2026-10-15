# Spec E — Overlay + Animation Correctness

**Status:** IMPLEMENTED
**Date:** 2026-05-17
**Branch base:** `feat/textual-migration`
**Addresses:** OVL-1, OVL-2, OVL-3, OVL-4; ANIM-1, ANIM-2, ANIM-5, ANIM-6 (from `audit_2026_05_17_part_anim_overlays.md`)
**Test file:** `tests/tui/test_overlay_anim_fixes.py` (new) + extensions to `test_anim_overlay.py`, `test_anim_engines_new.py`
**Estimated tests:** ~24
**Owner paths touched:** `hermes_cli/tui/overlays/interrupt.py`, `hermes_cli/tui/overlays/reference.py`, `hermes_cli/tui/overlays/context_menu.py`, `hermes_cli/tui/tools_overlay.py`, `hermes_cli/tui/browse_minimap.py`, `hermes_cli/tui/drawbraille_overlay.py`, `hermes_cli/tui/character_pacer.py`, `hermes_cli/tui/sdf_morph.py`

---

## Summary

Eight fixes across overlays and animation:
- Interrupt overlay focus-capture order (OVL-1).
- Tools overlay self-dismiss BINDINGS invisible (OVL-2).
- BrowseMinimap missing on_unmount + stale anchor reads (OVL-3, ANIM-2).
- Reference overlay stale widget ref on focus restore (OVL-4).
- Drawbraille overlay timer leak — needs ManagedTimerMixin (ANIM-1).
- CharacterPacer 3-strike stop leaves dead buffer (ANIM-5).
- SDFBaker unguarded dict lookup KeyError race (ANIM-6).

---

## OVL-1 — Interrupt overlay focus-capture order (HIGH)

### Problem
`overlays/interrupt.py:393–418` — in `_activate()`, `add_class("--visible")` and `self.display = True` (lines 393–394) fire BEFORE `self._capture_focus_caller()` (line 418). Setting `display=True` can trigger Textual's focus-arbitration pass, so by the time `_capture_focus_caller` reads `app.focused`, the overlay may already hold focus. Result: on dismiss, focus returns to the overlay itself (now being detached) rather than the original caller.

### Fix
In `_activate()`, move the `_capture_focus_caller()` call to the very first statement, before any `add_class` or `display` mutation:
```python
def _activate(self, payload: ...) -> None:
    self._capture_focus_caller()              # FIRST — read app.focused before any visibility change
    ...
    self.add_class("--visible")
    self.display = True
    ...
```

### Tests (3)
- `test_interrupt_overlay_captures_caller_before_focus_change`
- `test_interrupt_overlay_restores_to_pre_show_focused_widget`
- `test_interrupt_overlay_restore_handles_detached_caller`

---

## OVL-2 — Tools overlay self-dismiss BINDINGS invisible (HIGH)

### Problem
Per memory `feedback_textual_mixin_bindings_invisible.md`: non-DOMNode mixin BINDINGS are invisible to Textual. Tools overlay (and other overlays) inheriting their escape binding from a mixin → escape silently does nothing.

### Fix
Move escape BINDINGS directly onto each overlay class (not the mixin). One escape binding per overlay class, action `dismiss` or `pop_screen`.

Audit scope: `hermes_cli/tui/overlays/interrupt.py`, `hermes_cli/tui/overlays/reference.py`, `hermes_cli/tui/tools_overlay.py`, `hermes_cli/tui/overlays/context_menu.py`. `skill_picker.py` already has BINDINGS on the class (already fixed). `tooltip.py` and `min_size_overlay.py` have no escape BINDINGS at all — out of scope.

### Tests (4)
- `test_tools_overlay_escape_dismisses` — instantiate, press escape, assert hidden.
- `test_context_menu_escape_dismisses`
- `test_reference_overlay_escape_dismisses`
- `test_skill_picker_escape_dismisses`

---

## OVL-3 — BrowseMinimap missing on_unmount (HIGH)

### Problem
`browse_minimap.py:49-77` registers skin callback + watches `OutputPanel.scroll_y` in `on_mount`, no `on_unmount`. Relies on "leaf widget" exemption that no longer holds (panel can be re-mounted on layout change → duplicate callbacks).

### Fix
Add:
```python
def on_unmount(self) -> None:
    # il-ex-1-exempt: expected during teardown
    try:
        self._svc_skin.unregister(self._skin_callback)
    except (NoMatches, KeyError):
        pass
    self._scroll_watcher_handle.cancel()
```

Note: the `il-ex-1-exempt` comment must be on the line IMMEDIATELY preceding the `try` statement — NOT inline on `pass` — per `feedback_il_a1_preceding_line.md`.

Store the handles returned by register/watch so they can be cleanly removed.

### Tests (2)
- `test_browse_minimap_unmount_unregisters_skin_callback`
- `test_browse_minimap_remount_does_not_duplicate_callbacks`

---

## OVL-4 — Reference overlay stale widget ref on restore (HIGH)

### Problem
Reference overlay stores `_restore_widget` on show; if the widget is detached during the overlay's lifetime (e.g. panel re-mount), restore raises and the user is left with focus on root.

### Fix
On restore:
```python
def on_dismiss(self) -> None:
    target = self._restore_widget
    self._restore_widget = None
    if target is None:
        return
    if not target.is_attached:
        # walk DOM for a fallback
        target = self.app.query_one("#input-area", expect_type=None)
    try:
        target.focus()
    except NoMatches:
        _log.debug("reference overlay restore: no input-area; focus drops to root")
```

### Tests (2)
- `test_reference_overlay_restore_widget_detached_falls_back`
- `test_reference_overlay_restore_widget_attached_focuses_it`

---

## ANIM-1 — DrawbrailleOverlay timer leak surface (HIGH)

### Problem
`drawbraille_overlay.py` manages `_anim_handle`, `_auto_hide_handle`, and an SDF worker handle directly. No `ManagedTimerMixin` → individual cancellations on every code path; easy to miss one. Memory pattern.

### Fix
Inherit `ManagedTimerMixin` (`hermes_cli/tui/managed_timer_mixin.py`); replace direct `set_timer(...)` calls with `self._register_timer(self.set_timer(...))`. The mixin's `on_unmount` (via `_stop_all_managed()`) cancels all registered handles.

For the SDF worker, hold the worker ref returned by `@work` and call `.cancel()` in `on_unmount`.

### Tests (3)
- `test_drawbraille_overlay_inherits_managed_timer_mixin`
- `test_drawbraille_overlay_unmount_cancels_all_timers`
- `test_drawbraille_overlay_unmount_cancels_sdf_worker`

---

## ANIM-2 — BrowseMinimap reads stale app._browse_anchors (HIGH)

### Problem
`browse_minimap.py:110-111` reads `app._browse_anchors` / `app._browse_cursor`. Per memory `feedback_browse_service_anchor_owner.md` + MMP-M4: `BrowseService` is the owner; app copies are stale.

### Fix
Add read-only properties on `BrowseService` (`hermes_cli/tui/services/browse.py`):
```python
@property
def browse_anchors(self):
    return self._browse_anchors

@property
def browse_cursor(self):
    return self._browse_cursor
```
Then update `browse_minimap.py:110–111` to:
```python
anchors = self.app._svc_browse.browse_anchors
cursor = self.app._svc_browse.browse_cursor
```
(Rationale: public property avoids leaking private attr naming across two files, making future renames safer.)

### Tests (2)
- `test_browse_minimap_reads_browse_service_not_app`
- `test_browse_service_owns_anchor_state` — assert app no longer carries `_browse_anchors` attribute (or it's a thin proxy).

---

## ANIM-5 — CharacterPacer 3-strike stop leaves dead buffer (HIGH)

### Problem
`character_pacer.py:176–181` — after 3 consecutive `_on_reveal` failures (`_reveal_failure_count >= 3`), `self.stop()` is called but `_buf` is not cleared. The field tracking this is `_reveal_failure_count` (line 50), NOT "empty drains". Next `feed()` call re-arms the timer with stale characters buffered from the failed reveal sequence.

### Fix
```python
if self._reveal_failure_count >= 3:
    _log.error("CharacterPacer: stopping after 3 consecutive on_reveal failures")
    self._buf.clear()      # NEW — prevent stale buffer re-arming on next feed()
    self.stop()
```

### Tests (2)
- `test_character_pacer_3_reveal_failures_clears_buffer`
- `test_character_pacer_feed_after_stop_starts_with_clean_state`

---

## ANIM-6 — SDFBaker unguarded dict KeyError (HIGH)

### Problem
`sdf_morph.py:115-119` — `SDFBaker.get(ch)` is `self._cache[ch]`. Once `ready.is_set()`, baker may not have baked the *current* `char_a` (text-change race during engine swap). Raises KeyError into the overlay tick path → silent overlay crash.

### Fix
```python
def get(self, ch: str) -> SDFTile | None:
    if not self.ready.is_set():
        return None
    return self._cache.get(ch)  # .get, not [ch]
```

Caller in overlay tick checks for `None` and falls back to skeleton glyph.

### Tests (2)
- `test_sdf_baker_get_returns_none_for_unbaked_char`
- `test_sdf_overlay_tick_handles_none_tile_gracefully`

---

## Files Changed

**Modified:**
- `hermes_cli/tui/overlays/interrupt.py` — OVL-1 (focus capture before visibility mutation)
- `hermes_cli/tui/overlays/reference.py` — OVL-4 (stale widget ref on restore)
- `hermes_cli/tui/overlays/context_menu.py` — OVL-2 (BINDINGS on class)
- `hermes_cli/tui/tools_overlay.py` — OVL-2 (BINDINGS on class)
- `hermes_cli/tui/browse_minimap.py` — OVL-3 (on_unmount), ANIM-2 (read from BrowseService)
- `hermes_cli/tui/drawbraille_overlay.py` — ANIM-1 (ManagedTimerMixin migration)
- `hermes_cli/tui/character_pacer.py` — ANIM-5 (clear buf on 3-strike stop)
- `hermes_cli/tui/sdf_morph.py` — ANIM-6 (dict .get instead of [])
- `hermes_cli/tui/services/browse.py` — ANIM-2 (add browse_anchors/browse_cursor properties)

**New:**
- `tests/tui/test_overlay_anim_fixes.py` — 20 new tests
- Extensions added to `tests/tui/test_anim_overlay.py` and `tests/tui/test_anim_engines_new.py` — 4 tests

---

## Implementation order

1. ANIM-2 (one-line fix — independent).
2. ANIM-5, ANIM-6 (small, independent).
3. ANIM-1 (mixin migration — touches drawbraille).
4. OVL-2 (BINDINGS sweep — touches multiple overlays).
5. OVL-1 (interrupt focus order — depends on OVL-2 for testability).
6. OVL-3, OVL-4 (independent, late).

---

## Test file layout

```python
# tests/tui/test_overlay_anim_fixes.py
class TestInterruptFocusOrder: ...        # 3 (OVL-1)
class TestOverlayEscapeBindings: ...      # 4 (OVL-2)
class TestBrowseMinimapUnmount: ...       # 2 (OVL-3)
class TestReferenceOverlayRestore: ...    # 2 (OVL-4)
class TestDrawbrailleTimerMixin: ...      # 3 (ANIM-1)
class TestBrowseMinimapAnchorOwner: ...   # 2 (ANIM-2)
class TestCharacterPacerStrike: ...       # 2 (ANIM-5)
class TestSDFBakerGet: ...                # 2 (ANIM-6)
# Total: 20 new + 4 in existing files = 24
```
