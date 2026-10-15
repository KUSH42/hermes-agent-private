# Streaming — Inline-Image Prose Rewrite Duplication Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-20
**Branch base:** `feat/textual-migration`
**Implementation commit:** `1ddd4fba7` (+ adjust_cell_length follow-up on 2026-05-20)
**Addresses:** STREAM-DUP-IMG-1 (right-click "Copy full response" produces multi-pass duplicated content + inflated `virtual_size` after a response containing an inline image)
**Test file:** `tests/tui/test_stream_dup_inline_rewrite.py`
**Estimated tests:** 14 (12 enumerated + 2 defensive: out-of-range guard, render-failure guard)

---

## Summary

When a response contains an inline image and the prose stream emits prefix-extending paragraphs (the EOPD-3 ratchet's normal happy path), `InlineProseLog._rewrite_text_at` **appends** a new visual line every time the paragraph extends, instead of patching the existing entry in place. Each chunk that extends the paragraph adds another row to `RichLog.lines`, `_plain_lines`, and the `_visual_row_offsets` prefix sum. Visually only the tail row is in view (auto-scroll), but widget state carries the full chain: `T1`, `T2`, …, `Tn`. Right-click "Copy full response" reads from `_plain_lines` and gets every intermediate snapshot; the scrollbar reflects `virtual_size` and lets the user scroll past the rendered content into a blank region.

This spec patches the rewrite path so a single logical entry is updated in place — `_plain_lines[idx]`, `self.lines` strip(s) at the corresponding visual rows, `_logical_visual_rows[idx]`, and `_visual_row_offsets` — without appending. `_inline_lines` / `_inline_paint` are left untouched (preserving ImageSpans), matching the constraint that ruled out the `_replay_log_no_inline` clear+replay path.

---

## STREAM-DUP-IMG-1 — `_rewrite_text_at` appends instead of rewriting

### Problem

`hermes_cli/tui/widgets/prose.py:233-253`:

```python
def _rewrite_text_at(self, logical_index: int, new_text: "Any", new_plain: str) -> None:
    """H-SR-2: In-place prose rewrite for a single log entry without clear+replay.
    ...
    Only updates the widget display; _log_texts/_log_plains are already mutated
    by _apply_write_to_log before calling this.
    """
    # Replace the corresponding "wws" source op so reflow replay is consistent.
    wws_idx = 0
    for i, op in enumerate(self._source_ops):
        if op.kind == "wws":
            if wws_idx == logical_index:
                self._source_ops[i] = type(op)(kind="wws", content=(new_text, new_plain))
                break
            wws_idx += 1
    # Append the rewritten text as a new visual line (scrolled-up or mixed-inline
    # window path — caller already determined that clear+replay is unsafe).
    super().write_with_source(new_text, new_plain)
```

Trigger path (`hermes_cli/tui/response_flow.py:1144-1164` → `_apply_write_to_log:1428-1497`):

1. EOPD-3 prefix-extension ratchet detects `plain.startswith(prev_plain)` for the current tail (`commit_paragraph:1153-1164`).
2. `_apply_write_to_log` updates `_log_texts[idx]` / `_log_plains[idx]` (1457-1458).
3. `has_inline_anywhere = bool(_prose_log._inline_lines)` is True because the response contains a MEDIA image (1486).
4. `_rewrite_text_at` is called (1488-1489).
5. Inside `_rewrite_text_at`, `super().write_with_source(new_text, new_plain)` at line 253 appends — calls `CopyableRichLog.write_with_source` (renderers.py:283-327) which appends to `_plain_lines` (line 294) and routes to `super().write(...)` which appends to `RichLog.lines`. `InlineProseLog.write` override (prose.py:300-338) increments `_logical_count`, appends to `_visual_row_offsets`, bumps `virtual_size.height`.

After N prefix-extension emits the widget state has:
- `_log_texts[idx]` / `_log_plains[idx]` — correct (single entry, latest extension)
- `_plain_lines` — `[…, T1, T2, T3, …, Tn]` (N+1 entries; only the parallel-array entry at `idx` is rewritten in `_log_*`, but every rewrite appends a fresh row here too)
- `self.lines` — corresponding N stale visual rows + 1 current row
- `_visual_row_offsets[-1]` — sum includes every stale row
- `virtual_size.height` — same inflation

`copy_content()` (renderers.py:348-350) returns `"\n".join(self._plain_lines)` — every snapshot. Scrollbar reflects `virtual_size`. User sees one rendered tail row at first emoji-substitution stage, plus a tall blank region below.

The two-clipboard-pass shape (one with `🚀` resolved + `:gigachad:` literal, one with `:rocket:` unresolved + `:gigachad:` whitespace) is the fingerprint of two-or-more such snapshots taken at different points in `_substitute_unicode_shortcodes` (response_flow.py:181-227) and `ImageSpan` alt-text substitution lifecycles.

The `_rewrite_inline` path (prose.py:191-231) for inline-image rewrites does the correct thing — patches `_inline_lines[line_index]`, replaces the source op in place, calls `self.refresh()`, **does not append**. `_rewrite_text_at` is the prose analogue and should follow the same pattern.

**`logical_index in _inline_lines` safety**: the EOPD-3 ratchet guards against rewriting an inline-image entry via `prev_has_image` check (response_flow.py:1158). The caller (`_apply_write_to_log`) only invokes `_rewrite_text_at` for prose tail entries; image entries take a separate path. `_rewrite_text_at` therefore does not need to defend against `logical_index in _inline_lines`. Splicing `self.lines[start:end]` for a prose index never affects the `_inline_lines` / `_inline_paint` dicts, and the `_owner_line_for_visual_y` mapping is keyed on logical-index dict membership (not absolute row), so other inline entries remain correctly routed.

### Fix

Rewrite `InlineProseLog._rewrite_text_at` to patch in place:

1. **Compute visual row span** for `logical_index` using `_visual_row_offsets`:
   - `start = self._visual_row_offsets[logical_index]`
   - `old_row_count = self._logical_visual_rows.get(logical_index, 1)`
   - `end = start + old_row_count`
2. **Render new strips** for `new_text` at the current write width. Use the same width resolution `CopyableRichLog.write` uses (`_render_width` → `scrollable_content_region.width` → `size.width` → fallback). Invoke Rich's `Console.render_lines` via the same pipeline (delegate to a small helper `_render_text_to_strips(text, width)` that mirrors RichLog's strip production).
3. **Splice `self.lines`**: `self.lines[start:end] = new_strips`. New row count `new_row_count = len(new_strips)`.
4. **Update `_plain_lines[logical_index] = new_plain`** (single in-place replace; not append).
5. **Update `_line_links[logical_index] = None`** (rewrite path has no link).
6. **Update `_logical_visual_rows[logical_index] = new_row_count`**.
7. **Rebuild `_visual_row_offsets` from `logical_index` onward** — call existing `self._rebuild_visual_row_offsets()` (used by `on_resize`, already correct).
8. **Update `virtual_size`**: `self.virtual_size = Size(self.virtual_size.width, self._visual_row_offsets[-1])`.
9. **Keep the existing `_source_ops` in-place rewrite** (lines 244-250) — already correct.
10. **`self.refresh()`** — match `_rewrite_inline`'s contract.

