# Modal/Focus Arbiter + ModalOverlayBase (SPEC-MOD)

**Status:** IMPLEMENTED
**Date:** 2026-05-02
**Branch base:** `feat/textual-migration`
**Addresses:** H3, H6, M3, M4, M12, plus generalizes audit cluster #3
**Test file:** `tests/tui/test_modal_arbiter.py` + extension to `tests/tui/test_invariants.py`
**Estimated tests:** 22

---

## Summary

Every overlay in the TUI today individually adds/removes the `--modal` CSS class, owns its own `Esc` binding with `priority=True`, and writes its own focus-restore-to-`HermesInput` epilogue. This duplication is implemented inconsistently — `HelpOverlay`/`UsageOverlay` drop only `--visible` (leaving `--modal` stale); `SkillPickerOverlay` can stack against `InterruptOverlay` simultaneously; `ToolsScreen`'s narrow-resize exit path skips `--modal` cleanup; `ContextMenu.show` empty-items leaks stale `--modal`. The Focus/Nav Spec H assumes a central arbiter exists; the implementation only has the CSS class. This spec introduces a single `_modal_stack` list on `HermesApp` and a `ModalOverlayMixin` (used at composition time) that owns the Esc binding, class toggling, and focus restore. All four overlay types migrate to the mixin in lockstep.

---

## MOD-1 — Introduce `_modal_stack` on `HermesApp`

### Problem

No central arbiter for "which overlay currently owns the modal layer."

### Fix

In `hermes_cli/tui/app.py`:

```python
class HermesApp(App):
    # Initialized in __init__ (not as a class variable) to avoid shared mutable default:
    # self._modal_stack: list[Widget] = []
```

Methods:
- `push_modal(self, overlay: Widget) -> None` — appends; if non-empty before push, the previous top has `--modal-suppressed` added.
- `pop_modal(self, overlay: Widget) -> None` — removes; if predecessor exists, removes its `--modal-suppressed`. Focus restoration is handled by the caller (`ModalOverlayMixin.on_unmount` for ephemeral/Screen hosts, or `dismiss_overlay()` for permanent hosts — see MOD-3), not by `pop_modal` directly.
- `top_modal(self) -> Widget | None`.
- `is_modal_active(self) -> bool` — `bool(self._modal_stack)`.

`HermesInput.action_*` and other input-side handlers consult `app.is_modal_active()` instead of probing individual overlay classes.

### Tests (4)

- `test_push_modal_marks_top_overlay_only` — after `push_modal(a)` then `push_modal(b)`, asserts `b` is `top_modal()` and `a` has `--modal-suppressed`; `b` does not have `--modal-suppressed`
- `test_push_modal_suppresses_predecessor` — asserts that after a second push, the first overlay has `"--modal-suppressed"` in its classes
- `test_pop_modal_restores_predecessor_modal_class` — after push(a), push(b), pop(b): asserts stack top is `a`, `"--modal-suppressed"` removed from `a`
- `test_is_modal_active_reflects_stack` — asserts `is_modal_active()` is `False` on empty stack, `True` after push, `False` after pop to empty

---

## MOD-2 — `ModalOverlayMixin` consolidates Esc + class toggling

### Problem

Each overlay implements its own `--modal` add/remove, Esc binding (`priority=True`), and dismiss action. Drift is inevitable.

### Fix

New file `hermes_cli/tui/overlays/_modal_mixin.py`:

