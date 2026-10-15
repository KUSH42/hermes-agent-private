# Streaming Pipeline — Buffer Caps + Perf Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** M1, M4, M9, M10 from `docs/audit_streaming_typewriter_2026-04-25.md`
**Test file:** `tests/tui/test_streaming_caps_perf.py`
**Estimated tests:** 12

---

## Summary

Four defensive issues on the streaming path: unbounded buffers in `response_flow.py`
(footnote, citation, math, code-fence), `ReasoningPanel.append_delta` forcing a layout
reflow per chunk, `CopyableRichLog.write` width fallback wrapping at ~15 chars
pre-layout, and `StreamingSearchRenderer._last_emitted_path` carrying state across calls.
None are crash bugs; all degrade UX or memory under non-pathological load.

---

## M1 — Buffers in response_flow.py grow unbounded

### Problem

Four buffers in `hermes_cli/tui/response_flow.py` have no size cap:

| Buffer | Line | Cap proposal |
|---|---|---|
| `_math_lines` | :550 | 10 000 lines |
| `_footnote_defs` | :561 | 500 entries |
| `_cite_entries` | :567 | 500 entries |
| `_code_fence_buffer` | :576 | 500 lines |

Pathological agent output can balloon RAM until flush.

### Fix

Per-buffer caps as module-level constants:

```python
_MAX_FOOTNOTES = 500
_MAX_CITATIONS = 500
_MAX_MATH_LINES = 10_000
_MAX_CODE_FENCE_BUFFER = 500
```

On overflow:

- `_footnote_defs` / `_cite_entries`: log warning, drop subsequent **new-entry** appends in this
  turn. The cap is on entry count (`len(...) >= _MAX`); continuation lines that extend an
  **existing** entry (line 669: `self._footnote_defs[self._footnote_def_open] += ...`) are
  allowed — the entry is already counted. Only the `label not in self._footnote_defs` branch
  (line 663) is guarded.
- `_math_lines`: log warning, transition state machine out of `IN_MATH` to NORMAL (math block too long → render as raw and move on).
- `_code_fence_buffer`: log debug, drop overflow (numbered code-fence buffer is best-effort cosmetic state).

```python
if len(self._math_lines) >= _MAX_MATH_LINES:
    _log.warning("math block exceeded %d lines; aborting math state",
                 _MAX_MATH_LINES)
    self._state = "NORMAL"
    self._math_lines.clear()
    return
self._math_lines.append(raw)
```

### Tests (4)

- `test_footnote_buffer_cap` — feed 600 footnote defs; assert log warning, only first 500 retained.
- `test_citation_buffer_cap` — same shape for citations.
- `test_math_buffer_cap_resets_state` — feed 10001 math lines; assert state machine in NORMAL, log warning, buffer cleared.
- `test_code_fence_buffer_cap` — feed 600 numbered lines into the fence buffer; assert debug log, only first 500 retained.

---

## M4 — `ReasoningPanel.append_delta` reflows layout per chunk

### Problem

`hermes_cli/tui/widgets/message_panel.py:213`: every delta calls
`self.refresh(layout=True)`. At 10 tok/s, that's 10 layout passes/sec. Compositor cache
thrash, O(N children) recompute. Visible perf cliff during reasoning streams with many
siblings.

### Fix

Only line 213 is in scope. Lines 205–206 already schedule a deferred `refresh(layout=True)`
when `_reasoning_log._deferred_renders` is non-empty; the unconditional call at line 213 is a
duplicate escalation. For pure text-append cases — the common path — `refresh()` (no layout)
suffices.

Replace **only** line 213:

```python
# Before (line 213):
    self.refresh(layout=True)

# After:
    if self._reasoning_log._deferred_renders:
        self.refresh(layout=True)
    else:
        self.refresh()
```

Do not restructure the rest of `append_delta`; only this final refresh call changes.

### Tests (3)

- `test_append_delta_no_layout_reflow_for_plain_text` — patch `refresh`; feed 10 plain deltas; assert `refresh(layout=True)` never called, `refresh()` called 10 times.
- `test_append_delta_uses_layout_reflow_when_deferred_renders_pending` — populate `panel._reasoning_log._deferred_renders`; feed delta; assert `refresh(layout=True)` called once.
- `test_perf_layout_reflow_count_under_streaming` — instrument; feed 100 deltas in a tight loop; assert layout-reflow count ≤ 5 (tuneable threshold).

