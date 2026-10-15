# [Modal Arbiter] — SPEC-MOD Audit Fix

**Status:** IMPLEMENTED
**Date:** 2026-05-03
**Branch base:** `feat/textual-migration`
**Addresses:** MOD-H1, MOD-M1, MOD-M2, MOD-M3, MOD-M4, MOD-M5, MOD-M6, MOD-L1, MOD-L2, MOD-L3, MOD-L4, MOD-L5
**Test file:** `tests/tui/test_modal_arbiter.py`
**Estimated tests:** 10 (10 new tests across 5 existing test classes; 0 new test classes; existing tests unchanged)

---

## Summary

SPEC-MOD introduced `ModalOverlayMixin` and migrated six overlay classes. A post-merge audit found one HIGH defect (ToolsScreen.on_unmount never calls super, leaving `_modal_stack` permanently dirty after any /tools dismissal), two medium ordering/capture bugs in ContextMenu (browse-target captured too early; focus restored in wrong order), two medium duplicate-binding issues (SkillPickerOverlay and ReferenceModal each declare escape bindings the mixin already owns), two missing tests for stack-pop behaviours, and a cluster of LOW cleanups (docstring, two missing super().on_mount() calls, dead escape handler, race comment, missing _activate refresh test). This spec fixes all twelve issues in priority order.

---

## FIX-1 (MOD-H1) — `ToolsScreen.on_unmount` shadows the mixin; stack never popped

### Problem

`hermes_cli/tui/tools_overlay.py` line 430: `ToolsScreen.on_unmount()` cancels timers but never calls `super().on_unmount()`. `ModalOverlayMixin.on_unmount` is where `pop_modal`, `--modal` removal, and focus restore fire. After any `ToolsScreen` dismissal (via `app.pop_screen()`), `_modal_stack` retains the stale entry, `is_modal_active()` stays `True` forever, and skill picker is permanently locked out for the rest of the session.

```python
# CURRENT — line 430 in tools_overlay.py
def on_unmount(self) -> None:
    for task in (self._rebuild_task, self._filter_task):
        if task and not task.done():
            task.cancel()
    if self._stale_timer is not None:
        self._stale_timer.stop()
        self._stale_timer = None
    if self._refresh_timer is not None:
        self._refresh_timer.stop()
        self._refresh_timer = None
    # super().on_unmount() never called — mixin cleanup is dead
```

### Fix

Add `super().on_unmount()` as the **last** line of `ToolsScreen.on_unmount`. Timer cleanup must complete before the mixin does focus restore (the focused widget should still be available during cleanup). The mixin's `on_unmount` calls `pop_modal` then `_restore_focus_to()`.

```python
# FIXED — tools_overlay.py line 430
def on_unmount(self) -> None:
    for task in (self._rebuild_task, self._filter_task):
        if task and not task.done():
            task.cancel()
    if self._stale_timer is not None:
        self._stale_timer.stop()
        self._stale_timer = None
    if self._refresh_timer is not None:
        self._refresh_timer.stop()
        self._refresh_timer = None
    super().on_unmount()  # MOD-H1: pop_modal + --modal removal + focus restore
```

### Tests (2)

- `TestToolsScreenMigration.test_tools_screen_on_unmount_pops_modal_stack` — construct `ToolsScreen.__new__(ToolsScreen)`, populate `app._modal_stack = [screen]`, call `screen.on_unmount()` with patched app; assert stack is empty and `app.pop_modal` was called.
- `TestToolsScreenMigration.test_tools_screen_on_unmount_cancels_timers_before_super` — verify that mock timers receive `.stop()` during `on_unmount()` and that `super().on_unmount()` is invoked.