```python
class ModalOverlayMixin:
    """Mixed into Widget/Screen subclasses that own the modal layer.

    Owns:
      - --modal class toggle on mount/unmount
      - escape binding (priority=True)
      - app._modal_stack push/pop
      - focus return to pre-open focused widget (overridable via _restore_focus_to())

    Contract for subclasses:
      - Ephemeral Widget hosts (mounted once, removed on dismiss):
          call `super().on_mount()` first; `dismiss_overlay()` calls `self.remove()`.
          SkillPickerOverlay follows this pattern.
      - Screen hosts (push_screen / pop_screen lifecycle):
          call `super().on_mount()` first; override `dismiss_overlay()` to call
          `self.app.pop_screen()`. ToolsScreen follows this pattern.
      - Permanent Widget hosts (mounted once, shown/hidden across many opens):
          do NOT call `super().on_mount()` for class/stack management; instead,
          call `push_modal` and `_capture_focus_caller` explicitly in each
          `show_overlay()` call, and `pop_modal` + focus restore in each
          `dismiss_overlay()` call. The mixin provides helpers and BINDINGS only.
          InterruptOverlay, ContextMenu, HelpOverlay, UsageOverlay follow this pattern.
      - Override `_restore_focus_to()` to return a different post-dismiss focus target.
    """
    BINDINGS = [Binding("escape", "dismiss_modal", "close", priority=True)]

    #: Stores the widget that held focus when this overlay opened, so
    #: on_unmount can restore it.  Set by _capture_focus_caller().
    _focus_caller: Widget | None = None

    def on_mount(self) -> None:
        self._capture_focus_caller()
        self.add_class("--modal")
        self.app.push_modal(self)

    def on_unmount(self) -> None:
        target = self._restore_focus_to()
        self.remove_class("--modal")
        self.app.pop_modal(self)
        if target is not None and target.is_mounted:
            target.focus()

    def _capture_focus_caller(self) -> None:
        """Store whatever widget currently has focus so on_unmount can restore it."""
        self._focus_caller = self.app.focused

    def action_dismiss_modal(self) -> None:
        # Subclasses with queued items override action_dismiss_modal to drain
        # the queue before calling dismiss_overlay().
        self.dismiss_overlay()

    def dismiss_overlay(self) -> None:
        """Remove this overlay from the DOM.

        Widget hosts call self.remove(); Screen hosts override to call
        self.app.pop_screen() instead.
        """
        self.remove()

    def _restore_focus_to(self) -> Widget | None:
        """Return the widget to focus after dismissal.

        Default: the widget that was focused when the overlay opened
        (_focus_caller), falling back to HermesInput.  Subclasses override
        to pick a different target (e.g. ToolsScreen returns to the
        last-focused tool block).
        """
        if self._focus_caller is not None and self._focus_caller.is_mounted:
            return self._focus_caller
        try:
            return self.app.query_one(HermesInput)
        except NoMatches:
            return None
```

The mixin is **not a base class** — it's mixed in via class definition (e.g. `class SkillPickerOverlay(ModalOverlayMixin, Vertical):`). For ephemeral and Screen hosts, Pythonic MRO handles `on_mount`/`on_unmount` chaining and subclasses call `super().on_mount()` first. For permanent hosts, the `on_mount`/`on_unmount` lifecycle hooks are bypassed; only the mixin's BINDINGS and helper methods are used (see the "Permanent Widget hosts" contract above).

### Tests (3)

- `test_mixin_adds_modal_class_on_mount` — asserts `"--modal"` in overlay.classes after mount
- `test_mixin_removes_modal_class_on_unmount` — asserts `"--modal"` not in overlay.classes after dismiss
- `test_mixin_pushes_and_pops_app_stack` — asserts `app._modal_stack` contains overlay after mount, empty after dismiss

---

## MOD-3 — Focus restoration discipline

### Problem

`InterruptOverlay.action_drain_queue` (`overlays/interrupt.py:907-916`) does not restore focus to `HermesInput` after draining. `ToolsScreen` narrow-resize path (`tools_overlay.py:439-440`) calls `pop_screen` without restoring focus. Each overlay reinvents the rule and several do it wrong.

### Fix

Focus restoration is unified in `ModalOverlayMixin.on_unmount` (defined in MOD-2). The method calls `_restore_focus_to()` first — before the class is removed and stack is popped — so the restored widget receives focus while the overlay's CSS state transitions happen on the same frame.

Subclasses that need a non-default target override `_restore_focus_to()`. For example, `ToolsScreen._restore_focus_to()` returns the last-focused tool block widget rather than `HermesInput`. The default implementation (also in MOD-2) returns `_focus_caller` if still mounted, then falls back to `HermesInput`.

