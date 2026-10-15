# Streaming State + Tool Block State — Correctness Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** M-SR-3, M-SR-4 (regression test only), M-SR-5, M-TB-1, M-TB-2, M-TB-6, M-TB-7
**Test file:** `tests/tui/test_aud_g_streaming_toolblock.py`
**Estimated tests:** 26

---

## Summary

Seven medium-priority correctness issues across the streaming pipeline and tool-block state machine. M-SR-3 can silently drop all pre-engine buffered lines on a single bad line. M-SR-5 hides I-3 index divergence from production logs. M-TB-1 makes DONE and CANCELLED group states permanently sticky (only ERR should be). M-TB-2 gives COMPLETING blocks HERO density instead of DEFAULT. M-TB-6 leaves cancelled blocks with `kind=None`. M-TB-7 has a dead `mark_plan` parameter kept for call-site compatibility but the compatibility claim is untrue (callers can be updated trivially). M-SR-4 was already fixed in HEAD; a regression test is added.

---

## M-SR-3 — Pre-engine drain loop drops all lines on first exception

### Problem

`hermes_cli/tui/widgets/renderers.py:639-640` — the pre-engine buffer drain runs without any per-line exception handling:

```python
if buf:
    for buffered in buf:
        engine.process_line(buffered)   # raises → aborts entire drain
    buf.clear()
```

One malformed line (e.g. a partial ANSI escape the engine's state machine can't parse) raises an exception that propagates up through `_commit_lines`, leaving all subsequent buffered lines unprocessed. `buf.clear()` is never reached, so the same bad line is replayed on the next commit.

### Fix

Wrap the inner call and continue on failure:

```python
if buf:
    for buffered in buf:
        try:
            engine.process_line(buffered)
        except Exception:
            _log.exception(
                "LiveLineWidget: pre-engine drain line failed, skipping: %r", buffered
            )
    buf.clear()
```

### Tests (5)

- `test_drain_continues_after_bad_line` — given a buf with [good, bad, good], asserts both good lines reach the engine despite bad raising
- `test_drain_clears_buf_after_exception` — asserts `buf` is empty even when one line raises
- `test_drain_exception_logged` — asserts `_log.exception` is called with the offending line
- `test_drain_no_exception_no_log` — clean drain does not call `_log.exception`
- `test_drain_empty_buf_skipped` — empty `buf` does not call `engine.process_line` at all

---

## M-SR-4 — `_prev_raw` corruption on exception (regression test only)

### Problem

`hermes_cli/tui/response_flow.py:1972-1975` — this issue is already fixed in HEAD. The `finally` block correctly guards `_prev_raw` assignment:

```python
finally:
    if not self._recovery_happened:
        self._prev_raw = raw
```

### Fix

No code change. Add a regression test to prevent reintroduction.

### Tests (3)

- `test_prev_raw_not_updated_when_recovery_happened` — sets `_recovery_happened=True`, triggers a line, asserts `_prev_raw` is not updated to the new raw value
- `test_prev_raw_updated_on_normal_path` — `_recovery_happened=False`, asserts `_prev_raw = raw` on clean path
- `test_prev_raw_not_updated_on_exception` — raises inside process_line body, asserts `_prev_raw` unchanged

---

## M-SR-5 — I-3 index divergence check gated behind trace flag

### Problem

`hermes_cli/tui/response_flow.py:950-957` — the `_logical_index == len(_log_texts)` invariant (I-3) only runs in development/trace mode:

```python
if self._DUP_TRACE_ENABLED:
    if len(self._log_texts) != self._logical_index:
        _log.warning(
            "log_index_violation site=%s logical_index=%d len_texts=%d",
            ...
        )
```

Index drift in production is invisible. The check is cheap (integer comparison); there is no reason it should be conditional.

### Fix

Move the I-3 equality check outside the trace gate. Keep the full trace-only logging inside the gate:

```python
if len(self._log_texts) != self._logical_index:
    _log.warning(
        "I-3 divergence: site=%s logical_index=%d len_texts=%d",
        site,
        self._logical_index,
        len(self._log_texts),
    )
if self._DUP_TRACE_ENABLED:
    # existing verbose trace logging ...
```

### Tests (4)

- `test_i3_warning_fires_without_trace_flag` — `_DUP_TRACE_ENABLED=False`, mutates `_log_texts` to create divergence, asserts `_log.warning` was called
- `test_i3_no_warning_when_aligned` — clean state, asserts no `_log.warning` on divergence check
- `test_i3_warning_fires_with_trace_flag_too` — `_DUP_TRACE_ENABLED=True`, same mutation, asserts warning fires
- `test_i3_check_called_at_multiple_sites` — calls `_assert_log_invariant` from two different `site` values, confirms both can trigger warning

