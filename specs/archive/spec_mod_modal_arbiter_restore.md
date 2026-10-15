# Modal Arbiter Restoration (SPEC-MOD-RESTORE)

**Status:** IMPLEMENTED
**Date:** 2026-05-13
**Branch base:** `feat/textual-migration`
**Addresses:** COMP-AUDIT-H1, COMP-AUDIT-H2, COMP-AUDIT-H3, COMP-AUDIT-M7, APP-M3, SK-M2
**Priority:** P0 (blocks every other overlay-related correctness fix)
**Test files:** `tests/tui/test_modal_arbiter.py` (already authored against absent API), `tests/tui/test_input_focus_guard.py`, `tests/tui/test_overlay_interaction_fixes.py`, new `tests/tui/test_interrupt_overlay_focus_restore.py`, new `tests/tui/test_skill_picker_api.py`
**Estimated tests:** 19

---

## Summary

A recent merge removed `push_modal`, `pop_modal`, `top_modal`, `has_focus_capturing_modal`, and `_modal_stack` from `HermesApp` but left ~10 caller sites across overlays. Every site is wrapped in `try/except AttributeError: pass # graceful degrade`, so the modal stack is empty at all times, `HermesInput.can_focus` / `on_focus` always permit focus despite overlays, and Escape-priority + focus-suppression are silently no-ops. The `_modal_mixin.py` consumer still exists and assumes the API.

Independently, `HermesApp._open_skill_picker` is referenced by `input/widget.py:382` and `services/keys.py:113` but does not exist; typing `$` raises `AttributeError` inside `_resolve_assist` and breaks COMP-9 single-write-site.

`InterruptOverlay` is the third symptom: it never inherited `ModalOverlayMixin`, so even once the arbiter is restored, interrupt prompts skip focus restoration on dismiss.

This spec restores the arbiter, adds `_open_skill_picker`, migrates `InterruptOverlay` to the mixin, and idempotency-hardens `SkillPickerOverlay.dismiss` against the now-real stack.

---

## MOD-R1 — Restore the arbiter on `HermesApp`

### Problem

`HermesApp` has no `push_modal` / `pop_modal` / `top_modal` / `has_focus_capturing_modal` / `_modal_stack`. Mixin and ad-hoc callers all silently no-op.

### Fix

Add to `hermes_cli/tui/app.py`:

```python
class HermesApp(App):
    _modal_stack: list[Widget]  # initialised in __init__ — never set as class attribute

    def __init__(self, ...):
        super().__init__(...)
        self._modal_stack = []
        # ... existing init ...

    def push_modal(self, overlay: Widget) -> None:
        if overlay in self._modal_stack:
            return  # idempotent
        if self._modal_stack:
            try:
                self._modal_stack[-1].add_class("--modal-suppressed")
            except Exception:
                _log.debug("push_modal: failed to mark predecessor suppressed", exc_info=True)
        self._modal_stack.append(overlay)

    def pop_modal(self, overlay: Widget) -> None:
        try:
            self._modal_stack.remove(overlay)
        except ValueError:
            return
        if self._modal_stack:
            try:
                self._modal_stack[-1].remove_class("--modal-suppressed")
            except Exception:
                _log.debug("pop_modal: failed to clear predecessor suppression", exc_info=True)

    def top_modal(self) -> Widget | None:
        return self._modal_stack[-1] if self._modal_stack else None

    def has_focus_capturing_modal(self) -> bool:
        # WorkspaceOverlay is a permanent config pane and is not focus-capturing.
        # Filtering by class name string is fragile if the class is renamed — if
        # WorkspaceOverlay is ever renamed, update this check too, or introduce a
        # marker attribute (e.g. _is_focus_capturing_modal = True) on overlays that
        # should be counted, and filter by that instead.
        from hermes_cli.tui.overlays.config import WorkspaceOverlay  # local import to avoid cycle
        return any(
            not isinstance(w, WorkspaceOverlay)
            for w in self._modal_stack
        )
```

`HermesInput.can_focus` (input/widget.py:113) and `on_focus` (input/widget.py:120) both consult
`app.has_focus_capturing_modal()`; the logic already exists but always received an empty stack.
Once the arbiter is restored and the stack contains real entries, focus-guard re-activates without
further changes to `input/widget.py`.

Update `services/keys.py:168` to read `self.app._modal_stack` directly without the `getattr`
default (which silently shadowed stack state even when the attribute was absent).

### Tests (6)

