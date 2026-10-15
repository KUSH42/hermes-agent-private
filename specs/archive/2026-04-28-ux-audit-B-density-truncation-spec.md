# UX Audit B — Density / Truncation Logic Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-28
**Branch base:** `feat/textual-migration`
**Addresses:** Audit findings F4, F5, F11, F15, F20
**Test file:** `tests/tui/test_ux_audit_b_density_truncation.py`
**Estimated tests:** 14

---

## Summary

Fixes five distinct density / truncation bugs that degrade the readability
budget in COMPACT and during streaming: COMPACT drops the human-readable
`hero` summary before the digit `exit` code; OmissionBar visually breaks under
60 columns with no abbreviated label; the streaming skeleton-row delay is
hardcoded; the footer is hidden during streaming so error footers are
invisible; and the truncated-line count is tracked but never rendered.

Touches **only** `tool_panel/layout_resolver.py`, `tool_blocks/_streaming.py`,
`tool_blocks/_shared.py` (OmissionBar), `tool_blocks/_header.py` (truncated
count render), and the relevant TCSS for OmissionBar narrow mode. No
state-machine, skin, or service changes.

---

## B1 — COMPACT drop order preserves `hero` over `duration`

### Problem

`hermes_cli/tui/tool_panel/layout_resolver.py:82-100`:

```python
_DROP_ORDER_COMPACT = [
    "chip", "linecount", "flash", "kind", "diff",
    "hero",        # ← dropped before chevron and duration
    "chevron",
    "duration",
    "trace_pending", "exit",
]
```

In COMPACT, `hero` (human summary like `"git status: 3 files changed"`) is
dropped before `chevron`, `duration`, and `exit`. Result: tight rows show
`5.2s · 0` instead of `git status: 3 files changed`. The hero is the
load-bearing word; digits are decoration.

### Fix

Reorder so that `hero` is dropped after `duration` (later = preserved
longer):

```python
_DROP_ORDER_COMPACT = [
    "chip", "linecount", "flash", "kind", "diff",
    "duration",
    "hero",
    "chevron", "trace_pending", "exit",
]
```

`exit` keeps its position (always last to drop) because a non-zero exit code
is a load-bearing signal even when stripped to one character.

### Behavior table

| Tier   | Width | Visible tail (in order) |
|--------|-------|-------------------------|
| HERO   | any   | hero · duration · exit · chevron |
| DEFAULT| any   | hero · duration · exit · chevron |
| COMPACT| ≥40   | hero · duration · exit · chevron |
| COMPACT| 30-39 | hero · exit · chevron |
| COMPACT| 20-29 | hero · exit |
| COMPACT| <20   | exit |
| TRACE  | any   | (no tail) |

### Tests (3)

- `test_compact_keeps_hero_over_duration_at_30col` — width=30, COMPACT;
  assert `hero` in tail, `duration` not.
- `test_compact_keeps_exit_last` — width=15, COMPACT; assert tail == `["exit"]`.
- `test_drop_order_compact_constant` — assert the literal list ordering matches
  the table above (regression guard against silent reorders).

---

## B2 — Footer visible during streaming when error present

### Problem

`hermes_cli/tui/tool_panel/layout_resolver.py:253-261` always hides footer
during streaming. But footer carries error messages (timeout, parse failure).
If a streaming tool errors mid-flight, user can't see the error banner until
streaming terminates.

### Fix

```python
# layout_resolver, footer visibility:
if inputs.is_streaming and not (inputs.is_error and inputs.has_footer_content):
    footer_visible = False
else:
    footer_visible = (
        not inputs.user_collapsed
        and inputs.has_footer_content
    )
```

i.e. force-show footer when streaming AND error AND footer has content AND the
block is not user-collapsed. Other streaming-no-error cases keep current hide
behavior. The `user_collapsed` guard is preserved from the existing non-streaming
path — a user who collapsed the block does not see the footer even for errors.

### Behavior table

`user_collapsed=False` assumed throughout (if `user_collapsed=True`, footer is always hidden regardless of other flags).

| is_streaming | is_error | has_footer_content | footer_visible |
|--------------|----------|--------------------|----------------|
| False        | any      | True               | True           |
| False        | any      | False              | False          |
| True         | False    | any                | False          |
| True         | True     | False              | False          |
| True         | True     | True               | **True**       |

