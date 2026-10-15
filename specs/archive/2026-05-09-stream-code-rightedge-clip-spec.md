# Streaming Code Block — Right-Edge Clip Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** Audit issue C (`2026-05-09-streaming-render-audit.md`)
**Test file:** `tests/tui/test_streaming_code_block_clip.py`
**Estimated tests:** 6
**Breaking helper signature:** yes — `_prewrap_code_line` becomes `width`-required; helper is re-exported from `widgets/__init__.py:56` (public surface). Sole in-tree caller is `code_blocks.py:208`. No tests call the helper directly (verified by grep).
**Concept-doc impact:** none — bug fix, no clauses added (concept.md frozen v3.6 thru 2026-05-11)

---

## Summary

Long source lines in a streaming code block (e.g. URLs in string literals)
appear hard-clipped at the viewport's right edge with no continuation
marker (audit screenshot `20-00-37.png`).

**Soft-wrap with hanging indent already exists** —
`StreamingCodeBlock.append_line` (`hermes_cli/tui/widgets/code_blocks.py:202-212`)
calls `_prewrap_code_line` (`hermes_cli/tui/widgets/utils.py:143-226`),
which re-emits ANSI state, indents continuations, and breaks at the last
space before width.

**The defect is the width source.** `_prewrap_code_line` derives width
from `shutil.get_terminal_size((80,24)).columns - 6` (`utils.py:156`),
which returns the **host terminal** column count. The
`StreamingCodeBlock` is nested inside a tool panel
(`margin-left: 2`, parent border + padding) and writes into a
`CopyableRichLog` whose own scrollable content region is narrower than
the host terminal. Wrap therefore fires at the wrong width; the wrapped
output is wider than the log's render width, and `RichLog.render_line`
(which uses `self.scrollable_content_region.width`) crops the right edge.

This spec moves the width source from the host terminal to the log's
own `scrollable_content_region.width`, integrates with the existing
`CopyableRichLog` deferred-write and reflow infrastructure, and adds a
resize handler on `StreamingCodeBlock` so width changes during
`STREAMING` re-wrap the buffered source lines.

The wrap continuation (hanging indent + the rest of the line on the next
visual row) is itself the truncation affordance. **No new glyph is
added.** The audit's stated bug is "no continuation marker"; the marker
exists, it just never fires because the wrap width is wrong.

The COMPLETE/FLUSHED rendering path
(`_render_syntax` → `rich.Syntax(..., word_wrap=False)` at
`code_blocks.py:351-368`) is **out of scope**; it is a separate path
with separate semantics (line numbers, multi-line string context).
Pagination dot affordance (audit D1) is also out of scope.

---

## Existing infrastructure to reuse (do not duplicate)

`CopyableRichLog` (`widgets/renderers.py:82-308`) already provides:

- **Deferred pre-layout writes.** `write` (line 245-268) detects
  `region_w == 0` and re-issues the write via `call_after_refresh`,
  with a one-shot fallback to `app.size.width - 5`.
- **Source-op buffer.** `_source_ops` (line 130) records every
  `write` / `write_with_source` call with content + plain text + link.
- **Reflow on narrow.** `on_resize` (line 144-158) calls
  `_do_reflow` (line 387-419) when the widget shrinks below
  `_rendered_max_width`. `_do_reflow` clears the log and replays
  `_source_ops` against the new width.

The replay path replays the **already-wrapped Text** that was written
to it; it does NOT re-run a wrap function. So if the wrap was performed
at the wrong width up front, replay reproduces the same wrong wrap.

The fix is therefore at the **producer** side
(`StreamingCodeBlock.append_line`), not in `CopyableRichLog`.

---

## R-C1 — Wrap streaming code lines at the log's content width

### Problem

`utils.py:154-159` falls back to host terminal columns when no width
is passed; `code_blocks.py:208` calls `_prewrap_code_line(highlighted,
source_line=plain_line)` with no `width` argument. Production therefore
always uses host-terminal width, which is wrong for any nested context.

### Fix

#### 1. Add `StreamingCodeBlock._content_width()`

```python
def _content_width(self) -> int:
    """Wrap target width in cells, or 0 when layout is not yet known."""
    region = self._log.scrollable_content_region
    w = region.width if region is not None else 0
    # CopyableRichLog has overflow-y: hidden (renderers.py:113);
    # no scrollbar reservation needed.
    return max(0, w)
```

Return value `0` is the explicit "layout not ready" signal — the
caller routes to the deferred path.

#### 2. Rework `StreamingCodeBlock.append_line` — single coalesced path