---

## M9 — `CopyableRichLog.write` width fallback assumes layout

### Problem

`hermes_cli/tui/widgets/renderers.py:150-166`: pre-layout, `app.size.width` may be 0;
fallback computes `max(self.app.size.width - 5, 20)` → wrap at 20 chars, then full reflow
when layout completes. Double-render perf cliff and visible reflow flash.

### Fix

Cache width once layout is real. `on_resize` is the **primary** capture point — Textual fires
it exactly when the widget transitions from `(0,0)` to its real size after layout. `on_mount` +
`call_after_refresh` is best-effort pre-warm only.

```python
def __init__(self, ...):
    ...
    self._render_width: int | None = None

def on_mount(self):
    # Best-effort pre-warm only; on_resize is authoritative.
    self.call_after_refresh(self._capture_width)

def _capture_width(self):
    if self.size.width > 0:
        self._render_width = self.size.width

def on_resize(self, event: "Resize") -> None:
    # Authoritative: always set, always > 0 at this point.
    # event.size is textual.geometry.Size; event.size.width is the widget width.
    self._render_width = event.size.width

def write(self, content, *, _deferred: bool = False):
    if self._render_width is None:
        if not _deferred:
            # One-shot defer; on_resize will capture the real width.
            # Use default-arg capture (c=content) so mutable Rich objects
            # (e.g. Text) are not mutated by the caller before the callback fires.
            self.call_after_refresh(lambda c=content: self.write(c, _deferred=True))
            return
        # Second attempt: fall through to existing app-width fallback below
        # rather than deferring again indefinitely.
    ...
```

The `_deferred` flag limits the defer to exactly one attempt. If `_render_width` is still `None`
on the second attempt (widget dismounted or layout never fired), execution falls through to the
existing `max(self.app.size.width - 5, 20)` fallback already in the method body.

Tests must use `run_test` with an explicit resize event (not just mount) to reliably trigger
`_render_width` capture in headless environments.

### Tests (3)

- `test_write_before_layout_defers_once` — call `write` before mount; mount; fire resize event; assert content visible, deferred exactly once.
- `test_render_width_captured_on_resize` — mount in 80-col app; fire Resize(80); assert `_render_width == 80`.
- `test_render_width_updates_on_second_resize` — mount, fire Resize(80), then Resize(120); assert `_render_width == 120`.

---

## M10 — `StreamingSearchRenderer._last_emitted_path` cross-call leak

### Problem

`hermes_cli/tui/body_renderers/streaming.py:482`: instance attribute not reset between
sequential search-tool invocations on the same renderer instance. Stale path header
renders at the start of the next call.

### Fix

Reset in `__init__` (already present at line 482) and explicitly in `finalize`.

`__init__` is unchanged — `self._last_emitted_path = None` already exists. Only `finalize`
needs the reset:

```python
def finalize(self, all_plain: list[str], **kwargs: object) -> "ConsoleRenderable | None":
    self._last_emitted_path = None
    return super().finalize(all_plain, **kwargs)
```

The signature must match `BodyRenderer.finalize(self, all_plain, **kwargs)` exactly; a
zero-argument override would shadow correctly and raise `TypeError` when the call-site
passes `all_plain`.

### Tests (2)

- `test_search_renderer_emits_path_header_on_first_call` — happy path.
- `test_search_renderer_resets_path_between_calls` — drive two search calls through one renderer instance; assert path header re-emitted at start of second call (not suppressed because of leftover state).

---

## Implementation order

1. M10 first — one-line addition to `finalize`, no surface change.
2. M1 — module constants + per-site guards.
3. M4 — single conditional change.
4. M9 last — touches widget mount lifecycle, larger surface.

All four are independent; can also land in parallel commits if reviewers are available.

---

## Test file layout

```python
# tests/tui/test_streaming_caps_perf.py

class TestM1BufferCaps: ...               # 4 tests
class TestM4ReasoningReflow: ...          # 3 tests
class TestM9CopyableRichLogWidth: ...     # 3 tests
class TestM10SearchRendererReset: ...     # 2 tests
# Total: 12 tests
```

Buffer-cap tests drive synthetic input through `ResponseFlowEngine.feed`. Reflow tests
patch `refresh` and assert call counts. Width tests use `run_test` with explicit resize
events. Search-renderer test uses a fresh instance and drives two `start → stream →
finalize` cycles.
