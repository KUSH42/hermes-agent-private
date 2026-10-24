# Agent/TUI — Tool response boundaries spec

**Status:** IMPLEMENTED
**Implementation:** complete <!-- not started | partial | complete -->
**Acceptance:** passed <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-15
**Branch base:** `dev`
**Review baseline:** `59afec5aadc` (2026-10-15; TGI/TRL implemented)
**Addresses:** TRB-1..TRB-3; completion plan gap P2
**Test files:** `tests/agent/test_tool_response_boundaries.py`, `tests/tui/test_tool_response_boundaries.py`
**Estimated tests:** 18
**Depends on:** `spec_tool_generation_identity_contract.md` (TGI), `spec_tool_response_identity_lifecycle.md` (TRL), and `spec_tool_generation_identity_projection.md` (TGP), TGI/TRL IMPLEMENTED with scoped acceptance passed; TGP must reach APPROVED
**Related specs:** `spec_tool_generation_pairing.md` (GPR-1, GPR-2), `spec_tool_blocked_slot_identity.md` (SLI-3), `spec_tool_mount_order.md` (ORD-3)
**Plan owner:** `specs/tool-placement-completion-plan.md`, "Spec outlines and dependencies", row "Response boundaries"
**Recommended profile:** H. The plan's "Recommended implementation order and model guidance" (order 2) owns the profile's model and reasoning effort. The profile approves nothing.

Review log: pass 1 (2026-10-15, reviewed with TGI and TGP) found 1 HIGH,
14 MEDIUM, 5 LOW across the three specs; all applied; none rejected.
Pass 2 (2026-10-15) found 2 HIGH, 12 MEDIUM, 6 LOW across the three specs;
all applied; none rejected. Finding 12 (GPR status) was resolved by the
user's decision of 2026-10-15; see "Relation to GPR-2."
Pass 3 (2026-10-15) found 3 HIGH, 6 MEDIUM, 5 LOW across the three specs;
all applied; none rejected.
Pass 4 (2026-10-15) found 4 HIGH, 5 MEDIUM, 1 LOW across the three specs;
all applied; none rejected.
Pass 5 (2026-10-15) found 2 HIGH, 10 MEDIUM, 6 LOW across TGI, TGP, TRB, and
TRF; all applied except part of one LOW (recorded in TGI).

Lifecycle owner after TGI pass 7 (2026-10-15):
`spec_tool_response_identity_lifecycle.md` (TRL) owns every TGI-2 citation
in this file. Its "Delivery and retirement" section owns serialized
identity delivery. This citation update is not a new review pass; the
split and pass-7 fix were reviewed in TGI/TRL passes 8-13.
Order-1 implementation is the source baseline for this review.

Pass 6 (2026-10-15, fresh joint reviewer for TGP/TRB/TRF) found 0 HIGH,
2 MEDIUM, and 0 LOW: one MEDIUM here, one in TGP, none in TRF.
Both findings are applied; none rejected. The fixes were reviewed in pass 7.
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

GPR-2 detects a new response from indirect signals: a start, the
end-of-stream `None` delta, or a reused slot. GPR-2's "Residual gaps" lists
cases with no such signal: a rejected batch followed by new slot indices, and
a TTS-only configuration. A retry of the provider request has the same
problem. This spec makes the agent report the end of every response that it
opened, and makes the CLI detect a new response from the response ID. The CLI
then discards the response's unstarted generation panels at once, instead of
at turn end.

### Terms

