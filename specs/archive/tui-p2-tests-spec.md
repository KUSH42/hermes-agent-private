# TUI P2 Test Suite Spec

**Status:** Draft  
**Date:** 2026-04-12  
**Branch:** feat/textual-migration  
**Target:** ~20 new tests — 1 new file (`test_p2_gaps.py`), ~742 total TUI tests  

---

## Background

Four test scenarios were deferred as P2 from the extended integration spec. The original deferral reasons were:

| Item | Original deferral reason |
|---|---|
| Resize mid-stream | `pilot.resize()` API unknown |
| Overlay simultaneity | Narrow UX scenario |
| Selection stability during streaming | Text selection not in widget state |
| Browse mode + context menu | Low additional value |

`pilot.resize_terminal(w, h)` exists in Textual 8.2.3. All four items are now tractable.

---

## File: `tests/tui/test_p2_gaps.py`

Single file with four sections, one per gap.

---

## Section 1: Resize mid-stream (5 tests)

`pilot.resize_terminal(width, height)` resizes the terminal while streaming is active.
Focus areas: write-width logic in `CopyableRichLog`, `_user_scrolled_up` flag preservation,
`HistorySearchOverlay.on_resize` re-render path.

### Test 1.1 — `test_resize_wider_during_stream_no_crash`

Start at `(40, 24)`, begin a streaming turn, `resize_terminal(80, 24)` mid-stream,
finish the turn. Assert no exception and `output.current_message` is not None
(where `output = app.query_one(OutputPanel)`). `current_message` is a property on
`OutputPanel`, not `HermesApp`. Smoke test — confirms `CopyableRichLog.write()`
width calculation survives a live resize.

### Test 1.2 — `test_resize_narrower_during_stream_no_crash`

Start at `(80, 24)`, begin streaming, `resize_terminal(40, 24)` mid-stream, finish.
Same assertion: no crash, message committed. Narrowing is the dangerous direction
because `scrollable_content_region.width` can transiently return 0.

### Test 1.3 — `test_resize_does_not_corrupt_plain_lines`

Start `(80, 24)`, stream `"A" * 50 + "\n"`, resize to `(120, 24)` between flush and
turn-end, finish. Assert `_plain_lines[0]` contains all 50 `A`s. Plain lines are
source text — resizing must not truncate them.

### Test 1.4 — `test_scroll_lock_preserved_across_resize`

Start `(80, 24)`. Manually scroll up (set `_user_scrolled_up = True`). Stream a chunk.
Resize to `(60, 24)`. Assert `_user_scrolled_up` is still `True`. The resize path must
not reset the user's scroll position.

### Test 1.5 — `test_history_search_rerenders_on_resize`

Open history search overlay (Ctrl+F), then `resize_terminal(60, 24)`. Assert the
overlay still has class `--visible` and the result list widget exists. `on_resize`
re-calls `_render_results()` — verify it doesn't crash and overlay stays open.

---

## Section 2: Overlay simultaneity (5 tests)

Tests the mutual-exclusion rules between overlays. Code paths to exercise:

- `action_open_history_search` returns early if `CompletionOverlay` has `--visible`
- Escape priority: `--1` (history search) fires before `0` (completion), fires before browse-mode exit

### Test 2.1 — `test_history_search_blocked_when_completion_visible`

Manually add `--visible` to `CompletionOverlay`. Call `action_open_history_search`.
Assert `HistorySearchOverlay` does **not** gain `--visible`. Completion overlay takes
priority — history search must be gated.

### Test 2.2 — `test_completion_visible_does_not_block_escape`

Manually add `--visible` to `CompletionOverlay`. Press `Escape`. Assert
`CompletionOverlay` loses `--visible` and `HistorySearchOverlay` is not opened.

### Test 2.3 — `test_history_search_escape_priority_over_completion`

Add `--visible` to both overlays (manually — simulates a transient race).
Press `Escape`. Assert `HistorySearchOverlay` loses `--visible` first (priority -1),
`CompletionOverlay` remains on that same keypress. Press `Escape` again — assert
`CompletionOverlay` loses `--visible`.

### Test 2.4 — `test_history_search_toggles_when_completion_hidden`

`CompletionOverlay` has no `--visible`. Call `action_open_history_search`. Assert
`HistorySearchOverlay` gains `--visible`. Call again — assert it loses `--visible`
(toggle).

### Test 2.5 — `test_browse_mode_escape_clears_before_overlay_cancel`

**Precondition:** Mount at least one completed `ToolBlock` before setting
`browse_mode = True`. `watch_browse_mode(True)` immediately reverts to `False`
if no `ToolHeader`s exist in the DOM.

Enter browse mode (`browse_mode = True`). Open `HistorySearchOverlay` manually.
Press `Escape`. Escape priority chain: history-search (-1) fires first — history
search closes. `browse_mode` is NOT changed on that keypress. Assert
`HistorySearchOverlay` no longer `--visible`, `browse_mode` still `True`.
Press `Escape` again — assert `browse_mode` is `False`.

---

## Section 3: Selection stability during streaming (4 tests)

Textual's text selection is a rendering concept, not exposed as widget state we can
read back in headless. Reframe the P2 goal: assert that concurrent selection-like
operations (copy via ctrl+c, context-menu copy) do not corrupt `_plain_lines` or
crash when interleaved with active streaming.

### Test 3.1 — `test_copy_during_active_stream_no_crash`

Start streaming turn (agent_running=True, chunks queued). While queue is being
consumed, call `_copy_text_with_hint("")` (empty selection, no clipboard content).
Assert `HintBar.hint` updates and no exception raised. Empty-selection copy must
be a no-op, not a crash.

