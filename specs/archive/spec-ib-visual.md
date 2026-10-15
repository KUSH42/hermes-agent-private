# ImageBar — Visual Chips, Truncation, Overflow Spec (SPEC-IB-VISUAL)

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** IB-UX-2, IB-UX-4 (audit `AUDIT_imagebar_paste_drop_2026-05-09.md`)
**Test file:** `tests/tui/test_image_bar_visual.py`
**Estimated tests:** ~10

---

## Summary

Replace the comma-joined text with halfblock-thumbnail chips, truncate long
filenames, and collapse overflow into a `+N more` count chip when too many
attachments would exceed the available width. Adds a config flag to disable
thumbnails for users on slow or text-only terminals.

Depends on **SPEC-IB-INTERACTIVE** for the `AttachmentChip` host widget.
Depends on **SPEC-X-DESIGN-TOKENS** for skin colour vars.

---

## IB-VIS-1 — Halfblock thumbnail strip in chips

### Problem

`AttachmentChip` (introduced by SPEC-IB-INTERACTIVE) renders text-only. Users
get `📎 clip_20260509_120000_3.png` with no visual cue confirming the right
thing was attached.

### Fix

**Config flag.** Add `display.image_bar_thumbnails: true` to the `display`
section in `config.py` (same block as the existing `display.image_bar: true`
flag at `config.py:815`). Default: `true`.

**Shared decode helper.** Add to `hermes_cli/tui/widgets/inline_media.py`:

```python
# hermes_cli/tui/widgets/inline_media.py — shared helper
def _render_attachment_thumb(path: Path, cols: int = 6, rows: int = 3) -> list[Strip]:
    """Decode path and return halfblock strips (one per output row).

    Returns [] when path cannot be decoded as an image; the caller must
    then fall back to 1-row text rendering and reset chip height to 1.

    render_halfblock signature: render_halfblock(image, max_cols, max_rows, *, ...)
    — positional for both size args, matching kitty_graphics.render_halfblock.
    """
    from hermes_cli.tui.kitty_graphics import _load_image, render_halfblock
    img = _load_image(path)
    if img is None:
        return []
    return render_halfblock(img, cols, rows)
```

**`AttachmentChip` rendering.** `AttachmentChip` stores thumbnail strips in
`self._thumb_strips: list[Strip]` (populated by `@work(thread=True)` after
mount, see Risks). `_name_row` is set once when strips are loaded:
`self._name_row = len(self._thumb_strips) // 2` (middle row; for 3 strips,
row 1). Override `render_line`:

```python
def render_line(self, y: int) -> Strip:
    # When thumb strips are present, splice name text onto the middle row.
    # _name_row = len(_thumb_strips) // 2, set when strips load.
    if self._thumb_strips and 0 <= y < len(self._thumb_strips):
        thumb = self._thumb_strips[y]
        if y == self._name_row:
            # Strip.join() is the correct Textual 8.x API for concatenating
            # two Strip objects; the + operator is not defined on Strip.
            return Strip.join([thumb, Strip([Segment(f"  {self._display_name}  ✕")])])
        return thumb
    # Fallback: 1-row text mode (thumbnails disabled, loading, or decode failed).
    # Only y==0 is meaningful here; chip height is 1 in this mode.
    return Strip([Segment(f"📎 {self._display_name}  ✕")])
```

**Height contract.** When `_thumb_strips` is non-empty the chip's CSS height
is set to `len(self._thumb_strips)` (3 by default). When `_thumb_strips` is
empty (decode failed, flag off, or still loading) the chip height is 1. Height
is updated by calling `self.styles.height = …` after `_thumb_strips` is
assigned.

When `image_bar_thumbnails: false` or thumb decode returns `[]`, chip stays at
height 1 (text-only, current behaviour).

### Tests (3)

- `test_attachment_chip_thumb_strips_decoded` — mock `_render_attachment_thumb`
  to return 3 `Strip` objects; assert chip `_thumb_strips` has len 3 and
  `_name_row == 1`; assert the display name string appears in the segment text
  of `chip.render_line(1)` (i.e. any `seg.text` in `chip.render_line(1)._segments`
  contains `self._display_name`).
- `test_attachment_chip_thumb_disabled_falls_back_to_text` — set config flag
  false; assert `_thumb_strips` is empty and `render_line(0)` contains `📎`.
- `test_attachment_chip_thumb_decode_failure_falls_back_to_text` — mock
  `_render_attachment_thumb` to return `[]`; assert chip height remains 1 and
  `render_line(0)` contains `📎`.

---

## IB-VIS-2 — Width budget + name truncation

### Problem

