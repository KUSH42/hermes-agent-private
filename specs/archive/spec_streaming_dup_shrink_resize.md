# Streaming — Prose Duplication on Shrink Resize Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-19
**Branch base:** `feat/textual-migration`
**Addresses:** H-DUP-1 (audit `2026-05-19-screenshot-audit.md`)
**Test file:** `tests/tui/test_streaming_dup_shrink_resize.py`
**Estimated tests:** ~14

---

## Summary

A window-shrink resize during a streaming turn re-emits the cumulative prefix of the in-progress prose paragraph, causing the trailing 2-3 lines to commit twice to `InlineProseLog`. The 2026-05-19 wide-width fix (`spec_streaming_dup_wide_width.md`, FM-7) covers the *widening* path at SCP-2; this spec covers the *shrinking* path. Symptom: the duplicated copy is *missing* the trailing wide grapheme (emoji) on the affected line, confirming a cumulative-tracker desync rather than a verbatim re-render.

---

## H-DUP-1 — Shrink resize re-emits cumulative prefix tail

### Problem

In `hermes_cli/tui/response_flow.py`, `reflow_hrs_for_width` calls `_replay_log_no_inline()` (line 1316) after re-deriving HRs at the new width. The replay clears the prose log and re-commits all entries via `write_with_source`. The SCP-2 cumulative-tracker (`_guard_last_plain`, `_guard_tracking`) is not reset before replay, so entries that were previously committed as forward-extensions now re-enter the guard with a desynchronised baseline.

Specific failure:
1. Streaming paragraph reaches `"there u go bbg /home/xush/.hermes/poem.txt — a masterpiece of pure unhinged artistry 🌌"` at width W1 (wider). Tracker `_guard_last_plain` holds the full cumulative string; `_guard_tracking = True`.
2. User shrinks window → `InlineProseLog.on_resize` fires (prose.py:358) → calls `engine.reflow_hrs_for_width(new_width)` (prose.py:402) → calls `_replay_log_no_inline()` (response_flow.py:1316).
3. Replay re-commits every log entry through `write_with_source`, which calls `_guard_cumulative_prefix`.
4. `_guard_last_plain` still holds the wide-width full string. The new-width replay emits the same string but the grapheme accounting at W2 drops the trailing 🌌 (falls off the wrap boundary).
5. Guard sees the incoming plain as a *backward slide* of the stale baseline (line 1497: `last.startswith(plain)`) → returns `None` (drop). Meanwhile `_guard_tracking` remains `True` and `_guard_last_plain` is NOT updated.
6. After replay the tracker holds a stale baseline. The next streaming chunk extends the old baseline → guard sees a forward-extension → commits the full text again, this time without the dropped emoji.

Result: two committed lines, second copy missing the 🌌.

```python
# response_flow.py (simplified, current)
def reflow_hrs_for_width(self, new_width: int) -> None:
    ...
    if live_indices:
        ...
        if current_w != target_w:
            for idx in live_indices:
                self._log_texts[idx] = rule
            self._replay_log_no_inline()   # BUG: _guard_last_plain not reset before replay
```

```python
# _guard_cumulative_prefix (line 1497) — fires during replay:
if last.startswith(plain) and len(plain) < len(last) and self._guard_tracking:
    # Backward slide while tracking → drops the replay entry
    return None
```

### Fix

Add a `_scp_in_replay: bool` flag (default `False`). Set it (and reset the tracker) before any `_replay_log_no_inline()` call; clear it in a `finally` block. `_guard_cumulative_prefix` returns the plain text verbatim when in replay mode, and does NOT update `_guard_last_plain` or `_guard_tracking`.

```python
# response_flow.py
# __init__:
self._scp_in_replay: bool = False

# reflow_hrs_for_width — replace the bare _replay_log_no_inline() call at line 1316:
self._guard_last_plain = None   # reset tracker before replay
self._guard_tracking = False
self._scp_in_replay = True
try:
    self._replay_log_no_inline()
finally:
    self._scp_in_replay = False

# _guard_cumulative_prefix — insert at the very top (before `last = self._guard_last_plain`):
if self._scp_in_replay:
    return plain   # verbatim replay: no extension/shrink accounting, no tracker write
```

### Behavior table

| Tracker state | `_scp_in_replay` | Incoming `plain` | Action |
|---|---|---|---|
| `None` | False | "abc" | arm baseline, return "abc" (existing) |
| "abc" | False | "abcdef" | forward-extension, tracking=True (FM-7) |
| "abcdef" | False | "abc" | backward slide while tracking → drop (existing) |
| "abcdef" | True | "abc" | verbatim replay → return "abc", no tracker write — **new** |
| `None` | True | any | verbatim replay → return plain, no tracker write — **new** |

### Tests (14)

- `test_shrink_resize_does_not_duplicate_prose` — stream 2-line paragraph, shrink, assert log has exactly 2 entries.
- `test_shrink_resize_preserves_trailing_wide_grapheme` — same with 🌌 at line end; assert emoji present in committed line.
- `test_widen_resize_does_not_duplicate_prose` — guard against regression of FM-7 fix.
- `test_replay_flag_set_during_replay_log_call` — patch `_replay_log_no_inline` to capture `_scp_in_replay` value; assert True.
- `test_replay_flag_cleared_after_reflow` — assert `_scp_in_replay is False` after `reflow_hrs_for_width` returns normally.
- `test_replay_flag_cleared_on_exception` — make `_replay_log_no_inline` raise; assert flag is False after.
- `test_tracker_reset_before_replay` — assert `_guard_last_plain is None` and `_guard_tracking is False` at the start of replay.
- `test_guard_returns_plain_in_replay_regardless_of_tracker` — set `_guard_last_plain="xyz"`, `_scp_in_replay=True`; call guard with "abc"; assert returns "abc" and `_guard_last_plain` still "xyz".
- `test_resize_with_empty_log_is_noop` — empty `_log_texts`; assert no writes, no exceptions.
- `test_consecutive_resizes_do_not_accumulate` — fire `reflow_hrs_for_width` 3× in a row; assert log size unchanged.
- `test_resize_during_mid_paragraph_stream` — fire resize between two chunks of the same paragraph; assert no duplication and tracker resumes correctly post-resize.
- `test_resize_after_committed_hr_preserves_hr_derivation` — CHR-1 cross-check; assert HR positions still re-derive correctly.
- `test_truncated_emoji_repro_from_screenshot` — exact 2-line input from audit screenshot; assert committed log has 2 entries with emoji intact.
- `test_invariant_scp_in_replay_default_false` — `eng._scp_in_replay is False` on fresh engine (also added to `test_invariants.py`).

---

## Implementation order

1. Add `_scp_in_replay = False` to `__init__`.
2. Gate `_guard_cumulative_prefix` on the flag (top of method).
3. Set/clear the flag and reset tracker in `reflow_hrs_for_width` around the `_replay_log_no_inline()` call.
4. Write tests in declared order; verify each fails against pre-fix HEAD.
5. Add invariant gate `test_scp_in_replay_default_false` to `test_invariants.py`.

---

## Test file layout

```python
# tests/tui/test_streaming_dup_shrink_resize.py

class TestShrinkResizeNoDup: ...         # 3 tests
class TestReplayFlagLifecycle: ...       # 4 tests
class TestGuardBehaviourInReplay: ...    # 2 tests
class TestEdgeCases: ...                 # 3 tests
class TestRegression: ...                # 2 tests (screenshot repro + HR cross-check)
# Total: 14 tests
```