### Tests (3)

- `test_streaming_no_error_hides_footer` — baseline.
- `test_streaming_with_error_and_footer_shows` — new behavior.
- `test_streaming_with_error_no_footer_content_hides` — empty error footer
  doesn't reserve a row.

---

## B3 — Skeleton delay configurable via env var

### Problem

`hermes_cli/tui/tool_blocks/_streaming.py:51-54`:
`_SKELETON_DELAY_S = 0.1` is hardcoded. On fast tool replies (<100ms total),
skeleton appears and vanishes — visual flicker. On slow networks, 100ms is
too short.

### Fix

Replace the hardcoded constant with an env-var read at module import (consistent
with the `HERMES_*` env-var pattern used throughout the TUI).
`_streaming.py` has no existing `os` import — add one:

```python
import os
# logger already exists as module-level `logger` in _streaming.py
try:
    _SKELETON_DELAY_S: float = max(
        0.0,
        float(os.environ.get("HERMES_TOOL_SKELETON_DELAY_MS", "100")) / 1000.0,
    )
except ValueError:
    logger.warning("HERMES_TOOL_SKELETON_DELAY_MS is not a valid number; using 100ms default")
    _SKELETON_DELAY_S = 0.1
```

If `HERMES_TOOL_SKELETON_DELAY_MS=0`, `_SKELETON_DELAY_S == 0.0`. In
`_on_mount`, skip the skeleton timer when `_SKELETON_DELAY_S == 0.0`:

```python
if _SKELETON_DELAY_S > 0.0:
    self._skeleton_timer = self._register_timer(
        self.set_timer(_SKELETON_DELAY_S, self._maybe_mount_skeleton)
    )
```

### Tests (2)

- `test_skeleton_delay_reads_env_default_100ms` — env var unset; monkeypatch
  `os.environ`; re-import or directly assert `_SKELETON_DELAY_S == 0.1`.
- `test_skeleton_delay_zero_skips_timer` — set `HERMES_TOOL_SKELETON_DELAY_MS=0`
  via monkeypatch; mount streaming block; assert no skeleton timer scheduled
  (`self._skeleton_timer is None` after mount).

---

## B4 — OmissionBar narrow-mode label abbreviation

### Problem

`hermes_cli/tui/tool_blocks/_shared.py`:
- `on_resize` (line ~587-596): when `w < THRESHOLD_NARROW (60)`, it sets
  `self._label.display = False` — the range label disappears entirely.
- `set_counts` (line ~640-644): when lines are hidden, label shows
  `f"  {visible_start + 1}–{visible_end} of {total}  "` — full range text with
  no narrow variant.

Result: below 60 columns the range label vanishes with no indication of how
many lines are hidden.

### Fix

Three coordinated changes to `tool_blocks/_shared.py`:

**1. Replace display=False with abbreviated label text in `on_resize`:**

```python
# Replace:
#   self._label.display = w >= THRESHOLD_NARROW
# With:
if self._label is not None:
    if now_narrow:
        # Abbreviated text; label stays visible
        n_hidden = self._total - (self._visible_end - self._visible_start)
        if n_hidden > 0:
            self._label.update(f"↓{n_hidden}L↑")
        else:
            self._label.update("")
    else:
        self._label.display = True  # full-width path handled by set_counts
```

Note: `now_narrow` is already computed in `on_resize` at line 589.

**2. In `set_counts`, show abbreviated label when narrow:**

In the `set_counts` method (line ~641), after computing `all_showing`, replace
the single label update with a width-aware branch:

```python
if all_showing:
    self._label.update("")
elif self._narrow:
    n_hidden = total - (visible_end - visible_start)
    self._label.update(f"↓{n_hidden}L↑")
else:
    self._label.update(f"  {visible_start + 1}–{visible_end} of {total}  ")
```

`self._narrow` is already updated by `on_resize` before `set_counts` is called
(or synchronised on mount).

**3. Toggle `--narrow` CSS class on OmissionBar root in `on_resize`:**

After `self._narrow = now_narrow` (line ~591), add:

```python
self.toggle_class("--narrow", now_narrow)
```

Add TCSS for the narrow label (abbreviated text, no clipping needed):

