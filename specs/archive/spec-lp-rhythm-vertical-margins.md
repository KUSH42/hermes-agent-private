# Layout — Vertical Rhythm (LP-RHYTHM) Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** Audit `audit_layout_output_message_panels_2026-05-09.md` H3, M4, L2
**Test file:** `tests/tui/test_lp_rhythm_vertical_margins.py`
**Estimated tests:** ~14

---

## Summary

Inter-block vertical spacing in OutputPanel is data-dependent and unpredictable: tier-conditional `margin-bottom` on ToolPanel oscillates between 0 and 1 row depending on the tier of each successive block, breaking the visual rhythm. Adjacent `margin-top: 1` on UserMessagePanel (line 809 of `widgets/message_panel.py`) relies on Textual margin-collapse semantics that are not pinned in tests. This spec replaces tier-conditional inter-block margins with a uniform top-level rhythm and migrates margin ownership to a single side (margin-bottom on the producer) so collapse behavior is no longer load-bearing. Concept reference: the tier CSS class names are the DENSITY axis vocabulary defined in `docs/concept.md` §"KIND and DENSITY axis" — this spec does not add new axis values (concept is frozen at v3.6 through 2026-05-11); it only restructures which selector owns the inter-block gap.

---

## LP-RHYTHM-1 — Uniform top-level inter-block gap (H3)

### Problem

`hermes.tcss:878–892` (actual class names use `tool-panel--tier-` prefix):
```tcss
ToolPanel { margin-bottom: 0; }
ToolPanel.tool-panel--tier-hero,
ToolPanel.tool-panel--tier-default { margin-bottom: 1; }
ToolPanel.tool-panel--tier-compact,
ToolPanel.tool-panel--tier-trace   { margin-bottom: 0; }
ChildPanel.tool-panel--tier-hero,
ChildPanel.tool-panel--tier-default,
ChildPanel.tool-panel--tier-compact,
ChildPanel.tool-panel--tier-trace { margin-bottom: 0; }
ToolPanel.tool-panel--error,
ChildPanel.tool-panel--error { margin-bottom: 1; }
```

Three consecutive tools `default → compact → default` produce gaps `1 / 0 / 1`. Visual jitter; rhythm depends on which renderer happens to land in which tier.

### Fix

Single rule: every **top-level** block (ToolPanel, MessagePanel, UserMessagePanel) gets a 1-row bottom margin. `ChildPanel` (group children) must remain 0 — the group header is the rhythm landmark, not each child. Density compression moves **inside** the panel (body height, line clamps, footer toggle), never to inter-block whitespace.

Delete lines 878–892 of `hermes.tcss` and replace with:

```tcss
/* hermes.tcss — replace lines 878–892 */
/* Uniform inter-block rhythm: top-level blocks own their trailing gap. */
ToolPanel,
MessagePanel,
UserMessagePanel {
    margin-bottom: 1;
}
/* Group children pack tight — ChildPanel has no trailing gap. */
ChildPanel { margin-bottom: 0; }
/* Error tier accent stays via border/color, not extra margin. */
```

The old `ToolPanel.tool-panel--error { margin-bottom: 1 }` rule is redundant under the unified rule and is deleted. The new `ChildPanel { margin-bottom: 0; }` replaces the old per-tier ChildPanel overrides.

Also update `hermes.tcss:175` — `MessagePanel` currently declares `margin: 1 0 0 0` in the global rules block:

```tcss
/* hermes.tcss:174–177 — before */
MessagePanel {
    margin: 1 0 0 0;
    transition: opacity 0.3s in_out_cubic;
}

/* hermes.tcss:174–177 — after */
MessagePanel {
    margin: 0;             /* trailing gap owned by margin-bottom: 1 rule above */
    transition: opacity 0.3s in_out_cubic;
}
```

### Behavior table

Gap between two adjacent widgets = (first widget's margin-bottom) + (second widget's margin-top).

Current state (before this spec):
- `MessagePanel`: `margin: 1 0 0 0` — top:1, bottom:0
- `UserMessagePanel`: `margin: 1 0 0 0` — top:1, bottom:0
- `ToolPanel` (default/hero): `margin-bottom: 1`, no top
- `ToolPanel` (compact/trace): `margin-bottom: 0`, no top
- `ToolPanel` (error): `margin-bottom: 1`, no top