There is exactly one defer mechanism: a `_pending_render` flag
plus a `_rendered_count` cursor. Per-index callbacks are NOT used.

In `__init__` add:

```python
self._pending_render: bool = False     # coalesces pre-layout / re-entrant defers
self._rendered_count: int = 0          # incremental cursor; reset by _render_all_buffered
self._in_buffered_render: bool = False # set during _render_all_buffered to suppress reentry
self._last_resize_w: int = 0           # IL-RZ-1 delta-gate sentinel (see on_resize)
```

Then:

```python
def append_line(self, line: str) -> None:
    plain_line = _strip_ansi(line)
    self._code_lines.append(plain_line)
    self._render_incremental()

def _render_incremental(self) -> None:
    """Render any source lines past `_rendered_count` at the current
    content width. If layout is not yet known, schedule a single
    deferred full render."""
    if self._state != "STREAMING":
        # Late append after complete()/clear_partial — ignore.
        return
    if self._in_buffered_render:
        # Re-entry during _render_all_buffered loop. The new line is
        # already in _code_lines; the loop reads len() each iteration
        # and will pick it up.
        return
    width = self._content_width()
    if width <= 0:
        if not self._pending_render:
            self._pending_render = True
            self.call_after_refresh(self._render_all_buffered)
        return
    while self._rendered_count < len(self._code_lines):
        idx = self._rendered_count
        plain_line = self._code_lines[idx]
        highlighted = self._highlight_line(plain_line, self._lang)
        for wrapped_line in _prewrap_code_line(
            highlighted, source_line=plain_line, width=width
        ):
            self._log.write_with_source(
                Text.from_ansi(wrapped_line), _strip_ansi(wrapped_line)
            )
        self._rendered_count += 1
```

Notes:
- The unwrapped raw line is always stored in `self._code_lines`
  first (matches existing line 205). Storage is independent of
  render.
- `call_after_refresh` is **not idempotent on `(callback, args)`**;
  Textual queues each call. The `_pending_render` flag *coalesces*
  multiple pre-layout `append_line` calls into a single deferred
  full render.

#### 3. Add `_render_all_buffered`

```python
def _render_all_buffered(self) -> None:
    """Re-render every stored source line into the log at the
    current content width. Called after layout settles and on
    resize during STREAMING."""
    self._pending_render = False
    if self._state != "STREAMING":
        # complete()/finalize will own the log content; bail.
        return
    width = self._content_width()
    if width <= 0:
        self._pending_render = True
        self.call_after_refresh(self._render_all_buffered)
        return
    self._in_buffered_render = True
    try:
        # CopyableRichLog.clear() resets _plain_lines/_line_links/
        # _plain_replay_index but does NOT touch _source_ops or
        # _rendered_max_width (renderers.py:366-370). If we don't reset
        # them here, every rewrite cycle (resize storm, deferred
        # initial render) doubles _source_ops until the SOURCE_OPS_CAP
        # truncates from the front, AND _rendered_max_width stays at
        # the historical maximum so a later shrink reads stale
        # geometry. Reset both explicitly:
        self._log.clear()
        self._log._source_ops.clear()
        self._log._rendered_max_width = 0
        idx = 0
        while idx < len(self._code_lines):
            plain_line = self._code_lines[idx]
            highlighted = self._highlight_line(plain_line, self._lang)
            for wrapped_line in _prewrap_code_line(
                highlighted, source_line=plain_line, width=width
            ):
                self._log.write_with_source(
                    Text.from_ansi(wrapped_line), _strip_ansi(wrapped_line)
                )
            idx += 1
        self._rendered_count = len(self._code_lines)
    finally:
        self._in_buffered_render = False
```

The loop reads `len(self._code_lines)` each iteration so any
`append_line` arriving during the rewrite (handled by the
`_in_buffered_render` guard in `_render_incremental` so it only
appends to the list and returns) is picked up by the in-flight loop.

This intentionally does not invoke `CopyableRichLog._do_reflow`.
Because we always wrap to the log's width, every Text we write fits;
`_rendered_max_width` stays at or below the log width, so the log's
own `on_resize` (`renderers.py:144-158`) will not schedule
`_do_reflow` on subsequent shrinks within the range we already
re-rendered for.

#### 4. Add `on_resize` on `StreamingCodeBlock`

Add the import at the top of `code_blocks.py` (not currently
imported):

```python
from textual import events
```

Then on `StreamingCodeBlock`:

