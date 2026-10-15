# UX Audit F — Overlays / Polish Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-28
**Branch base:** `feat/textual-migration`
**Addresses:** Audit findings F28, F29, F30, F31, F32, F33, F34
**Test file:** `tests/tui/test_ux_audit_f_overlays_polish.py`
**Estimated tests:** 14

---

## Summary

Seven low-risk polish fixes across overlays and chrome: CompletionList
auto-dismiss timer surfaced as a hint; SkillPicker `[d]` literal markup bug
fixed (was rendering as raw text); SkillPicker shows a useful message when
filter returns only disabled items; SkillPicker's left-pane border switches
from `$primary` to `$pane-border`; OmissionBar reset-button opacity raised
from 50% to 70% so the affordance is visible; focus-ring style unified across
overlays via a TCSS helper; ApprovalWidget diff `max-height` becomes
responsive instead of hardcoded.

*(StatusBar key-symbol consistency moved to Spec E as E4 — same modules as E3.)*

Touches `completion_list.py`, `overlays/skill_picker.py`,
`overlays/approval_widget.py`, `hermes.tcss`. No state-machine, service, or
skin-token changes.

---

## F2 — CompletionList auto-dismiss surfaced

### Problem

`hermes_cli/tui/completion_list.py:262-268` (`_maybe_schedule_auto_close`):
empty-state list auto-closes after 1.5s or 3.0s (based on `empty_reason`).
No visible hint about the timer; list disappears silently.

Note: during active searching (`self.searching == True`) the shimmer row
renders (`_render_shimmer_row`), not the empty-state row. The countdown
must appear in the **post-search empty-state row** (when `self.searching
== False` and no items).

### Fix

**Step 1 — Add tracking fields to `__init__`** (after `self._auto_close_timer`):

```python
self._auto_close_delay: float = 0.0
self._auto_close_started_at: float = 0.0
```

**Step 2 — Record start time in `_maybe_schedule_auto_close`** (before
`self.set_timer`):

```python
import time  # add at module top if not already present
delay = 3.0 if self.empty_reason in {"too_short", "no_slash_match"} else 1.5
self._auto_close_delay = delay
self._auto_close_started_at = time.monotonic()
self._auto_close_timer = self.set_timer(delay, self._fire_auto_dismiss)
```

Also reset in `_cancel_auto_close`:

```python
self._auto_close_delay = 0.0
self._auto_close_started_at = 0.0
```

**Step 3 — Show countdown in empty-state row** (`render_line`, line ~362,
inside `if y == 0:` empty-state block):

```python
if self._auto_close_timer is not None and self._auto_close_delay > 0:
    elapsed = time.monotonic() - self._auto_close_started_at
    remaining = max(0.0, self._auto_close_delay - elapsed)
    label = f"  {base_label} (closes in {remaining:.0f}s)"
else:
    label = base_label
```

### Tests (3)

- `test_empty_shows_countdown_when_timer_active` — set `_auto_close_timer`
  to a mock, `_auto_close_delay=3.0`, `_auto_close_started_at=monotonic()-1.0`;
  call `render_line(0)`; assert returned strip text contains `"closes in 2s"`.
- `test_empty_no_countdown_without_timer` — `_auto_close_timer=None`;
  call `render_line(0)`; assert `"closes in"` not in text.
- `test_empty_countdown_clamps_to_zero` — started 4s ago with 3s delay;
  assert `"closes in 0s"` (not negative).

---

## F3 — SkillPicker `[d]` markup bug

### Problem

`hermes_cli/tui/overlays/skill_picker.py:179`:

```python
disabled_badge = "  [d]" if not candidate.enabled else ""
```

`[d]` is **not valid Rich markup**. Output renders the literal characters
`"  [d]"` next to the row label — looks broken.

### Fix

```python
disabled_badge = "  [dim](disabled)[/dim]" if not candidate.enabled else ""
```

### Tests (1)

- `test_disabled_skill_renders_dim_label_not_d_literal` — render disabled
  candidate; assert plain-text rendering contains `"(disabled)"` and does
  NOT contain `"[d]"`.

---

## F4 — SkillPicker filter-only-disabled empty state

### Problem

`overlays/skill_picker.py:188-196` (`_refresh_detail`): when filter returns
only disabled skills, `_selected_candidate()` returns `None` (no item
highlighted), so the detail pane falls back to `"Select a skill to see
details."` — but no skill is selectable. User sees nothing actionable.

Note: `_filtered_candidates()` returns only `SkillCandidate` objects (with
`enabled`, `name`, etc.). Section headers are separate `Option` objects added
in `_rebuild_list` and are not part of `_filtered_candidates()`.

### Fix

Add a no-selectable guard to `_refresh_detail` (line ~194), before the
`if selected is None:` check:

```python
def _refresh_detail(self) -> None:
    try:
        detail = self.query_one("#picker-right", ScrollableContainer)
    except NoMatches:
        return
    detail.remove_children()

    # Check for all-disabled filtered results
    filtered = self._filtered_candidates()
    selectable = [c for c in filtered if c.enabled]
    if not selectable:
        if self._filter:
            msg = "[dim]All matching skills are disabled. Try a different filter.[/dim]"
        else:
            msg = "[dim]No skills installed.[/dim]"
        detail.mount(Static(msg, classes="detail-empty", markup=True))
        return

    selected = self._selected_candidate()
    if selected is None:
        detail.mount(Static("Select a skill to see details.", classes="detail-empty"))
        return
    # ... rest of method unchanged
```

### Tests (2)

