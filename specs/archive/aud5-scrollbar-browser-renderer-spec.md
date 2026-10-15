# AUD5-SB — Scrollbar Sync + Browser Action Renderer Fixes

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** H-SB-1, M-SB-1
**Test file:** `tests/tui/test_aud5_sb_fixes.py`
**Estimated tests:** 14

---

## Summary

Two distinct bugs visible in the same session screenshot. H-SB-1: when the user
scrolls to the true content bottom, the scrollbar thumb sits at ~65% instead of
100%. M-SB-1: `browser_scroll` with no element target renders `✓ Scrolled  ?`
because the `_build_action` label fallback emits `"?"` when no element/ref/key/text
is present in the result dict.

---

## H-SB-1 — Scrollbar position stale at content bottom

### Problem

`OutputPanel` (`widgets/output_panel.py`) is a `ScrollableContainer`. Its
scrollbar position is computed from `scroll_y / max_scroll_y` where
`max_scroll_y = virtual_size.height - viewport_height`. When content is at the
true bottom, `scroll_y` = true max, but `virtual_size.height` is overcounted,
making the ratio < 1.0 and the thumb appears above the bottom of the track.

**Root cause (confirmed by static analysis):** `FooterPane` visibility toggle.

When streaming completes (STREAMING → DONE), `FooterPane`
(`tool_panel/_footer.py:561–573`) transitions from `display: none` to
`display: block`. This adds height to every `ToolPanel` in the conversation.
`scroll_end_if_pinned()` (`output_panel.py:317`) calls
`self.app.call_after_refresh(self.scroll_end)` — but `call_after_refresh`
schedules work for the CURRENT refresh cycle; the FooterPane layout recalculation
is a SUBSEQUENT cycle. When `scroll_end()` fires, `OutputPanel.virtual_size.height`
hasn't yet grown to include the newly-visible footers. `scroll_y` is set to the
old `max_scroll_y`. On the next layout pass, `virtual_size.height` grows
(footers included) but `scroll_y` stays at the old value, making
`scroll_y / max_scroll_y < 1.0`. The thumb appears at ~65%.

**Secondary cause (inline images):** `InlineProseLog` has no `get_content_height`
override (`widgets/prose.py:37`). `RichLog.get_content_height` returns
`len(self.lines)`. For inline-image lines, `_logical_visual_rows[i]` may be > 1
after an `on_resize` recalculates paint plans; `_visual_row_offsets[-1]` has the
correct visual height but the layout system uses `get_content_height`. This is
a secondary contributor for sessions with Kitty images but does not explain the
news dump case (no images).

### Fix

**Fix A (primary) — defer `scroll_end` past the footer layout pass.**

File: `hermes_cli/tui/widgets/output_panel.py`

`scroll_end_if_pinned()` currently uses one `call_after_refresh`. Replace with
a double-deferred call so `scroll_end` fires AFTER the FooterPane layout pass:

```python
def scroll_end_if_pinned(self, *, animate: bool = False) -> None:
    """W-9/W-11: call scroll_end only when pinned; increment pending count when not.

    Double-deferred: first call_after_refresh lets pending FooterPane
    display changes settle; second fires scroll_end with updated virtual_size.
    """
    if not self._user_scrolled_up:
        def _do_scroll_end():
            self.call_after_refresh(self.scroll_end, animate=animate)
        self.call_after_refresh(_do_scroll_end)
    else:
        self._anchored_pending_count += 1
        self._update_scroll_badge()
```

**Fix B (secondary) — override `get_content_height` + sync `virtual_size` in `write()`.**

File: `hermes_cli/tui/widgets/prose.py`

**B-1: override `get_content_height`** (add after `_rebuild_visual_row_offsets`, line ~268):

```python
def get_content_height(self, container, viewport, width: int) -> int:
    """Return actual visual row count for correct scrollbar calculation.

    RichLog.get_content_height returns len(self.lines) (logical count).
    InlineProseLog tracks visual rows separately via _visual_row_offsets
    to account for multi-row inline-image lines after on_resize.
    """
    visual_h = self._visual_row_offsets[-1] if len(self._visual_row_offsets) > 1 else len(self.lines)
    return max(visual_h, super().get_content_height(container, viewport, width))
```

**B-2: sync `virtual_size` in `write()`** (extend the `if delta > 0` block, ~line 308):

```python
if delta > 0:
    # Actual write happened: record and increment. O(1) append.
    self._logical_visual_rows[idx] = delta
    self._visual_row_offsets.append(self._visual_row_offsets[-1] + delta)
    self._logical_count += 1
    # EOPD-5 (write path): keep virtual_size.height in sync so the scrollbar
    # reflects the new row count immediately, without waiting for on_resize.
    new_height = self._visual_row_offsets[-1]
    if new_height != self.virtual_size.height:
        from textual.geometry import Size
        self.virtual_size = Size(self.virtual_size.width, new_height)
```

`Size` import is already at module top in prose.py (`from textual.geometry import Size`); the inline import is shown for clarity — remove if already imported at module level.

**Fix C — tighten `watch_scroll_y` PINNED re-engagement threshold.**

`output_panel.py:203`: add ±2 fuzz band to tolerate any residual off-by-one
from Textual layout precision:

```python
# was:
if self.max_scroll_y > 0 and new_y >= self.max_scroll_y - 1:
# becomes:
if self.max_scroll_y > 0 and new_y >= max(0, self.max_scroll_y - 2):
```