Names render uncontrolled width: `clip_20260509_120000_3.png` (28 chars) × 3
attachments overflows on 80-col terminals.

### Fix

**Budget formula.** Per-chip budget:
`max(1, min(40, terminal_width // max_chips))`
where `max_chips = max(1, len(paths))`. The floor of 1 ensures the budget
is always at least 1 column even on very narrow terminals. The budget is in
terminal columns and governs name display width only (thumbnail columns are
fixed at 6 and are additional to the budget).

**`ChipPlan` dataclass** (defined in `hermes_cli/tui/widgets/inline_media.py`):

```python
from dataclasses import dataclass

@dataclass
class ChipPlan:
    path: Path
    display_name: str   # final name to render (possibly truncated)
    show_thumb: bool    # whether to show halfblock thumbnail
    show_size: bool     # whether to append size suffix
```

**Width-budget ladder** (applied per chip, in order, until the chip fits
within `budget` columns):

1. Drop trailing size suffix `(123 KB)` — reclaims 8–12 cols.
2. Truncate name using `_truncate(name, 12)` from
   `hermes_cli.tui.widgets.status_bar` (already re-exported via
   `widgets/__init__.py:180`) — reclaims to ≤12 chars for name.
3. Drop thumbnail — reverts chip to 1-row, freeing vertical space and allowing
   narrower layout (`show_thumb = False`).

**Chip-count overflow.** After the per-chip ladder, if the number of chips that
fit within `terminal_width` still exceeds a maximum visible count, the excess
chips are collapsed: `visible_plans` is truncated to `_MAX_VISIBLE_CHIPS`
entries and the remainder count is returned as `hidden_count`. The caller
renders an `OverflowChip(f"+{hidden_count} more")` as the final item.

```python
_MIN_CHIP_WIDTH = 14  # minimum cols for a fully-collapsed 1-row chip:
                      # 📎 (2) + 8 name chars + "  ✕" (3) + 1 padding = 14
# _MAX_VISIBLE_CHIPS is computed per call inside _layout_chips:
#   max_visible = max(1, width // _MIN_CHIP_WIDTH)
```

**`OverflowChip`.** A simple 1-row `Static`-based widget with label
`+N more` and CSS class `--overflow-chip`.

```python
def _layout_chips(width: int, paths: list[Path]) -> tuple[list[ChipPlan], int]:
    """Return (visible_plans, hidden_count).

    visible_plans: chips to render, each with budget-aware display_name,
                   show_thumb, and show_size fields set.
    hidden_count:  number of paths collapsed into the +N more chip (0 if none).
    """
    ...
```

**Thumbnail-drop threshold.** `show_thumb = False` when
`budget < _THUMB_DROP_BUDGET` where `_THUMB_DROP_BUDGET = 15` (constant,
defined at module level). This keeps the ladder deterministic and testable.

### Behavior table

