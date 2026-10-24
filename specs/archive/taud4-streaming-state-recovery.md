# TAUD-4 — Streaming State Recovery Zero-Out Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** CORE-4
**Test file:** `tests/tui/test_response_flow_unknown_state_recovery.py`
**Estimated tests:** 3

---

## Summary

`_handle_unknown_state` resets `_state` and `_active_block` but leaves `_prev_raw` set to the previous line. The next NORMAL classification's indented-code detection checks `self._prev_raw.strip() == ""` — a stale non-blank value silently suppresses indented-code openings that should fire.

---

## CORE-4 — Zero `_prev_raw` in `_handle_unknown_state`

### Problem

`hermes_cli/tui/response_flow.py:1394-1411`. After unknown-state recovery, the engine returns to NORMAL but `_prev_raw` retains content from before the unknown-state excursion. `is_indented_code` at `:1366` requires `self._prev_raw.strip() == ""` to fire — recovery-then-indented-code fails.

### Fix

Add one line to `_handle_unknown_state` in `hermes_cli/tui/response_flow.py` after `self._active_block = None` (line 1410):

```python
        self._state = "NORMAL"
        self._active_block = None
        self._prev_raw = ""   # NEW: clear so indented-code blank-line gate works on next NORMAL line
        return False  # caller falls through to NORMAL classification + prose
```

All surrounding logic (`_reset_fence_state()` call, orphaned-block flush, exception handler, docstring) is unchanged.

### Behavior table

| `_prev_raw` before recovery | Next line after recovery | Expected outcome |
|-----------------------------|--------------------------|------------------|
| `""` (already blank)        | `    print("x")`         | `IN_INDENTED_CODE` (unchanged from pre-fix behavior) |
| `"some text"` (non-blank)   | `    print("x")`         | `IN_INDENTED_CODE` (bug fixed: was silently suppressed) |
| `"some text"` (non-blank)   | `regular prose`          | stays `NORMAL`, renders as prose (unaffected by fix) |
| any                         | any, with `_active_block` set | orphaned block is flushed, `_active_block` set to `None`, `_prev_raw` cleared |

### Tests (3)

- `test_unknown_state_recovery_clears_prev_raw` — set `_state` to `"BOGUS"` and `_prev_raw` to `"existing line"`; call `process_line("any")` to trigger `_handle_unknown_state`; assert `flow._prev_raw == ""` after the call.
- `test_indented_code_opens_after_unknown_recovery` — set `_state` to `"BOGUS"` and `_prev_raw` to `"non-blank"`; call `process_line("any")` (triggers recovery); then call `process_line("    print('x')")`; assert `flow._state == "IN_INDENTED_CODE"`.
- `test_unknown_recovery_does_not_reset_block_buf` — set `_state` to `"BOGUS"` and pre-load `_block_buf` via `_block_buf.process_line("buffered")`; trigger recovery with `process_line("any")`; assert `_block_buf` is the same object reference (not replaced) and its `flush()` still returns the buffered content.

### Implementation amendment (STR5-7 finally suppression, 2026-05-16 reconciliation)

The spec's one-line fix (`self._prev_raw = ""`) is insufficient on its own:
`process_line` has a `try/finally` that re-assigns `_prev_raw = raw` on
exit. Without an additional guard, the cleared value is immediately
overwritten by the same line that triggered recovery, defeating the fix.

Shipped code (`hermes_cli/tui/response_flow.py:1559-1588` + `1721-1756`)
adds the `_recovery_happened` flag (STR5-7):

```python
# _handle_unknown_state (after clearing _prev_raw):
self._prev_raw = ""           # STR3-6: clear for blank-line gate
self._recovery_happened = True  # STR5-7: suppress finally reassignment

# process_line entry:
self._recovery_happened = False  # cleared at entry; only recovery sets it

# process_line finally:
if not self._recovery_happened:
    self._prev_raw = raw
```

Effective post-recovery state on the triggering call: `_prev_raw == ""` and
`_recovery_happened is True`. The shipped test asserts both.

The spec's clause-1 test (`test_unknown_state_recovery_clears_prev_raw`)
end-state still matches prod; the prior test-file revision in this branch
had asserted `_prev_raw == "any"` (the unguarded finally outcome) which
was the wrong assertion against this spec, not against prod.

---

## Implementation order

1. CORE-4 — only issue; no dependencies.

---

## Test file layout

```python
# tests/tui/test_response_flow_unknown_state_recovery.py

class TestCore4UnknownStateRecovery:  # 3 tests
    def test_unknown_state_recovery_clears_prev_raw(self): ...
    def test_indented_code_opens_after_unknown_recovery(self): ...
    def test_unknown_recovery_does_not_reset_block_buf(self): ...
# Total: 3 tests
```

All tests instantiate `ResponseFlow` directly (no mounted DOM required) and
manipulate `_state`, `_prev_raw`, and `_block_buf` as white-box instance
attributes. No full app runs needed.
