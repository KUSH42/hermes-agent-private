# MSG — Message Prose Reflow on Viewport Narrowing Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** prose text clipped at right edge when terminal window is made narrower
**Test file:** `tests/tui/test_msg_reflow.py`
**Estimated tests:** 22

---

## Summary

`CopyableRichLog.write()` renders Rich `Text` objects into Textual's internal line
buffer at the resolved `_render_width` at write-time. When the terminal is later
narrowed, `on_resize` correctly updates `_render_width` for future writes, but the
already-baked lines remain at their original wider width. `overflow-x: hidden` on
all prose containers then clips those lines rather than reflowing them.

This spec adds a reflow buffer (`_source_ops`) to `CopyableRichLog` that stores the
original write arguments, triggers a clear-and-replay when the viewport narrows below
the max rendered width, debounces rapid resize events, and guards against reflowing
during active streaming.

---

## REFLOW-H1 — Text clipped on narrow resize

### Problem

`CopyableRichLog.write()` calls `super().write(content, width=resolved_width, …)`.
Textual's `RichLog` renders the content to `Segment` sequences at that width and
appends them to `self._lines`. When `on_resize` fires with a smaller width, the
stored segments remain at the original wider width; `render_line()` reads them
unchanged. `overflow-x: hidden` clips any segment wider than the current viewport.

```python
# renderers.py:219 — baked at write-time width, no reflow path
return super().write(content, width=width, expand=False, shrink=False, ...)
```

The user sees bullet-list text truncated mid-line (e.g. "called th", "i" at right
edge) after narrowing the terminal.

### Fix

**Step 1 — Add `_WriteOp` dataclass and `_source_ops` buffer to `CopyableRichLog`.**

```python
# renderers.py — after imports, before CopyableRichLog

from dataclasses import dataclass, field
from typing import Literal

@dataclass
class _WriteOp:
    kind: Literal["text", "wws", "inline"]
    content: Any            # Text or str for "text"/"wws"; list (InlineLine) for "inline"
    plain: str = ""         # populated for "wws" ops
    link: str | None = None

# Note: `InlineLine` is a type alias (list) defined in hermes_cli.tui.inline_prose.
# Do NOT import it into renderers.py at runtime — use `Any` / comment annotation only
# to avoid a circular import. If TYPE_CHECKING guard is desired, import under:
#   from __future__ import annotations
#   from typing import TYPE_CHECKING
#   if TYPE_CHECKING:
#       from hermes_cli.tui.inline_prose import InlineLine
```

In `CopyableRichLog.__init__` (adding to the *existing* attribute block; `_render_width`
is already initialized to `None` in the existing code and must not be re-declared):
```python
self._source_ops: list[_WriteOp] = []
self._rendered_max_width: int = 0   # widest width ever rendered
self._reflow_scheduled: bool = False
self._replaying: bool = False
self._streaming_active: bool = False
# Note: self._render_width: int | None = None  — already in existing __init__
```

**Step 2 — Append to `_source_ops` in `write()` and `write_with_source()`.**

In `CopyableRichLog.write()`, after the width is resolved but before calling
`super().write()`. (`_deferred` is an existing keyword-only parameter of `write()`;
`_deferred=True` is used internally to skip scroll/refresh work — ops appended while
deferred should not be stored separately as they are replays of already-recorded ops.)
```python
if not _deferred and not self._replaying:
    if isinstance(content, (Text, str)):
        # Only Text/str ops are stored; other Renderables are rendered once but
        # cannot be replayed (they have no stable repr). This is acceptable since
        # all prose content uses Text, and non-Text writes (e.g. Rule) are layout
        # dividers that do not need reflowing.
        self._source_ops.append(_WriteOp(kind="text", content=content, link=link))
    self._rendered_max_width = max(self._rendered_max_width, width)
```

