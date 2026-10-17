# Agent — Tool response close-failure handling spec (TRF)

**Status:** IMPLEMENTED
**Implementation:** complete <!-- not started | partial | complete -->
**Acceptance:** passed <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-15 (split from `spec_tool_response_boundaries.md`, TRB-1 "Failure handling")
**Branch base:** `dev`
**Review baseline:** `59afec5aadc` (2026-10-15; TGI/TRL implemented)
**Addresses:** TRF-1 (delivery failure of the response-closed notification)
**Test file:** `tests/agent/test_tool_response_boundaries.py`
**Estimated tests:** 3
**Depends on:** `spec_tool_response_identity_lifecycle.md` (TRL, historical issue TGI-2) and `spec_tool_response_boundaries.md` (TRB-1), TRL IMPLEMENTED with scoped acceptance passed; TRB must reach APPROVED
**Recommended profile:** H. The plan's "Recommended implementation order and model guidance" (order 2) owns the profile's model and reasoning effort. The profile approves nothing.

Review log: this text went through identity passes 2-4 inside TRB-1, where
it produced most of the late HIGH findings. Split out on 2026-10-15 with the
user's permission. Identity pass 5 (2026-10-15) reviewed it with TGI, TGP,
and TRB and found 4 MEDIUM here; all applied; none rejected.

Lifecycle owner after TGI pass 7 (2026-10-15):
`spec_tool_response_identity_lifecycle.md` (TRL) owns every TGI-2 citation
in this file. Its "Delivery and retirement" section owns serialized
identity delivery. This citation update is not a new review pass; the
split and pass-7 fix were reviewed in TGI/TRL passes 8-13.
Order-1 implementation is the source baseline for this review.

