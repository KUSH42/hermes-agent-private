# Approval Overlay — Scrim + Button Glyph Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-19
**Branch base:** `feat/textual-migration`
**Addresses:** H-APV-1, M-APV-2 (audit `2026-05-19-screenshot-audit.md`)
**Test file:** `tests/tui/test_approval_overlay_mask.py`
**Estimated tests:** ~12

Note: L-SKL-1 (skill renderer mid-letter clip) is dropped from this spec. `SkillRenderer` in `body_renderers/skill.py` does not render "category lines" — it renders a skill name header and args blurb. The described fix does not apply to the actual code structure. The clip-at-boundary visual, if real, should be addressed in a separate spec after identifying the exact widget/line responsible.

---

## Summary

The approval overlay (`InterruptOverlay` in `hermes_cli/tui/overlays/interrupt.py`) renders as a top-docked 80-col panel without a dim-scrim backdrop, allowing prior message-area content to bleed through on the right. Additionally, the approval button template in `_render_choice_row()` emits a stray backslash before the closing bracket (`[ once ←\]`) because `\\]` in a Python f-string produces `\]` in the Rich markup string — `]` does not need escaping in Rich, so it renders as a literal backslash followed by a bracket.

---

## H-APV-1 — Approval overlay leaks prior content through right margin

### Problem

`InterruptOverlay.DEFAULT_CSS` (lines 160-207 in `interrupt.py`) docks the overlay at the top with `width: 1fr; max-width: 80`. The widget does not cover the full screen width, leaving message-area content visible to the right.

```tcss
/* Current: */
InterruptOverlay {
    dock: top;
    width: 1fr;
    max-width: 80;
    ...
}
```

### Fix

For the APPROVAL interrupt kind only, switch to a full-screen scrim mode. Add a CSS class `--approval-active` applied when `_activate` is called with an approval payload. The `--approval-active` class overrides width/height to full-screen with a semi-transparent background, and centres the existing `#interrupt-body` container horizontally.

```tcss
InterruptOverlay.--approval-active {
    width: 100%;
    height: 100%;
    dock: left;      /* undock from top; cover full area */
    background: $background 50%;   /* scrim: 50% alpha dim */
    align: center middle;
    padding: 0;
    margin: 0;
    max-width: 10000;  /* override max-width: 80 */
}

InterruptOverlay.--approval-active #interrupt-body {
    width: 70;
    background: $surface;
    border: tall $accent;
    padding: 1 2;
    height: auto;
    max-height: 30;
}
```

Note: the Textual 8.x CSS alpha syntax is `background: <color> <alpha>%` (integer percent), matching the existing pattern in `DrawbrailleScrim.DEFAULT_CSS` (`background: black 40%`).

Apply the class in `InterruptOverlay._activate` when `payload.kind == InterruptKind.APPROVAL` (or equivalent check). Remove it in `_teardown_current`.

### Tests (6)

- `test_approval_adds_approval_active_class` — activate with APPROVAL payload; assert `--approval-active` class present.
- `test_non_approval_does_not_add_class` — activate with non-APPROVAL kind; assert class absent.
- `test_approval_active_class_removed_on_teardown` — activate then teardown; assert class absent.
- `test_overlay_body_centered_when_approval_active` — apply `--approval-active`; query `#interrupt-body`; assert `region.x > 0` and `region.x < screen_width - 70`.
- `test_scrim_class_overrides_max_width` — assert effective width > 80 when `--approval-active`.
- `test_non_approval_max_width_unchanged` — assert max_width still honoured for non-approval kinds.

---

## M-APV-2 — Approval button template emits stray `\` before closing bracket

### Problem

In `_render_choice_row` (interrupt.py lines 747–755):

```python
if i == payload.selected:
    parts.append(f"[bold #FFD700]\\[ {label} ←\\][/bold #FFD700]")
else:
    parts.append(f"[dim]\\[ {label} \\][/dim]")
```

`\\[` in a Python f-string becomes `\[` in the string literal. In Rich markup `\[` is an escaped opening bracket that renders as a literal `[`. That works.

`\\]` becomes `\]` in the string. Rich does not treat `]` as a special character and does not recognise `\]` as an escape — it renders as a literal backslash followed by `]`. Rendered output: `[ once ←\]`.

### Fix

Remove the backslash before the closing bracket:

```python
if i == payload.selected:
    parts.append(f"[bold #FFD700]\\[ {label} ←][/bold #FFD700]")
else:
    parts.append(f"[dim]\\[ {label} ][/dim]")
```

No other changes needed — the opening `\[` escape is correct.

### Tests (6)

- `test_selected_button_no_trailing_backslash` — render selected choice; assert `\\` not in the rendered string portion that follows the label.
- `test_unselected_button_no_trailing_backslash` — same for unselected.
- `test_selected_button_closes_with_bracket` — assert rendered string ends with `]` (not `\]`).
- `test_unselected_button_closes_with_bracket` — same.
- `test_selected_button_retains_opening_bracket` — assert `[` appears before the label.
- `test_render_choice_row_no_backslash_anywhere` — full row render; assert `\\` not in any non-markup portion of the output.

---

## Implementation order

1. M-APV-2 first — one-line fix in `_render_choice_row`, no structural changes.
2. H-APV-1 second — CSS class addition in `_activate`/`_teardown_current`.

---

## Test file layout

```python
# tests/tui/test_approval_overlay_mask.py

class TestScrimClass: ...         # 6 tests (H-APV-1)
class TestButtonGlyph: ...        # 6 tests (M-APV-2)
# Total: 12 tests
```