- `test_push_modal_marks_predecessor_suppressed` — push two overlays; assert first has CSS class `--modal-suppressed`
- `test_pop_modal_clears_predecessor_suppression` — push two overlays, pop top; assert predecessor no longer has `--modal-suppressed`
- `test_push_modal_idempotent_on_double_push` — push same overlay twice; assert `len(_modal_stack) == 1`
- `test_has_focus_capturing_modal_excludes_workspace` — stack contains only a `WorkspaceOverlay` instance; assert `has_focus_capturing_modal()` returns `False`
- `test_top_modal_returns_top_or_none` — empty stack → `None`; non-empty → last item
- `test_modal_arbiter_restored_no_getattr_guard` — AST/grep sweep of the codebase; asserts no remaining `getattr(app, "push_modal", None)` or bare `try: app.push_modal` / `except AttributeError` patterns in non-mixin modules

---

## MOD-R2 — Add `_open_skill_picker` to `HermesApp`

### Problem

`input/widget.py:382` and `services/keys.py:113` call `self.app._open_skill_picker(seed_filter=..., trigger_source=...)`. The method does not exist; `AttributeError` propagates out of `_resolve_assist`, breaking COMP-9 (single ASSIST write-site invariant). `self.assist` never set to PICKER. Alt+$ chord crashes the key handler.

`SkillPickerOverlay` inherits from `Widget`, not `Screen`. It is mounted directly into the app
DOM (not pushed as a screen). The implementation must use `self.mount()`, not `push_screen()`.

### Fix

Add to `hermes_cli/tui/app.py`:

```python
def _open_skill_picker(self, *, seed_filter: str = "", trigger_source: str = "") -> bool:
    """Idempotently mount a SkillPickerOverlay.

    If one is already mounted, calls `set_filter()` and returns True.
    Otherwise mounts a new instance and returns True. Returns False only on
    mount failure (logged at exception level).

    Note: SkillPickerOverlay is a Widget, not a Screen; use self.mount(),
    not push_screen().
    """
    from hermes_cli.tui.overlays.skill_picker import SkillPickerOverlay
    try:
        results = self.query(SkillPickerOverlay)
        if len(results):
            results.first().set_filter(seed_filter)
            return True
        self.mount(SkillPickerOverlay(seed_filter=seed_filter, trigger_source=trigger_source))
        return True
    except Exception:
        _log.exception("_open_skill_picker: mount failed")
        return False
```

`self.query(SkillPickerOverlay)` returns a `DOMQuery` object which is always truthy even when
empty. Always check `len(results)` or call `.first()` inside a try/except, never `if results:`.

`SkillPickerOverlay.set_filter` already exists (skill_picker.py:279).

### Tests (3)

- `test_open_skill_picker_mounts_when_absent` — mock `self.query` to return empty results and `self.mount` as a mock; assert `mount` called once with a `SkillPickerOverlay` instance and return value is `True`
- `test_open_skill_picker_set_filter_when_present` — mock `self.query` to return a result containing a mock overlay; assert `set_filter(seed_filter)` called on that overlay and return value is `True`
- `test_open_skill_picker_returns_false_on_mount_failure` — mock `self.mount` to raise `Exception`; assert return value is `False`

---

## MOD-R3 — Migrate `InterruptOverlay` to `ModalOverlayMixin`

### Problem

`hermes_cli/tui/overlays/interrupt.py:151` declares `InterruptOverlay(Widget, can_focus=True)` without inheriting the mixin. Layer ordering (`layer: interrupt`) covers the visual case, but the widget steals focus via `call_after_refresh(self.focus)` (line 367) without ever capturing `_focus_caller` or restoring focus on `_teardown_current` (line 394). Cross-overlay stacking (Config open → CLARIFY arrives) is invisible to the arbiter.

### Fix

Change class declaration to:

```python
from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin

class InterruptOverlay(ModalOverlayMixin, Widget):
    _push_modal_on_mount = False  # permanent widget; push/pop in _activate / _teardown_current
    can_focus = True
```

`_push_modal_on_mount = False` suppresses the mixin's `on_mount` auto-registration because
`InterruptOverlay` is a permanent widget that lives in the DOM across multiple interrupt
activations. Push/pop must happen at the `_activate` / `_teardown_current` level instead.
Because this is a class attribute (not set in `__init__`), the mixin's `on_mount` reads it via
normal attribute lookup before any instance state is available — this is the correct usage.