```python
def on_resize(self, event: events.Resize) -> None:
    # IL-RZ-1: delta-gate width changes. tests/tui/test_invariants.py:2446-2493
    # AST-scans every on_resize and requires a recognised sentinel
    # (`_last_resize_w` is in the gate set at line 2461).
    w = event.size.width
    if w == self._last_resize_w:
        return
    self._last_resize_w = w
    if self._state != "STREAMING":
        return  # COMPLETE/FLUSHED: rich.Syntax owns rendering
    if not self._code_lines:
        return
    self._render_all_buffered()
```

Textual delivers `Resize` to each widget independently; the parent
and the inner `CopyableRichLog` each receive their own. Ordering
between them is undefined. Coordination with the log's own reflow:

Use the existing public `set_streaming(active)` API
(`renderers.py:376-385, 505-507`):

- In `__init__`, after creating `self._log`, call
  `self._log.set_streaming(True)`. While streaming-active, the log's
  `_do_reflow` body reschedules itself rather than running
  (`renderers.py:393-400`), so the log will never reflow on its own
  during STREAMING.
- In `complete()`, after `self._state = "COMPLETE"`, call
  `self._log.set_streaming(False)`. This may dispatch a queued
  `_do_reflow`. By the time it runs, `_finalize_syntax` has called
  `_log.clear()` and written the Syntax block via
  `write_with_source(syntax, code)` (`code_blocks.py:_render_syntax`)
  which appended exactly one `wws` op to `_source_ops`. `_do_reflow`
  therefore replays one identical op against the same width —
  idempotent, not zero-op. Net result: no visible change, no data
  loss. (Earlier draft of this spec claimed "0 ops"; corrected.)
- In `flush()` (`code_blocks.py:407-419`), also call
  `self._log.set_streaming(False)`. Otherwise after a flushed (i.e.
  abandoned mid-stream) block, the log keeps `_streaming_active=True`
  forever and its own reflow infrastructure never fires.
- This removes any need to touch `_replaying` directly. Spec's
  earlier draft used that flag; the public `set_streaming` is the
  intended integration point and is preferred.

Note on per-widget Resize delivery: Textual delivers `Resize` to
each widget when its own size changes. The host-terminal resize
flows down through layout: parent panel resized → child
`StreamingCodeBlock` resized → child `CopyableRichLog` resized.
All three handlers fire (per-widget). The `StreamingCodeBlock.on_resize`
fires on its own size change; the inner `CopyableRichLog.on_resize`
fires on its own change. Synchronous re-entrance from
`write_with_source` calls inside `_render_all_buffered` does not
trigger parent Resize because the parent's geometry is stable
during the rewrite — `_log.virtual_size` may update but the
`StreamingCodeBlock`'s own size does not.

#### 5. `complete()` must release streaming gate and drop pending render

Two ordering facts in `complete()` (`code_blocks.py:233-251`) make the
race safe but require explicit hygiene to stay safe across edits:

1. The state flip `self._state = "COMPLETE"` happens at line 238,
   which is BEFORE `self.call_after_refresh(self._finalize_syntax, …)`
   at line 251. So any `_render_all_buffered` callback that was
   queued earlier in STREAMING will, when it runs, observe
   `self._state == "COMPLETE"` and early-return on the first guard
   in the function body.
2. Callbacks run in queue order. A pre-layout `_render_all_buffered`
   queued during STREAMING was queued before `_finalize_syntax`
   (which is queued only inside `complete()`), so it runs first and
   bails before `_finalize_syntax` writes the Syntax block.

Required edits to `complete()` to keep the above invariants:

```python
self._pending_render = False        # hygiene; the real guard is the state check
self._log.set_streaming(False)      # release the reflow gate (matches set_streaming(True) in __init__)
```

Insert both lines after `self._state = "COMPLETE"` at
`code_blocks.py:238` and before `_log.debug(...)` at line 239.

A late-arriving `append_line` after complete() routes through
`_render_incremental`, which checks `self._state != "STREAMING"`
and returns early — no log write, source line still appended to
`self._code_lines` (harmless; `_finalize_syntax` reads
`self._code_lines` to build the Syntax block).

Covered by a new explicit test: `test_complete_during_pending_render_is_safe`.

#### 6. Remove the host-terminal fallback from `_prewrap_code_line`

`utils.py:154-159` becomes:

```python
def _prewrap_code_line(highlighted, source_line="", *, width: int) -> list[str]:
    if width <= 0:
        # Caller error — width must be positive. Fail loud.
        raise ValueError("_prewrap_code_line requires positive width")
```

