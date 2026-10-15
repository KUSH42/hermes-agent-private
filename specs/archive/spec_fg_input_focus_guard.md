# Focus Guard — Input Bar Focus Lock During Modal Overlays

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** FG-H1, FG-H2, FG-H3, FG-M1, FG-M2
**Test file:** `tests/tui/test_input_focus_guard.py`
**Estimated tests:** 14

---

## Summary

When any modal overlay (HelpOverlay, CompletionOverlay, SessionOverlay, SkillPicker, etc.) is active, pressing Tab or clicking the input bar should not give HermesInput focus. WorkspaceOverlay is the sole exception: it is intentionally non-focus-capturing and HermesInput must retain focus while it is open.

Currently there is no guard: `HermesInput.can_focus = True` unconditionally, and all three `HermesInput.focus()` call sites in app.py fire regardless of modal state. A user who clicks the input bar while a SkillPicker is open silently steals focus from the overlay.

---

## FG-H1 — `HermesApp.has_focus_capturing_modal()`

### Problem

`HermesApp.is_modal_active()` (`app.py:741`) returns `True` for every overlay on `_modal_stack`, including WorkspaceOverlay. There is no way to distinguish "a focus-stealing overlay is active" from "only WorkspaceOverlay is on the stack."

### Fix

Add a method immediately after `is_modal_active()`:

```python
# app.py, after line 743
def has_focus_capturing_modal(self) -> bool:
    """True when any modal on the stack is not WorkspaceOverlay.

    WorkspaceOverlay is the only overlay that intentionally leaves
    HermesInput in focus; all others steal it.
    """
    # Import here to avoid circular dependency with overlays module
    from hermes_cli.tui.overlays.reference import WorkspaceOverlay
    return any(not isinstance(m, WorkspaceOverlay) for m in self._modal_stack)
```

### Behavior table

| `_modal_stack` contents | Result |
|---|---|
| `[]` | `False` |
| `[WorkspaceOverlay]` | `False` |
| `[HelpOverlay]` | `True` |
| `[WorkspaceOverlay, SkillPicker]` | `True` |
| `[SkillPicker, WorkspaceOverlay]` | `True` (WorkspaceOverlay stacked under another) |

### Tests (3)

- `test_empty_stack_not_capturing` — empty `_modal_stack` → `False`
- `test_workspace_only_not_capturing` — stack with only a WorkspaceOverlay stub → `False`
- `test_other_overlay_capturing` — stack with a non-WorkspaceOverlay stub → `True`; mixed stack tested in both orderings: `[WorkspaceOverlay, SkillPicker]` and `[SkillPicker, WorkspaceOverlay]` → both `True`

---

## FG-H2 — HermesInput `can_focus` property (Tab prevention)

### Problem

`HermesInput` is declared `can_focus=True` at class level (`input/widget.py:82`). Textual's `Screen.focus_next()` / `focus_previous()` consults `widget.can_focus` at runtime; if the property returns `True`, Tab can land on HermesInput even while a modal is active.

### Fix

Remove the `can_focus=True` kwarg from the class declaration and define a `can_focus` property in the class body. The kwarg must be removed — if present, `Widget.__init_subclass__` runs after the class body and overwrites any property with `cls.can_focus = True`. Without the kwarg, `__init_subclass__` skips the assignment and the property descriptor survives.

```python
# hermes_cli/tui/input/widget.py

class HermesInput(_HistoryMixin, _AutocompleteMixin, _PathCompletionMixin, TextArea):
    # can_focus=True kwarg removed; replaced by property below

    @property
    def can_focus(self) -> bool:  # type: ignore[override]
        """Deny focus when a focus-capturing modal overlay is active."""
        try:
            return not self.app.has_focus_capturing_modal()
        except AttributeError:
            return True  # app not yet attached (pre-mount) — allow
```

**Note:** `# type: ignore[override]` is needed because the base class declares `can_focus` as `ClassVar[bool]` but the property signature is compatible at runtime.

### Behavior table

| `has_focus_capturing_modal()` | `can_focus` result |
|---|---|
| `False` (no capturing modal, or WorkspaceOverlay only) | `True` |
| `True` (any other modal on stack) | `False` |
| `AttributeError` (pre-mount / test stub without app) | `True` |

### Tests (3)

- `test_can_focus_no_modal` — `has_focus_capturing_modal` returns `False` → property returns `True`
- `test_can_focus_with_capturing_modal` — returns `False` when capturing modal active
- `test_can_focus_pre_mount_fallback` — `AttributeError` from `self.app` → returns `True`