In `CopyableRichLog.write_with_source()`, replace the existing store of
`_plain_lines`/`_line_links` with a combined approach: continue writing to
`_plain_lines` (for copy) but also append a `"wws"` op:
```python
if not getattr(self, "_replaying", False) and not getattr(self, "_inline_source_appending", False):
    self._source_ops.append(_WriteOp(kind="wws", content=styled, plain=plain, link=link))
    self._rendered_max_width = max(
        self._rendered_max_width,
        self._render_width if self._render_width is not None else 0,
    )
```

(`_render_width` holds the current render width at the time of the call — the same
value that `write()` would resolve for future writes. `write_with_source` calls
`write()` internally, so the width used for the actual render is `_render_width` at
that moment.)

**Step 3 — Trigger reflow in `on_resize` when width shrinks.**

```python
def on_resize(self, event: events.Resize) -> None:
    w = event.size.width
    if w <= 0:
        _log.debug("CopyableRichLog.on_resize: event.size.width == 0; skipping update")
        return
    self._render_width = w
    if (
        self._source_ops
        and w < self._rendered_max_width
        and not self._reflow_scheduled
        and not getattr(self, "_replaying", False)
    ):
        self._reflow_scheduled = True
        self.call_after_refresh(self._do_reflow)
```

**Step 4 — Implement `_do_reflow`.**

```python
def _do_reflow(self) -> None:
    """Clear the log and replay all stored write ops at the current width."""
    self._reflow_scheduled = False
    if not self._source_ops:
        return
    # Guard: don't reflow during active streaming (content may arrive concurrently)
    if getattr(self, "_streaming_active", False):
        # Reschedule; streaming will clear this flag when complete
        self._reflow_scheduled = True
        self.call_after_refresh(self._do_reflow)
        return
    ops = list(self._source_ops)
    self._replaying = True
    try:
        # Reset all accumulated state
        self._source_ops.clear()
        self._plain_lines.clear()
        self._line_links.clear()
        self._rendered_max_width = 0
        self.clear()  # RichLog.clear() — clears _lines and virtual size
        # Replay all ops at current (narrower) width
        for op in ops:
            if op.kind == "text":
                # Pre-existing limitation: write() at line 219 does not forward link=
                # to super().write(), so hyperlink styling is not applied even when
                # link is non-None. This spec does not fix that; reflow preserves the
                # same behavior (link captured in _WriteOp but not rendered).
                self.write(op.content, link=op.link)
            elif op.kind == "wws":
                self.write_with_source(op.content, op.plain, link=op.link)
            elif op.kind == "inline":
                # InlineProseLog overrides _do_reflow to handle "inline" ops
                self._replay_inline_op(op)
    finally:
        self._replaying = False
```

`_replay_inline_op` is a stub in `CopyableRichLog` base (add it after `_do_reflow`):
```python
def _replay_inline_op(self, op: "_WriteOp") -> None:  # noqa: F821
    raise NotImplementedError("only InlineProseLog handles 'inline' ops")
```
`InlineProseLog` overrides it (see REFLOW-H2).

**Step 5 — `_streaming_active` and `set_streaming` API.**

Both `_streaming_active` and `_replaying` are initialized in `__init__` (Step 1 above).

Callers that write incrementally during a streaming response must set
`log._streaming_active = True` before the first token and `False` when complete.
The response flow engine (`response_flow.py`) already calls through `CopyableBlock`;
add `set_streaming(active: bool)` to `CopyableBlock` and `CopyableRichLog`:
```python
# CopyableRichLog
def set_streaming(self, active: bool) -> None:
    self._streaming_active = active
    if not active and self._reflow_scheduled:
        self.call_after_refresh(self._do_reflow)

# CopyableBlock
def set_streaming(self, active: bool) -> None:
    self._log.set_streaming(active)
```

Wire calls are in `app.py` and `message_panel.py` — see REFLOW-M1 for exact call sites.

### Behavior table