In `_activate`:
- Call `self._capture_focus_caller()` *before* `call_after_refresh(self.focus)`. This records
  the currently focused widget (`self._focus_caller`) before the interrupt steals focus.
- Call `self.app.push_modal(self)`.

In `_teardown_current`:
- Capture `restore_target = self._focus_caller` before resetting it.  Resetting means assigning
  `self._focus_caller = None` so that a subsequent `_activate` starts with a clean state. Do
  this assignment after you have captured `restore_target` but before `self.display = False`.
- After `self.display = False`, call `self.app.pop_modal(self)`.
- Call `self.app.focused` and then `restore_target.focus()` if `restore_target.is_mounted`.
  Do not call `self._restore_focus_to()` here — that helper reads `self._focus_caller` which
  has already been cleared to `None`. Restore manually using the captured `restore_target`.

### Tests (3)

- `test_interrupt_overlay_pushes_modal_on_activate` — call `_activate` with a mock payload; assert `app.push_modal` called with the overlay instance and `_capture_focus_caller` was invoked before `push_modal`
- `test_interrupt_overlay_restores_focus_on_dismiss` — set `_focus_caller` to a mock widget; call `_teardown_current`; assert mock widget's `focus()` called and `app.pop_modal` called
- `test_interrupt_overlay_stacks_above_config` — push a mock config overlay then activate the interrupt; assert `_modal_stack == [config_mock, interrupt_overlay]` and config_mock has `--modal-suppressed`

---

## MOD-R4 — `SkillPickerOverlay.dismiss` no longer duplicates mixin teardown

### Problem

`overlays/skill_picker.py:318-338` `dismiss()` manually removes `--modal` (line 321), calls
`self._restore_focus_to()` to capture the focus target (line 326), calls `self.remove()` which
triggers `on_unmount`, and then calls `target.focus()` directly (lines 333-338).

With the arbiter restored, `on_unmount` calls `self.app.pop_modal(self)` and then restores
focus to `_focus_caller` via `_restore_focus_to()`. The current `dismiss()` does not call
`pop_modal` directly, so there is no double-pop today — but the manual focus restore in `dismiss`
races with `on_unmount`'s focus restore when `self.remove()` fires `on_unmount` synchronously.
The manual `remove_class("--modal")` in `dismiss()` also violates the mixin invariant that
`--modal` is owned exclusively by `on_unmount`. Both the manual class removal and the manual
focus hand-off must be deleted.

### Fix

Delete the duplicate teardown in `dismiss()`. Replace body with:

```python
def dismiss(self) -> None:
    """Tear down via on_unmount; mixin handles pop_modal + focus restore."""
    try:
        self.remove()
    except Exception:
        _log.debug("SkillPickerOverlay.dismiss: remove() failed", exc_info=True)
```

Mixin's `on_unmount` restores focus to `_focus_caller` and calls `pop_modal`. The manual
`remove_class("--modal")`, `_restore_focus_to()` call, and explicit `target.focus()` at
skill_picker.py:321-338 are all deleted.

### Tests (2)

- `test_skill_picker_dismiss_pops_modal_once` — call `dismiss()` on a mock-mounted overlay; assert `app.pop_modal` called exactly once (via `on_unmount`), not twice
- `test_skill_picker_dismiss_restores_focus_via_mixin` — set `_focus_caller` to a mock widget before calling `dismiss()`; assert mock widget's `focus()` called exactly once (by mixin `on_unmount`), confirming no double restore

---

## MOD-R5 — Add diagnostic log on focus-fallback swallow

### Problem

`overlays/_modal_mixin.py:121-127` `_restore_focus_to` checks `caller.is_mounted` and, if the
check raises `Exception` (e.g. because `caller` is in mid-teardown and property access fails),
silently catches the exception and falls back to `HermesInput`. The race is real — a widget can
be unmounting while we query `is_mounted` — but swallowing with no log makes the race invisible
in diagnostics.

Note: the current code catches `Exception` (not just `AttributeError`). The fix described
below matches the actual code.

### Fix

Inside `_restore_focus_to`, in the `except Exception` block that wraps the `caller.is_mounted`
check, add a `_log.debug` call before falling through to the HermesInput fallback:

```python
except Exception:
    _log.debug(
        "_restore_focus_to: is_mounted check on caller %r failed; treating as unmounted",
        caller,
        exc_info=True,
    )
```

No behavioural change. Gives a traceable diagnostic when the race triggers.

### Tests (1)