Implementation order: Fix A first (load-bearing — footers are the primary cause
in text-only sessions). Fix B (B-1 + B-2) second (image sessions + write-path
virtual_size sync). Fix C only if A+B leave a residual.

### Behavior table

| Scenario | Before | After |
|---|---|---|
| Content at true bottom, no images | Scrollbar ~65% | Scrollbar at 100% |
| Content at true bottom, with inline images | Scrollbar undercounted | Scrollbar at 100% |
| Content mid-scroll | Scrollbar proportional | Scrollbar proportional (unchanged) |
| Resize while at bottom | May drift | Stays at 100% (EOPD-5 + Fix A) |

### Tests (8)

- `test_get_content_height_matches_visual_rows` — IPL with 3 write()s; get_content_height() == _visual_row_offsets[-1]
- `test_get_content_height_fallback_when_no_inline_rows` — fresh IPL (empty); get_content_height() does not crash
- `test_virtual_size_synced_after_write` — after one write(), virtual_size.height == _visual_row_offsets[-1]
- `test_virtual_size_synced_after_multiple_writes` — after 10 writes, virtual_size.height stays in sync
- `test_virtual_size_not_set_when_unchanged` — write() with same height does not re-set virtual_size (no churn)
- `test_watch_scroll_y_pinned_at_max` — OutputPanel mock with max_scroll_y=100; watch fires at 98 → PINNED
- `test_watch_scroll_y_not_pinned_midscroll` — fires at 50 of 100 → stays NOT PINNED
- `test_get_content_height_image_line_multi_row` — IPL with _logical_visual_rows[0]=3 set manually; get_content_height() >= 3

---

## M-SB-1 — browser_scroll shows "✓ Scrolled  ?" with no element target

### Problem

`body_renderers/browser_navigate.py:143`:

```python
label = ref or data.get("key") or data.get("text", "")[:40] or "?"
```

When `browser_scroll` result contains `{"success": true, "scrolled": true}` with
no `element`, `ref`, `key`, or `text` field, `label` falls back to `"?"`.
The rendered line is `✓ Scrolled  ?` — the `?` is meaningless and confusing.
A scroll action has no natural target element (unlike click or type).

### Fix

File: `hermes_cli/tui/body_renderers/browser_navigate.py`

In `_build_action` (line ~139), add a scroll-specific branch before the generic
label fallback:

```python
def _build_action(self, data: dict, success: bool, tool_name: str):
    ...
    if element:
        label = element
        suffix = f" (ref={ref})" if ref else ""
    elif tool_name == "browser_scroll":
        # Scroll has no natural element target; show direction if available.
        # browser_scroll result dict uses key "scrolled".
        # Guard isinstance: scrolled may be True (bool) when no direction string given.
        direction = data.get("scrolled")
        label = direction.lower() if isinstance(direction, str) else ""
        suffix = ""
    else:
        label = ref or data.get("key") or data.get("text", "")[:40] or "?"
        suffix = ""
    ...
```

Also update `summary_line` for consistency:

```python
if tok in _ACTION_TOOLS:
    success = bool(data.get("success", True))
    icon = "✓" if success else GLYPH_ERR
    if tok == "browser_scroll":
        # Guard isinstance: scrolled may be True (bool); only show string directions.
        direction = data.get("scrolled")
        target = direction.lower() if isinstance(direction, str) else ""
    else:
        target = data.get("element") or data.get("ref") or data.get("text", "")[:30] or ""
    verb_map = {"browser_click": "click", "browser_type": "type",
                "browser_scroll": "scroll", "browser_press": "press"}
    verb = verb_map.get(tok, tok)
    return f"{icon} {verb} {target}".strip()
```

### Behavior table

| Result dict | Before | After |
|---|---|---|
| `{"success": true, "scrolled": true}` | `✓ Scrolled  ?` | `✓ Scrolled` |
| `{"success": true, "scrolled": "down"}` | `✓ Scrolled  ?` | `✓ Scrolled  down` |
| `{"success": true, "element": "main"}` | `✓ Scrolled  main` | `✓ Scrolled  main` (unchanged) |
| `{"success": false}` | `✗ Scrolled  ?` | `✗ Scrolled` |

### Tests (6)

- `test_scroll_no_element_no_question_mark` — `_build_action` with `{"success": true}` → label != "?"
- `test_scroll_direction_shown` — `{"success": true, "scrolled": "down"}` → `✓ Scrolled  down`
- `test_scroll_no_direction_empty_label` — `{"success": true}` → `✓ Scrolled` (no trailing space artifact)
- `test_scroll_element_override_still_works` — element in result → label = element (unchanged path)
- `test_summary_line_scroll_no_direction` — summary_line with no direction → `"✓ scroll"` (no `?`)
- `test_summary_line_scroll_with_direction` — `{"scrolled": "up"}` → `"✓ scroll up"`

---

## Implementation order

1. M-SB-1 first — small isolated change, can verify immediately with targeted test
2. H-SB-1 Fix A (defer scroll_end via double call_after_refresh) — primary footer-layout fix
3. H-SB-1 Fix B (get_content_height override + virtual_size sync in write) — image sessions + write-path accuracy; B-1 then B-2
4. H-SB-1 Fix C (watch_scroll_y threshold) — only if A+B don't fully resolve the issue

---

## Test file layout

```python
# tests/tui/test_aud5_sb_fixes.py

class TestScrollbarSync:          # 8 tests (H-SB-1)
class TestBrowserScrollLabel:     # 6 tests (M-SB-1)
# Total: 14 tests
```

All tests use targeted mocks / SimpleNamespace stubs. No full app runs.