```python
def test_tools_screen_on_unmount_cancels_timers_before_super(self):
    """Timers must be cancelled before super().on_unmount() fires."""
    from hermes_cli.tui.tools_overlay import ToolsScreen
    from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin
    screen = ToolsScreen.__new__(ToolsScreen)
    screen._rebuild_task = None
    screen._filter_task = None
    stale = MagicMock()
    refresh = MagicMock()
    screen._stale_timer = stale
    screen._refresh_timer = refresh
    screen._focus_caller = None

    call_order = []
    stale.stop.side_effect = lambda: call_order.append("stale")
    refresh.stop.side_effect = lambda: call_order.append("refresh")

    app = _make_app()
    app._modal_stack = [screen]
    app.focused = None

    with _patch_app(screen, app):
        with patch.object(ModalOverlayMixin, "on_unmount",
                          side_effect=lambda: call_order.append("super")) as mock_super:
            screen.on_unmount()

    assert "stale" in call_order
    assert "refresh" in call_order
    assert call_order.index("super") > call_order.index("stale"), \
        "super().on_unmount() must fire after timer cancellation"
    assert mock_super.call_count == 1
```

---

## FIX-2 (MOD-M1) — `ContextMenu._opener_browse_target` captured at DOM mount, always None

### Problem

`hermes_cli/tui/context_menu.py` lines 146–154: `on_mount()` queries `.--browse-focused` at app startup, when no widget has that class. The capture is always `None`, making W-8 browse-target restore in `dismiss_overlay()` dead code for every menu invocation.

```python
# CURRENT — context_menu.py lines 146–154
def on_mount(self) -> None:
    # Intentionally does NOT call ModalOverlayMixin.on_mount().
    # ...
    self._opener_browse_target = next(
        (w for w in self.app.query(".--browse-focused")), None
    )
```

### Fix

Remove the capture from `on_mount()` (the method body becomes a comment-only block). Add the capture to `show()`, immediately before `self._capture_focus_caller()` at line ~260, so it fires at the moment the menu is actually opened.

```python
# FIXED — context_menu.py on_mount (lines 146–162)
def on_mount(self) -> None:
    # Intentionally does NOT call ModalOverlayMixin.on_mount().
    # ContextMenu is a permanent pre-mounted widget; modal registration
    # happens lazily in show(), not at DOM mount time.
    pass  # _opener_browse_target captured lazily in show()
```

```python
# FIXED — context_menu.py show() — insert before _capture_focus_caller call (~line 260)
async def show(self, items: list[MenuItem], screen_x: int, screen_y: int) -> None:
    ...
    # W-8 / MOD-M1: capture browse target at actual show time, not at DOM mount
    self._opener_browse_target = next(
        (w for w in self.app.query(".--browse-focused")), None
    )
    self._capture_focus_caller()  # record focus caller before stealing focus
    ...
```

### Tests (1)

- `TestContextMenuMigration.test_context_menu_show_captures_browse_target` — build a `ContextMenu.__new__` stub, give the mock app a widget with `--browse-focused`, call `show()` with mock items; assert `_opener_browse_target` is that widget after `show()` returns. Also assert it is `None` after a fresh `on_mount()` with no `--browse-focused` widgets.

---

## FIX-3 (MOD-M2) — `ContextMenu.dismiss_overlay` calls `_restore_focus_to()` AFTER `pop_modal`

### Problem

`hermes_cli/tui/context_menu.py` lines 281–301: the current dismiss sequence is:

1. `remove_class("--visible")`
2. `remove_class("--modal")`
3. `app.pop_modal(self)`
4. `target = self._restore_focus_to()`
5. `target.focus()`

Steps 4–5 happen after the stack pop. The correct contract (matching `InterruptOverlay.dismiss_overlay` and `ReferenceModal.dismiss_overlay`) is: capture focus target first, then remove classes, then pop, then call `.focus()`.

```python
# CURRENT — context_menu.py lines 281–301 (wrong order)
def dismiss_overlay(self) -> None:
    if self._opener_browse_target is not None:
        ...
    self.remove_class("--visible")
    self.remove_class("--modal")
    try:
        self.app.pop_modal(self)
    except AttributeError:
        pass
    target = self._restore_focus_to()   # TOO LATE — after pop
    if target is not None and self.app.focused is self:
        ...
        target.focus()
```