`action_drain_queue` in `InterruptOverlay` resolves all queued payloads then calls `self.dismiss_current("__cancel__")`. After MOD-5, `_teardown_current` calls `self.dismiss_overlay()` (see MOD-5), which pops the modal stack, removes `--modal`, and restores focus. No separate focus-restore call is needed in `action_drain_queue`.

The mixin guarantees a focus target is always set after dismissal, satisfying the AT-* invariants from `docs/project_focus_nav_concept.md`.

### Tests (3)

- `test_focus_restores_to_hermes_input_by_default` — asserts `app.focused` is `HermesInput` after dismissing a plain mixin overlay with no `_focus_caller`
- `test_subclass_override_restore_focus` — asserts that a subclass overriding `_restore_focus_to()` to return a custom widget receives focus after dismiss
- `test_no_crash_when_target_widget_unmounted` — asserts no exception and no focus call when `_restore_focus_to()` returns a widget that is no longer mounted

---

## MOD-4 — Migrate `SkillPickerOverlay` (closes H3)

### Problem

`SkillPickerOverlay` stacks against `InterruptOverlay`; both bind Esc `priority=True`; dispatch order undefined.

### Fix

`SkillPickerOverlay` mixes in `ModalOverlayMixin`. Existing `on_mount` class-add (`self.add_class("--modal")`) and Esc binding (`Binding("escape", "dismiss_picker", priority=True)`) are deleted; the mixin provides both.

`_open_skill_picker` guard logic (in `hermes_cli/tui/app.py:2714`):

```python
top = app.top_modal()
if isinstance(top, SkillPickerOverlay):
    # Re-opening while already open: pop the existing one first, then mount fresh.
    top.dismiss_overlay()
elif app.is_modal_active():
    # A different modal (e.g. InterruptOverlay) is up — refuse silently.
    return
```

This makes SkillPickerOverlay the only overlay allowed to replace itself while another SkillPickerOverlay is the top modal. Any other active modal blocks the open.

### Tests (3)

- `test_skill_picker_refuses_when_interrupt_modal_active` — asserts a second `_open_skill_picker` call while `InterruptOverlay` is top-of-stack returns without mounting a new overlay
- `test_skill_picker_replaces_existing_skill_picker` — asserts that calling `_open_skill_picker` while a `SkillPickerOverlay` is top-of-stack dismisses the old one and mounts a fresh one
- `test_skill_picker_pop_restores_input_focus` — asserts `app.focused` is `HermesInput` after `SkillPickerOverlay.dismiss_overlay()`

---

## MOD-5 — Migrate `InterruptOverlay` (closes M4, partial M8)

### Problem

`action_drain_queue` doesn't restore focus. Countdown danger-class can persist on `hide_if_kind` path (M8).

### Fix

`InterruptOverlay` is a permanently-mounted `Widget` — it is never removed from the DOM, only shown/hidden via `display` and CSS classes (same pattern as `ContextMenu`). Therefore it must override `dismiss_overlay()` to use show/hide rather than `self.remove()`:

```python
def dismiss_overlay(self) -> None:
    target = self._restore_focus_to()
    self.remove_class("--modal")
    self.app.pop_modal(self)  # keep stack in sync
    if target is not None and target.is_mounted:
        target.focus()
    # display=False and --visible removal already handled by _teardown_current
```

Because `on_unmount` never fires for a permanently-mounted widget, the mixin `on_mount`/`on_unmount` lifecycle hooks are **not** used for class toggling or stack management in `InterruptOverlay`. Instead:
- `_activate()` (the show path, `interrupt.py:327`): change line 345 from `self.add_class("--visible", "--modal")` to `self.add_class("--visible")`, and add these three lines immediately before it:
  ```python
  self._capture_focus_caller()
  self.app.push_modal(self)
  self.add_class("--modal")
  ```
- `dismiss_overlay()` above handles stack pop, class removal, and focus restore.