| Sequence | Old gap | New gap |
|----------|---------|---------|
| user → assistant | 1 or 2 (UserMessagePanel.mb:0 + MessagePanel.mt:1; collapse-dependent on adjacent margins) | 1 |
| assistant → tool default | 0 (MessagePanel.mb:0 + ToolPanel.mt:0) | 1 |
| tool default → tool compact | 1 (default.mb:1 + compact.mt:0) | 1 |
| tool compact → tool default | 0 (compact.mb:0 + default.mt:0) | 1 |
| tool error → user | 1 or 2 (error.mb:1 + UserMessagePanel.mt:1, collapse-dependent) | 1 |
| group child → sibling child | 0 | 0 (ChildPanel exempt) |

The original symptom — "three consecutive tools `default → compact → default` produce gaps `1 / 0 / 1`" — refers to: gap after first default = 1 (default.mb:1), gap after compact = 0 (compact.mb:0), gap after second default = 1 (default.mb:1). After this spec, all three gaps become 1.

### Tests (6)

- `test_two_default_tools_gap_eq_1` — two ToolPanel default-tier widgets; `gap_between(w1, w2) == 1`
- `test_two_compact_tools_gap_eq_1` — two ToolPanel compact-tier widgets; `gap_between(w1, w2) == 1`
- `test_default_then_compact_gap_eq_1` — default then compact; `gap_between == 1`
- `test_compact_then_default_gap_eq_1` — compact then default; `gap_between == 1`
- `test_error_tool_gap_eq_1` — ToolPanel with `.tool-panel--error`; `gap_between == 1`
- `test_user_to_tool_gap_eq_1` — UserMessagePanel then ToolPanel; `gap_between == 1`

All assert via `gap_between()` helper (see LP-RHYTHM-4) on rendered positions in a Pilot-mounted synthetic OutputPanel.

---

## LP-RHYTHM-2 — Single-source margin ownership (M4)

### Problem

`widgets/message_panel.py:809` (UserMessagePanel) declares `margin: 1 0 0 0`. Whether two adjacent blocks produce a 1-row or 2-row gap depends on Textual 8.x margin-collapse semantics — not asserted in the test suite. Future Textual upgrades could silently change rendered spacing.

Note: `MessagePanel` does NOT declare a top margin in `DEFAULT_CSS` (line 254); its top margin is in `hermes.tcss:175` (`margin: 1 0 0 0`). Both sites are addressed.

### Fix

Drop `margin-top` from all block widgets, migrating entirely to the `margin-bottom: 1` producer contract established in LP-RHYTHM-1.

Change `widgets/message_panel.py:809` (UserMessagePanel.DEFAULT_CSS) — modify only the `margin` line:

```python
# widgets/message_panel.py:809 — before
        margin: 1 0 0 0;

# widgets/message_panel.py:809 — after
        margin: 0;            /* trailing gap owned by margin-bottom: 1 in hermes.tcss */
```

`hermes.tcss:175` (MessagePanel global rule) is already addressed in LP-RHYTHM-1 Fix above.

Combined with LP-RHYTHM-1's `margin-bottom: 1`, the contract is: each block owns its **trailing** gap. First block in OutputPanel needs no leading gap; OutputPanel's own padding-top handles edge cases.

### Tests (4)

- `test_first_block_no_leading_gap` — first widget in OutputPanel; `widget_first_row(w) == OutputPanel.styles.padding.top` (accounts for any OutputPanel top padding; typically 0)
- `test_consecutive_user_messages_gap_eq_1` — two UserMessagePanels adjacent; `gap_between == 1`; guards against margin-collapse regression
- `test_user_then_assistant_gap_eq_1` — UserMessagePanel then MessagePanel; `gap_between == 1`
- `test_assistant_then_user_gap_eq_1` — MessagePanel then UserMessagePanel; `gap_between == 1`

---

## LP-RHYTHM-3 — OutputPanelScrollBadge does not obscure last row (L2)

### Problem