| Scenario | Expected |
|----------|----------|
| Terminal narrowed during idle (no streaming) | Content reflowed at new width within one frame |
| Terminal narrowed during streaming | Reflow deferred; fires when streaming ends |
| Terminal widened (new width > rendered max) | No reflow triggered |
| Terminal narrowed multiple times rapidly | Single reflow at final width (debounced via `_reflow_scheduled` flag) |
| Empty log (no ops) | No reflow, no crash |

### Tests (8)

- `test_reflow_triggers_on_narrow` — write text at width 80, fire resize(40), assert `_do_reflow` called, `_source_ops` cleared, RichLog lines reflect 40-col wrapping
- `test_reflow_not_triggered_on_widen` — write at 60, fire resize(80), assert `_do_reflow` NOT called
- `test_reflow_debounced` — write at 80, fire resize(60) then resize(40) in same frame, assert `_do_reflow` called exactly once
- `test_reflow_preserves_plain_lines` — after reflow, `_plain_lines` equals original list
- `test_reflow_preserves_line_links` — after reflow, `_line_links` equals original list
- `test_reflow_deferred_during_streaming` — `_streaming_active=True`, fire narrow resize, assert `_do_reflow` NOT called until `set_streaming(False)`
- `test_set_streaming_false_triggers_pending_reflow` — `_reflow_scheduled=True`, call `set_streaming(False)`, assert `_do_reflow` scheduled
- `test_rendered_max_width_tracks_widest` — three writes at widths 60, 80, 70; `_rendered_max_width` == 80

---

## REFLOW-H2 — InlineProseLog must replay inline ops

### Problem

`InlineProseLog.write_inline(iline)` builds `_inline_lines`, `_inline_paint`, and
`_logical_visual_rows` state indexed by logical line number. `_do_reflow` replays
using `write()`/`write_with_source()` which would write the text portion correctly
but not rebuild `_inline_lines`/`_inline_paint`. After a reflow, inline images would
be absent and `_logical_visual_rows` stale.

### Fix

**Step 0 — Initialize `_inline_source_appending` in `InlineProseLog.__init__`.**

```python
self._inline_source_appending: bool = False
```

**Step 1 — Store inline ops in `InlineProseLog.write_inline()`.**

`write_inline` calls `super().write_with_source(text, plain)` after building local
state. Before that call, append an `"inline"` op to `_source_ops`. Two guards are
required: skip the append during replay (`_replaying`) and suppress the duplicate
`"wws"` op that `write_with_source` would normally add (`_inline_source_appending`).

```python
# Guard 1: skip append during _do_reflow replay (_replay_inline_op → write_inline
#           would otherwise double-append the op on every reflow cycle)
if not self._replaying:
    self._source_ops.append(_WriteOp(kind="inline", content=line))
# Guard 2: prevent write_with_source from also appending a "wws" op for this call
self._inline_source_appending = True
try:
    super().write_with_source(text, plain)
finally:
    self._inline_source_appending = False
```

The guard in `CopyableRichLog.write_with_source()` (already added in REFLOW-H1
Step 2) checks both flags before appending. `getattr` is used for
`_inline_source_appending` because `write_with_source` lives on `CopyableRichLog`
which does not initialize that flag — only `InlineProseLog` does (Step 0). The
`getattr` default makes the guard safe on the base class without requiring the
base to know about the subclass flag:
```python
if not self._replaying and not getattr(self, "_inline_source_appending", False):
    self._source_ops.append(...)
```

**Step 2 — Implement `_replay_inline_op` in `InlineProseLog`.**

```python
def _replay_inline_op(self, op: "_WriteOp") -> None:
    self.write_inline(op.content)
```

**Step 3 — Override `_do_reflow` in `InlineProseLog` to reset extra state.**

```python
def _do_reflow(self) -> None:
    # Reset inline-specific state before base reflow
    self._inline_lines.clear()
    self._inline_paint.clear()
    self._logical_visual_rows.clear()
    self._logical_count = 0
    super()._do_reflow()
```

### Tests (5)