### Fix

Move `target = self._restore_focus_to()` to the **first** line of `dismiss_overlay`, before any class mutations. The `.focus()` call stays at the end.

```python
# FIXED — context_menu.py dismiss_overlay
def dismiss_overlay(self) -> None:
    """MOD-M2: capture focus target first, then remove CSS, then pop stack, then focus."""
    target = self._restore_focus_to()  # capture before any state mutation
    # W-8 / R-2: restore browse highlight if applicable
    if self._opener_browse_target is not None:
        try:
            self._opener_browse_target.add_class("--browse-focused")
        except Exception:  # widget may be DOM-detached or garbage-collected — best-effort only
            logger.debug("ContextMenu: browse-target restore failed", exc_info=True)
    self.remove_class("--visible")
    self.remove_class("--modal")  # il-m1: owned by ContextMenu.dismiss_overlay
    try:
        self.app.pop_modal(self)
    except AttributeError:  # app has no pop_modal — graceful degrade
        pass
    if target is not None and self.app.focused is self:
        try:
            if target.is_mounted:
                target.focus()
        except Exception:
            logger.debug("ContextMenu.dismiss_overlay: focus restore failed", exc_info=True)
```

### Tests (1)

- `TestContextMenuMigration.test_context_menu_dismiss_overlay_captures_target_before_pop` — stub `_restore_focus_to` to record the app stack state at call time; assert it was called while `app._modal_stack` still contained `menu` (i.e., before `pop_modal` fires).

---

## FIX-4 (MOD-M3) — `SkillPickerOverlay` has duplicate `escape` binding

### Problem

`hermes_cli/tui/overlays/skill_picker.py` lines 103–106: `BINDINGS` contains `Binding("escape", "dismiss_picker", priority=True, show=False)`. `ModalOverlayMixin` also injects `Binding("escape", "dismiss_modal", priority=True)`. Both have `priority=True`; Textual resolves the subclass binding first, making the mixin's `action_dismiss_modal` unreachable via escape.

```python
# CURRENT — skill_picker.py lines 103–106
BINDINGS = [
    # escape is provided by ModalOverlayMixin; dismiss_picker is kept for
    # backward compatibility with any caller that references the action name.
    Binding("escape", "dismiss_picker", priority=True, show=False),
]
```

### Fix

Delete the `BINDINGS` class variable from `SkillPickerOverlay` entirely. Keep `action_dismiss_picker` — the mixin's escape binding calls `action_dismiss_modal`, which calls `dismiss_overlay()`, which is the same path `action_dismiss_picker` uses. Any caller using `action_dismiss_picker` by name still works because the method exists.

```python
# FIXED — skill_picker.py: remove the BINDINGS block (lines 103–107) entirely
# No BINDINGS class variable — inherits mixin's escape binding.
# action_dismiss_picker() method is retained for backward-compat callers.
```

### Tests (1)

- `TestSkillPickerMigration.test_skill_picker_no_duplicate_escape_binding` — collect all bindings from `SkillPickerOverlay` (including MRO), assert there is exactly one binding with `key == "escape"`.

---

## FIX-5 (MOD-M4) — `ReferenceModal` redeclares mixin's escape binding

### Problem

`hermes_cli/tui/overlays/reference.py` lines 70–72: `ReferenceModal` declares `BINDINGS = [Binding("escape", "dismiss_modal", priority=True)]`. This is identical to the mixin's binding. Every concrete subclass (HelpOverlay, CommandsOverlay, etc.) ends up with 3 escape bindings in its MRO (own class, ReferenceModal, mixin).

```python
# CURRENT — reference.py lines 70–72
BINDINGS = [
    Binding("escape", "dismiss_modal", priority=True),
]
```

### Fix

