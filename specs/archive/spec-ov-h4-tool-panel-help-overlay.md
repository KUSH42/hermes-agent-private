# OV-H4 — ToolPanelHelpOverlay Modal Arbiter Integration

**Status:** IMPLEMENTED
**Date:** 2026-05-03
**Branch base:** `feat/textual-migration`
**Addresses:** OV-H4 (TUI deep audit 2026-05-02)
**Test file:** `tests/tui/test_ov_h4_tool_panel_help_overlay.py`
**Estimated tests:** 5

---

## Summary

`ToolPanelHelpOverlay` is a permanent overlay widget (show/hide via `--visible`,
never removed from DOM) with three bugs from the TUI deep audit:

- **OV-H4-1** — Does not inherit `ModalOverlayMixin`. It bypasses
  `push_modal`/`pop_modal` entirely and never sets `--modal`, so the modal
  arbiter stack is unaware of the overlay's lifecycle. Any overlay opened while
  the help panel is visible can fire focus-steal or keyboard-capture logic
  against an incomplete stack.
- **OV-H4-2** — `action_dismiss` hard-codes focus to `HermesInput` instead of
  the prior focused widget (almost always a `ToolPanel`). This violates the R-1
  focus-restoration contract in `docs/concept.md` and leaves the user's keyboard
  in the wrong widget after dismiss.
- **OV-H4-3** — `on_key` uses raw string comparison (`event.key == "escape"`)
  rather than a `BINDINGS` entry. The `question_mark` path in `on_key` also
  never calls `action_dismiss`, so dismiss doesn't happen on `?`.

The fix mirrors the `SessionOverlay` reference implementation already in
`hermes_cli/tui/overlays/_legacy.py:72–166`: inherit `ModalOverlayMixin`,
override `on_mount`/`on_unmount` to be no-ops, call
`_capture_focus_caller()` + `push_modal` in `show_overlay()`, and call
`pop_modal` + focus restore in `dismiss_overlay()`.

No logic changes to `_build_table`, `_SECTIONS`, `_HEADER_CHIPS`, `compose`,
or the CSS are needed.

---

## Issues

### OV-H4-1 — Missing `ModalOverlayMixin` base class

**Site:** `hermes_cli/tui/overlays/_legacy.py:310`

**Problem:** `class ToolPanelHelpOverlay(Widget)` bypasses the modal arbiter.
`push_modal`/`pop_modal` are never called. `--modal` CSS class is never set.
The focus-stack can become inconsistent if another overlay opens while this one
is visible.

**Fix — change base class and add lifecycle overrides:**

```python
class ToolPanelHelpOverlay(ModalOverlayMixin, Widget):
    """Binding reference for focused ToolPanel. Shown by F1, dismissed by Esc."""
    ...

    def on_mount(self) -> None:
        # Permanent widget: do NOT call ModalOverlayMixin.on_mount().
        # push_modal / --modal are managed per show_overlay() / dismiss_overlay() cycle.
        pass

    def on_unmount(self) -> None:
        # Permanent widget: never removed from DOM. ModalOverlayMixin.on_unmount must NOT
        # be called here — stack/focus cleanup is owned by dismiss_overlay(), not lifecycle hooks.
        pass
```

| Scenario | Before | After |
|---|---|---|
| Overlay opens | `push_modal` not called; stack empty | `push_modal` called in `show_overlay()` |
| Overlay dismisses | `pop_modal` not called; stack orphan | `pop_modal` called in `dismiss_overlay()` |
| Second overlay opens over help | Stack inconsistent | Stack correctly reflects both layers |
| `--modal` CSS class | Never set | Set in `show_overlay()`, cleared in `dismiss_overlay()` |

---

### OV-H4-2 — `show_overlay` / `dismiss_overlay` — focus capture and restore

**Site:** `hermes_cli/tui/overlays/_legacy.py:432–449`

**Problem:** `show_overlay()` does not capture the focused widget before
stealing focus. `action_dismiss` hard-wires focus to `HermesInput`, not to the
prior focused widget (`ToolPanel`). Violates the R-1 contract.

**Fix — replace `show_overlay`, `hide_overlay`, `dismiss`, and `action_dismiss`
with a conformant pair using the `SessionOverlay` pattern:**

```python
def show_overlay(self) -> None:
    if self.has_class("--visible"):
        return  # already open — don't double-push the modal stack
    self.border_title = "Tool keys"
    self._capture_focus_caller()  # capture ToolPanel (or whatever has focus) before we steal it
    try:
        self.app.push_modal(self)  # il-m1: register in arbiter stack
    except AttributeError:
        _log.debug("ToolPanelHelpOverlay.show_overlay: app has no push_modal")
    self.add_class("--modal", "--visible")  # il-m1: owned by show_overlay (permanent widget override)
    self.focus()

def hide_overlay(self) -> None:
    """Alias kept for call-sites that use hide_overlay(); delegates to dismiss_overlay."""
    self.dismiss_overlay()

def dismiss_overlay(self) -> None:
    """Permanent-widget dismiss: hide without removing from DOM."""
    target = self._restore_focus_to()
    self.remove_class("--visible", "--modal")  # il-m1: owned by dismiss_overlay (permanent override)
    try:
        self.app.pop_modal(self)  # il-m1: deregister from arbiter stack
    except AttributeError:
        _log.debug("ToolPanelHelpOverlay.dismiss_overlay: app has no pop_modal")
    if target is not None:
        try:
            if target.is_mounted:
                target.focus()
        except Exception:
            _log.debug("ToolPanelHelpOverlay.dismiss_overlay: focus restore failed", exc_info=True)

def dismiss(self) -> None:
    """Public close helper — delegates to dismiss_overlay."""
    self.dismiss_overlay()

def action_dismiss(self) -> None:
    """Action bound to Esc via BINDINGS — delegates to dismiss_overlay."""
    self.dismiss_overlay()
```