- `test_inline_op_stored` — `write_inline(iline)` stores one `"inline"` op, zero `"wws"` ops
- `test_inline_reflow_rebuilds_inline_lines` — write_inline, resize to narrower width, assert `_inline_lines` non-empty after reflow
- `test_inline_reflow_no_duplicate_plain_lines` — after inline reflow, `_plain_lines` length matches op count
- `test_inline_reflow_clears_stale_paint` — stale `_inline_paint` from pre-reflow is absent after reflow
- `test_inline_logical_count_reset` — write N inline-only ops, trigger reflow; assert `_logical_count == N` (all ops are inline; for mixed-content logs, `_logical_count` < `len(_source_ops)`)

---

## REFLOW-M1 — Wire `set_streaming` in app.py

### Problem

Without wiring `set_streaming(True/False)` calls, the reflow guard never fires and a
reflow during streaming would corrupt the log (replaying from `_source_ops` while
new ops are still arriving concurrently on the main thread).

### Fix

The streaming lifecycle is driven by hooks in `hermes_cli/tui/app.py`, not
`response_flow.py`. Modify **two methods in `HermesApp`**:

1. **`mark_response_stream_started()` (`app.py`)** — fires `on_streaming_start` hook.
   After that hook fires, call `set_streaming(True)` on the active prose block.
   The active panel is reached via the `OutputPanel`. `current_message` returns
   `MessagePanel | None`; `MessagePanel._active_prose_block` always exists (set in
   `MessagePanel.__init__`), so no `hasattr` guard is needed:
   ```python
   panel = self.query_one(OutputPanel).current_message
   if panel is not None:
       panel._active_prose_block.set_streaming(True)
   ```

2. **`finalize_response_metrics()` (`app.py`)** — fires `on_streaming_end` hook.
   Wrap the hook call + `set_streaming(False)` in a `try/finally` so `set_streaming`
   fires even if the hook raises:
   ```python
   panel = self.query_one(OutputPanel).current_message
   try:
       self.hooks.fire("on_streaming_end")
   finally:
       if panel is not None:
           panel._active_prose_block.set_streaming(False)
   ```