Delete the `BINDINGS = [...]` class variable from `ReferenceModal` entirely (lines 70–72). Subclasses that need their own escape action (`HelpOverlay`, `CommandsOverlay`, etc.) already declare their own `BINDINGS` with `Binding("escape", "dismiss")` — those remain untouched.

```python
# FIXED — reference.py: remove lines 70–72 entirely.
# ReferenceModal inherits escape from ModalOverlayMixin.
```

### Tests (1)

- `TestReferenceMigration.test_reference_modal_no_duplicate_escape_binding` — collect all bindings on `ReferenceModal` itself (not subclasses) via `ReferenceModal.BINDINGS` and mixin MRO, assert no duplicate key `"escape"` entries (i.e., the key appears exactly once across the combined list).

---

## FIX-6 (MOD-M5) — Missing test: `ToolsScreen.on_unmount` pops the modal stack

### Problem

`tests/tui/test_modal_arbiter.py`: `TestToolsScreenMigration` has only 2 tests — both check inheritance and `dismiss_overlay`. Neither exercises `on_unmount`. MOD-H1 would have been caught immediately if this test existed.

### Fix

Add `test_tools_screen_on_unmount_pops_modal_stack` to `TestToolsScreenMigration`.

```python
def test_tools_screen_on_unmount_pops_modal_stack(self):
    """on_unmount() must pop the screen from the arbiter stack via super()."""
    from hermes_cli.tui.tools_overlay import ToolsScreen
    screen = ToolsScreen.__new__(ToolsScreen)
    # Null out timer attrs so the timer-cancel block is a no-op
    screen._rebuild_task = None
    screen._filter_task = None
    screen._stale_timer = None
    screen._refresh_timer = None
    screen._focus_caller = None

    app = _make_app()
    app._modal_stack = [screen]
    app.focused = None

    with _patch_app(screen, app):
        screen.on_unmount()

    assert app._modal_stack == [], "on_unmount must pop screen from modal stack"
```

### Tests (1, defined in FIX-1)

`test_tools_screen_on_unmount_pops_modal_stack` is defined in FIX-1's "Tests" section and counted there. FIX-6 identified the missing test; FIX-1 is where both the production fix and the test are implemented. Both must land together — the test fails before FIX-1 and passes after.

---

## FIX-7 (MOD-M6) — Missing test: `ReferenceModal.dismiss_overlay` pops the stack

### Problem

`tests/tui/test_modal_arbiter.py`: `TestReferenceMigration` verifies that `show_overlay()` pushes to the stack but has no counterpart test for `dismiss_overlay()` popping it.

### Fix

Add `test_reference_modal_dismiss_overlay_pops_stack` to `TestReferenceMigration`.

```python
def test_reference_modal_dismiss_overlay_pops_stack(self):
    """dismiss_overlay() removes the overlay from the arbiter stack and strips --modal."""
    from hermes_cli.tui.overlays.reference import ReferenceModal

    class _TestModal(ReferenceModal):
        _modal_id = "test"
        _modal_title = "Test"
        border_title = ""

        def __init__(self):
            self._focus_caller = None
            self._classes: set = set()

        @property
        def is_mounted(self):
            return True

        def add_class(self, *names):
            self._classes.update(names)

        def remove_class(self, *names):
            self._classes.difference_update(names)

        def remove(self):
            pass  # no-op for permanent widget test

    overlay = _TestModal()
    overlay._classes = {"--modal", "--visible"}

    app = _make_app()
    app._modal_stack = [overlay]
    app.focused = None

    with _patch_app(overlay, app):
        overlay.dismiss_overlay()

    assert overlay not in app._modal_stack, "dismiss_overlay must pop from modal stack"
    assert "--modal" not in overlay._classes, "dismiss_overlay must remove --modal class"
```

### Tests (1)

- `TestReferenceMigration.test_reference_modal_dismiss_overlay_pops_stack` — as above.

---

## FIX-8 (MOD-L1) — `ToolsScreen.dismiss_overlay` docstring is factually wrong

