# FileRenderer — Single Render Path Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-19
**Branch base:** `feat/textual-migration`
**Addresses:** M-FR-1 (audit `2026-05-19-screenshot-audit.md`)
**Test file:** `tests/tui/test_file_renderer_single_path.py`
**Estimated tests:** ~8

Note: L-FOOTNOTE-1 is dropped. The `⤺` glyph described in the original spec does not appear in `file_renderer.py` — there is no such file. FileRenderer lives in `body_renderers/streaming.py` (line 281). Its `finalize()` method at line 330 emits `↻ rendered as {lang}` (U+21BB, clockwise open circle arrow) as a rule separator — this is correct and intentional. The caption is not misleading; no fix needed.

---

## Summary

After `ToolComplete`, a tool block with FileRenderer can show the syntax-highlighted `finalize()` output AND a separate diff widget (from DiffRenderer mounted via `_swap_renderer`). Both appear simultaneously. This spec enforces that the non-streaming renderer swap path correctly clears the streaming body content before mounting the replacement widget, so only the DiffRenderer output is visible on completion.

---

## M-FR-1 — Plain-text fallback co-exists with diff renderer after swap

### Problem

`_swap_renderer` in `tool_panel/_completion.py` (line 285) calls `body_pane.clear_streaming_lines()` **only when** `getattr(new_renderer_cls, "supports_streaming", True) is False`. If DiffRenderer is configured with `supports_streaming=True`, the pre-swap clear is skipped, and the previously committed FileRenderer streaming lines (including the `finalize()` Group output) remain in the `CopyableRichLog` beneath the newly mounted DiffRenderer widget.

Additionally, `_swap_renderer` mounts the new widget via `old_block.replace_body_widget(new_widget)`. If `replace_body_widget` appends rather than replaces, both widgets coexist.

Visible artefact from screenshot SS2:
```
— ↻ rendered as text —          ← FileRenderer finalize() rule (streaming content)
roses are mid
...
● /home/xush/.hermes/poem.txt   Added 6 lines   ← DiffRenderer widget
```

Two render outputs for the same tool call.

### Fix

**Step 1:** Verify `DiffRenderer.supports_streaming` in `body_renderers/diff.py`. If it is `True`, the pre-swap clear at line `body_pane.clear_streaming_lines()` is skipped. Set `DiffRenderer.supports_streaming = False` if DiffRenderer is intended as a Phase-C-only renderer (it processes the complete diff, not streaming chunks).

**Step 2:** Ensure `replace_body_widget` performs a true replacement — remove the old body log widget from the DOM and mount the new widget in its place. If `replace_body_widget` currently appends, that is the bug. Add an assertion:

```python
# In _swap_renderer, after replace_body_widget call (tool_panel/_completion.py):
streaming_children = [
    c for c in old_block.children
    if getattr(c, "_is_body_log", False)
]
assert len(streaming_children) == 0, \
    f"replace_body_widget left {len(streaming_children)} body log child(ren) after swap"
```

This assertion catches regressions where the body log is not removed before the new widget is mounted.

**Step 3:** If `replace_body_widget` is confirmed correct but `finalize()` output bypasses `clear_streaming_lines()`, add an explicit clear call in `_swap_renderer` unconditionally (not just for non-streaming renderers):

```python
# tool_panel/_completion.py — in _swap_renderer, before renderer.build_widget():
if body_pane is not None and hasattr(body_pane, "clear_streaming_lines"):
    body_pane.clear_streaming_lines()   # always clear before swap
```

Move the existing conditional clear at step 2b to be unconditional, or add a second unconditional clear before `build_widget`.

### Tests (8)

- `test_diff_renderer_only_output_after_swap` — stream FileRenderer lines, trigger swap to DiffRenderer; assert CopyableRichLog has zero lines after swap.
- `test_swap_calls_clear_streaming_lines` — mock `body_pane.clear_streaming_lines`; trigger swap; assert called.
- `test_no_finalize_output_after_diff_swap` — stream finalize Group; trigger swap; assert the `↻ rendered as` rule text is not present.
- `test_replace_body_widget_removes_old_log` — assert no `_is_body_log` child after swap.
- `test_assertion_fires_if_body_log_remains` — patch `replace_body_widget` to not remove old log; assert assertion raises.
- `test_diff_renderer_supports_streaming_false` — `DiffRenderer.supports_streaming is False`.
- `test_screenshot_repro_single_output` — full lifecycle fixture matching SS2 dimensions; assert only DiffRenderer output visible.
- `test_non_diff_swap_also_clears` — swap to a different non-streaming renderer; assert clear called.

---

## Implementation order

1. Check `DiffRenderer.supports_streaming` — if True, set to False.
2. Make `clear_streaming_lines()` call in `_swap_renderer` unconditional (or verify existing condition covers the case).
3. Add `replace_body_widget` assertion.
4. Write tests in declared order.

---

## Test file layout

```python
# tests/tui/test_file_renderer_single_path.py

class TestSwapClearsStreamingLines: ...   # 5 tests (M-FR-1 core)
class TestDiffRendererContract: ...       # 1 test (supports_streaming)
class TestRegression: ...                 # 2 tests (screenshot repro + assertion)
# Total: 8 tests
```