Both methods are on the main Textual thread (they're invoked from the event loop),
so no threading concern.

`ReasoningPanel._reasoning_log` (an `InlineProseLog`) also streams content. The
reasoning log is written via `ReasoningPanel.append_delta()` and `close_box()`.
Apply the same `set_streaming()` calls at the reasoning block lifecycle in
`message_panel.py`:

```python
# append_delta: only on the first call that opens the box
def append_delta(self, line: str) -> None:
    if not self._reasoning_open:
        self._reasoning_log.set_streaming(True)
    ...  # existing logic

# close_box: ensure set_streaming(False) fires even if close_box raises
def close_box(self) -> None:
    try:
        ...  # existing close logic
    finally:
        self._reasoning_log.set_streaming(False)
```

Subsequent `append_delta()` calls while the box is already open are no-ops for the
flag (idempotent; `set_streaming(True)` on an already-True flag is safe). Note:
`_reasoning_open` already exists on `ReasoningPanel` — this spec does not invent it.

### Tests (4)

- `test_set_streaming_true_blocks_reflow` — mock `CopyableBlock.set_streaming(True)` called at streaming start site
- `test_set_streaming_false_called_at_finalize` — mock confirms `set_streaming(False)` called at finalize site
- `test_reasoning_log_set_streaming` — `ReasoningPanel._reasoning_log.set_streaming` called at reasoning start/end
- `test_streaming_guard_integration` — end-to-end: write at wide width, set streaming True, resize narrow, fire tokens, set streaming False → assert reflow fires once after False

---

## REFLOW-M2 — Memory bound for `_source_ops`

### Problem

`_source_ops` grows unbounded. A long conversation with many messages accumulates
Rich `Text` objects across all `CopyableRichLog` instances. Each `Text` object is
typically 0.5–2 KB; 1000 messages × 100 ops/message × 1 KB ≈ 100 MB.

### Fix

Add a class-level constant and trim in `write()`. `ClassVar` is imported from
`typing` (add to existing import if not already present).

```python
_SOURCE_OPS_CAP: ClassVar[int] = 2000  # per widget

# In write(), after appending:
if len(self._source_ops) > self._SOURCE_OPS_CAP:
    # Drop oldest N ops; update _rendered_max_width by re-scanning
    drop = len(self._source_ops) - self._SOURCE_OPS_CAP
    del self._source_ops[:drop]
    # Partial reflow is valid; just can't reflow lines before the cap
    # Update rendered_max_width (stays the same — we only drop old ops,
    # new ops drive the max forward). No change needed.
```

2000 ops × 1 KB = 2 MB per widget. For typical messages (20–200 ops), this covers
10–100 messages before the oldest are evicted. The cap is per-widget.

**Trade-off:** After eviction, `_rendered_max_width` stays at its historical high (e.g.
80) even if the remaining ops were all written at 60. This means reflow can trigger
unnecessarily (since `w < 80` remains true), but is harmless — it re-renders the
retained ops correctly at the new width. The alternative (re-scanning remaining ops to
lower `_rendered_max_width`) is O(N) on every eviction and not worth it. The
conservative max is a safe upper bound: it over-triggers reflow, never under-triggers.

### Tests (3)

- `test_source_ops_capped_at_2000` — write 2001 ops; assert `len(_source_ops) == 2000`
- `test_cap_drops_oldest` — write 2001 unique items; after cap, first item absent, last present
- `test_rendered_max_width_conservative_after_eviction` — write 2001 ops all at width 80, then evict; assert `_rendered_max_width == 80` (stays conservatively high; does not reset to 0 after oldest ops are dropped)

---

## REFLOW-L1 — `_do_reflow` guard during `_replaying` (invariant check)

### Problem

If `write()` is called from within `_do_reflow` (while `_replaying = True`), the
`_source_ops.append()` guard must be present in **both** `write()` and
`write_with_source()`. Omitting it in either site causes double-appending of ops
during replay, corrupting `_source_ops` length and `_plain_lines`.

### Fix

This is not a new code change — REFLOW-H1 Step 2 adds the guard to `write()` and
REFLOW-H2 Step 1 adds it to `write_with_source()`. REFLOW-L1 exists solely to name
the invariant and provide regression tests that verify both guards are present
together.

### Tests (2)

- `test_no_double_append_during_replay` — trigger `_do_reflow()` directly; assert `len(_source_ops)` after replay equals number of ops replayed (no doubling)
- `test_plain_lines_not_duplicated_during_replay` — after reflow, `len(_plain_lines)` equals number of `"wws"` + `"text"` ops

---

## Implementation order

1. **REFLOW-H1** first — core buffer + reflow logic in `CopyableRichLog`; all base tests pass without touching `InlineProseLog`
2. **REFLOW-L1** alongside H1 — guard is a one-liner added during H1 implementation
3. **REFLOW-H2** second — `InlineProseLog` override; depends on H1's `_WriteOp` type and `_do_reflow` signature
4. **REFLOW-M2** third — cap enforcement is additive, doesn't affect correctness tests
5. **REFLOW-M1** last — wiring in `app.py` and `message_panel.py`; requires H1+H2 stable; integration test can be written after H1 stubs exist

---

## Test file layout

```python
# tests/tui/test_msg_reflow.py

class TestReflowCore:          # 8 tests  — REFLOW-H1
class TestInlineReflow:        # 5 tests  — REFLOW-H2
class TestStreamingWire:       # 4 tests  — REFLOW-M1
class TestSourceOpsCap:        # 3 tests  — REFLOW-M2
class TestReplayGuards:        # 2 tests  — REFLOW-L1
# Total: 22 tests
```

All tests use `_FakeTP` pattern from existing test stubs. No full app runs.
`CopyableRichLog` and `InlineProseLog` are instantiated with `_FakeTP` app context
only where `call_after_refresh` must be exercised (substitute with direct
`_do_reflow()` call in synchronous tests).
