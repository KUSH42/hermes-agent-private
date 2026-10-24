# Streaming — Reasoning-Panel HR Resize Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-19
**Branch base:** `feat/textual-migration`
**Addresses:** Deferred from `spec_committed_hr_resize.md` § Out-of-scope — `ReasoningFlowEngine._sync_prose_log` is a no-op (response_flow.py:2849); CHR-1's backref wiring never runs for reasoning. Reasoning-panel HRs (rare but possible) stay at write-time width on resize.
**Test file:** `tests/tui/test_reasoning_hr_resize.py`
**Estimated tests:** ~12

---

## Summary

`ReasoningFlowEngine` inherits `ResponseFlowEngine` but overrides
`_sync_prose_log` to a no-op because its prose log is a stable
`_DimRichLogProxy` (no section switching). CHR-1 wires the
`_response_engine` backref in `_sync_prose_log`, so reasoning never
gets the backref, so `InlineProseLog.on_resize` on the reasoning log
cannot find an engine to call back into.

This spec wires the backref through the reasoning init path explicitly
and verifies `reflow_hrs_for_width` works on the proxied log.

---

## RHR-1 — Set engine backref in ReasoningFlowEngine.__init__

### Problem

`ResponseFlowEngine._sync_prose_log` (line 1481) sets
`self._prose_log._response_engine = self`. `ReasoningFlowEngine`
overrides this to a no-op (line 2849); backref never gets set on the
reasoning proxy.

### Fix

In `ReasoningFlowEngine.__init__` (lines 2801-2831), immediately after
the `_DimRichLogProxy` is created (line 2806), add:

```python
# Set the CHR-1 backref on the UNDERLYING InlineProseLog, not on
# the proxy. InlineProseLog.on_resize (prose.py:400) checks
# getattr(self, "_response_engine") on the real log widget.
# Setting it on the _DimRichLogProxy does nothing.
panel._reasoning_log._response_engine = self
# Set _tracked_prose_log so teardown() (response_flow.py:886) can
# clear the backref — teardown clears via _tracked_prose_log, not _prose_log.
self._tracked_prose_log = panel._reasoning_log
```

The inherited `teardown()` at line 886 already handles clearing:
```python
prev_log = self._tracked_prose_log  # = panel._reasoning_log
if prev_log is not None and getattr(prev_log, "_response_engine", None) is self:
    prev_log._response_engine = None
self._tracked_prose_log = None
```
No teardown override needed.

### Tests (4)

- `test_reasoning_engine_sets_backref_on_underlying_log` — assert
  `panel._reasoning_log._response_engine is engine` (not `self._prose_log`)
- `test_reasoning_engine_sets_tracked_prose_log` — assert
  `engine._tracked_prose_log is panel._reasoning_log`
- `test_reasoning_engine_clears_backref_on_teardown` — teardown() clears both
- `test_reasoning_backref_survives_section_clear` — no-op `_sync_prose_log`
  does not reset `_tracked_prose_log`

---

## RHR-2 — `_DimRichLogProxy.on_resize` delegates to engine

### Problem

`_DimRichLogProxy` (`response_flow.py:614`) wraps the underlying
`InlineProseLog` but may intercept events. Verify whether `on_resize`
falls through to the wrapped log or needs explicit proxy delegation.

### Fix

The `_DimRichLogProxy` at line 670 has `__getattr__(self, name)` that
returns `getattr(self._log, name)`. Textual's event dispatch calls
`getattr(widget, 'on_resize')` to find handlers — so **the proxy
object itself is never the direct event target**; the event goes to
`panel._reasoning_log` (the underlying InlineProseLog widget mounted in
the DOM). `InlineProseLog.on_resize` is called directly on the real
widget.

No `on_resize` forwarder needed on `_DimRichLogProxy`. This subsection
is verification-only.

### Tests (3)

- `test_proxy_forwards_on_resize_to_wrapped_log`
- `test_proxy_on_resize_triggers_engine_reflow`
- `test_proxy_without_engine_backref_no_op` (defensive)

---

## RHR-3 — Reasoning HR reflow end-to-end

### Problem

Even with backref set, `reflow_hrs_for_width` uses `_replay_log_no_inline`
which calls `write_with_source` — verify reasoning's prose log
supports this primitive. `_DimRichLogProxy.write` raises
("removed — callers must use write_with_source", line 635), which is
the expected path; just confirm.

### Fix

No code change expected. End-to-end test only.

### Tests (6)

- `test_reasoning_hr_widens_on_resize`
- `test_reasoning_hr_narrows_on_resize`
- `test_reasoning_hr_respects_reasoning_panel_width_cap`
- `test_reasoning_multiple_hrs_in_response`
- `test_reasoning_hr_set_cleared_on_panel_close`
- `test_reasoning_hr_indices_not_shared_with_response_set`

---

## Out of scope

- Reasoning-panel footnote dividers — unlikely in reasoning content;
  address as extension to `spec_footnote_divider_resize.md` if seen.
- Subagent reasoning regions (`_reasoning_region`). Different lifecycle;
  separate spec.
- FM-5 reactivation. Same as CHR-1 — not in scope.

---

## Implementation order

1. RHR-1 — backref wiring.
2. RHR-2 — proxy delegation (may be no-op).
3. RHR-3 — verification.

---

## Risk

Low. Reasoning HRs are rare in practice (no user-reported regression).
This spec is preventive; the cost is small (backref + 1 forwarder).
If reasoning content gains HRs from a future agent change, this
prevents a regression report.