### Problem

`hermes_cli/tui/tools_overlay.py` lines 402–407: the docstring says "The mixin's on_unmount fires after pop_screen and handles stack/CSS cleanup." Before FIX-1 this is false — the mixin's on_unmount never fired.

```python
# CURRENT — tools_overlay.py lines 402–407
def dismiss_overlay(self) -> None:
    """MOD-7: Screen pattern — pop_screen instead of remove().
    The mixin's on_unmount fires after pop_screen and handles stack/CSS cleanup.
    """
    self.app.pop_screen()
```

### Fix

Update the docstring to accurately describe what happens after FIX-1.

```python
# FIXED
def dismiss_overlay(self) -> None:
    """MOD-7: Screen pattern — pop_screen instead of remove().

    Textual calls on_unmount() after pop_screen completes. ToolsScreen.on_unmount
    cancels timers then delegates to super().on_unmount(), which calls pop_modal,
    removes --modal, and restores focus.
    """
    self.app.pop_screen()
```

### Tests (0)

Docstring change — no test required.

---

## FIX-9 (MOD-L2) — `HelpOverlay.on_mount` and `CommandsOverlay.on_mount` skip `super().on_mount()`

### Problem

`hermes_cli/tui/overlays/reference.py`:

- `HelpOverlay.on_mount` (line ~172): calls `self._refresh_commands_cache()` only; never calls `super().on_mount()`.
- `CommandsOverlay.on_mount` (line ~557): calls `self._lines_cache = []` and `self._refresh_content()` only; never calls `super().on_mount()`.

`ReferenceModal.on_mount` (~line 74) sets `self.border_title` — skipped for both subclasses. `border_title` is never set when the widget is first mounted.

```python
# CURRENT — reference.py HelpOverlay.on_mount (~line 172)
def on_mount(self) -> None:
    self._refresh_commands_cache()
    # no super().on_mount() — ReferenceModal.on_mount never runs
```

```python
# CURRENT — reference.py CommandsOverlay.on_mount (~line 557)
def on_mount(self) -> None:
    self._lines_cache: list[str] = []
    self._refresh_content()
    # no super().on_mount() — ReferenceModal.on_mount never runs
```

### Fix

Add `super().on_mount()` as the **first** line of both `on_mount` methods so `ReferenceModal.on_mount` runs (and sets `border_title`) before subclass-specific setup.

```python
# FIXED — reference.py HelpOverlay.on_mount (line 172)
def on_mount(self) -> None:
    super().on_mount()  # MOD-L2: sets border_title via ReferenceModal.on_mount
    self._refresh_commands_cache()
```

```python
# FIXED — reference.py CommandsOverlay.on_mount (line 557)
def on_mount(self) -> None:
    super().on_mount()  # MOD-L2: sets border_title via ReferenceModal.on_mount
    self._lines_cache: list[str] = []
    self._refresh_content()
```

### Tests (2)

- `TestReferenceMigration.test_help_overlay_on_mount_sets_border_title` — construct a minimal `HelpOverlay` stub (mock `_refresh_commands_cache`, set `_modal_title = "Help"`); call `on_mount()`; assert `border_title` equals `"Help"`.
- `TestReferenceMigration.test_commands_overlay_on_mount_sets_border_title` — same pattern for `CommandsOverlay`.

---

## FIX-10 (MOD-L3) — `ContextMenu.on_key` has dead `escape` handler

### Problem

`hermes_cli/tui/context_menu.py` lines 311–315: `on_key` checks `event.key == "escape"` and calls `self.dismiss()`. The mixin's `priority=True` escape binding intercepts the keypress before `on_key` is dispatched; this branch never executes.

```python
# CURRENT — context_menu.py lines 311–315
def on_key(self, event) -> None:
    """Escape dismisses the menu and consumes the event."""
    if event.key == "escape":
        self.dismiss()
        event.prevent_default()
```