- `test_filter_only_disabled_shows_disabled_message` — set `_filter="foo"`;
  all candidates disabled; call `_refresh_detail()`; assert mounted
  Static text contains `"All matching skills are disabled"`.
- `test_filter_with_enabled_shows_default_prompt` — at least one enabled
  candidate; no filter-only-disabled case; assert detail shows
  `"Select a skill to see details."`.

---

## F5 — SkillPicker border uses `$pane-border`

### Problem

`overlays/skill_picker.py:63` (inline CSS):
`border-right: solid $primary 30%`. On dark themes where `$primary` is
near-black, divider vanishes.

### Fix

```css
border-right: solid $pane-border;
```

(`$pane-border` is the existing repo-wide divider token — see hermes.tcss.)
Drop the explicit opacity — `$pane-border` is already tuned for visibility.

### Tests (1)

- `test_skill_picker_left_pane_uses_pane_border` — parse the inline CSS
  string; assert `$pane-border` present, `$primary` not present in
  `border-right`.

---

## F6 — OmissionBar reset-button opacity

### Problem

`hermes.tcss:788`:
`OmissionBar Button.--at-default { color: $text-muted 50%; }`. At 50%
opacity, the reset affordance is nearly invisible against the omission bar
background.

### Fix

```css
OmissionBar Button.--at-default { color: $text-muted 70%; }
```

### Tests (1)

- `test_omission_reset_button_70pct` — parse hermes.tcss; assert opacity
  for `--at-default` is `70%`.

---

## F7 — Unified focus ring across overlays

### Problem

`hermes.tcss:670-672` (ClarifyWidget/ApprovalWidget:focus) uses
`outline: tall $accent 50%` with no background tint.
`hermes.tcss:863` (ToolPanel:focus) uses `background: $accent 10%` with no
outline. Two inconsistent focus treatments for similar focusable surfaces.

Note: TCSS has no `@extend` or `@mixin`. Reuse requires either Python-driven
`add_class()` or duplicated rules. This fix chooses **rule duplication** to
avoid adding Python `on_focus`/`on_blur` hooks — it's 4 lines and the
comment documents the intent.

### Fix

Replace the existing `ClarifyWidget:focus, ApprovalWidget:focus` rule at
line ~670:

```css
/* focus-ring contract: outline + tinted bg — keep in sync with ToolPanel:focus below */
ClarifyWidget:focus,
ApprovalWidget:focus {
    outline: tall $accent 60%;
    background: $accent 8%;
}
```

Update `ToolPanel:focus` at line ~863 to add `outline` alongside the existing
`background` and `border-left`:

```css
ToolPanel:focus {
    outline: tall $accent 60%;   /* match ClarifyWidget/ApprovalWidget focus contract */
    background: $accent 10%;     /* intentionally 10% — border-left already tints; bg stays lighter */
    border-left: vkey $accent 60%;
}
```

ToolPanel keeps `background: $accent 10%` (not 8%) because its `border-left`
category tint already tints the left edge; a stronger bg balances this. The
shared contract is `outline: tall $accent 60%` — `background` can vary.

### Tests (3)

- `test_clarify_widget_focus_has_outline_60pct` — parse hermes.tcss; assert
  `ClarifyWidget:focus` has `outline: tall $accent 60%`.
- `test_clarify_widget_focus_has_background_tint` — assert `ClarifyWidget:focus`
  has `background: $accent 8%`.
- `test_tool_panel_focus_has_outline` — assert `ToolPanel:focus` has
  `outline: tall $accent 60%`.

---

## F8 — ApprovalWidget diff max-height responsive

### Problem

`hermes.tcss:674-680`:
`ApprovalWidget > CopyableRichLog#approval-diff { max-height: 20; }`.
Hardcoded 20 lines. On 24-row terminals (laptop split-pane), the diff
panel takes 100% of visible content, leaving no room for prompt + buttons.

### Fix

Switch to a relative height bound:

```css
ApprovalWidget > CopyableRichLog#approval-diff {
    max-height: 60%;
    min-height: 6;
}
```

`60%` of the parent ApprovalWidget container leaves 40% for prompt +
button row at any terminal size. `min-height: 6` keeps the diff readable
even on tiny terminals (degraded but usable).

### Tests (3)

- `test_approval_diff_max_height_is_percent` — parse TCSS; assert
  `max-height: 60%` (or any `%` form).
- `test_approval_diff_has_min_height` — assert `min-height: 6` declared.
- `test_approval_diff_no_literal_20` — assert no `max-height: 20` (regression
  guard).

---

## Implementation order

1. **F3** first — pure bug fix, smallest surface.
2. **F6** — single number bump.
3. **F5** — token swap.
4. **F8** — TCSS height responsive.
5. **F4** — SkillPicker empty-state branches.
6. **F2** — CompletionList countdown render.
7. **F7** — focus-ring class consolidation; touches multiple selectors.

All seven are independent and could land in any order.

---

## Test file layout

```python
# tests/tui/test_ux_audit_f_overlays_polish.py

class TestF2CompletionAutoDismissHint: ... # 3
class TestF3SkillPickerDisabledBadge: ...  # 1
class TestF4SkillPickerEmptyState: ...     # 2
class TestF5SkillPickerBorderToken: ...    # 1
class TestF6OmissionBarResetOpacity: ...   # 1
class TestF7UnifiedFocusRing: ...          # 3
class TestF8ApprovalDiffResponsive: ...    # 3
# Total: 14 tests
```

All are pure unit / parse-tcss tests — no app run required for any of them.