Two changes to `_teardown_current`:

1. `overlays/interrupt.py:430` — the line `self.remove_class("--visible", "--diff-hint-visible", "--modal")` becomes `self.remove_class("--visible", "--diff-hint-visible")`. The `--modal` removal, stack pop, and focus restore are now owned by `dismiss_overlay()`. At the end of `_teardown_current`, replace `self.display = False` with:
   ```python
   self.dismiss_overlay()  # removes --modal, pops stack, restores focus
   self.display = False    # visual hide (separate from modal bookkeeping)
   ```
   Both calls are needed: `dismiss_overlay()` handles modal state; `display = False` hides the widget visually.

2. The urgency CSS classes (`--urgency-danger`, `--urgency-warning`, etc.) are already cleared in `_teardown_current` unconditionally (at line ~432: `for urg_cls in _URGENCY_CLASSES.values(): self.remove_class(urg_cls)`). The `hide_if_kind` path calls `_teardown_current(resolve=False, value=None)`, which reaches this loop. `_stop_countdown_timer()` is the first call in `_teardown_current` (line ~406), so the timer is stopped before the urgency clear loop runs — the timer cannot re-add `--urgency-danger` after removal. No additional change is needed for urgency class cleanup beyond the `--modal` removal fix in item 1.

### Tests (3)

- `test_drain_queue_restores_focus_to_input` — calls `action_drain_queue()` with two queued payloads; asserts `app.focused` is `HermesInput` afterwards
- `test_hide_if_kind_clears_urgency_danger_class` — activates an overlay with `--urgency-danger`, calls `hide_if_kind(matching_kind)`, asserts `"--urgency-danger"` not in overlay classes
- `test_interrupt_pops_from_modal_stack_on_hide` — asserts `app._modal_stack` is empty after `hide_if_kind` dismisses the overlay

---

## MOD-6 — Migrate `HelpOverlay` and `UsageOverlay` (closes M3)

### Problem

Both override `action_dismiss` to remove only `--visible`, leaving `--modal` stale.

### Fix

`HelpOverlay` and `UsageOverlay` are permanently-mounted widgets (shown/hidden via `--visible`, never removed from DOM — same pattern as `ContextMenu` and `InterruptOverlay`). They must override `dismiss_overlay()` to avoid calling `self.remove()`:

```python
def dismiss_overlay(self) -> None:
    # Permanent widget: hide via class removal, not self.remove().
    target = self._restore_focus_to()
    self.hide_overlay()           # removes --visible (existing ReferenceModal method)
    self.remove_class("--modal")
    self.app.pop_modal(self)      # keep stack in sync
    if target is not None and target.is_mounted:
        target.focus()
```

`ReferenceModal.show_overlay()` must call `self._capture_focus_caller()` and `self.app.push_modal(self)` before adding `--visible`. The existing `action_dismiss` overrides in `overlays/reference.py` (lines ~196 and ~480) are deleted; the mixin's `action_dismiss_modal` calls `dismiss_overlay()` instead.

`--visible` is a **separate** CSS class that controls `display` and is *not* managed by the mixin; `hide_overlay()` continues to own it.

`ReferenceModal.on_mount` currently calls `self.add_class("--modal")` (`reference.py:73`). After migration this line is **deleted** — `--modal` is managed per-show cycle, not per-widget-lifetime. The mixin's `on_mount` is also **not used** for `ReferenceModal` (permanently-mounted widgets do not use the lifecycle-based class toggling). The mixin contributes only the `BINDINGS` (`action_dismiss_modal`) and the helper methods (`_capture_focus_caller`, `_restore_focus_to`, `dismiss_overlay`). `push_modal` / `pop_modal` are called on each `show_overlay()` / `dismiss_overlay()` cycle to keep the arbiter stack accurate.

### Tests (2)