| Width | Count | budget (min(40,w//n)) | Result |
|-------|-------|-----------------------|--------|
| 100   | 2     | 40                    | 2 thumb chips; names untruncated; size suffix shown when `budget - len(name) >= 6` |
| 80    | 4     | 20                    | 4 thumb chips (20 ≥ 15); names truncated to ≤12 chars; size suffix when room |
| 60    | 5     | 12                    | no thumb (12 < 15); `_MAX_VISIBLE_CHIPS = max(1, 60 // _MIN_CHIP_WIDTH) = 4`; 4 chips + `+1 more` |
| 40    | 3     | 13                    | no thumb (13 < 15); `_MAX_VISIBLE_CHIPS = max(1, 40 // _MIN_CHIP_WIDTH) = 2`; 2 chips + `+1 more` |

*(Note: the exact visible-chip counts follow from `_MAX_VISIBLE_CHIPS =
max(1, terminal_width // _MIN_CHIP_WIDTH)` where `_MIN_CHIP_WIDTH = 14`
is the minimum column width of a fully-collapsed 1-row chip — `📎` glyph (2)
+ 8 truncated name chars + `  ✕` (3) + 1 padding = 14. Adjust the constant
if the minimum chip layout changes.)*

### Tests (4)

- `test_image_bar_full_names_when_width_allows` — `_layout_chips(100, 2 paths)`
  → both `ChipPlan` entries have `show_thumb=True`, `show_size=True`, full names.
- `test_image_bar_truncates_names_when_budget_tight` — `_layout_chips(80, 4 paths)`
  → each `display_name` ≤ 12 chars (after `_truncate`), `show_thumb=True`.
- `test_image_bar_drops_thumbnail_when_budget_below_threshold` —
  `_layout_chips(60, 5 paths)` → all visible plans have `show_thumb=False`.
- `test_image_bar_overflow_collapses_to_count_chip` — `_layout_chips(40, 3 paths)`
  → `hidden_count >= 1`; `len(visible_plans) + hidden_count == 3`.

---

## IB-VIS-3 — Size suffix + accessible label

### Problem

`ImageBar` shows filenames without file size, and has no tooltip identifying
the attachment. Both make it hard to verify the right file was attached.

### Fix

**Size suffix.** Append `(<size>)` after name when `ChipPlan.show_size` is
true (i.e. when chip width budget allows ≥ 6 spare cells after the name).
Use `streaming_microcopy._human_size` (private function; intentional — used
consistently across the codebase at `write_file_block.py:143`,
`tool_panel/_actions.py:437`, etc.). Guard against `OSError` from deleted files:

```python
from hermes_cli.tui.streaming_microcopy import _human_size

def _size_suffix(path: Path, budget_spare: int) -> str:
    """Return ' (N KB)' when spare budget >= 6; '' otherwise or on stat error."""
    if budget_spare < 6:
        return ""
    try:
        return f" ({_human_size(path.stat().st_size)})"
    except OSError:
        return ""
```

`_layout_chips` sets `plan.show_size = True` when
`budget - len(display_name) >= 6`.

**Tooltip.** `AttachmentChip` sets its tooltip to the full path + size,
unconditionally (regardless of width budget). Define a dedicated helper:

```python
def _size_str_for_path(path: Path) -> str:
    """Return human-readable size string for path, or '' on OSError."""
    try:
        return _human_size(path.stat().st_size)
    except OSError:
        return ""
```

Tooltip assignment in `AttachmentChip.__init__` (or `on_mount`):

```python
size_str = _size_str_for_path(self._path)
self.tooltip = f"{self._path.as_posix()} ({size_str})" if size_str else self._path.as_posix()
```

### Tests (3)

- `test_image_bar_size_suffix_present_when_room` — mock stat to return 2048;
  `_size_suffix(path, budget_spare=10)` → `" (2 KB)"`.
- `test_image_bar_size_suffix_omitted_when_tight` — `_size_suffix(path, 4)` → `""`.
- `test_image_bar_chip_tooltip_full_path_and_size` — mock stat; construct
  `AttachmentChip` directly (no mounted DOM required — tooltip is set in
  `__init__`/`on_mount` before any Textual DOM queries); assert `chip.tooltip`
  contains the full posix path and the human-readable size; assert that when
  stat raises `OSError`, the tooltip contains only the posix path.

---

## Implementation order

1. **IB-VIS-1** — add config flag + `_render_attachment_thumb` helper +
   `AttachmentChip.render_line` with height contract. Must land first because
   IB-VIS-2's `_layout_chips` reads `show_thumb` which depends on the
   `_THUMB_DROP_BUDGET` constant introduced here.
2. **IB-VIS-2** — add `ChipPlan` dataclass + `_layout_chips` + `OverflowChip`.
   Depends on IB-VIS-1 for the `show_thumb` field semantics and threshold.
3. **IB-VIS-3** — add `_size_suffix` helper + tooltip wiring. Depends on
   IB-VIS-2 for `ChipPlan.show_size` field used to gate the suffix.

---

## Test file layout

```python
# tests/tui/test_image_bar_visual.py

class TestImageBarThumbnails:    # 3 tests
class TestImageBarWidthBudget:   # 4 tests
class TestImageBarSizeAndLabel:  # 3 tests
# Total: 10 tests
```

All tests use mocked `_render_attachment_thumb` / `path.stat` — no full app
runs required; `_layout_chips` and `_size_suffix` are pure functions testable
without a mounted DOM.

---

## Risks

- Thumb decode runs on each new attachment; reuse `@work(thread=True)` worker
  pattern from `InlineThumbnail._load_strips` (`inline_media.py:297`). The
  chip must handle the transient state where `_thumb_strips` is empty while
  the worker is in flight (render as 1-row text until strips arrive, then
  call `self.refresh()` to repaint at the correct height).
- Width budget recomputation on resize must be debounced via the existing
  RZ-APP-DEBOUNCE flush hygiene; do not call `_layout_chips` inside
  `on_resize` directly.
- Skin tokens from SPEC-X-DESIGN-TOKENS (`attachment-chip-fg/bg`) must exist
  before this lands; fall back to `$accent` / `$panel` if tokens are missing
  (consistent with existing `_get_attachment_css_vars` fallback pattern).
- `_human_size` is a private function in `streaming_microcopy.py`. Its use
  here is intentional and consistent with existing call sites. If it is ever
  made public (renamed without leading underscore), update the import.