The [identity concept, IC-V](../docs/tool-call-identity-concept.md#ic-v--vocabulary-and-identity-boundaries),
owns shared terms. TRL owns open-response state; TGI-1 owns
`RESPONSE_OUTCOMES` and the identity representation.

### Concept-doc citations

The [identity concept](../docs/tool-call-identity-concept.md), IC-L, owns
shared retirement intent; IC-D owns delivery ordering; IC-F owns failure
boundaries; IC-C owns legacy compatibility. This spec retains callback
signatures, emission sites, CLI bookkeeping, cancellation, and acceptance
checks. The reconciliation changes no behavior or review allowance.

- `docs/concept.md` UX guarantee 8 (Placement stability): only unstarted
  generation panels are removed; no started block moves.
- `docs/concept.md` §"PHASE transition model": a discarded GENERATED view
  leaves without a PHASE transition (GPR-1 owns `_discard_generation`).

### Relation to GPR-2 (implemented)

For generation events that carry an identity, TRB-2 replaces GPR-2's
response-boundary rules (a) and (b) (`spec_tool_generation_pairing.md`,
GPR-2 "Response boundary," implemented at `cli.py:12566-12573`). Events
without an identity keep GPR-2. After TGI and TGP, every streamed CLI
generation carries an identity, so rules (a) and (b) no longer run on
production CLI events.

GPR's "Change control" and SLI's "Compatibility with approved specs" require
a GPR return to DRAFT when GPR behavior changes. User decision 2026-10-15
(plan row FU-2, option A): the GPR-2/GPR-3 amendment and fresh GPR review
that TGP's "Relation to GPR" describes also cover rules (a) and (b). TRB
implementation must not start before that GPR review ends at zero issues.

GPR-2's statement "a slot index is unique within one response" stays true
under the TGI definition of a response, because each stream-helper retry is a
new response (TGI-2 step 4).

### Scope

In scope: the response-closed notification, its emission points after a
response is received, and the CLI response bookkeeping. Failure handling of
the notification belongs to `spec_tool_response_close_failures.md` (TRF).

Not in scope: response allocation, the open/closed state, and the two
`"abandoned"` closes (TGI-2); identity matching (TGI-1, TGP-1); user retry of
a finished call (GPR-2 keeps it out of pairing, and it opens no response);
the turn-start reset (GPR-2 step 5) and GPR-1 turn-end cleanup, which stay as
the final backstop; persisting response IDs. TRB-2 adds two fields to the
existing turn-start reset but does not change its other behavior.

---

## TRB-1 — The agent does not report the end of a response

### Problem

The agent signals the end of a response only with
`stream_delta_callback(None)` before execution
(`agent/conversation_loop.py:3382-3386`). That signal is sent only when
`stream_delta_callback` is set (line 3382). TTS-only configurations (only
`_stream_callback` set) never receive it. It is also absent when:

- the batch has an unknown tool name and the loop rejects it
  (`agent/conversation_loop.py:3177-3213`: `continue` at line 3213, and the
  `return` after three rejections at lines 3187-3198);
- the batch has invalid JSON arguments (branch at line 3237: `return` at
  line 3258, `continue` at lines 3276 and 3305);
- the attempt loop retries a failed provider request (`retry_count += 1` at
  lines 1214 and 2233; line 2956 is the compression restart, which also
  starts a new request);
- the stream helper retries a dropped tool call: the mid-tool-call retry
  after text was delivered (`agent/chat_completion_helpers.py:1782-1830`), or
  the transient-error retry that a tool-call-only stream takes
  (lines 1878-1904).

### Fix

1. Add the optional constructor callback

   ```python
   tool_response_callback(response_id: str, outcome: str) -> None
   ```

   at the end of the `AIAgent.__init__` parameter list (after
   `tool_blocked_callback`, `run_agent.py:458`), forward it by keyword to
   `agent/agent_init.py`, and store it as `agent.tool_response_callback`
   (default `None`). `outcome` is a TGI response outcome.
2. Extend `_close_tool_response_locked` (TGI-2 step 2). After it sets
   `_tool_response_open = False`, call the callback when it is set. On a
   callback exception call `self._stream_callback_failed(error)` inside the
   handler, as the other required display callbacks do. That method
   (`run_agent.py:3089-3098`) re-raises every `StreamDeliveryError`, after
   calling `self.interrupt()` unless the reason is `'stale'`; it logs and
   swallows every other exception.
3. Emission points in `agent/conversation_loop.py`, in addition to TGI-2's
   two `"abandoned"` closes:
   - Unknown-name rejection: immediately before
     `agent._invalid_tool_retries += 1` (line 3179), call
     `agent._close_tool_response("rejected")`. This covers the `continue` and
     the three-rejection `return`.
   - Invalid-JSON rejection: as the first statement inside
     `if invalid_json_args:` (line 3237), call
     `agent._close_tool_response("rejected")`. This covers the `return` and
     both `continue` exits of that branch.
   - Executed: immediately after `agent._execute_tool_calls(...)` returns
     (line 3388), call `agent._close_tool_response("executed")`.
   - No tools: as the first statement of the branch commented
     "No tool calls - this is the final response" (line 3475), call
     `agent._close_tool_response("no_tools")`. A valid response with empty
     content takes this branch.
4. Do not emit from any other place. A response that leaves the loop by
   another path stays open until the next `_begin_tool_response` or
   `_end_tool_turn` closes it as `"abandoned"` (TGI-2 steps 2 and 6).

### Failure handling

`spec_tool_response_close_failures.md` (TRF) owns what happens when the
notification fails to deliver at each emission point. TRB-1 must be
implemented together with TRF.

### Behavior table

Every turn ends with a response that has no tool calls; rows that execute
calls therefore end with a `no_tools` close.

Fixture conditions for all rows except row 3: an agent built with
`init_agent`; `stream_delta_callback` set (streaming path);
`run_agent.AIAgent._create_request_openai_client` patched to return a
scripted client, as `tests/run_agent/test_streaming.py:65` does;
`HERMES_STREAM_RETRIES=2`. Row 3 uses the non-streaming path:
`stream_delta_callback=None`, no `_stream_callback`, and `agent.client` a
`Mock` whose create call returns the scripted responses
(`conversation_loop.py:1091-1097` then turns streaming off). On the
streaming path, invalid arguments are repaired or reported as truncation
(`chat_completion_helpers.py:1566-1594`) and never reach line 3237.

| Fixture in one turn | Callbacks in order |
|---|---|
| 1. request 1 returns 2 valid calls; request 2 returns text | `(resp-1, executed)`, `(resp-2, no_tools)` |
| 2. request 1 has an unknown tool name; request 2 returns a valid call; request 3 returns text | `(resp-1, rejected)`, `(resp-2, executed)`, `(resp-3, no_tools)` |
| 3. non-streaming: request 1 returns a tool call with arguments `{bad}` (invalid JSON that ends with `}`, so the truncation check at `conversation_loop.py:3244-3245` does not apply and the `continue` at line 3276 runs); request 2 returns a valid call; request 3 returns text | `(resp-1, rejected)`, `(resp-2, executed)`, `(resp-3, no_tools)` |
| 4. request 1 raises `openai.InternalServerError` before any stream chunk (not transient for the helper, lines 1878-1880); the attempt loop retries; request 2 returns text | `(resp-1, abandoned)`, `(resp-2, no_tools)` |
| 5. request 1 streams a tool-call-only chunk with a name, then raises `httpx.ConnectError`; the helper retries (lines 1878-1904); the retry returns a valid call; the next request returns text | `(resp-1, abandoned)`, `(resp-2, executed)`, `(resp-3, no_tools)` |
| 6. request 1 returns text only | `(resp-1, no_tools)` |
| 7. request 1 returns a valid call with no text content; request 2 is a valid response with empty content and no tool calls (the nudge `continue` at line 3602); request 3 returns text | `(resp-1, executed)`, `(resp-2, no_tools)`, `(resp-3, no_tools)` |
| 8. request 1 returns a valid call; `_execute_tool_calls` raises `RuntimeError`; the outer handler (line 3806) continues; request 2 returns text | `(resp-1, abandoned)`, `(resp-2, no_tools)` |

Row 8: the `executed` close never runs, so `resp-1` stays open until
request 2's begin closes it.

### Acceptance criteria

- Precondition: the fixture conditions above and a recording
  `tool_response_callback`. Input: each behavior-table fixture. Action: run
  one turn through `run_conversation`. Result: the callback sequence equals
  the row. Failure: a missing, extra, or reordered call. Verification: unit
  tests.
- Precondition: an agent with `_stream_callback` set and
  `stream_delta_callback=None`. Input: fixture 2. Result: the callback
  receives `(resp-1, rejected)` first. Verification: unit test.

### Tests (10)

- `test_trb_1_executed_response_reports_executed` — row 1. Why: the CLI must
  know that every start of the response has arrived.
- `test_regression_trb_1_rejected_batch_reports_rejected` — row 2. Why: P2
  no-start case; GPR-2 residual gap.
- `test_trb_1_invalid_json_batch_reports_rejected` — row 3. Why: the JSON
  rejection exits also leave generations without starts.
- `test_trb_1_request_retry_reports_abandoned_before_new_response` — row 4.
  Why: P2 retry case at the attempt loop.
- `test_trb_1_stream_helper_retry_reports_abandoned` — row 5. Why: P2
  retry-inside-response case; the helper re-streams slots from 0.
- `test_trb_1_final_text_reports_no_tools` — row 6. Why: generations of a
  text-only response must not wait for turn end.
- `test_trb_1_empty_response_nudge_reports_no_tools` — row 7. Why: an empty
  response is a no-tools response, and its retry is a new response.
- `test_trb_1_execution_exception_leaves_response_for_next_begin` — row 8.
  Why: the backstop path must stay defined.
- `test_trb_1_tts_only_configuration_receives_close` — second acceptance
  fixture. Why: P2 TTS-only case has no `None` signal.
- `test_trb_1_close_is_idempotent` — two closes give one callback; a close
  before any begin gives none. Why: double cleanup must not discard the next
  response's panels.

---

## TRB-2 — Panels of a retired response stay until turn end

### Problem

`_on_tool_gen_start` (`cli.py:12566-12573`) sets `new_response` from
`_gen_boundary_pending` or from a reused slot. After a rejected response with
slots `{0, 1}`, a later response that streams only slot 2 sees neither
signal. With TGP, TGI-1 rule 1 already keeps a start of the later response
from adopting a slot of the rejected response. The rejected response's
GENERATED panels, however, stay visible until GPR-1's turn-end cleanup.

### Fix

1. Add `self._gen_response_id: "str | None" = None` and
   `self._last_closed_response_id: "str | None" = None` next to
   `_pending_gen_index` (`cli.py:3061`). Reset both to `None` at the
   turn-start reset (`cli.py:14623-14626`). TGP-1's lock list covers them.
2. In `_on_tool_gen_start`, when `identity` (TGP-1) is not `None`, under the
   lock:
   - If `identity.response_id == self._last_closed_response_id`, drop the
     event with a debug log. This check is the first statement of
     `_on_tool_gen_start`, before `_tool_gen_active`, `_flush_stream()`,
     `_close_reasoning_box()` (`cli.py:12556-12560`), and the PT-mode return
     (line 12564), so a dropped event has no side effect.
   - Otherwise compute `new_response = identity.response_id !=
     self._gen_response_id`. If `new_response` is True, clear
     `_pending_gen_index` and `_pending_gen_identity` and set
     `_gen_boundary_pending = False`. Then set `self._gen_response_id =
     identity.response_id`, record the slot (TGP-1 step 2), and dispatch
     with `new_response`. Do not apply the GPR-2 rules for this event.
   When `identity` is `None`, keep the GPR-2 rule unchanged.
3. Add the CLI callback
   `_on_tool_response_closed(self, response_id: str, outcome: str) -> None`
   and register it as `tool_response_callback` next to
   `tool_blocked_callback=self._on_tool_blocked` (`cli.py:5183`).
   - Under the lock: set `self._last_closed_response_id = response_id`. If
     `response_id != self._gen_response_id`, release and return. Otherwise
     copy the pending `(slot, name)` pairs, clear `_pending_gen_index` and
     `_pending_gen_identity`, set `_gen_boundary_pending = True`, and set
     `_gen_response_id = None`.
   - After releasing the lock, in TUI mode, send one generation-only
     cancellation per copied pair through the SLI-3 path:
     `tui.call_from_thread(tui.cancel_tool_call, gen_index=slot,
     generated_name=name)`. Use the delivery-error handling of
     `_on_tool_blocked` (`cli.py:12753-12763`): re-raise
     `StreamDeliveryError`, and raise `StreamDeliveryError('projection') from
     error` for any other exception. The CLI state is already cleared; if a
     cancellation fails, the remaining panels stay until GPR-1's turn-end
     cleanup, and the agent ends the turn (TRF).
   - In PT mode (`_hermes_app is None`), clear the CLI state and return.
4. The outcome does not change the CLI behavior. Log it at debug level with
   the response ID and the number of discarded slots.

### Ordered generation removal

The synchronous close callback completes cancellation admission. DOM removal
runs later on the event loop. GPR-1's `_discard_generation`
(`services/tools.py:1532-1567`) unindexes first, then waits for a mount
acknowledgement in a removal worker. An empty generation index does not prove
that the panel has left the DOM. Preserve the strict TRB-3 removal ordering
with this projection barrier:

1. Add optional keyword-only `removal_done=None` to `_discard_generation`.
   Existing callers keep their behavior. When supplied, the value is an
   event-loop-owned `asyncio.Future`. Complete it only after the mount
   acknowledgement, shell detach/release, and generation reservation release.
   If there is no widget, complete it immediately. On removal failure, keep
   existing traceback logging and retained charges, and complete the future
   with that exception. Set a result or exception only if the future is not
   already done.
2. In the generation-only branch of service `cancel_tool_call`, create that
   future only for a matching GENERATED view, pass it to `_discard_generation`,
   and return it. An absent, adopted, or differently named view returns
   `None`. Runtime-ID cancellation keeps its existing behavior. Return the
   service result from the app's `cancel_tool_call` forwarder.
3. In ingress `_project_one`, retain a returned removal future from a
   generation-only cancellation as the single current projection barrier.
   Finish the cancellation's existing bookkeeping and release its event item
   once. Before popping any following projection item, return `False` while
   the barrier reference exists, including after the future becomes done
   but before its done callback runs. Admission and capture continue;
   neither the producer nor the response-lock holder waits for this future.
4. Register a done callback on the event loop. After validating successful
   completion, clear the barrier and call ingress `_schedule` once to resume
   projection.
   `_project_one`, `_schedule`, and `drain_ui` must remain blocked while the
   barrier reference exists, even when the future is done. This avoids
   a standalone-host rescheduling loop and animation-clock polling. On
   failure or unexpected cancellation, consume the exception, log with its
   traceback, call `fail('projection')`, and retain the barrier reference as
   a failed latch and keep later items unprojected until committed rebind or
   shutdown releases them.
5. Bind the barrier to the session/capture identity and a unique barrier
   token when it is installed. A done callback validates both against the
   active barrier before changing ingress state. `gate` and `reopen` retain
   the barrier and its callback: preparation does not retire the capture.
   If the transition aborts, the retained queue stays blocked until removal
   succeeds; success resumes it once, and failure fails that capture.
   A same-session transition that aborts follows this rule too.
6. Invalidate the barrier only on committed `rebind` of that capture or on
   shutdown that discards its projection queue. Under ingress's condition,
   retire its token before detaching the old queue, so a late callback
   cannot affect the replacement capture. Cancel the future and clear its
   event-loop reference on the app loop. `StreamIngress.close` runs off the
   event loop: marshal that cancellation with `loop.call_soon_threadsafe`
   without waiting for UI projection. If the loop has closed, log the
   scheduling failure at debug level with its traceback; the retired token
   still bars effects. Do not cancel the removal worker; its GPR-1 cleanup
   still runs. The worker's done check prevents writing into a cancelled
   future. Preserve existing drain deadlines and single-release ownership.

FIFO projection therefore completes each earlier generation cancellation's
removal before projecting a later response's generation. The barrier adds
no response ID to stream events or archive storage. It changes no started
view's parent, order, or cancellation behavior. Include the completion
acknowledgement in the FU-2 GPR amendment before implementation.

A removal failure after admission is an asynchronous ingress projection
failure. TRF handles synchronous close-notification admission failures;
its no-further-request guarantee starts when that required failure reaches
the agent. This barrier cannot retract provider work started before an
asynchronous projection failure becomes visible.

The concept's [IC-L retirement rule](../docs/tool-call-identity-concept.md#closing-and-retirement)
owns outcome-independent cleanup and executed-close ordering. TGI-4's final
Fix paragraph supplies the executor ordering used by this implementation.

### Behavior table

| CLI state before | Event | Result |
|---|---|---|
| `_gen_response_id=resp-1`, slots {0, 1} | close `(resp-1, rejected)` | 2 generation cancels; state cleared |
| `_gen_response_id=resp-1`, slots {} | close `(resp-1, executed)` | no cancel; state cleared |
| `_gen_response_id=resp-2` | close `(resp-1, abandoned)` | only `_last_closed_response_id` changes |
| `_gen_response_id=resp-1`, slot {0} | generation `(2, resp-2)` | `new_response=True`; slots {2} |
| `_last_closed_response_id=resp-1` | generation `(0, resp-1)` | dropped |
| `_gen_response_id=None` | generation without identity | GPR-2 rule |

### Acceptance criteria

- Precondition: `HermesCLI` with a stub TUI that records `call_from_thread`.
  Input: generations `(0, terminal, resp-1, id-a)` and
  `(1, frobnicate_widget, resp-1, id-b)`; close `(resp-1, rejected)`;
  generation `(2, terminal, resp-2, id-c)`. Action: the CLI callbacks.
  Result: two generation-only cancellations, for slots 0 and 1, recorded
  before the slot-2 generation dispatch; the slot-2 generation carries
  `new_response=True`. Failure: a missing cancellation or a cancellation
  after the slot-2 dispatch. Verification: unit test.

The last-closed-response field is a defensive check, not the retirement
ordering guarantee. TRL's "Delivery and retirement" section serializes the
producer guard and full generation callback with close, end, and begin.
A delayed R1 producer therefore cannot enter CLI bookkeeping after R2
records its slots, including after the turn-start reset in Fix step 1.
Do not replace that producer guarantee with a last-ID comparison.

### Tests (5)

- `test_regression_trb_2_rejected_response_panels_cancelled_at_close` — the
  acceptance fixture. Why: P2, retired panels must leave at the boundary,
  not at turn end.
- `test_trb_2_close_of_other_response_is_ignored` — rows 2 and 3: an
  executed close with no pending slots sends no cancel and clears the state;
  a close of another response changes only `_last_closed_response_id`. Why: a late close
  must not discard the current response's panels.
- `test_trb_2_identity_generation_sets_new_response_and_clears_slots` —
  row 4. Why: the response ID replaces slot heuristics when present.
- `test_trb_2_generation_of_closed_response_is_dropped` — row 5 plus
  parameterized producer cases across multiple closes and a new turn.
  Through the real agent's `_fire_tool_gen_started`, pause R1 after guard
  admission, request retirement, and use TRL's synchronized fixture to finish
  delivery before retirement. After recording R2's slot, attempt R1 again.
  Assert `_pending_gen_index`, `_pending_gen_identity`, `_gen_response_id`,
  and TUI dispatches are unchanged by the stale attempt. On the next-turn
  case, run the real CLI turn-start reset between R1 and R2. On the
  multiple-close case, close R1 and an intervening response before R2.
  Why: a delayed old response must not clear the current response's slots,
  even after `_last_closed_response_id` resets or changes.
- `test_trb_2_close_delivery_failure_raises_stream_delivery_error` — the stub
  `call_from_thread` raises; assert the CLI state is cleared and
  `StreamDeliveryError` is raised. Also parameterize a real ingress whose
  projection is paused: cancellation admission finishes without waiting;
  stopped ingress raises a required delivery error. Exercise removal
  completion, failure, and transition/shutdown invalidation: success wakes
  projection exactly once, failure prevents later projection and latches
  `projection`, and stale completion cannot wake or fail a new capture.
  Set an exceptional future and call `_project_one` before its scheduled
  done callback runs: no later item projects before or after failure is
  latched. Parameterize `gate -> abort/reopen`, including same-session
  abort: the barrier survives, then success resumes once or failure latches
  against the retained capture. Check committed rebind and off-loop
  shutdown separately: token retirement precedes queue replacement, and
  old callbacks cannot wake or fail another capture. Assert no repeated
  scheduling while a barrier exists and no double event-item or
  reservation release. Why: a lost cancel must be visible (SLI-2), and the
  UI barrier must preserve admission liveness and resource ownership.

---

## TRB-3 — End-to-end response retirement

### Problem

TRB-1 and TRB-2 are unit-level. No test proves the visible result: a
retired response's generation panels leave the DOM before the next
response's first generation projects, and ORD anchors of later panels stay
correct.

### Fix

No new production code. Add the integration gates below.

### Acceptance criteria

- Precondition: Pilot app on the archive display, CLI callbacks bound to
  the app, and an agent with a scripted mock streaming client. Input:
  response 1 streams `terminal` (slot 0) and `frobnicate_widget` (slot 1)
  and is rejected; response 2 streams `terminal` at slot 2 (new indices, so
  GPR-2 rule (b) cannot detect the change) and executes. Action: one turn
  through the agent. Retain response-1 panel objects and delay a mount
  acknowledgement with a test event. Admit response 2 while that acknowledgement is pending.
  Assert response 2 is admitted but its first generation has not projected.
  Release the acknowledgement. A wrapper around service
  `open_tool_generation` records both indexes and original panel attachment
  before response 2's first generation runs. Result: every original panel
  is detached and absent from the DOM; no response-1 view is indexed; after
  the turn, one `terminal` ToolPanel exists, it is response 2's generation panel, and it holds the
  output; no GENERATED view remains. Failure: a response-1 view at that
  moment, two `terminal` panels, output in a response-1 panel, or a
  GENERATED leftover. Verification: Pilot test.

### Tests (3)

- `test_trb_3_rejected_response_panels_removed_before_next_response` — the
  acceptance fixture. Why: P2 visible result; fails on code without TRB.
- `test_trb_3_stream_helper_retry_removes_panel_before_restream` — the stream
  helper's first attempt streams `terminal` at slot 0 and drops with a
  transient error; its retry streams `terminal` at slot 0 again and executes.
  The same delayed-acknowledgement fixture and DOM/index wrapper assert
  that every response-1 panel is detached before the retry's first
  generation call starts; after the turn, one panel and no
  GENERATED leftover. Why: the abandoned close, not the retry's own
  same-slot discard, must retire the panel.
- `test_trb_3_retired_response_keeps_later_ord_anchor` — prose, rejected
  response, prose, executed response at new slots. Settle, unload, and
  reload the turn as ORD-3's reload tests do (`spec_tool_mount_order.md`,
  `test_ord_3_archive_reload_preserves_generation_order_boundary`); the
  executed panel's anchor follows the second prose. Why: discard must not
  shift ORD placement.