Make `width` keyword-only and required. The fallback was only ever
masked the bug; removing it ensures no future caller silently regresses
to host-terminal width. Update any other call sites
(`grep -rn _prewrap_code_line hermes_cli`) — currently only
`code_blocks.py:208`.

### Behaviour table

`W` = `self._content_width()`.

| Condition | Output |
|---|---|
| `len(plain_line) <= W` | unchanged single visual line |
| `len(plain_line) > W`, contains spaces | soft-wrap at last space ≤ W; continuation rows carry source-line indent (or 4-space fallback); ANSI re-emitted at chunk start (existing behaviour) |
| `len(plain_line) > W`, no breakable space | force-break at every `W` cells (existing behaviour) |
| Empty line | unchanged |
| CJK / wide chars | **out of scope this spec** — `_prewrap_code_line` (`utils.py:200-218`) currently wraps by `len(remaining)` (codepoints), not visual cells. CJK behaviour is unchanged from today; tracked separately. |
| Pre-layout call (`W == 0`) | line stored in `_code_lines`; render deferred via `call_after_refresh` to `_render_all_buffered`; no log write until layout settles |
| Resize while `STREAMING` | `_render_all_buffered` clears log + `_source_ops` + `_rendered_max_width`, re-prewraps every stored line at new W, rewrites. Reflow gating uses the public `set_streaming` API (no direct `_replaying` manipulation). |
| Resize while `COMPLETE`/`FLUSHED` | no-op (`rich.Syntax` owns rendering) |

### Tests (6)

`tests/tui/test_streaming_code_block_clip.py`. All tests mount via
`run_test`/pilot to obtain a real `scrollable_content_region`. Tests
that need a controlled width construct the host app at a known
terminal size (`size=(120, 40)`) and place the `StreamingCodeBlock`
inside a container with known padding, then read
`block._content_width()` to compute the expected wrap width `W`.

Pygments runs un-mocked (hard dep). Assertions read
`block._log._plain_lines` (existing internal buffer; already used
by 8 other test files in `tests/tui/`). Visual width per emitted
line is asserted with `len(plain)` (the spec's wrap math is
codepoint-based; see CJK note in behaviour table — out of scope).

- `test_short_line_unchanged` — line of `W // 2` cells: one entry in
  `_plain_lines`, equal to the input, no continuation indent.

- `test_long_line_wraps_at_last_space` — line `f"x = {' '.join(['word']*W)}"`
  exceeds `W`: ≥2 entries, every entry has `len <= W`, continuation
  entries start with leading whitespace matching the source indent
  (or 4 spaces if source has none).

- `test_unbreakable_token_force_breaks` — single 300-char URL with no
  spaces: ≥2 entries, every entry has `len <= W`, no data loss
  (concatenating entries minus indent equals original).

- `test_pre_layout_writes_deferred_then_rendered` — to make the
  pre-layout window deterministic the test patches
  `block._content_width` to return `0` (instance attribute shadow:
  `block._content_width = lambda: 0`). Steps:
  1. Patch to 0.
  2. Call `block.append_line("x" * 200)`.
  3. Assert `block._log._plain_lines == []` and
     `block._pending_render is True`.
  4. **Restore** the bound method:
     `del block._content_width` (the class method on
     `StreamingCodeBlock` is now visible again).
  5. Call `block._render_all_buffered()` directly to simulate the
     deferred callback firing. Now `_content_width()` returns the
     real region width.
  6. Assert `block._pending_render is False`,
     `len(block._log._plain_lines) >= 1`, and every entry has
     `len <= block._content_width()`.

  (Relying on `pilot.pause()` ordering to observe pre-layout state
  is not reliable across Textual versions — `run_test` may complete
  initial layout before yielding. Patching `_content_width` is the
  only deterministic way. Restoring before the manual call is
  required because `_render_all_buffered` reads `_content_width()`
  itself and would re-defer if still patched to 0.)

- `test_resize_during_streaming_rewraps_all_lines` — append 5 long
  lines at host width 120; `await pilot.pause()`; resize the host
  to 60 via `await pilot.resize_terminal(60, 40)`; then loop:
  ```
  for _ in range(10):
      await pilot.pause()
      if not block._pending_render:
          break
  ```
  to flush parent + child resize cascade. Use
  `await pilot.resize_terminal(60, 40)` (the canonical Textual 8.x
  test API; see `tests/tui/test_p2_gaps.py:84`,
  `test_compact_layout.py:115`). Assert every entry in
  `_plain_lines` has `len <= block._content_width()` AND the joined
  plain text (continuation indents stripped) equals the joined
  original `_code_lines`. (Single `pilot.pause()` is unreliable
  because parent and child receive Resize independently and
  `_render_all_buffered` may itself defer once if width is still
  in transition.)