### Test 3.2 — `test_context_menu_copy_during_stream_no_crash`

Start streaming turn. Before turn ends, build context items via
`_build_context_items(mock_event)` where mock_event.widget points to a `MessagePanel`.
Assert items list is non-empty and calling `copy_item.action()` does not raise.
Context-menu build must be safe at any point during a turn.

### Test 3.3 — `test_plain_lines_not_corrupted_by_concurrent_read`

Stream 20 lines. After each 5-line batch, read `_plain_lines` directly (simulating
concurrent clipboard read). Assert final `_plain_lines` contains all 20 lines and
there are no duplicates. `_plain_lines` is a plain list — no lock needed, but the
test documents that concurrent reads are safe.

### Test 3.4 — `test_copy_during_active_stream_stable_plain_lines`

Stream 5 lines. After each line, call `_copy_text_with_hint(current_plain)` with
the content accumulated so far (simulating clipboard read mid-stream). After the
turn ends, assert `_plain_lines` contains all 5 lines with no duplicates. Verifies
that concurrent clipboard reads don't mutate or corrupt the accumulation list.

---

## Section 4: Browse mode + context menu interactions (6 tests)

Browse mode and context menus are independently covered. These tests exercise the
intersection: right-click on a focused block while in browse mode, copy key 'c'
in browse mode, and browse mode exit via context action.

### Test 4.1 — `test_browse_mode_context_menu_shows_tool_items`

Create a completed `ToolBlock`. Enter browse mode. Simulate a right-click event on
`ToolHeader` via `_build_context_items(mock_event)`. Assert "Copy tool output" item
is present. Browse mode must not suppress context menu items.

### Test 4.2 — `test_browse_mode_c_key_copies_focused_block`

Create two completed `ToolBlock`s with known content. Enter browse mode. Navigate
to block 1 (index=0). Press `c`. Assert `copy_to_clipboard` was called with block 1's
content (not block 2's). Confirm focus routing is correct.

### Test 4.3 — `test_browse_mode_enter_toggles_focused_block`

Create a collapsed `ToolBlock` with **≥4 lines** (`lines=["line"] * 5`). Blocks
with ≤3 lines have `_has_affordances=False` and `toggle()` is a no-op. Enter browse
mode. Press `Enter`. Assert block is now expanded (`_body.has_class("expanded")`).

### Test 4.4 — `test_browse_mode_a_expands_all_blocks`

Create 3 `ToolBlock`s each with **≥4 lines** (required for toggle affordance). Enter
browse mode. Press `a`. Assert all 3 have `_body.has_class("expanded")`.

### Test 4.5 — `test_browse_mode_shift_a_collapses_all_blocks`

Create 3 `ToolBlock`s each with **≥4 lines**, manually add `"expanded"` class to
each `_body`. Enter browse mode. Press `A`. Assert all 3 lose
`_body.has_class("expanded")`.

### Test 4.6 — `test_browse_mode_exits_on_printable_key`

Enter browse mode (requires a ToolBlock in DOM — see test 2.5 precondition). Press
`x` (printable key). Assert `browse_mode` is `False`. Character insertion is
best-effort (`insert_text` only called if `hasattr(inp, "insert_text")`) — do NOT
assert `value contains "x"` as that is implementation-dependent.

---

## Implementation Notes

### Resize tests
`pilot.resize_terminal` is **async** (calls `await self.pause()` internally):
```python
async with app.run_test(size=(40, 24)) as pilot:
    await pilot.pause()
    # … start turn …
    await pilot.resize_terminal(80, 24)   # must await
    # … assert …
```

### Overlay simultaneity
```python
from hermes_cli.tui.completion_overlay import CompletionOverlay
co = app.query_one(CompletionOverlay)
co.add_class("--visible")
await pilot.pause()
await pilot.press("ctrl+f")
await pilot.pause()
hs = app.query_one(HistorySearchOverlay)
assert not hs.has_class("--visible")
```

### Browse mode setup
```python
# Enter browse mode directly (avoids needing agent_running=False check)
app.browse_mode = True
await pilot.pause()
```

### Creating completed ToolBlocks for browse tests
`ToolBlock.__init__` signature is `(label, lines, plain_lines, **kwargs)` — it takes
display lines and plain-text lines, NOT a `tool_call_id`. Use ≥4 lines for toggle
affordances (`_has_affordances = len(lines) > COLLAPSE_THRESHOLD` where threshold=3):
```python
from hermes_cli.tui.tool_blocks import ToolBlock, COLLAPSE_THRESHOLD
from hermes_cli.tui.widgets import ToolPendingLine

output = app.query_one(OutputPanel)
lines = [f"output line {i}" for i in range(COLLAPSE_THRESHOLD + 2)]  # 5 lines
block = ToolBlock(label="test cmd", lines=lines, plain_lines=lines)
output.mount(block, before=output.query_one(ToolPendingLine))
await pilot.pause()
# ToolBlock auto-collapses on mount when len > COLLAPSE_THRESHOLD
```

Note: `pilot.resize_terminal(w, h)` is **async** — always `await` it. The method calls
`await self.pause()` internally (verified Textual 8.2.3 source).

---

## Test Count Summary

| Section | Tests |
|---|---|
| Resize mid-stream | 5 |
| Overlay simultaneity | 5 |
| Selection stability during streaming | 4 |
| Browse mode + context menu | 6 |
| **Total new** | **20** |
| **Running total** | **~742** |

---

## Deferred Beyond This Spec

None. All four original P2 items are now fully covered.