**Assumption (must hold at every call site):** `logical_index` is the engine-level prose index
(0-based index into `_log_texts`). This method treats it as the widget-level all-writes index
into `_visual_row_offsets`, `_plain_lines`, and `self.lines`. These two index spaces are
identical **only when every prose write precedes all inline-image writes that follow it** —
the invariant that holds in the EOPD-3 ratchet (prose is written first; inline images are
embedded after the prose tail). If an inline-image write appears in the widget log *before*
the prose entry at `logical_index`, the splice and plain-patch will corrupt the wrong slot.
The caller (`_apply_write_to_log`) must not call this method in that case; the condition
`has_inline_anywhere = bool(_prose_log._inline_lines)` is a necessary but not sufficient
guard. This assumption is documented here and not checked at runtime — adding a runtime check
would require scanning `_source_ops` on every call (O(N)), which is unacceptable in the hot path.

```python
def _rewrite_text_at(self, logical_index: int, new_text: "Any", new_plain: str) -> None:
    """In-place prose rewrite — patches widget state without appending a new row.

    Only callable from _apply_write_to_log, which has already mutated
    _log_texts[logical_index] / _log_plains[logical_index]. This method updates
    the widget-side mirrors (_plain_lines, self.lines, _logical_visual_rows,
    _visual_row_offsets, virtual_size) so copy_content() and the scrollbar
    reflect the canonical single-entry state.

    Preserves _inline_lines / _inline_paint for any inline-image lines at other
    indices — the spliced range is scoped to logical_index only.

    Precondition: prose writes at indices 0..logical_index precede any inline-image
    writes in widget write order. See assumption note above.
    """
    # Guard: engine/widget desync — logical_index beyond widget's known range.
    # The second condition (>= len) is logically redundant (len == _logical_count + 1)
    # but defends against the invariant itself being broken.
    if logical_index >= self._logical_count or logical_index >= len(self._visual_row_offsets):
        _log.warning(
            "_rewrite_text_at: logical_index %d out of range "
            "(_logical_count=%d, _visual_row_offsets len=%d); skipping",
            logical_index, self._logical_count, len(self._visual_row_offsets),
        )
        return

    # Patch the matching "wws" source op so a future _do_reflow replays the new content.
    # Note: _source_ops is a capped FIFO (cap = _SOURCE_OPS_CAP = 2000, ClassVar in
    # renderers.py:119). For very long responses where logical_index > cap, the wws_idx
    # counter never reaches logical_index and the loop exits silently without patching.
    # This is acceptable: display and copy_content() are corrected by the parallel-array
    # patches below; _do_reflow after the response ends replays from the capped buffer
    # anyway (which also lacks the entry).
    wws_idx = 0
    for i, op in enumerate(self._source_ops):
        if op.kind == "wws":
            if wws_idx == logical_index:
                self._source_ops[i] = type(op)(kind="wws", content=new_text, plain=new_plain, link=None)
                break
            wws_idx += 1

    # Resolve write width using the same cascade CopyableRichLog.write uses.
    width = self._render_width
    if width is None:
        width = self.scrollable_content_region.width or self.size.width or 80

    try:
        new_strips = self._render_text_to_strips(new_text, width)
    except Exception:
        _log.exception(
            "_rewrite_text_at: _render_text_to_strips failed for logical_index=%d; "
            "aborting in-place rewrite to avoid partial state corruption",
            logical_index,
        )
        return

    new_row_count = max(1, len(new_strips))

    start = self._visual_row_offsets[logical_index]
    old_row_count = self._logical_visual_rows.get(logical_index, 1)
    end = start + old_row_count

    # Splice visual rows
    self.lines[start:end] = new_strips

    # Patch parallel arrays (no append)
    if logical_index < len(self._plain_lines):
        self._plain_lines[logical_index] = new_plain
        if logical_index < len(self._line_links):
            self._line_links[logical_index] = None

    self._logical_visual_rows[logical_index] = new_row_count
    self._rebuild_visual_row_offsets()
    self.virtual_size = Size(self.virtual_size.width, self._visual_row_offsets[-1])
    self.refresh()
```