- `test_complete_during_pending_render_is_safe` — set
  `_pending_render = True` (or use the `_content_width` monkey-patch
  to force it), call `complete(skin_vars)`; `pilot.pause()` long
  enough for any queued callback to fire; assert the log contains
  the `rich.Syntax` finalised content (not raw highlighted lines).
  Concretely: assert `block._state == "COMPLETE"` and
  `block._pending_render is False` and
  `block._log._streaming_active is False` (locks the
  `set_streaming(False)` contract from `complete()` step 6 of the
  implementation order) and that the last line written to
  `_plain_lines` (or the rendered Syntax line buffer) matches the
  expected fully-formatted output, not the raw highlighted
  intermediate.

A regression check covering the original symptom is folded into
`test_long_line_wraps_at_last_space` and
`test_resize_during_streaming_rewraps_all_lines`: both assert
`len(entry) <= W` for every emitted line, where `W` is the log's
actual content width — so a future reversion to host-terminal
width would fail both.

---

## Out of scope

- COMPLETE/FLUSHED `rich.Syntax(word_wrap=False)` rendering
  (`code_blocks.py:351-368`).
- Pagination dot affordance (audit D1).
- New skin tokens. No new tokens needed.
- Visible truncation glyph. The hanging-indent continuation row IS
  the affordance; adding `…` on top would clutter normal multi-line
  wraps and would require resolving the project glyph collision
  (`›` is `FOCUS_PREFIX` in `body_renderers/_grammar.py:25`; `…` is
  `GLYPH_ELLIPSIS` and is reserved for elided tail context).

---

## Implementation order

1. `_prewrap_code_line` — make `width` keyword-only and required;
   remove the `shutil.get_terminal_size` fallback. Confirm no test
   callers via `grep -rn _prewrap_code_line tests/`. Note the
   re-export in `widgets/__init__.py:56`.
2. Add `from textual import events` to `code_blocks.py`.
3. `StreamingCodeBlock.__init__`: add `_pending_render`,
   `_rendered_count`, `_in_buffered_render`, `_last_resize_w`;
   after creating `self._log`, call `self._log.set_streaming(True)`.
4. Add `_content_width`, `_render_incremental`,
   `_render_all_buffered`, `on_resize` (with IL-RZ-1 delta gate).
5. Wire `append_line` to `_render_incremental`.
6. In `complete()`, after the `self._state = "COMPLETE"` line at
   `code_blocks.py:238`, add (in order):
   `self._pending_render = False` and
   `self._log.set_streaming(False)`.
7. In `flush()` (`code_blocks.py:407-419`), after the state flip
   to `"FLUSHED"`, add `self._log.set_streaming(False)`.
8. Tests.

---

## Risks / open questions

- **Resize storm.** Drag-resize fires many `on_resize` events.
  `_render_all_buffered` clears + re-emits every stored line; for a
  500-line block that's 500 Pygments highlight calls per resize tick.
  If profiling shows this regresses interactive resize, debounce
  with a coalescing timer (timer is reset/replaced on each resize
  via a `_resize_timer` attribute that the next handler cancels
  before scheduling a new one) — a bare `set_timer(0.05, ...)` per
  resize would itself produce N timers and not actually coalesce.
  Not pre-optimised; add only if a targeted measurement shows
  >50ms per resize event.
- **Pygments cache.** `_highlight_line` is per-line and creates a
  fresh formatter every call. If the resize-storm risk above
  materialises, memoise highlight by `(plain_line, lang)` keyed on
  `self._highlight_cache: dict[tuple[str, str], str]`. Out of scope
  for this spec; flag for follow-up.
- **Reflow gating.** Resolved — uses the public
  `CopyableRichLog.set_streaming(active)` API
  (`renderers.py:376-385`). No direct `_replaying` manipulation in
  this spec.

- **Cross-class private writes.** `_render_all_buffered` writes
  `self._log._source_ops.clear()` and
  `self._log._rendered_max_width = 0` directly. This is a coupling
  to `CopyableRichLog`'s internal buffers. Acceptable for this
  spec because adding a public `reset_source_state()` helper to
  `CopyableRichLog` is a public-surface change and the reviewer
  surface for this PR is already wide. If future specs need the
  same reset, promote it to a public helper at that time.
