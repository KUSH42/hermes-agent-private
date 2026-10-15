# Tool rendering — Approval callback failure handling spec

**Status:** IMPLEMENTED
**Implementation:** done 2026-10-11 (cli.py, services/watchers.py)
**Acceptance:** 2 new tests pass and fail on the old code; targeted suites 365 passed
**Date:** 2026-10-11
**Branch base:** `feat/textual-migration`
**Addresses:** L-A1 failure sites (a), (b), (c)
**Parent spec:** `2026-10-08-tool-rendering-lifecycle-approval-spec.md` (eligibility and key policy)
**Investigation report:** `2026-10-11-approval-preview-investigation.md` (section 6)
**Test file:** `tests/tui/test_apv_callback_failures.py` (new)
**Estimated tests:** 2 new

## Summary

`HermesCLI._write_approval_callback` can fail to show its prompt in three ways. Two of
them leave the tool waiting up to 60 s for an answer that cannot come. This spec makes
each failure deny at once, exactly once, and clean up. It is independent of the
preview-eligibility work in the parent spec. The user approved this spec on 2026-10-11; the header status is the owner of the current state.

## Problem

Order today: publish `approval_state` (the watcher shows the overlay), mark the tool
awaiting, then wait on the response queue (60 s deadline, started after
`_approval_lock` is acquired). Probe results (investigation section 6):

| Site | Observed | Gap |
| --- | --- | --- |
| (a) publish raises | Returns `deny` at once with one flash. | If `setattr` ran and a later step raised, the outer `except` does not clear `approval_state` or the awaiting flag. |
| (b) overlay absent | `setattr` returns normally. No log. Nobody reads the queue. | `on_approval_state` in `services/watchers.py` has no `else` for a missing overlay. The callback waits for the 60 s deadline, then denies. |
| (c) `mark_tool_awaiting_approval` raises | The thread waits. `approval_state` stays set. | The inner `except` logs at debug only and does not deny. The deadline deny is the only exit. |

The callback cannot detect (b) today.

## Fix

Order: publish `approval_state`, then `mark_tool_awaiting_approval(True)`. The
callback has no separate "confirm the overlay shows" step. The watcher detects an absent
overlay (site b) and denies through the queue. The parent spec adds no call to the callback;
its eligibility recompute runs inside `mark_awaiting_user_input(True)`, after the publish.

- **(a)** The outer `except` keeps its warning log, flash, and deny. It also clears
  `approval_state` and the awaiting flag. It adds no second deny path.
- **(b)** When `value` is not `None` and the overlay is absent, `on_approval_state` puts
  `deny` on `value.response_queue` and logs at error level without a traceback. When
  `value` is `None`, it does nothing. The callback then reads `deny` from its queue and
  runs its normal result path, which clears `approval_state` and the awaiting flag.
  `_make_on_resolve` already uses the queue pattern.
- **(c)** The inner `except` logs at warning level or higher with `exc_info`, denies,
  and returns. It does not re-raise.
- **Late `dismiss_current`:** harmless, so the fix adds no resolved marker. Clearing
  `approval_state` tears the overlay down with `resolve=False`, and a new approval
  replaces it with `resolve=False`. A late dismiss is possible only if the cleanup
  failed. Then `on_resolve` puts a value on a queue nobody reads and sets
  `approval_state` to `None`. A test asserts that the late dismiss enqueues nothing the
  callback reads.
- **Cleanup failure:** if clearing raises (it runs through `call_from_thread`), log a
  warning with a traceback, still deny once, and do not reach the outer `except`.

Required outcomes:

- Each request is denied exactly once across (a), (b), and (c).
- The deny at (c) does not reach the outer `except`.
- Every immediate deny clears `approval_state` and the awaiting flag. No overlay stays
  visible on a dead queue and no thread waits for a missing overlay.
- Opening or closing a preview adds no permission answer.

The same function has silent `except Exception: pass` blocks around the
`approval_state` and awaiting-flag clears. Change them only where the sites above
require it. Report the rest.

## Tests

| Test | Expected assertion |
| --- | --- |
| `test_regression_l_a1_failed_publication_denies_once_and_cleans_up` | Sites (a) and (c): deny once, traceback logged at warning level or higher, `approval_state` and awaiting flag cleared, no waiter left. A late `dismiss_current` after the deny enqueues nothing. |
| `test_absent_overlay_denies_with_error_log_and_cleanup` | Site (b): deny once, error-level log without traceback, `approval_state` and awaiting flag cleared, no waiter left |

Both use the real `_write_approval_callback` in a worker thread and a real `HermesApp`.
These fixes are HIGH, so each needs a regression pin named
`test_regression_l_a1_<phrase>`. Rename one row on implementation. The rename adds no test.

## Order and verification

Independent of the parent spec. Touches `cli.py` and `services/watchers.py` only.
Verify with `tests/tui/test_apv_callback_failures.py`,
`tests/tui/test_interrupt_hardening.py`,
`tests/tui/test_tool_call_lifecycle_regression.py`, and `tests/tui/test_invariants.py`.
Never run the whole TUI directory.

Unverified: a real agent thread with the `ContextVar` tool id. The late-dismiss
result comes from reading the code, not from a run. No reviewer may infer implementation authorization from this draft.