```css
OmissionBar.--narrow .--ob-label {
    width: auto;
}
```

### Behavior table

| width  | lines hidden | label visible | label text              |
|--------|-------------|---------------|-------------------------|
| ≥60    | yes         | Yes           | `  1–50 of 200  `       |
| ≥60    | no          | Yes (empty)   | `""`                    |
| <60    | yes         | Yes           | `↓150L↑`                |
| <60    | no          | Yes (empty)   | `""`                    |

### Tests (3)

- `test_omission_label_abbreviated_below_60col` — call `set_counts` with
  `visible_start=0, visible_end=50, total=200` on a mounted OmissionBar at
  width=50; assert label text == `"↓150L↑"`.
- `test_omission_label_full_at_or_above_60col` — same call at width=60;
  assert label text contains `"of 200"`.
- `test_omission_narrow_class_applied` — trigger `on_resize` at width=50;
  assert `"--narrow"` in `ob.classes`.

---

## B5 — Render truncated line count in header tail

### Problem

`hermes_cli/tui/tool_blocks/_streaming.py:166`: `_truncated_line_count` is
tracked but not rendered in the header tail `linecount` cell (it is rendered
only in the `cap_msg` footer text at streaming.py:733-745, which is not
visible during streaming). User sees `100L` in the tail when 100 of 500 lines
were captured (rest dropped by buffer cap). No way to know during streaming
that capture is incomplete.

### Fix

**Step 1 — Add attribute to `ToolCallHeader.__init__`** (`tool_blocks/_header.py`,
after `self._line_count = line_count` at line ~115):

```python
self._truncated_line_count: int = 0
```

**Step 2 — Sync from streaming block** (`tool_blocks/_streaming.py`,
after `self._header._line_count = self._total_received` at line ~423):

```python
self._header._truncated_line_count = self._truncated_line_count
```

**Step 3 — Render in header tail** (`tool_blocks/_header.py`, in `_render_v4`,
replace the `linecount` cell block at line ~399):

```python
if self._line_count and not _has_diff_in_tail and not self._primary_hero:
    lc_text = ">99K" if self._line_count > 99999 else f"{self._line_count}L"
    _c = self._colors()
    if self._truncated_line_count > 0:
        lc_text = f"{lc_text} [trunc:{self._truncated_line_count}]"
        tail_segments.append(("linecount", Text(f"  {lc_text}", style=f"dim {_c.warning_dim}")))
    else:
        tail_segments.append(("linecount", Text(f"  {lc_text}", style="dim")))
```

Use `self._colors().warning_dim` (same pattern as `_header.py:476` which uses
`f"dim italic {self._colors().warning_dim}"` for flash tone). No CSS class
change needed — the style is applied inline to the `Text` object.

The `linecount` cell must remain in the COMPACT drop order at its current
position (no reorder needed for B5).

### Tests (3)

- `test_linecount_no_truncation_renders_plain` — `_truncated_line_count=0`;
  assert label == `"42L"`.
- `test_linecount_with_truncation_renders_badge` — truncated=50; assert label
  contains `"[trunc:50]"`.
- `test_linecount_truncated_uses_warning_style` — truncated>0; build the
  `Text` segment returned by the linecount branch; assert its style contains
  `warning_dim` color (i.e. `_colors().warning_dim` is in the style string).

---

## Implementation order

1. **B1** first — pure constant reorder, no test scaffolding needed.
2. **B2** — small layout_resolver branch; depends on no other change.
3. **B3** — config plumbing; can land independently.
4. **B5** — header tail render change; uses existing tail pipeline.
5. **B4** last — OmissionBar narrow-mode requires the most TCSS + Python
   coordination.

---

## Test file layout

```python
# tests/tui/test_ux_audit_b_density_truncation.py

class TestB1CompactDropOrder: ...        # 3
class TestB2FooterDuringStreamingError: ... # 3
class TestB3SkeletonDelayConfig: ...     # 2
class TestB4OmissionBarNarrowLabel: ...  # 3
class TestB5LinecountTruncatedBadge: ... # 3
# Total: 14 tests
```

All tests use `LayoutResolver` direct instantiation with mock `DensityInputs`
where possible; OmissionBar / streaming-block tests use mounted `App(App)`
test harness (NOT `HermesApp`, per known VarSpec crash gotcha).