- `test_help_overlay_dismiss_removes_modal` — asserts `"--modal"` not in `HelpOverlay.classes` after `action_dismiss_modal()`; asserts `app.focused` is `HermesInput`
- `test_usage_overlay_dismiss_removes_modal` — asserts `"--modal"` not in `UsageOverlay.classes` after `action_dismiss_modal()`; asserts `app.focused` is `HermesInput`

---

## MOD-7 — Migrate `ToolsScreen` (closes H6)

### Problem

`on_resize` narrow-terminal path calls `pop_screen` without removing `--modal`.

### Fix

`ToolsScreen` mixes in `ModalOverlayMixin`. Because `ToolsScreen` is a `Screen` subclass (pushed via `push_screen`, removed via `pop_screen`), it overrides `dismiss_overlay()`:

```python
def dismiss_overlay(self) -> None:
    self.app.pop_screen()
```

The mixin's `on_unmount` fires automatically when `pop_screen` completes, so `--modal` removal and focus restoration happen without any extra call.

All three existing pop paths in `tools_overlay.py` are updated:

| Current call | Replacement |
|---|---|
| `tools_overlay.py:440` — `self.app.pop_screen()` (narrow resize) | `self.dismiss_overlay()` |
| `tools_overlay.py:665-666` — `self.remove_class("--modal"); self.app.pop_screen()` (jump-to-panel) | `self.dismiss_overlay()` (mixin handles class) |
| `tools_overlay.py:704-705` — `self.remove_class("--modal"); self.app.pop_screen()` (cooperative dismiss) | `self.dismiss_overlay()` |

`on_pause`/`on_screen_suspend` are **not** intercepted by the mixin — Textual's `Screen.on_unmount` fires reliably on `pop_screen`, which is sufficient. Adding suspend hooks would cause double-pops if the screen is ever suspended and resumed without removal.

### Tests (2)

- `test_tools_screen_narrow_resize_pops_modal_class` — simulates `on_resize` with width < 60; asserts `"--modal"` not in any screen's classes after the resize and that `app._modal_stack` is empty
- `test_tools_screen_jump_to_panel_pops_modal_class` — triggers jump-to-panel dismiss path; asserts `"--modal"` removed and `app._modal_stack` empty

---

## MOD-8 — Fix `ContextMenu.show` empty-items leak (M12)

### Problem

`ContextMenu.show` at `context_menu.py` adds `--modal` and `--visible` only inside the non-empty path (line ~255). The empty-items early return (line ~214: `if not items: return`) skips the `--modal` add — but if a prior `show()` call opened the menu and was not explicitly dismissed (e.g., because a different modal overlay replaced focus before `on_blur` could fire), the menu retains stale `--modal`/`--visible` from that prior open. Calling `show([])` in that state silently returns without clearing either class.

### Fix

`ContextMenu` mixes in `ModalOverlayMixin`. The empty-items branch becomes:

```python
if not items:
    if "--modal" in self.classes or "--visible" in self.classes:
        self.dismiss_overlay()  # clears stale state from prior open
    return
```

`ContextMenu` is a permanently-mounted `Widget` — never removed from the DOM, only shown/hidden. The mixin's `on_mount`/`on_unmount` lifecycle hooks do not fire on each show/hide cycle. Integration with the mixin uses explicit push/pop:

```python
def dismiss_overlay(self) -> None:
    # Permanent widget: hide via class removal, not self.remove().
    target = self._restore_focus_to()
    self.remove_class("--visible", "--modal")
    self.app.pop_modal(self)  # keep stack in sync
    if target is not None and target.is_mounted:
        target.focus()
```

`ContextMenu` overrides `_restore_focus_to()` to return `self._prev_focus` (the field it already saves before opening), preserving existing focus-restore behavior:

```python
def _restore_focus_to(self) -> Widget | None:
    if self._prev_focus is not None and self._prev_focus.is_mounted:
        return self._prev_focus
    try:
        return self.app.query_one(HermesInput)
    except NoMatches:
        return None
```

The existing `dismiss()` method at `context_menu.py:258` is updated to call `self.dismiss_overlay()` instead of directly calling `self.remove_class(...)` and restoring focus inline. This unifies the teardown path.