### Fix

Remove the `if event.key == "escape":` branch entirely. If `on_key` has no other cases, remove the method entirely; otherwise keep it and delete only the escape branch. Based on the grep output the method body is only the escape branch — delete the whole method.

```python
# FIXED — context_menu.py: delete on_key entirely (lines 311–315).
# Mixin's priority=True binding handles escape via action_dismiss_modal.
```

### Tests (0)

The dead branch is unreachable — no new test required. Existing `TestContextMenuMigration` tests exercise `dismiss_overlay()` directly and will continue to pass.

---

## FIX-11 (MOD-L4) — Race window in `_open_skill_picker` guard — add comment

### Problem

`hermes_cli/app.py`: in `_open_skill_picker()`'s `NoMatches` except branch, if `top_modal()` returns a `SkillPickerOverlay` between its `remove()` and `on_unmount`, a second picker mounts briefly. Harmless in practice but undocumented.

### Fix

Add a comment documenting the race window. No code change.

```python
# FIXED — app.py, in _open_skill_picker(), in the NoMatches except branch
# (exact line number may drift; search for "top_modal()" in _open_skill_picker)
# MOD-L4: race window — if top_modal() returns SkillPickerOverlay between
# remove() and on_unmount, a second picker mounts for ~1 frame. Harmless:
# on_unmount pops the first; the second is the intended replacement.
```

### Tests (0)

Comment-only change.

---

## FIX-12 (MOD-L5) — No test for `_focus_caller` refresh across multiple `InterruptOverlay._activate()` calls

### Problem

`tests/tui/test_modal_arbiter.py`: `TestInterruptMigration` tests single-call lifecycle but not repeated `_activate()` invocations. Each `_activate()` calls `_capture_focus_caller()` which should overwrite `_focus_caller` with the currently focused widget.

### Fix

Add `test_interrupt_activate_refreshes_focus_caller` to `TestInterruptMigration`.

```python
def test_interrupt_activate_refreshes_focus_caller(self):
    """Each _activate() call must refresh _focus_caller to current focused widget."""
    from hermes_cli.tui.overlays.interrupt import InterruptOverlay

    overlay = InterruptOverlay.__new__(InterruptOverlay)
    overlay._focus_caller = None
    overlay._current_payload = None
    overlay._unmasked = False
    overlay._merge_strategy = "squash"
    overlay._ns_base = "current"
    overlay._queue = []
    overlay.current_kind = None

    # Stub out all Textual side-effects
    overlay.add_class = lambda *a: None
    overlay.remove_class = lambda *a: None
    overlay.display = False
    overlay.is_mounted = True
    overlay._render_current = lambda: None
    overlay.call_after_refresh = lambda fn, *a, **kw: None
    overlay.focus = lambda: None
    overlay._stop_countdown_timer = lambda: None

    widget_a = _make_mock_widget(name="widget_a")
    widget_b = _make_mock_widget(name="widget_b")

    app = _make_app()

    # First activation — focused = widget_a
    app.focused = widget_a
    app._modal_stack = []

    payload = MagicMock()
    payload.countdown_s = None
    payload.urgency = "info"

    with _patch_app(overlay, app):
        overlay._activate(payload)

    first_caller = overlay._focus_caller

    # Second activation — focused = widget_b
    app.focused = widget_b
    with _patch_app(overlay, app):
        overlay._activate(payload)

    assert overlay._focus_caller is not first_caller, \
        "_activate must refresh _focus_caller on second call"
    assert overlay._focus_caller is widget_b
```

### Tests (1)

- `TestInterruptMigration.test_interrupt_activate_refreshes_focus_caller` — as above.

---

## Implementation order