The `_render_text_to_strips` helper:

```python
def _render_text_to_strips(self, text: "Any", width: int) -> "list[Strip]":
    """Render Text to a list of Strip objects at the given width.

    Mirrors the Rich → Strip pipeline RichLog.write uses, so spliced rows are
    visually indistinguishable from append-rendered rows.
    """
    from rich.console import Console
    console = self.app.console if self.app is not None else Console()
    options = console.options.update_width(width)
    segments_per_line = console.render_lines(text, options, new_lines=False, pad=False)
    # adjust_cell_length(width) pads each strip to the canvas width so spliced
    # rows match RichLog's append-path output (which pads via _render_line).
    # Without this, wrap-to-shorter rewrites leave a narrower strip at the
    # spliced index, producing visual fragments at the right margin.
    return [Strip(segs).adjust_cell_length(width) for segs in segments_per_line]
```

### Edge cases

| Case | Behavior |
|------|----------|
| `logical_index >= self._logical_count` or `>= len(_visual_row_offsets)` (engine/widget desync) | Log warning at `_log.warning` level and return immediately. Arrays are left unchanged; `_assert_log_invariant` in `_apply_write_to_log` will catch the desync on the next tick. |
| `_render_text_to_strips` raises | Log with `_log.exception`; return immediately; all parallel arrays remain at their pre-call state (no partial corruption). |
| `new_row_count != old_row_count` (extension wraps to a new visual line) | Splice handles it; `_rebuild_visual_row_offsets` recomputes correctly. |
| `old_row_count == 0` (defensive only — not reachable in production: `_logical_visual_rows` is only assigned with `delta > 0` in `write()` (prose.py:386) or `max(len(plan), 1)` in `on_resize` (prose.py:454)) | `end == start`; splice becomes an insertion. Visual ordering matches logical ordering. |
| Width unresolved (pre-layout) | Fall through to 80-col default (matches `CopyableRichLog.write` fallback). The next resize replays via `_do_reflow` → `_source_ops` (already patched in-place). |
| `_logical_visual_rows.get(logical_index, 1)` missing | Default to 1; same fallback `_rebuild_visual_row_offsets` uses. |

### Tests (14)

12 enumerated below + 2 defensive tests added during implementation: `test_out_of_range_index_logs_warning_and_returns` (covers the `_log.warning` desync guard) and `test_render_failure_logs_exception_and_returns` (covers the `_log.exception` strip-render fallback).

`tests/tui/test_stream_dup_inline_rewrite.py`:

- `test_rewrite_text_at_does_not_append_to_plain_lines` — write_with_source one line, then `_rewrite_text_at(0, …)`; assert `len(_plain_lines) == 1` and value is the new plain. Fails against pre-fix.
- `test_rewrite_text_at_patches_plain_lines_in_place` — verify `_plain_lines[0]` equals `new_plain`, not the old value.
- `test_rewrite_text_at_preserves_logical_count` — `_logical_count` unchanged after rewrite.
- `test_rewrite_text_at_updates_logical_visual_rows` — old row count was 1; new text wraps to 2; assert `_logical_visual_rows[0] == 2`.
- `test_rewrite_text_at_rebuilds_visual_row_offsets` — after wrap-row-count change, `_visual_row_offsets[-1]` matches sum of `_logical_visual_rows`.
- `test_rewrite_text_at_updates_virtual_size` — `virtual_size.height` equals `_visual_row_offsets[-1]` post-rewrite.
- `test_rewrite_text_at_splices_self_lines` — `len(self.lines)` reflects the new row count, not old+new combined.
- `test_rewrite_text_at_preserves_inline_image_at_other_index` — write_with_source at idx 0, write_inline (ImageSpan) at idx 1, write_with_source at idx 2, then `_rewrite_text_at(0, …)`; assert `_inline_lines[1]` still present and unchanged.
- `test_rewrite_text_at_patches_source_op_in_place` — `_source_ops` length unchanged; the matching `"wws"` op carries the new content/plain.
- `test_copy_content_after_rewrite_has_single_entry` — copy_content() returns just the new plain (no concatenation of prior snapshots).
- `test_repeated_rewrites_no_growth` — call `_rewrite_text_at(0, T1)`, `(0, T2)`, `(0, T3)`; assert `len(_plain_lines) == 1`, `_logical_count == 1`, `virtual_size.height == _logical_visual_rows[0]`.
- `test_regression_stream_dup_img_1_eopd3_with_image_no_dup` — integration-style: drive `ResponseFlowEngine` with a write_inline ImageSpan line followed by N prefix-extension prose emits via `commit_paragraph(kind="prose")`; assert `copy_content()` contains exactly one prose entry and `virtual_size.height` equals the actual rendered row count. Fails against pre-fix.

---

## Out of scope

- `_apply_write_to_log` fallback path at response_flow.py:1491-1492 / 1505-1506 (plain `CopyableRichLog` without `_rewrite_text_at`) — this code is only reached if the prose log is not an `InlineProseLog`. In production all prose logs are `InlineProseLog`. If a regression is found there, treat as a separate spec.
- `_substitute_unicode_shortcodes` ordering — the two-pass emoji-resolution divergence in the clipboard is a *symptom* of the duplication, not a separate bug. Once duplication is eliminated only one resolution stage is captured per line and the divergence cannot manifest.
- HR / footnote-divider rewrite paths — those go through `_replay_log_no_inline` or `_FrozenReflowState.reflow`, both of which clear before re-writing and do not exhibit the bug.
- The `_rewrite_prose_at_index` engine method (response_flow.py:1231-1244) — this updates engine arrays, not widget state. Out of scope for this spec; the engine arrays were already correct.

---

## Implementation order

1. Add `_render_text_to_strips` helper to `InlineProseLog`.
2. Rewrite `_rewrite_text_at` per the new contract.
3. Land all 12 tests in one file. Run `pytest tests/tui/test_stream_dup_inline_rewrite.py` — must be green.
4. Re-run targeted suites per `.claude/CLAUDE.md` matrix for `prose.py` / `response_flow.py` (`test_streaming_dup_wide_width_repro.py`, `test_committed_hr_resize.py`, `test_stream_cumulative_prefix.py`, `test_inline_image_bar_lifecycle.py`, `test_invariants.py`). All must remain green.
5. Update `~/.claude/skills/tui-development/SKILL.md` changelog with: new `_render_text_to_strips` helper, `_rewrite_text_at` contract change, gotcha that `_plain_lines` must be patched in place (any append duplicates copy).

---

## Test file layout

```python
# tests/tui/test_stream_dup_inline_rewrite.py

class TestRewriteTextAtInPlace:    # 13 unit tests (11 enumerated + 2 defensive)
    ...
class TestRegressionStreamDupImg1: # 1 integration regression test
    ...
# Total: 14 tests
```

Tests mount a real `InlineProseLog` via Textual's `App.run_test` / `pilot` harness. The `make_engine_wide` fixture in `test_streaming_dup_wide_width_repro.py` cannot be reused as-is — its `_WideProseLogStub` is a `MagicMock` without `_inline_lines`, `_rewrite_text_at`, `_visual_row_offsets`, or `_plain_lines`, so `_apply_write_to_log`'s `has_inline_anywhere` check would be False and the rewrite path would never be reached. The regression test stands up its own mounted widget + minimal engine wiring.
