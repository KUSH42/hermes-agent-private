# Modal-Arbiter Coverage for Animation Panels (SPEC-MODANIM)

**Status:** APPROVED
**Date:** 2026-05-14
**Branch base:** `feat/textual-migration`
**Addresses:** CMP-H2 (HIGH), CMP-M6 (MED — Esc binding cleanup)
**Test file:** `tests/tui/test_modal_arbiter_anim_panels.py`
**Estimated tests:** ~8
**Audit:** `/home/xush/.hermes/tui_deep_audit_2026-05-14.md`

---

## Problem

`hermes_cli/tui/widgets/anim_config_panel.py:150` (`AnimConfigPanel`) and L655 (`AnimGalleryOverlay`) are:
- `can_focus = True`
- Carry rich keyboard nav (Tab, arrows, Enter, priority-Esc bindings)
- `AnimConfigPanel` has an `on_blur` focus-trap (L353-367) that refocuses the panel; `AnimGalleryOverlay` currently lacks one (must be added)

But they:
- Do NOT inherit from `ModalOverlayMixin`
- Do NOT call `app.push_modal(self)` on mount
- Are marked `# il-m1: non-modal floating panel` — which is incorrect; they DO capture focus and keyboard input

### Consequence

While either panel is shown, `HermesApp.has_focus_capturing_modal()` returns `False`. Composer-level guards that gate on it — most notably `HermesInput.action_jump_turn_prev_from_composer` (widget.py:1093) and the global key dispatch table in `services/keys.py` — will fire *through* the visible panel. Concrete symptom: pressing `Alt+Up` while the anim config panel is open jumps to the previous turn in the output pane.

---

## Fix

### MODANIM-1 — Bring `AnimConfigPanel` under `ModalOverlayMixin`

Inherit `ModalOverlayMixin` with `_push_modal_on_mount=False` (matching `ConfigOverlay`'s pattern — see `hermes_cli/tui/overlays/config.py:73, 216, 239`). Push/pop explicitly in the show/dismiss lifecycle:

```python
class AnimConfigPanel(ModalOverlayMixin, Widget):
    _push_modal_on_mount = False

    def show(self, *args, **kwargs) -> None:
        # existing show logic
        self.app.push_modal(self)

    def action_dismiss(self) -> None:
        self.app.pop_modal(self)
        # existing dismiss logic
```

Remove the `# il-m1: non-modal floating panel` comment.

### MODANIM-2 — Same treatment for `AnimGalleryOverlay`

`AnimGalleryOverlay` currently has NO `on_blur` focus-trap (unlike `AnimConfigPanel` which has one at L353-367). Two changes are required:

1. Inherit `ModalOverlayMixin` with `_push_modal_on_mount=False`; add `app.push_modal(self)` in `show()` (L697) and `app.pop_modal(self)` in `action_dismiss()` (L765).
2. Add `on_blur` focus-trap copying the pattern from `AnimConfigPanel.on_blur` (L353-367) — without it the gallery will leak focus to `HermesInput` when keyboard nav leaves the gallery widget tree.

### MODANIM-3 — Verify `has_focus_capturing_modal()` returns True

The modal arbiter's `has_focus_capturing_modal()` should return True whenever either panel is on the stack. The default mixin behaviour does this; verify with a regression test.

### MODANIM-4 (MED, CMP-M6) — Verify `AttachmentChip` Esc binding does not interfere with modal dismiss

`hermes_cli/tui/widgets/status_bar.py:1264`: `Binding("escape", "blur_back", "Back to input")` has no explicit `priority=` argument, so it defaults to `priority=False`. Since `ModalOverlayMixin` declares its dismiss binding with `priority=True`, the modal always wins when a modal is on the stack. The binding is therefore safe as-is.

**Action required**: Add a test asserting that when `AttachmentChip` has focus while an anim panel is showing, pressing Esc dismisses the panel (not the chip). Add a `# Intentional: priority=False; modal Esc (priority=True) takes precedence` comment to the binding declaration to prevent future confusion.

---

## Tests

- `test_anim_config_panel_inherits_modal_overlay_mixin`
- `test_anim_config_panel_push_modal_on_show`
- `test_anim_config_panel_pop_modal_on_dismiss`
- `test_anim_config_panel_has_focus_capturing_modal_returns_true`
- `test_alt_up_does_not_jump_turn_while_anim_config_open` (the actual user-visible bug)
- `test_anim_gallery_overlay_inherits_modal_overlay_mixin`
- `test_anim_gallery_overlay_alt_up_blocked`
- `test_attachment_chip_esc_defers_to_modal_when_anim_panel_open` (CMP-M6 — Esc dismisses panel, not chip, when modal stack non-empty)

---

## Convergence

Together with MOD-R1..R5 (already implemented), this closes the modal-arbiter coverage for `AnimConfigPanel` and `AnimGalleryOverlay`. Note: `StartupBannerWidget.action_open_skill_picker` uses `push_screen` rather than `app._open_skill_picker`; that bypass is addressed in CMPDRIFT-3 (`spec_cmp_doc_code_drift.md`). The `ModalOverlayMixin.BINDINGS` invisibility issue (see also CMPDRIFT-12) means each overlay still redeclares its own Esc binding; document this in the mixin docstring once.