| Scenario | Before | After |
|---|---|---|
| Dismiss after `ToolPanel` had focus | Focus goes to `HermesInput` | Focus goes back to `ToolPanel` |
| Dismiss when `HermesInput` had focus | Focus goes to `HermesInput` (correct but accidental) | `_restore_focus_to()` fallback returns `HermesInput` (correct) |
| Double `show_overlay()` call | `push_modal` called twice | Early-return guard prevents double-push |

---

### OV-H4-3 — `on_key` raw string match replaced by `BINDINGS`

**Site:** `hermes_cli/tui/overlays/_legacy.py:451–454`

**Problem:** `on_key` manually checks `event.key in ("escape", "question_mark")`
and calls `remove_class("--visible")` directly — no `action_dismiss` call, no
`pop_modal`, no focus restore. The `?` key path also never dismisses properly
since only `--visible` is removed without the full dismiss sequence.

**Fix — delete `on_key`, add `BINDINGS` entries:**

```python
BINDINGS = [
    Binding("escape",        "dismiss", "Close", priority=True, show=False),
    Binding("question_mark", "dismiss", "Close", priority=True, show=False),
]
```

`action_dismiss` (defined in OV-H4-2 above) then runs the full dismiss sequence
via `dismiss_overlay()`. The `escape` binding also satisfies
`ModalOverlayMixin.BINDINGS` intent (the mixin's own `escape → action_dismiss_modal`
is inherited but this class's higher-priority binding takes precedence).

| Key | Before | After |
|---|---|---|
| `Escape` | `on_key` removes `--visible` only | `action_dismiss` → full `dismiss_overlay()` |
| `?` | `on_key` removes `--visible` only | `action_dismiss` → full `dismiss_overlay()` |
| Other keys | Ignored | Ignored |

---

## Implementation order

1. **OV-H4-1** — Change base class; add `on_mount`/`on_unmount` no-op overrides.
   No runtime behavior change yet (mixin hooks are bypassed).
2. **OV-H4-3** — Delete `on_key`; add `BINDINGS`. At this point `escape` and `?`
   dispatch to `action_dismiss` (old hard-coded version still present — keeps
   tests green during migration).
3. **OV-H4-2** — Replace `show_overlay`, `hide_overlay`, `dismiss`,
   `action_dismiss` with the conformant implementations above.

Each step is independently safe to commit.

---

## Acceptance criteria

1. `ToolPanelHelpOverlay` inherits `ModalOverlayMixin, Widget`.
2. `show_overlay()` calls `_capture_focus_caller()` then `app.push_modal(self)` and
   adds both `--modal` and `--visible`.
3. `dismiss_overlay()` calls `_restore_focus_to()`, removes `--visible` and
   `--modal`, calls `app.pop_modal(self)`, then calls `target.focus()`.
4. `BINDINGS` contains `escape → action_dismiss` and `question_mark → action_dismiss`;
   `on_key` is deleted.
5. `hide_overlay()` delegates to `dismiss_overlay()` (no direct class-removal).
6. All 5 tests in `tests/tui/test_ov_h4_tool_panel_help_overlay.py` pass.

---

## Tests

File: `tests/tui/test_ov_h4_tool_panel_help_overlay.py`

All tests mock `app.push_modal`, `app.pop_modal`, `app.focused`, and
`target.is_mounted` — no live Textual runtime needed.

### `test_show_overlay_captures_focus_and_pushes_modal`

Arrange: create a standalone `ToolPanelHelpOverlay`; attach a mock app with
`push_modal`, `pop_modal`, `focused = mock_tool_panel`.  
Call `show_overlay()`.  
Assert: `app.push_modal` called once with the overlay; overlay has `--visible`
and `--modal` classes; `_focus_caller` is `mock_tool_panel`.

### `test_dismiss_overlay_pops_modal_and_restores_focus`

Arrange: same setup; call `show_overlay()` then `dismiss_overlay()`.  
Assert: `app.pop_modal` called once with the overlay; `mock_tool_panel.focus()`
called; overlay lacks `--visible` and `--modal` classes.

### `test_double_show_overlay_does_not_double_push`

Arrange: call `show_overlay()` twice in sequence.  
Assert: `app.push_modal` called exactly once (guard fires on second call).

### `test_action_dismiss_delegates_to_dismiss_overlay`

Arrange: monkeypatch `dismiss_overlay` on the instance to a `MagicMock`.  
Call `action_dismiss()`.  
Assert: `dismiss_overlay` mock called exactly once.

### `test_bindings_contain_escape_and_question_mark`

Inspect `ToolPanelHelpOverlay.BINDINGS` (class attribute, no runtime needed).  
Assert: at least one `Binding` with `key="escape"` and `action="dismiss"`;
at least one `Binding` with `key="question_mark"` and `action="dismiss"`.
Assert: `on_key` attribute does not exist on the class (i.e. `hasattr` is False
or points only to an inherited no-op from `Widget` — confirm by checking
`"on_key" not in ToolPanelHelpOverlay.__dict__`).
