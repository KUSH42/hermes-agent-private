# TUI — User Message Glyph + Separation Spec

**Status:** IMPLEMENTED (2026-05-10)
**Date:** 2026-05-10
**Branch base:** `feat/textual-migration`
**Addresses:** UMP-GLYPH-1, UMP-SEP-1
**Test file:** `tests/tui/test_ump_glyph_sep.py`
**Estimated tests:** 10

---

## Summary

Two cosmetic issues with `UserMessagePanel` / `_EchoBullet` in the TUI:

1. **UMP-GLYPH-1** — The user-message prefix glyph is `❯` (right-pointing chevron). Replace it with `●` (filled circle, U+25CF) to better convey "origin / speaker" rather than "direction".
2. **UMP-SEP-1** — The visual boundary between an assistant response and the following user message is too weak. The `border-top: hkey $surface-darken-2` on `UserMessagePanel` is very low-contrast (dark-on-dark). The internal `PlainRule` above the echo bullet uses the same dim-gray palette as assistant content, so it reads as ambient noise rather than a boundary. The combined effect is that turns visually bleed into each other.

---

## UMP-GLYPH-1 — Replace ❯ chevron with ● circle

### Problem

`_EchoBullet.render()` and `_EchoBullet.get_text()` both hardcode the `❯` glyph at:

- `hermes_cli/tui/widgets/message_panel.py:767`
- `hermes_cli/tui/widgets/message_panel.py:792`

The class docstring at line 691 also references the chevron.

```python
# line 767 / 792 (same in both methods)
t.append("❯ ", style=f"bold {color}")
```

### Fix

Replace both occurrences with `●` and update the docstring:

```python
# line 767 / 792
t.append("● ", style=f"bold {color}")
```

```python
# line 691 — docstring update
"""Single-line user message display with a pulsing ● circle glyph.
```

No logic changes. Both glyphs are three UTF-8 bytes and one display cell wide in this project's target environment (Rich's `cell_len()` returns 1 for `●`; `ea_width=A` means CJK terminals may render it as 2 cells, but that environment is not a target for this TUI). No layout impact.

### Tests (3)

- `test_render_glyph_is_circle` — instantiate `_EchoBullet("hello")`, call `render()`, assert the returned `Text` starts with `"● "`
- `test_get_text_glyph_is_circle` — call `get_text()`, assert same leading `"● "`
- `test_no_chevron_in_render_or_get_text` — assert `"❯"` does not appear in either `render()` or `get_text()` output (regression guard). Note: the existing `test_visual_properties.py:370` OR-guard (`"●" in plain or "❯" in plain`) will continue to pass after the fix — it does not need updating, but it also does not catch `❯` re-appearing. This new test provides the hard guard.

---

## UMP-SEP-1 — Strengthen UserMessagePanel turn boundary

### Problem

Two weak signals conspire to lose the user/assistant turn boundary:

**A. `border-top` too subtle**
`hermes.tcss:581`:
```css
UserMessagePanel {
    border-top: hkey $surface-darken-2;
}
```
`hkey` is a half-height key-line at the top cell, rendered in `$surface-darken-2` — a very dark near-background colour. This is invisible on dark skins.

**B. Internal `PlainRule` blends in**
`UserMessagePanel.compose()` yields `PlainRule(max_width=30, id="echo-rule-top")` at line 828. This rule uses `rule-dim-color` (dim gray) fading to `rule-bg-color`/`app-bg`, the exact same palette as separator rules inside assistant content. Capped at 30 columns it reads as interior decoration, not a boundary marker.

### Fix

**A. Upgrade `border-top` to a coloured accent line**

In `hermes.tcss`, change the `UserMessagePanel` border-top rule (line 581) to use the same accent that drives the left rail, matching its intensity:

```css
/* before */
UserMessagePanel {
    border-top: hkey $surface-darken-2;
}

/* after */
UserMessagePanel {
    border-top: hkey $user-accent 60%;
}
```

`hkey` is kept deliberately — it draws inside the existing top cell (zero extra height added to the widget), so there is no layout shift. `solid` was considered but rejected because it would add 1 extra row to `height: auto` widget height and create a 1-row height mismatch with the browse-active override at line 585 (which also uses `hkey`). Using `hkey` at both levels keeps heights consistent across all states.

The `$user-accent` token is already used for `border-left` on the same widget at 60% opacity, so the top and left rails become visually tied together — the "corner" effect reinforces that this is a new speaker block.

Keep the browse-mode overrides at lines 584–592 unchanged (they already override `border-top`). Keep the `--no-turn-boundary` suppression at line 589 unchanged (`border-top: none` still wins via specificity).

**B. Remove the redundant internal `PlainRule`**

