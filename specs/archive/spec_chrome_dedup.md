# Chrome — Turn-Header Right Padding

**Status:** IMPLEMENTED
**Date:** 2026-05-17
**Branch base:** `feat/textual-migration`
**Addresses:** Audit 2026-05-17 (screenshot 04:13) — header metrics crowd window-close button area
**Test files:** `tests/tui/test_titled_rule.py` (extend or new)
**Estimated tests:** 2

---

## Summary

**CHR-2 — Turn-header right edge crowding.** `TitledRule` renders `tok/s · elapsed · HH:MM` flush to the right column with no right padding. On terminals with window-decoration buttons (Hermes title-bar X/_), the metrics text crowds the button cluster.

**CHR-1 (scoped out):** The audit screenshot showed what appeared to be a duplicate agent name at the bottom nameplate above the composer. Code review refuted this diagnosis: `AssistantNameplate { display: none; }` is set in `hermes.tcss:788` and the widget is never visible; `TitledRule._nameplate` is initialized to `None` at `renderers.py:861` and `link_to_rule()` is never called anywhere, making the `_np_text` branch dead code. The actual source of any visible name duplication requires fresh investigation with a live session and is deferred to a separate spec.

---

## CHR-2 — Add right padding to TitledRule

### Problem

`widgets/renderers.py:828-832` (TitledRule DEFAULT_CSS) defines no horizontal padding:

```python
DEFAULT_CSS = """
TitledRule {
    height: 1;
}
"""
```

`_render_normal()` appends metrics + timestamp as `f" {metrics_text}"` and `f" · {ts_text}"` (lines 1089-1092) directly after the fill, so the last character of `HH:MM` sits at column `width-1`. Hermes window-decoration buttons occupy the top-right of the window; the metrics text visually butts against them.

### Fix

Add `padding: 0 2 0 0` to `TitledRule` DEFAULT_CSS:

```python
DEFAULT_CSS = """
TitledRule {
    height: 1;
    padding: 0 2 0 0;
}
"""
```

**Important:** Do **not** change `_render_normal()`'s fill arithmetic. CSS `padding-right: 2` constrains the widget's content region. `_rule_width()` reads `self.size.width` (outer box), not `content_region.width`; these are not equal after padding is applied. In a live session Textual clips the rendered `Text` to the content region automatically — the Text can be produced at full outer width and padding cells are rendered blank on top. The test stubs `_rule_width = lambda: 78` directly to assert the render output fits a 78-cell content area, which is the correct production constraint. No arithmetic change in `_render_normal()` is needed.

### Edge cases

- Narrow terminal (<60 cols): right padding still applies; metrics text may wrap or truncate per existing overflow rules. Confirm no regression in any existing narrow-width render test for `TitledRule`.
- No window decoration (tmux, plain terminal without title bar): padding is harmless — 2 cells of right whitespace is visually neutral.

### Tests (2)

In `tests/tui/test_titled_rule.py`, class `TestRightPadding`:

- `test_titled_rule_has_right_padding` — assert `TitledRule.DEFAULT_CSS` matches `re.search(r'padding(?:-right)?\s*:\s*(?:0 2 0 0|2\b)', css)`. This accepts `padding: 0 2 0 0` and `padding-right: 2` but rejects `padding: 0 2` (which would also add left padding) and rejects malformed values. Parse the CSS string directly; no mounted app needed.

- `test_titled_rule_metrics_not_at_terminal_right_edge` — use the existing `_make_titled_rule()` fixture from `tests/tui/test_nameplate_and_polish.py` (or re-implement the same pattern). The fixture creates a `TitledRule` subclass via `object.__new__` with all required instance attributes initialized (`_fade_start`, `_fade_end`, `_accent`, `_title_color`, `_glyph_error`, `_show_state`, `_settled`, `_settled_timer`, `_was_running`, `_nameplate`, `_response_tok_s`, `_response_elapsed_s`, `_response_streaming`, `_created_at`) plus reactive backing stores (`obj.__dict__["_id"] = "test-rule"`, `obj.__dict__["_reactive_title_text"] = "Hermes"`). After obtaining the instance, assign `rule._rule_width = lambda: 78` on the **instance** — this shadows the subclass method override and simulates a content width of 78 (full terminal width=80 minus 2 padding cells). Call `rule._render_normal()`; assert `0 < result.cell_len <= 78`. The lower bound confirms the stub works; the upper bound confirms no over-fill. Note: `_brand_glyph` is not a required attribute when `_show_state=False` (the factory default) — `_compute_phase_glyph` only reads it on the `show_state=True` branch.

---

## Implementation order

Single issue, single commit. No dependency.

---

## Test file layout

```python
# tests/tui/test_titled_rule.py — extend or new
class TestRightPadding: ...   # 2 tests (CHR-2)
# Total: 2 tests
```

No mounted app required. Stub `_rule_width` as described above.

---

## Out of scope

- CHR-1 agent name duplication: `AssistantNameplate` is `display: none`; `_nameplate` is always `None`; actual duplication source needs live-session investigation — separate spec.
- Redesigning the morph animation.
- Changing the turn header glyph (`●`) or its colour scheme.
- Composer layout above the nameplate.
- Coverage of the scroll chip issue — that lives in `spec_scroll_chip.md`.