`show()` must call `self._capture_focus_caller()` (or assign `self._prev_focus` as it already does) and `self.app.push_modal(self)` after `self.add_class("--visible", "--modal")` (replacing the current line ~255). All dismiss paths go through `dismiss_overlay()`.

### Tests (1)

- `test_context_menu_empty_items_clears_stale_modal_class` — pre-sets `--modal`/`--visible` on the `ContextMenu` widget (simulating a prior open), then calls `show([])`, and asserts both classes are removed and `app._modal_stack` does not contain the menu

---

## IL-M1 — Invariant gate: every overlay claiming `--modal` uses `ModalOverlayMixin`

### Problem

Future overlays may add `--modal` raw and re-introduce the inconsistency.

### Fix

Add `tests/tui/test_invariants.py::TestModalDiscipline::test_il_m1_modal_class_only_added_via_mixin`. AST-walk `hermes_cli/tui/` for `Call` nodes whose `func` is `add_class` / `remove_class` with `"--modal"` as a string arg. Assert each enclosing class either inherits from `ModalOverlayMixin` OR carries an `# il-m1: <reason>` exemption.

### Tests (1)

- `test_il_m1_rejects_raw_modal_class_add` — AST-walks `hermes_cli/tui/`; asserts every `add_class("--modal")` or `remove_class("--modal")` call site is enclosed in a class that inherits from `ModalOverlayMixin` or carries an `# il-m1: <reason>` exemption comment

---

## Behavior table — modal stacking

| Sequence | Top of stack after | Predecessor `--modal-suppressed`? |
|---|---|---|
| (empty) | None | n/a |
| Open Skill | Skill | n/a |
| Open Skill, then Interrupt arrives | Interrupt | Skill: yes |
| Skill refused while Interrupt up | Interrupt | n/a |
| Pop Interrupt while Skill suppressed | Skill | Skill: removed |
| ToolsScreen pushed, then narrow resize triggers dismiss_overlay() | None | n/a (stack empty; `--modal` removed by on_unmount) |
| ContextMenu open, then show([]) called | None | n/a (dismiss_overlay clears stale --modal; pop_modal called) |

---

## Implementation order

1. **MOD-1 + MOD-2 + MOD-3** — land arbiter + mixin together; no overlay migrated yet.
2. **MOD-4** — Skill picker first; smallest blast radius and highest visibility (H3).
3. **MOD-5** — Interrupt overlay; trickiest because it has queue semantics.
4. **MOD-6** — Reference modals; trivial.
5. **MOD-7** — ToolsScreen; verify on_resize path.
6. **MOD-8** — ContextMenu; trivial.
7. **IL-M1** last — gate has no false positives once all overlays migrated.

---

## Test file layout

```python
# tests/tui/test_modal_arbiter.py

class TestModalStack: ...                  # 4   (MOD-1)
class TestModalMixinLifecycle: ...         # 3   (MOD-2)
class TestFocusRestoration: ...            # 3   (MOD-3)
class TestSkillPickerMigration: ...        # 3   (MOD-4)
class TestInterruptMigration: ...          # 3   (MOD-5)
class TestReferenceMigration: ...          # 2   (MOD-6)
class TestToolsScreenMigration: ...        # 2   (MOD-7)
class TestContextMenuMigration: ...        # 1   (MOD-8)
# Total: 21

# tests/tui/test_invariants.py (extension)
class TestModalDiscipline: ...             # 1
# Total: 1

# Grand total: 22
```

Tests in `TestModalStack` and `TestModalMixinLifecycle` use a minimal `_TestApp(HermesApp)` that composes a single stub overlay widget, allowing direct calls to `app.push_modal`/`pop_modal` without a full DOM. Tests in `TestFocusRestoration` and the migration classes use `Pilot`-mounted overlay-only apps where `HermesInput` is present so `app.focused` can be asserted. `TestModalDiscipline` (IL-M1) is a pure-AST test with no running app; no `Pilot` needed.