---

## M-TB-1 — `_TERMINAL_GROUP_STATES` makes DONE and CANCELLED permanently sticky

### Problem

`hermes_cli/tui/tool_group.py:147-168`:

```python
_TERMINAL_GROUP_STATES = frozenset({
    ToolGroupState.DONE,
    ToolGroupState.ERR,
    ToolGroupState.CANCELLED,
})

def _recompute_group_state(children, *, current_state=None):
    if current_state in _TERMINAL_GROUP_STATES:
        return current_state   # early-return absorbs DONE and CANCELLED too
```

Only ERR should be sticky — a group that errored should not be overwritten by later DONE (retry scenario). But DONE and CANCELLED are incorrectly sticky: if a child is retried after a group reaches DONE, `_recompute_group_state` never re-evaluates and the group stays DONE even while a child is RUNNING.

### Fix

Change the early-return to only apply for ERR:

```python
def _recompute_group_state(children, *, current_state=None):
    if current_state == ToolGroupState.ERR:
        return current_state
    # ... rest unchanged
```

### Behavior table

| `current_state` | Child transitions | Expected result |
|-----------------|-------------------|-----------------|
| ERR             | DONE child added  | ERR (sticky)    |
| DONE            | RUNNING child     | RUNNING         |
| CANCELLED       | RUNNING child     | RUNNING         |
| None            | Any mix           | derived normally|

### Tests (5)

- `test_err_is_sticky` — group at ERR, add DONE child, assert still ERR
- `test_done_not_sticky_on_retry` — group at DONE, add RUNNING child, assert RUNNING
- `test_cancelled_not_sticky_on_retry` — group at CANCELLED, add RUNNING child, assert RUNNING
- `test_none_state_derives_normally` — no current_state, mix of children, assert correct derivation
- `test_err_still_blocks_done_children` — group at ERR with all-DONE children, assert ERR held

---

## M-TB-2 — COMPLETING maps to HERO density (should be DEFAULT)

### Problem

`hermes_cli/tui/tool_panel/layout_resolver.py:476`:

```python
elif inp.phase in (ToolCallState.COMPLETING, ToolCallState.DONE):
    # ... HERO eligibility check
```

COMPLETING is a transient one-frame state. Giving it HERO sizing produces a one-frame phantom HERO flash before the block settles to DONE. The concept doc (`docs/concept.md` line 521, the PHASE table TB-11 reserved-state note) says: "COMPLETING is a transient latch reserved for the classifier run; it is never emitted as a settled terminal state — DONE/ERR/CANCELLED supersede it within the budget." A transient state must not trigger HERO density, which is reserved for settled terminal blocks.

### Fix

Remove COMPLETING from the HERO eligibility branch and handle it separately with DEFAULT:

```python
elif inp.phase == ToolCallState.DONE:
    # ... HERO eligibility check (unchanged)
elif inp.phase == ToolCallState.COMPLETING:
    # Transient — do not trigger HERO; settle to DEFAULT or COMPACT
    if inp.body_line_count > inp.threshold:
        base = DensityTier.COMPACT
    else:
        base = DensityTier.DEFAULT
```

### Tests (4)

- `test_completing_phase_never_hero` — `phase=COMPLETING`, eligible body size and kind, asserts density != HERO
- `test_completing_phase_compact_when_over_threshold` — `phase=COMPLETING`, body_line_count > threshold, asserts COMPACT
- `test_completing_phase_default_when_under_threshold` — `phase=COMPLETING`, body_line_count <= threshold, asserts DEFAULT
- `test_done_phase_still_hero_eligible` — `phase=DONE`, same inputs, asserts HERO (no regression)

---

## M-TB-6 — CANCEL transition skips classifier; `kind` stays None

### Problem

`hermes_cli/tui/services/tools.py:1508-1527` — `cancel_tool_call` calls `_terminalize_tool_view` with `terminal_state=CANCELLED` but never runs the classifier. If the tool was cancelled before `classify_tool_result` ran, `view.kind` stays `None` (the KIND axis field on `ToolCallViewState`, declared at line 138; there is no `result_kind` attribute on the view — `ResultKind` is the *enum* whose members are the values stored in `view.kind`). The renderer then receives a view with `kind=None`, which falls through the routing table to the fallback renderer unexpectedly.

### Fix