---

## Implementation order

1. Confirm that the GPR amendment and review are complete ("Relation to
   GPR-2").
2. TRB-1 together with TRF — the agent emits closes and handles their
   delivery failures; no consumer registers yet.
3. TRB-2 — requires TGP-1's `identity` keyword and lock on the CLI callbacks.
4. TRB-3 — integration gates.

---

## Verification procedure

1. Before any change, run a baseline of the targeted sets that the
   "Testing workflow" section of `AGENTS.md` names for `services/tools.py`, plus
   `tests/tui/test_tool_generation_pairing.py`,
   `tests/tui/test_tool_blocked_slot_identity.py`,
   `tests/tui/test_tool_mount_order.py`,
   `tests/agent/test_tool_blocked_callback.py`, and the TGI regression files
   (TGI "Verification procedure," step 1).
2. Run the 18 TRB tests and TRF's 3 tests (21 in the two test files) with the single-test syntax for
   each new or changed test.
3. Run the step-1 files again. No new failure against the baseline is
   allowed.
4. Live check (unverified until run): tmux, `TERM=xterm-256color`, 120x40, a
   fake provider that streams the TRB-3 fixture: response 1 with `terminal`
   (slot 0) and `frobnicate_widget` (slot 1), rejected; response 2 with
   `terminal` at slot 2, executed. Record terminal type, size, OS, and the
   capture path.

---

## Change control

If an `APPROVED` spec changes behavior, set `Status` back to `DRAFT`, name the
changed issue IDs, and mark their evidence unverified. Editorial fixes do not
reset approval. `Acceptance` stays `unverified` until evidence exists; do not
infer it from `IMPLEMENTED`. TGI's "Change control" dependency map owns
which TGI changes return this spec to `DRAFT`; TRL's dependency table owns
lifecycle invalidation. A change to TGP-1 also returns this spec to DRAFT.

---

## Test file layout

```python
# tests/agent/test_tool_response_boundaries.py
class TestResponseCloseEmission: ...   # 10 tests (TRB-1)
class TestResponseCloseFailures: ...   # 3 tests, owned by TRF

# tests/tui/test_tool_response_boundaries.py
class TestCliResponseBookkeeping: ...  # 5 tests (TRB-2)
class TestResponseRetirement: ...      # 3 tests (TRB-3)
# Total: 18 TRB tests (21 tests in the two files with TRF's class)
```

Agent tests use a scripted mock client and recording callbacks. CLI tests use
the TGP stub TUI. TRB-3 mounts the app because it asserts DOM state.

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