1. **FIX-1 (MOD-H1)** — highest severity; skill picker lockout. Must land first.
2. **FIX-8 (MOD-L1)** — docstring for `dismiss_overlay`; only accurate after FIX-1 lands; edit at same time.
3. **FIX-2 (MOD-M1)** — context menu browse-target capture; self-contained, no dependency.
4. **FIX-3 (MOD-M2)** — context menu dismiss order; depends on FIX-2 being in place so the browse-target is actually non-None in tests.
5. **FIX-4 (MOD-M3)** — remove duplicate escape from SkillPickerOverlay; self-contained.
6. **FIX-5 (MOD-M4)** — remove duplicate escape from ReferenceModal; self-contained.
7. **FIX-9 (MOD-L2)** — add super().on_mount() to HelpOverlay/CommandsOverlay; self-contained.
8. **FIX-6 (MOD-M5)** — new test for ToolsScreen.on_unmount stack pop; must be written after FIX-1 (test will fail before, pass after).
9. **FIX-7 (MOD-M6)** — new test for ReferenceModal dismiss_overlay; self-contained.
10. **FIX-10 (MOD-L3)** — delete dead escape handler from ContextMenu.on_key; self-contained.
11. **FIX-11 (MOD-L4)** — add race-window comment in app.py; self-contained.
12. **FIX-12 (MOD-L5)** — new test for InterruptOverlay._activate refresh; self-contained.

---

## Test file layout

All new tests are added to the existing `tests/tui/test_modal_arbiter.py`. No new test file is created.

```python
# tests/tui/test_modal_arbiter.py  — additions only

class TestToolsScreenMigration:           # existing class, add 2 tests
    # existing: test_tools_screen_inherits_mixin
    # existing: test_tools_screen_dismiss_overlay_calls_pop_screen
    # NEW (FIX-1 / FIX-6):
    def test_tools_screen_on_unmount_pops_modal_stack: ...
    def test_tools_screen_on_unmount_cancels_timers_before_super: ...

class TestReferenceMigration:             # existing class, add 4 tests
    # existing: test_reference_modal_inherits_mixin
    # existing: test_reference_modal_show_overlay_pushes_stack
    # NEW (FIX-5):
    def test_reference_modal_no_duplicate_escape_binding: ...
    # NEW (FIX-7):
    def test_reference_modal_dismiss_overlay_pops_stack: ...
    # NEW (FIX-9):
    def test_help_overlay_on_mount_sets_border_title: ...
    def test_commands_overlay_on_mount_sets_border_title: ...

class TestContextMenuMigration:           # existing class, add 2 tests
    # existing: test_context_menu_inherits_mixin
    # existing: test_context_menu_dismiss_overlay_pops_stack
    # NEW (FIX-2):
    def test_context_menu_show_captures_browse_target: ...
    # NEW (FIX-3):
    def test_context_menu_dismiss_overlay_captures_target_before_pop: ...

class TestSkillPickerMigration:           # existing class, add 1 test
    # existing: test_skill_picker_inherits_mixin (and others)
    # NEW (FIX-4):
    def test_skill_picker_no_duplicate_escape_binding: ...

class TestInterruptMigration:             # existing class, add 1 test
    # existing: test_interrupt_inherits_mixin
    # existing: test_interrupt_on_mount_does_not_push_modal
    # existing: test_interrupt_dismiss_overlay_pops_stack
    # NEW (FIX-12):
    def test_interrupt_activate_refreshes_focus_caller: ...

# Total new tests: 10
# (FIX-8 MOD-L1, FIX-10 MOD-L3, FIX-11 MOD-L4: code/comment-only, 0 new tests)
```

All tests use `__new__` construction, `MagicMock`, or lightweight stub subclasses. No full `App` pilot runs — widget internals are patched via `_patch_app` (existing helper in the test file).

---

## Next spec

Once this spec is IMPLEMENTED, proceed to:

**`/home/xush/.hermes/spec_mod_legacy_overlay_migration.md`** — migrates `ConfigOverlay`, `SessionOverlay`, `HistorySearchOverlay` to `ModalOverlayMixin`, and fixes `dismiss_all_info_overlays` stack bypass. 26 tests.