Pass 6 (2026-10-15, fresh joint reviewer for TGP/TRB/TRF) found 0 HIGH,
2 MEDIUM, and 0 LOW: one in TGP, one in TRB, none here. Both findings
are applied; none rejected. The fixes were reviewed in pass 7.
Pass 7 (2026-10-15, fresh joint reviewer) found 0 HIGH, 2 MEDIUM, and
0 LOW, both MEDIUM in TRB. Both findings are applied; none rejected.
Pass 8 verifies these fixes. TGP and TRF have no pass-7 findings.
Pass 8 (2026-10-15, fresh joint reviewer) found 0 HIGH, 0 MEDIUM, and
0 LOW across all three specs. The loop stops and all three specs move to
APPROVED under the user-adopted gate. Implementation is not started;
runtime acceptance remains unverified. No findings are rejected.
Only lifecycle metadata, review records, and prose wrapping change after
this pass; the reviewed behavior and assertions stay unchanged.
The [order-2 review record](archive/tool-placement-completion-records.md#order-2-review)
owns finding details and verification.

---

## Summary

TRB-1 makes the agent report the end of every response through
`tool_response_callback`. If that callback fails to deliver, the agent must
end the turn in one defined way at every emission point, for every failure
reason, and must not cancel the user's next turn. This spec owns that
handling; TRB owns the notification and its emission points, and TGI-2 owns
the response state and the begin, close, end, and bar methods.

The [identity concept, IC-F](../docs/tool-call-identity-concept.md#ic-f--delivery-failures),
owns the shared failure boundaries. IC-L and IC-D own response retirement
and delivery ordering. This spec retains per-emission exception handling,
exact end states, and tests. The ownership reconciliation changes no behavior,
review allowance, or acceptance check.

## TRF-1 — A failed close notification has no defined end state

### Problem

TRB-1 Fix step 2 calls `_stream_callback_failed(error)` when the callback
raises. That method (`run_agent.py:3089-3098`) re-raises every
`StreamDeliveryError` and, unless the reason is `'stale'`, first calls
`self.interrupt()`. The emission points sit in different exception scopes:
inside the attempt `try` (`agent/conversation_loop.py:1010`), on the stream
worker thread, inside the outer response-processing `try` (line 2978), and in
the forwarder's `finally` (TGI-2 step 6).

### Fix

Fixture references below ("fixture N") cite the behavior table of
`spec_tool_response_boundaries.md`, TRB-1; "TRB-1 Fix step 3" names that
spec's emission points.

#### Handling by emission point

Required end state for a close-delivery failure at the first three
emission points (the rows below other than turn exit): `run_conversation`
returns normally with `result["interrupted"] is True`
(`agent/conversation_loop.py:4062`), `clear_interrupt()` runs, and no further
provider request starts after the failure. Turn-exit end state: the turn's
result is unchanged, the interrupt is cleared, and the next
`run_conversation` call on the same agent runs normally.

| Emission point | Thread | Mechanism to reach the end state |
|---|---|---|
| Attempt-loop begin (TGI-2 step 3) | agent | Wrap the call: on `StreamDeliveryError`, call `agent.interrupt()`, then `raise InterruptedError("tool response delivery failed") from error`. The call is inside the attempt `try` (line 1010), so the existing `except InterruptedError` (line 1719) sets `interrupted = True` and a final response, and breaks. |
| Stream-helper begin (TGI-2 step 4) | stream worker | TGI-2 step 4 stores the error in `result["begin_error"]` and raises `InterruptedError` on the agent thread after the join loop; line 1719 handles it. Before storing a `StreamDeliveryError`, call `agent.interrupt()`. |
| Rejected, executed, no-tools closes (TRB-1 Fix step 3) | agent | Wrap each call: on `StreamDeliveryError`, call `agent.interrupt()`, set `interrupted = True`, `_turn_exit_reason = "interrupted"`, and `final_response = "Operation interrupted: tool display delivery failed."` when it is `None`, then `break` out of the main loop. A non-`None` final response keeps the post-loop budget path (line 3857, taken when `api_call_count >= max_iterations`) from making another request. This does not rely on the outer handler (line 3806), which does not set `interrupted` and, below the iteration limit, continues the loop. |
| Turn exit (`_end_tool_turn`, TGI-2 step 6) | agent | Catch `StreamDeliveryError` in the forwarder's `finally`, log it with `logger.warning(..., exc_info=True)`, then call `self.clear_interrupt()`. Comment: the turn is already over, the CLI turn-start reset clears the display state, and the interrupt that `_stream_callback_failed` set must not end the user's next turn (`conversation_loop.py:569-574` keeps a pending interrupt). |

Every row except the turn-exit row calls `agent.interrupt()` regardless of
the error's reason, so a `'stale'` delivery error (`stream_ingress.py:79-81`)
also ends the turn. The turn-exit row clears the interrupt instead, because
the turn has already ended.

Import `StreamDeliveryError` from `hermes_cli.tui.services.stream_ingress`
inside the functions that catch it, as `run_agent.py:3091` does.

Required delivery here means synchronous admission through the real
`producer_call_from_thread`/ingress path (TGP, "Shutdown delivery contract").
TRB-2's removal barrier is asynchronous. Its failures use existing ingress
projection-failure handling; they do not retroactively turn a successful
close admission into a synchronous TRF failure.

### Acceptance criteria

- Precondition: TRB-1's fixture conditions; a callback that raises
  `StreamDeliveryError` with reason `'projection'` or `'stale'` on its first
  call. Input, each in a separate run: fixture 4 (attempt-loop begin),
  fixture 5 (stream-helper begin), fixture 1 (executed close), fixture 2
  (rejected close), fixture 6 (no-tools close). Action:
  `AIAgent.run_conversation`. Result: the first-three-rows end state above,
  and the scripted client receives no request after the failure. Failure: a
  raise out of `run_conversation`, `result["interrupted"]` not True, or
  another provider request. Verification: unit tests in the test file.
- Precondition: an agent whose streaming request is interrupted mid-stream
  (TGI-2 step 5), so the response is still open at turn exit; a callback
  that raises `StreamDeliveryError('projection')` only for the `"abandoned"`
  close that `_end_tool_turn` sends. Action: `AIAgent.run_conversation`,
  then a second `AIAgent.run_conversation` on the same agent. Result: the
  first call returns normally; the second makes its provider request and
  completes. Failure: a raise, or a second turn that ends as interrupted
  without a request. Verification: unit test.

### Tests (3)

- `test_trf_begin_close_delivery_failure_ends_turn_interrupted` — first
  criterion, parameterized over fixtures 4 and 5 and over the reasons
  `'projection'` and `'stale'`. Why: a lost cancel must not become a
  provider retry or escape the turn.
- `test_trf_close_delivery_failure_ends_turn_interrupted` — first criterion,
  parameterized over the close point (executed with fixture 1, rejected with
  fixture 2, no-tools with fixture 6), over the reasons `'projection'` and
  `'stale'`, and over a run whose close happens at
  `api_call_count == max_iterations` (the budget path would otherwise send
  one more request). Why: same end state at every point, for every reason,
  and no extra budget request.
- `test_trf_turn_exit_close_failure_does_not_interrupt_next_turn` — second
  criterion. Why: a failed turn-exit notification must not cancel the next
  user turn.

## Implementation order

1. Implement with TRB-1 (same change); TRB-1 without this spec leaves the
   failure end state undefined.

## Verification procedure

TRB's "Verification procedure" covers this spec's tests and baselines.

## Change control

If an `APPROVED` spec changes behavior, set `Status` back to `DRAFT`, name the
changed issue IDs, and mark their evidence unverified. Editorial fixes do not
reset approval. TRL's "Change control" dependency map owns lifecycle
changes that return this spec to `DRAFT`; a change to TRB-1's emission points
also does. Implementation requires explicit user instruction.

## Test file layout

```python
# tests/agent/test_tool_response_boundaries.py
class TestResponseCloseFailures: ...   # 3 tests (TRF-1)
# Total: 3 tests
```

## Implementation evidence

The user authorizes implementation on 2026-10-15. The implementation commit
uses subject `feat(tui): preserve tool identity across response boundaries`.
[Order-2 evidence](order-2-verification/SUMMARY.md) owns the acceptance
mapping, exact commands, baseline comparison, live captures, and limitations.
All new acceptance checks pass. The broader comparison records 1,697 passes,
one pre-existing failure, and one comment-specificity failure fixed by the
passing focused check. Its only production edit is comment-only; the Python
runtime AST stays identical. No further full scoped run follows that comment
fix. The full suite and real-provider behavior remain unverified. FU-1's
provider-ID limits remain open and unaccepted. No new review pass runs.