- `test_restore_focus_logs_when_caller_unmounted` — construct a mock `caller` whose `is_mounted` property raises `AttributeError`; set `_focus_caller = caller` on a bare `ModalOverlayMixin` instance with a mock app; call `_restore_focus_to()`; assert `_log.debug` was called with a message containing `"is_mounted check"` and `exc_info=True`

---

## Implementation order

1. **MOD-R1** first — all other fixes depend on `push_modal` / `pop_modal` / `_modal_stack` existing on `HermesApp`.
2. **MOD-R2** second — unblocks the `$` / Alt+$ code path; no dependency on MOD-R3 or MOD-R4.
3. **MOD-R3** third — requires MOD-R1 (calls `push_modal` / `pop_modal` directly).
4. **MOD-R4** fourth — requires MOD-R1 so `on_unmount` → `pop_modal` path is real before deleting the manual override.
5. **MOD-R5** last — standalone log addition; no ordering constraint.

---

## Test file layout

```python
# tests/tui/test_modal_arbiter.py  (already authored; extend with new classes)
class TestPushPopModal: ...   # 3 tests (push_idempotent, marks_predecessor, clears_predecessor)
class TestHasFocusCapturingModal: ...  # 1 test (excludes_workspace)
class TestTopModal: ...  # 1 test (returns_top_or_none)
class TestModalArbiterRestored: ...  # 1 test (no_getattr_guard AST sweep)
# Subtotal: 6 tests

# tests/tui/test_skill_picker_api.py  (new file)
class TestOpenSkillPicker: ...  # 3 tests (mounts_when_absent, set_filter_when_present, returns_false_on_failure)
class TestSkillPickerDismiss: ...  # 2 tests (pops_modal_once, restores_focus_via_mixin)
# Subtotal: 5 tests

# tests/tui/test_interrupt_overlay_focus_restore.py  (new file)
class TestInterruptOverlayMixin: ...  # 3 tests (pushes_modal_on_activate, restores_focus_on_dismiss, stacks_above_config)
# Subtotal: 3 tests

# tests/tui/test_overlay_interaction_fixes.py  (existing file, extend)
class TestRestoreFocusLog: ...  # 1 test (logs_when_caller_unmounted)
# Subtotal: 1 test

# tests/tui/test_input_focus_guard.py  (existing file, re-run against real arbiter)
# FG-H1..M2 tests — no new tests authored here; these verify that the restored
# arbiter re-activates the already-coded focus guard in input/widget.py.
# Not counted in the estimated total above.

# Total tests across new/extended files: 6 + 5 + 3 + 1 = 15
# (test_modal_arbiter.py is listed in the header as "already authored against
# absent API" — its 6 classes are written but fail today; this spec makes them pass.
# The header's "Estimated tests: 19" reflects the full count including
# test_input_focus_guard.py's existing FG-H1..M2 suite (≈4 tests) that pass
# once the arbiter is real.)
```

All tests use `types.SimpleNamespace` / `MagicMock` with `spec=` / targeted mocks. No full app
runs unless the widget requires a mounted DOM.

---

## Success criteria

1. `tests/tui/test_modal_arbiter.py` passes against real (not mocked) `HermesApp` API.
2. `tests/tui/test_input_focus_guard.py` re-verifies FG-H1..M2 against restored arbiter.
3. Typing `$` in `HermesInput` does not raise `AttributeError`; `self.assist == PICKER` after.
4. Opening Config, then receiving a CLARIFY: Esc dismisses CLARIFY, focus returns to Config (not HermesInput).
5. Closing the skill picker via Esc does not double-restore focus (no redundant `target.focus()` call outside `on_unmount`).
6. `TestModalArbiterRestored` (in `test_modal_arbiter.py`) greps the codebase for any `getattr(app, "push_modal", None)` / `try: app.push_modal` / `except AttributeError` patterns in non-mixin files and fails if any are found; the API is now real and guards are dead code.

## Rejected alternatives

- **Delete the consumers** instead of restoring the API. Loses focus-guard, suppression, escape priority. Not viable — Spec MOD (2026-05-02) deliberately concluded the arbiter is necessary.
- **Move the arbiter to `_modal_mixin.py` as module state.** App-instance lifecycle is the right scope (multi-app test harnesses exist).
- **`_push_modal_on_mount = False` as instance attribute (in `__init__`).** The mixin reads this flag inside `on_mount`, which Textual calls for every class in the MRO before any user `__init__` code has run. Setting it in `__init__` would race with the MRO dispatch. It must be a class attribute so it is visible during `on_mount` without requiring instance initialisation.