`hermes.tcss:1257–1267` — badge is `dock: bottom; height: 1; background: $panel-lighten-1 80%`. The 80% alpha means content beneath the badge is partially visible but illegible. When OutputPanel is full and the badge is shown, the last content row is overlaid by a semi-transparent badge.

### Fix

Set the badge background to fully opaque `$surface` so content beneath the badge is hidden rather than semi-visible and illegible. OutputPanel auto-scrolls past the docked badge when pinned.

Change `hermes.tcss:1259`:

```tcss
/* hermes.tcss:1257–1264 — before */
OutputPanelScrollBadge {
    dock: bottom;
    background: $panel-lighten-1 80%;
    color: $text-muted;
    padding: 0 1;
    height: 1;
    display: none;
}

/* hermes.tcss:1257–1264 — after */
OutputPanelScrollBadge {
    dock: bottom;
    background: $surface;          /* fully opaque: hides rather than blurs last row */
    color: $text-muted;
    padding: 0 1;
    height: 1;
    display: none;
}
```

### Tests (2)

- `test_scroll_badge_has_opaque_bg` — assert `OutputPanelScrollBadge` resolved CSS background is fully opaque: `widget.styles.background.a == 1.0` after mounting in a Pilot app
- `test_scroll_badge_height_eq_1` — assert `widget.styles.height.value == 1`

---

## LP-RHYTHM-4 — Test infra: rendered-position helper

### Problem

Existing tests rarely assert rendered row positions. Without a helper, all LP-RHYTHM tests duplicate Pilot setup and region arithmetic.

### Fix

Add `tests/tui/_rendered_position.py` (helper module, not a test file itself):

```python
# tests/tui/_rendered_position.py

def widget_first_row(widget) -> int:
    """Return the OutputPanel-relative top row of a mounted widget.

    Requires the widget to be mounted and laid out (call after await pilot.pause()).
    """
    return widget.region.y - widget.parent.region.y

def gap_between(w1, w2) -> int:
    """Rows between the bottom edge of w1 and the top edge of w2."""
    return widget_first_row(w2) - (widget_first_row(w1) + w1.region.height)
```

Note: `pilot` parameter removed from both helpers — `widget.region` is available directly after layout; no Pilot call needed.

### Tests (2) — in `TestRenderedPositionHelper` class in the main test file

- `test_helper_widget_first_row` — mount two Static widgets with known heights; assert `widget_first_row(w) == 0` for the first
- `test_helper_gap_between` — mount two Static widgets with explicit `margin-bottom: 2`; assert `gap_between(w1, w2) == 2`

---

## Implementation order

1. **LP-RHYTHM-4** first — helper module unblocks gap assertions in LP-RHYTHM-1/2.
2. **LP-RHYTHM-1 + LP-RHYTHM-2** as one PR — both migrate to `margin-bottom: 1`-only ownership; partial landing leaves the margin-collapse fragility unresolved.
3. **LP-RHYTHM-3** independent; can land any order after LP-RHYTHM-4.

---

## Test file layout

```python
# tests/tui/test_lp_rhythm_vertical_margins.py

class TestUniformInterBlockGap: ...      # 6 tests (LP-RHYTHM-1)
class TestSingleSourceMargin: ...        # 4 tests (LP-RHYTHM-2)
class TestScrollBadge: ...               # 2 tests (LP-RHYTHM-3)
class TestRenderedPositionHelper: ...    # 2 tests (LP-RHYTHM-4)
# Total: 14
```

All tests use `run_test` / Pilot with a synthetic OutputPanel and minimal mounted children (no full HermesApp). Helper module lives at `tests/tui/_rendered_position.py` and is imported by the test classes.

---

## Out of scope

- Per-skin rhythm overrides (no current request).
- Density-compact rhythm: `HermesApp.density-compact MessagePanel { margin: 0; }` and `HermesApp.density-compact UserMessagePanel { margin: 0; padding: 0 1; }` at `hermes.tcss:757–760` have specificity (0,2,1), which wins over the new `MessagePanel { margin-bottom: 1; }` rule at (0,0,1). Compact density is therefore protected by existing rules and requires no changes here.