In `cancel_tool_call`, after retrieving the view, set `view.kind` to `ResultKind.EMPTY` if it is still `None`. Because `kind` is in `_AXIS_FIELDS` (line 112) and direct assignment is rejected under `HERMES_AXIS_BUS_STRICT=1`, the write must go through the `set_axis` helper (line 207):

```python
from hermes_cli.tui.tool_payload import ResultKind  # already imported lazily at line 49

if view is not None:
    if view.kind is None:
        set_axis(view, "kind", ResultKind.EMPTY)
    self._terminalize_tool_view(
        tool_call_id,
        terminal_state=ToolCallState.CANCELLED,
        ...
    )
```

`set_axis` is a module-level function already in scope (defined at line 207 of the same file); no new import is required. `ResultKind` is already imported lazily inside two functions at lines 49 and 70 of `services/tools.py`. Add the same lazy import at the top of `cancel_tool_call` (`from hermes_cli.tui.tool_payload import ResultKind`) rather than hoisting to module level — matching the established pattern and avoiding any risk of import-cycle reshuffle.

### Tests (3)

- `test_cancel_sets_empty_kind_when_unclassified` — cancel unclassified view (`view.kind is None`), assert `view.kind == ResultKind.EMPTY` after the call
- `test_cancel_preserves_existing_kind` — cancel view already classified (`view.kind == ResultKind.TEXT` set via `set_axis`), assert `view.kind` unchanged
- `test_cancel_with_none_tool_call_id_no_crash` — `tool_call_id=None`, asserts no exception (the existing `if tool_call_id is not None:` guard short-circuits before any kind write)

---

## M-TB-7 — `mark_plan` parameter is dead code

### Problem

`hermes_cli/tui/services/tools.py:1529-1553` — `_terminalize_tool_view` accepts `mark_plan: bool` but discards it:

```python
# mark_plan is now a no-op: ...
_ = mark_plan  # keep param for call-site compatibility
```

There are exactly three callers, all in this same file:
- preemption branch inside `_preempt_existing_view` (line 1312): `mark_plan=False`
- `complete_tool_call` (line 1501): `mark_plan=True`
- `cancel_tool_call` (line 1519): `mark_plan=False`

All three are internal to `ToolRenderingService`. "Call-site compatibility" is an internal implementation detail, not an API contract. Keeping a dead parameter makes the method signature misleading.

### Fix

Remove `mark_plan` from `_terminalize_tool_view` signature; remove `_ = mark_plan`; remove the comment; update **all three** callers (lines 1312, 1497, 1519) to not pass the argument.

```python
# Before (callers):
self._terminalize_tool_view(..., mark_plan=True, ...)
self._terminalize_tool_view(..., mark_plan=False, ...)

# After:
self._terminalize_tool_view(..., ...)
```

### Tests (2)

- `test_terminalize_accepts_no_mark_plan` — calls `_terminalize_tool_view` without `mark_plan`, asserts no TypeError; with `mark_plan=True` asserts TypeError (signature actually pruned)
- `test_all_callers_drop_mark_plan_kwarg` — uses `inspect.getsource` over the three caller call-sites (`_preempt_existing_view`, `complete_tool_call`, `cancel_tool_call`) and asserts the string `"mark_plan"` does not appear; this catches any missed call site without requiring three separate monkeypatch tests

---

## Implementation order

1. **M-TB-7** first — pure signature cleanup, zero risk, reduces noise in remaining diffs
2. **M-SR-3** — exception safety, self-contained
3. **M-SR-5** — unconditional I-3 check (must land before M-TB-1/2 so tests can rely on the gate)
4. **M-TB-1** — sticky-ERR-only change; no other issue depends on it
5. **M-TB-2** — COMPLETING density change; independent of M-TB-1
6. **M-TB-6** — CANCEL kind fix; independent of M-TB-1/2
7. **M-SR-4** — regression test only; can land any time

---

## Test file layout

```python
# tests/tui/test_aud_g_streaming_toolblock.py

class TestPreEngineDrain:     # 5 tests  (M-SR-3)
class TestPrevRawRegression:  # 3 tests  (M-SR-4)
class TestI3InvariantCheck:   # 4 tests  (M-SR-5)
class TestGroupStateStickyErr:# 5 tests  (M-TB-1)
class TestCompletingDensity:  # 4 tests  (M-TB-2)
class TestCancelKind:         # 3 tests  (M-TB-6)
class TestMarkPlanRemoval:    # 2 tests  (M-TB-7)
# Total: 26 tests
```

All tests use direct unit instantiation or `types.SimpleNamespace` stubs. No full app mounts required.