The `echo-rule-top` `PlainRule` served as a visual spacer between the top border and the echo text, but with a visible `border-top` that role is filled by the border itself. Remove the yield:

```python
# message_panel.py — UserMessagePanel.compose()  (line 827-831)

# before
def compose(self) -> ComposeResult:
    yield PlainRule(max_width=self._ECHO_RULE_WIDTH, id="echo-rule-top")
    yield _EchoBullet(self._message, id="echo-text")
    if self._images:
        yield Static(self._format_images(), id="echo-images")

# after
def compose(self) -> ComposeResult:
    yield _EchoBullet(self._message, id="echo-text")
    if self._images:
        yield Static(self._format_images(), id="echo-images")
```

Also remove `_ECHO_RULE_WIDTH = 30` (line 820) — it has no other callers. Also remove `PlainRule` from the import block at line 27 (`from .renderers import (PlainRule, TitledRule, ...)`); `TitledRule` stays — it is used at lines 268, 271, 284, and 412.

**Existing tests to update as part of this step:**

Two existing tests assert the presence of the widget and constant being removed. They must be updated (assertions inverted / removed) before the targeted test run:

- `tests/tui/test_visual_properties.py:462–463` — asserts `panel.query_one("#echo-rule-top") is not None`. Change to assert `query("#echo-rule-top")` returns empty (or delete the assertion and add a note).
- `tests/tui/test_streaming_integration.py:643` — asserts `rule._max_width == UserMessagePanel._ECHO_RULE_WIDTH`. Remove this line (attribute no longer exists).

**Behavior table**

| Condition | Before | After |
|---|---|---|
| Normal turn boundary | `hkey $surface-darken-2` dim line + 30-char dim rule | `hkey $user-accent 60%` accent line, no internal rule (zero height change) |
| `--no-turn-boundary` class | `border-top: none` | `border-top: none` (unchanged) |
| Browse-active (`HermesApp.--browse-active`) | `border-top: hkey $browse-turn` (line 585) | Unchanged — overrides at higher specificity; also `hkey` so no height mismatch |
| Browse-focused (`.--browse-focused`) | `border: tall $warning 40%` (full border shorthand, overrides top) | Unchanged |
| Compact density | `margin: 0; padding: 0 1` | Unaffected (no layout change from this spec) |

### Tests (7)

- `test_compose_no_plain_rule` — compose a `UserMessagePanel`, assert no child with `id="echo-rule-top"` is yielded
- `test_compose_has_echo_bullet` — assert `_EchoBullet` is the first (or only non-image) child
- `test_compose_with_images_no_plain_rule` — compose with `images=2`, assert still no `echo-rule-top` child
- `test_echo_rule_width_removed` — assert `UserMessagePanel` has no `_ECHO_RULE_WIDTH` class attribute
- `test_border_top_css_uses_user_accent` — read `hermes.tcss` as a string, regex-search the bare `UserMessagePanel {` block (not a prefixed selector), assert it contains `border-top: hkey $user-accent`; assert it does not contain `$surface-darken-2`
- `test_border_top_not_suppressed_by_default` — read `hermes.tcss` as a string, assert the bare `UserMessagePanel {` block does not set `border-top: none` (guards against the accent rule accidentally being suppressed at the base selector level)
- `test_no_turn_boundary_class_overrides_in_tcss` — grep/assert `--no-turn-boundary UserMessagePanel` rule still sets `border-top: none` in `hermes.tcss`

> Note: `border-top` lives in `hermes.tcss`, not in `UserMessagePanel.DEFAULT_CSS` (which only contains `height`, `margin`, `padding`, `border-left`). All CSS assertions in `TestSepCSS` must read the TCSS file, not `DEFAULT_CSS`.

---

## Implementation order

1. **UMP-GLYPH-1** first — isolated, zero risk, good warm-up
2. **UMP-SEP-1-A** — `hermes.tcss` border-top change
3. **UMP-SEP-1-B** — update existing tests (`test_visual_properties.py:462–463`, `test_streaming_integration.py:643`); remove `PlainRule` yield + `_ECHO_RULE_WIDTH`; run `test_visual_properties.py`, `test_streaming_integration.py`, and `test_invariants.py` to confirm no regressions from the DOM change

---

## Test file layout

```python
# tests/tui/test_ump_glyph_sep.py

class TestGlyph:        # 3 tests — UMP-GLYPH-1
class TestSepCompose:   # 4 tests — UMP-SEP-1 compose/DOM
class TestSepCSS:       # 3 tests — UMP-SEP-1 CSS assertions
# Total: 10 tests
```

All tests use direct widget instantiation + `_FakeApp` stubs or string/regex assertions on CSS. No full app runs required.