---

## FG-H3 — HermesInput `on_focus` guard (mouse-click / programmatic prevention)

### Problem

Even with `can_focus` returning `False`, Textual may still allow programmatic `.focus()` calls (e.g., from app.py call sites) to succeed. A user clicking the input area when a modal is open can also trigger an `on_focus` event if the click reaches HermesInput before the modal intercepts it.

`can_focus` alone does not block `.focus()` called programmatically.

### Fix

Add an `on_focus` handler in HermesInput that immediately blurs and redirects focus to the active modal:

```python
# hermes_cli/tui/input/widget.py, inside HermesInput

def on_focus(self, event: events.Focus) -> None:
    try:
        app = self.app
        if not app.has_focus_capturing_modal():
            return
        # A focus-capturing modal is active — reject this focus.
        self.blur()
        top = app.top_modal()
        if top is not None:
            try:
                top.focus()
            except Exception:
                _log.debug("on_focus: modal focus redirect failed", exc_info=True)
    except AttributeError:
        pass  # pre-mount — no app yet, nothing to redirect to
```

### Tests (3)

- `test_on_focus_no_modal_noop` — `has_focus_capturing_modal` False → `blur()` not called
- `test_on_focus_with_modal_blurs` — capturing modal active → `blur()` called, `top_modal().focus()` called
- `test_on_focus_no_top_modal_no_crash` — capturing modal active but `top_modal()` returns `None` → no exception

---

## FG-M1 — Gate `action_focus_input_from_output`

### Problem

`action_focus_input_from_output` (`app.py:2334`, bound to `i`) unconditionally focuses HermesInput. When a modal is open, pressing `i` silently removes focus from the overlay.

### Fix

```python
# app.py
def action_focus_input_from_output(self) -> None:
    """i: move focus back to HermesInput from output area."""
    if self.has_focus_capturing_modal():
        return
    try:
        from hermes_cli.tui.input_widget import HermesInput
        self.query_one(HermesInput).focus()
    except Exception:
        logger.debug("action_focus_input_from_output: focus skipped", exc_info=True)
```

### Tests (2)

- `test_action_focus_input_blocked_when_modal` — `has_focus_capturing_modal` True → `query_one` not called / `focus()` not called
- `test_action_focus_input_allowed_no_modal` — no modal → proceeds normally

---

## FG-M2 — Gate auto-focus calls in `on_ready` and session handlers

### Problem

Three additional `HermesInput.focus()` call sites in app.py fire without checking modal state:

- `app.py:916` — `on_ready` / post-startup initial focus
- `app.py:1899` — new turn start (W-7 / AT-Z3 focus restore)
- `app.py:2429` — session resume

If any overlay is open at these moments (e.g., a persistent overlay shown during startup, or the session switcher open during a resume), focus is stolen.

### Fix

Wrap each site with the same guard pattern:

```python
# Pattern applied at all three sites:
if not self.has_focus_capturing_modal():
    try:
        from hermes_cli.tui.input_widget import HermesInput as _HI
        self.query_one(_HI).focus()
    except (NoMatches, ImportError):
        pass  # widget not yet mounted or import unavailable — focus skipped
```

### Tests (3)

- `test_on_ready_focus_blocked_when_modal` — mocked `has_focus_capturing_modal` True → `focus()` not called
- `test_new_turn_focus_blocked_when_modal` — same for turn-start path
- `test_session_resume_focus_blocked_when_modal` — same for resume path

---

## Implementation order

1. **FG-H1** first — `has_focus_capturing_modal()` is the predicate used by all subsequent fixes
2. **FG-H2** — `can_focus` property (Tab prevention, least invasive)
3. **FG-H3** — `on_focus` guard (programmatic backstop)
4. **FG-M1** — gate the explicit action binding
5. **FG-M2** — gate the three auto-focus sites

---

## Test file layout

```python
# tests/tui/test_input_focus_guard.py

class TestHasFocusCapturingModal:   # 3 tests  (FG-H1)
class TestCanFocusProperty:         # 3 tests  (FG-H2)
class TestOnFocusGuard:             # 3 tests  (FG-H3)
class TestActionFocusInputGate:     # 2 tests  (FG-M1)
class TestAutoFocusSiteGates:       # 3 tests  (FG-M2)
# Total: 14 tests
```

All tests use `types.SimpleNamespace` stubs / `unittest.mock.patch` — no full app run required.
`HermesInput` tested via direct instantiation with a `_FakeApp` stub that exposes
`has_focus_capturing_modal()` and `top_modal()`.
