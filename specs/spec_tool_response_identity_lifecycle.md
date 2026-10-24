# Agent — Tool response identity lifecycle spec (TRL)

**Status:** IMPLEMENTED
**Implementation:** complete
**Acceptance:** passed
**Date:** 2026-10-15 (split from TGI after review pass 7)
**Branch base:** `dev`
**Source revision:** `94de3cd1ce0` (citations checked in review pass 13; no `.py` change since `98b4ae43285`)
**Concept owners:** `docs/tool-call-identity-concept.md` IC-V, IC-L, IC-D, IC-C; `docs/concept.md` UX guarantee 8 (related, not owning)
**Addresses:** TGI-2; completion plan gap P2, response state and delivery ordering
**Test file:** `tests/agent/test_tool_response_identity_lifecycle.py`
**Estimated tests:** 6
**Depends on:** `spec_tool_generation_identity_contract.md`, TGI-1 schema and response outcomes; TGI-3 guard predicates and producer `response_id`; TGI-4 start identity (spec invalidation; "Implementation order" owns code and verification order)
**Related specs:** TGI-3/4 in `spec_tool_generation_identity_contract.md`; `spec_tool_generation_identity_projection.md` (TGP); `spec_tool_response_boundaries.md` (TRB); `spec_tool_response_close_failures.md` (TRF)
**Plan owner:** `specs/tool-placement-completion-plan.md`, "Spec outlines and dependencies", row "Response identity lifecycle"
**Recommended profile:** H; E if recovery semantics remain disputed. Implementation order 1, together with TGI.

Review log: inherits the TGI-2 review history through TGI pass 7; the split
is not a new review allowance. TGI pass 7 (2026-10-15) found 1 HIGH here,
0 MEDIUM, and 0 LOW. The HIGH is applied: serialize identity delivery and
retirement with a reentrant response lock. No finding is rejected.
Pass 8 (2026-10-15, fresh reviewer, TRL with TGI; user-requested loop) found
0 HIGH, 6 MEDIUM, and 6 LOW across both files; TRL holds 2 MEDIUM and
2 LOW. All are applied; none rejected. The pass confirms that retirement
cannot overtake an admitted delivery.
Pass 9 (2026-10-15, fresh reviewer, TRL with TGI) found 0 HIGH, 6 MEDIUM,
and 6 LOW unique findings; TRL holds 4 MEDIUM and 4 LOW. All are applied;
none rejected.
Pass 10 (2026-10-15, fresh reviewer, TRL with TGI) found 1 HIGH, 4 MEDIUM,
and 6 LOW; TRL holds 1 HIGH, 3 MEDIUM, and 4 LOW. All are applied except
the location part of finding 5 (rejected: a review loop edits only the
specs under review; after the user allowed plan edits, plan row FU-8
records the gate). The original 10-pass limit is
reached. The pass-10 fixes are not re-reviewed, so the spec stays DRAFT.
Fold (2026-10-15, user request): TGI-3 step 5 adds the argument-delta
guard. This spec's lock scope, threading rules, delivery contract, and
liveness precondition now name the guarded delta. Passes 11-15 follow
(user request, at most 5).
Pass 11 (2026-10-15, fresh reviewer, TRL with TGI) found 0 HIGH, 2 MEDIUM,
and 6 LOW; TRL holds 1 MEDIUM and 3 LOW. All are applied; none rejected.
Pass 12 (2026-10-15, fresh reviewer, TRL with TGI) found 0 HIGH, 2 MEDIUM,
and 9 LOW; TRL holds 1 MEDIUM and 2 LOW, and both specs share 2 LOW. All
are applied; none rejected.
Pass 13 (2026-10-15, fresh reviewer, TRL with TGI) found 0 HIGH, 2 MEDIUM,
and 4 LOW; TRL holds 2 LOW (Summary and change-control row now name
guarded argument-delta delivery; a "Scope and owners" section is added).
All are applied; none rejected. The user said "do not start a pass 14"
(2026-10-15), so the pass-13 fixes are not re-reviewed.
Approval (2026-10-15, user decision "approve"): Status is APPROVED by user
override of the 0 HIGH / 0 MEDIUM gate, together with TGI. No pass met the
gate; TGI's review log records the basis. Approval does not authorize
implementation.

## Summary

This spec owns response state, response ID allocation, begin/close/end/bar
methods, and ordering between retirement and both generation delivery and
guarded argument-delta delivery (TGI-3 step 5). TGI owns
the schema, matching algorithm, and producer payloads. The historical
issue ID TGI-2 stays unchanged so dependent citations have one owner.
Every TGI-2 citation now refers to this file. TRB owns close notifications;
TRF owns their delivery failures. This spec adds no PHASE value or edge in
`docs/concept.md`, "PHASE transition model". Placement stability remains
owned by that document's UX guarantee 8.

The [identity concept](../docs/tool-call-identity-concept.md) owns shared
vocabulary (IC-V), lifecycle intent (IC-L), delivery invariants (IC-D), and
compatibility boundaries (IC-C). This spec retains concrete state, methods,
lock behavior, threading rules, and acceptance checks. The
[ownership reconciliation](../docs/tool-call-identity-concept.md#ownership-reconciliation-record)
changes no behavior, review count, or approval gate.

## Scope and owners

In scope: the response state and ID allocation, the begin, close, end, and
bar methods, the reentrant response lock, the threading rules, and the
ordering of retirement against generation and guarded argument-delta
delivery (TGI-2 Fix steps 1-6).

Not in scope:

- The identity schema, the matcher, producer payloads, and the guard
  predicates at the dispatch sites (TGI: TGI-1, TGI-3, TGI-4).
- CLI identity selection and the CLI shutdown liveness of the
  `call_from_thread` wait (TGP; plan row FU-8).
- The response-closed notification and its emission points (TRB).
- Close-delivery failure end states (TRF).
- Any PHASE value or placement rule (`docs/concept.md`).

---

## TGI-2 — A response has no identity

### Problem

The conversation loop makes each provider request at
`agent/conversation_loop.py:1099-1104`, inside the attempt loop that starts at
line 962. `interruptible_streaming_api_call`
(`agent/chat_completion_helpers.py:1199`) is the only streaming path. Its
inner `_call` (line 1705) retries the stream up to `HERMES_STREAM_RETRIES`
times (default 2, line 1708; loop at line 1714). Two retry paths re-stream
tool calls from slot 0 after resetting `tool_calls_acc` (lines 1389-1396):
the mid-tool-call retry after text was delivered (lines 1751-1846), and the
transient-error retry (lines 1878-1904), which a tool-call-only stream takes
because only text sets `deltas_were_sent` (line 1452). The agent does not
mark which request produced a generation or a start.

`run_conversation` has many early `return` statements (for example the
interrupt during retry wait at lines 1316-1320), so no single statement
inside it runs at every turn exit. Its only caller path is the
`AIAgent.run_conversation` forwarder (`run_agent.py:4020-4033`).

Test fixtures build agents with `AIAgent.__new__` and skip `init_agent`
(for example `tests/agent/test_wave5_callbacks_port.py:25-42`), and those
fixtures call `interruptible_streaming_api_call`.

### Fix

1. **State.** Define class-level defaults on `AIAgent` in `run_agent.py`:
   `_tool_response_id = None`, `_tool_response_open = False`,
   `_tool_response_barrier = False`, `_tool_response_counter = None`, and
   `_tool_response_lock = None`. In `agent/agent_init.py`, next to
   `agent.tool_blocked_callback` (line 346), set
   `agent._tool_response_counter = itertools.count(1)` and
   `agent._tool_response_lock = threading.RLock()`. The class-level defaults
   keep `__new__` fixtures working; code reads the attributes directly.
2. **Methods** in `run_agent.py`, next to `_fire_tool_gen_started`
   (line 3162). `_tool_response_lock` is a `threading.RLock`.
   `_close_tool_response`, `_begin_tool_response`, `_end_tool_turn`,
   `_bar_tool_workers`, identity generation delivery, and guarded
   argument-delta delivery (TGI-3 steps 1 and 5) acquire it when it is not
   `None`. TGI-3 applies this spec's "Delivery and retirement" contract.
   Reentrancy lets a declaring generation callback call a lifecycle method
   on the same thread, as TGI-3's guard fixture requires.
   Lifecycle methods use the internal close helper while holding the lock:
   - `_close_tool_response_locked(self, outcome: str) -> None` (internal; the
     caller holds the lock): raise `ValueError` if
     `outcome not in RESPONSE_OUTCOMES`; return if the response is not open;
     otherwise set `_tool_response_open = False`. TRB extends this helper
     with the display notification.
   - `_close_tool_response(self, outcome: str) -> None`: acquire the lock and
     call `_close_tool_response_locked(outcome)`.
   - `_begin_tool_response(self, *, from_worker: bool = False,
     expected_id: str | None = None) -> str`: if `from_worker` is True and
     any of these holds, raise `InterruptedError("tool response retired")`
     and change nothing: `_tool_response_barrier` is True;
     `_interrupt_requested` is True; `_tool_response_id != expected_id`; or
     `_tool_response_open` is False. The last two checks stop an earlier
     turn's stream worker from closing the next turn's response after the
     next turn's agent-thread begin cleared the barrier.
     Otherwise call `_close_tool_response_locked("abandoned")`, set
     `_tool_response_barrier = False`, create the counter if it is `None`,
     set `_tool_response_id = f"resp-{next(counter)}"` and
     `_tool_response_open = True`, and return the ID.
   - `_end_tool_turn(self) -> None`: under the lock, set
     `_tool_response_barrier = True`, then call
     `_close_tool_response_locked("abandoned")`.
   - `_bar_tool_workers(self) -> None`: under the lock, set
     `_tool_response_barrier = True` only.
3. **Attempt loop.** In `agent/conversation_loop.py`, call
   `agent._begin_tool_response()` immediately before `if _use_streaming:`
   (line 1099). Both the streaming and the non-streaming request get a
   response ID. This agent-thread begin clears the barrier of the previous
   turn.
4. **Stream helper.** In `interruptible_streaming_api_call`, make the first
   statement `response_holder = {"id": agent._tool_response_id}`. In `_call`'s
   `for _stream_attempt in range(...)` loop (line 1714), immediately after
   the interrupt check (lines 1721-1722) and before the attempt's `try`
   (line 1723), run
   `response_holder["id"] = agent._begin_tool_response(from_worker=True,
   expected_id=response_holder["id"])`
   when `_stream_attempt > 0` and `response_holder["id"]` is not `None`.
   When `response_holder["id"]` is `None` (no agent-thread begin ran, for
   example a test that calls the helper directly, as
   `tests/run_agent/test_streaming.py:563` and
   `tests/run_agent/test_stream_interrupt_retry.py:101` do), the retry skips
   the begin, keeps `response_holder["id"] = None`, and its generations carry
   no identity (TGI-3 step 1). In `_call`, catch `InterruptedError` (and,
   with TRF, `StreamDeliveryError`, TRF row 2) raised by that call, store it
   in a new `result["begin_error"]`, and return without a provider
   request. After the join loop and before
   `if result["error"] is not None:` (line 2065), raise
   `InterruptedError("tool response begin failed")` from
   `result["begin_error"]` when it is set. The streaming call runs inside the
   attempt-loop `try` (`agent/conversation_loop.py:1010`), so its
   `except InterruptedError` (`agent/conversation_loop.py:1719`) ends the
   attempt as interrupted. Every producer in this function passes
   `response_id=response_holder["id"]` to `_fire_tool_gen_started` (TGI-3),
   and the chat producer passes it to `_fire_tool_gen_args_delta` (TGI-3
   step 5).
5. **Interrupt during streaming.** In `interruptible_streaming_api_call`,
   immediately before the agent thread raises
   `InterruptedError("Agent interrupted during streaming API call")`
   (`agent/chat_completion_helpers.py:2064`), call `agent._bar_tool_workers()`.
   Do the same in the Bedrock join loop, immediately before it raises
   `InterruptedError("Agent interrupted during Bedrock API call")`
   (`agent/chat_completion_helpers.py:1298`).
   From then on a worker retry cannot open a response, even after
   `clear_interrupt()` runs and before the turn exit below.
6. **Turn exit.** In the `AIAgent.run_conversation` forwarder
   (`run_agent.py:4020-4033`), wrap the call in `try/finally` and call
   `self._end_tool_turn()` in the `finally` block. This covers every return
   and exception path of `run_conversation`. After it, a worker cannot open
   a new response (step 2 barrier), and TGI-3's guard drops late generation
   events and guarded argument deltas that it checks after that point,
   because no response is open.

Response ID scope, equality, and persistence boundaries are owned by
[IC-V](../docs/tool-call-identity-concept.md#ic-v--vocabulary-and-identity-boundaries).

### Threading rules

- Chat and Anthropic generation callbacks, and step 4's begin with its
  `"abandoned"` close, run on the stream worker thread
  (`agent/chat_completion_helpers.py:1993`). Bedrock generation callbacks run
  on the `_bedrock_call` thread (created at line 1293; function at line 1244).
- Step 3's begin, step 5's `_bar_tool_workers`, step 6's `_end_tool_turn`,
  start, blocked, and TRB's
  executed, rejected, and no-tools closes run on the agent thread.
- While a worker runs, the agent thread waits in its join loop (line 1997
  for the stream worker). Events of one response therefore arrive in order
  from one thread at a time.
- Exception: on interrupt the agent thread raises `InterruptedError`
  (lines 2053-2064 for the stream worker, line 1298 for the Bedrock thread)
  while the worker can continue. Step 5 sets the barrier first, so the worker
  cannot open a response, and TGI-3's delivery guard drops its later
  generation events and guarded argument deltas. The chat delta producer
  runs on the same stream worker thread
  (`agent/chat_completion_helpers.py:1521`).
- The delivery guard and the declaring generation callback run in one
  response-lock critical section. "Delivery and retirement" below owns
  the ordering guarantee; TRB-2's last-closed-response field is only a
  defensive check. A turn-start reset cannot make a retired producer valid.
  A guarded argument delta (TGI-3 step 5) runs in its own critical section
  under the same response lock.
- `_tool_response_lock` serializes begin, close, end, bar, identity
  generation delivery, and guarded argument-delta delivery. TRB's display
  notification runs inside `_close_tool_response_locked` while the lock is
  held. Close notifications therefore follow state changes and completed
  generation and delta deliveries.
- A producer captures its response ID at helper entry and at each retry
  begin (step 4); it never reads `agent._tool_response_id` when a
  generation or an argument delta fires.
- "Delivery and retirement" below owns the lock order and the liveness
  precondition for the response lock.

### Delivery and retirement

This section implements the concept's
[IC-D invariants](../docs/tool-call-identity-concept.md#ic-d--delivery-and-retirement-invariants)
for TGI-3. When a callback declares
`identity` and the producer captured a response ID, `_fire_tool_gen_started`
holds `_tool_response_lock` from the first delivery-guard read until the
callback returns or raises. The existing `_stream_callback_failed` handler
runs after the critical section releases the lock. Legacy dispatch with no
identity keeps its existing behavior. Agents constructed with `__new__`
keep the lock-absent fixture behavior from Fix step 1; concurrent delivery
checks use an agent initialized through `init_agent`.

The same rule applies to `_fire_tool_gen_args_delta` when TGI-3 step 5
activates its guard. It holds the lock from the first guard read until the
delta callback returns or raises. TGI-3-AC4 part (c),
`test_tgi_3_stale_or_interrupted_args_delta_is_not_delivered`, checks this
rule for deltas.

Read TGI-3's guard predicates under the same lock. IC-D1 through IC-D4 own
the rejection, full-callback serialization, stale-delivery, and reentrancy
requirements. The `threading.RLock` in Fix steps 1-2 provides those rules;
do not release it between the guard and callback.

Lock order: acquire the response lock before TGP-1's CLI generation-state
lock. TGP-1 releases its lock before `tui.call_from_thread`, as it already
requires. A consumer must not hold its generation-state lock while waiting
for another thread to enter an agent lifecycle method. A lifecycle method
on another thread waits for the current synchronous generation callback;
it must not time out and retire the response while that callback runs.

Liveness precondition: while a thread holds the response lock, every thread
it waits on must not acquire the response lock. Each waited-on thread must
finish or fail the work that the lock holder waits for. The response lock
is held during a declaring generation callback, during a guarded
argument-delta callback, and during TRB's close notification. Each consumer
that waits on another thread inside those calls owns this precondition. For
the CLI, TGP-1 owns the wait in `tui.call_from_thread`. The CLI delta
callback `_on_tool_gen_args_delta` (`cli.py:12577`) also waits in
`tui.call_from_thread` (line 12583); the delta guard holds the lock there
once TGP declares `identity`, so the TGP review must cover that wait too.
Textual 8.2.8 `App.call_from_thread` waits on `future.result()` with no
timeout. It raises `RuntimeError` when the app loop is `None` or when it
is called on the app thread. Failure scenario (inference, unverified):
`cli.py:17724-17734` stops the app and then calls
`agent.interrupt("CLI shutdown")`. A worker admitted into a generation
callback can then stay blocked in `call_from_thread`. In that case, Fix
step 5's `_bar_tool_workers()` blocks on the response lock, and Fix step 6's
`finally` does not run. This spec does not add a timeout. The later TGP review
must state how TGP-1 meets this precondition at shutdown.

This rule covers the pass-7 failure at
`fe443235839:specs/spec_tool_generation_identity_contract.md:396-400`. An R1
generation cannot pass the guard, pause, and then mutate the CLI after R1
closes and R2 starts. Retirement either runs before the guarded delivery,
which drops R1, or waits until that delivery finishes. The rule does not
compare response IDs by order or retain a set of historical IDs.

### Behavior table

The table describes competing threads for one initialized agent. Each row
also applies to a guarded argument delta (TGI-3 step 5) in place of the
generation.

| First operation under the response lock | Competing operation | Result |
|---|---|---|
| Admitted R1 generation callback | Close, bar, or end R1 | Callback returns before the competing operation changes state |
| Close, bar, or end R1 | R1 generation delivery | Guard drops the event before consumer side effects |
| Begin R2 | Delayed R1 generation delivery | Response-ID mismatch drops R1 |
| R1 callback reenters begin on its own thread | Next R1 generation | Reentrant begin succeeds; the next R1 generation is dropped |

### Acceptance criteria

- **TGI-2-AC1.** Precondition: an agent built with `init_agent` with a
  stream consumer set;
  `run_agent.AIAgent._create_request_openai_client` patched to return a
  scripted client, as `tests/run_agent/test_streaming.py:65` does. The
  scripted client's first streaming request raises
  `openai.InternalServerError` before any chunk (not transient for the
  helper, lines 1878-1880); its second request streams a tool call; its
  third request returns text only. The scripted client's `create` records
  `agent._tool_response_id` on each call. Action: run one turn through
  `AIAgent.run_conversation`. Result: the three recorded IDs differ; every
  start of the turn carries the second. Failure: repeated IDs, or a start
  that carries another ID. Verification:
  `test_tgi_2_each_request_attempt_gets_new_response_id`, with the recording
  client and a recording start callback.
- **TGI-2-AC2.** Precondition: `agent._begin_tool_response()` returned R1;
  a stub chat
  stream delivers a tool-call-only chunk with a name, then raises
  `httpx.ConnectError`, then succeeds on the helper's retry
  (`HERMES_STREAM_RETRIES=2`). Action: run `interruptible_streaming_api_call`
  with a declaring generation callback. Result: the first generation
  carries R1, the re-streamed generation carries R2 ≠ R1, and
  `agent._tool_response_id == R2` afterward. Failure: equal IDs.
  Verification: `test_tgi_2_stream_helper_retry_gets_new_response_id`.
- **TGI-2-AC3.** Precondition: an agent built with `init_agent`, with no
  stream consumer and `agent._disable_streaming = True`, so every request
  takes the non-streaming path (`agent/conversation_loop.py:1079-1080`).
  The streaming helper always builds one choice
  (`agent/chat_completion_helpers.py:1612-1615`), so exit (a) needs this
  path. Action: let
  `AIAgent.run_conversation` return through (a) the interrupt-during-retry
  return at `agent/conversation_loop.py:1316-1320`: the scripted client
  returns a response with an empty `choices` list (invalid,
  `conversation_loop.py:1204`), and `agent.conversation_loop.jittered_backoff`
  (imported at line 64) is patched to call `agent.interrupt()` and return
  `1.0`, so the wait loop sees the interrupt on its first check; (b) a
  normal final answer, and (c) an exception
  that escapes `run_conversation`: the scripted client returns an unknown
  tool name, and `agent._build_assistant_message` is patched to raise
  `KeyboardInterrupt` (called on the agent thread in the rejection branch,
  `conversation_loop.py:3200`; no `except` in the loop catches it). Result:
  `_tool_response_open` is False and `_tool_response_barrier` is True after
  each. Then `_begin_tool_response(from_worker=True)` raises
  `InterruptedError`. Failure: an open response, or a worker begin that
  succeeds. Verification:
  `test_tgi_2_turn_exit_closes_open_response_on_every_exit`.
- **TGI-2-AC4.** Precondition: an agent built with `AIAgent.__new__` as in
  `tests/agent/test_wave5_callbacks_port.py:25-42`, with a generation
  callback that declares `*, identity=None` (TGI-1's declaration rule).
  Action: run `interruptible_streaming_api_call` with a stub stream. Result: no
  `AttributeError`; the callback receives no `identity`. Failure: an
  `AttributeError`, or a generation callback that receives `identity`.
  Verification: `test_tgi_2_agent_without_requests_has_no_response_id`.
  The existing tests in that file must also pass unchanged (Verification
  procedure); their `lambda *a` callbacks cannot detect identity.
- **TGI-2-AC5.** Precondition: an agent built with `init_agent` and an open
  response. Action: call `agent._close_tool_response("unknown")`. Result:
  `ValueError`; `_tool_response_open` stays True. Failure: no exception, or
  a closed response. Verification:
  `test_tgi_2_turn_exit_closes_open_response_on_every_exit`. TGI-2-AC5 and
  TGI-2-AC7 call lifecycle and delivery methods directly, because
  `run_conversation` cannot pass an unknown outcome or arrange the paused
  race.
- **TGI-2-AC6.** Precondition: an agent built with `init_agent` whose first
  turn was a single text-only request and has ended
  (`_tool_response_barrier` is True). Action: run a second turn through
  `AIAgent.run_conversation` with a scripted text-only response. Result: the
  second turn's agent-thread begin sets `_tool_response_barrier` to False and
  allocates `resp-2` after `resp-1`. Failure: the barrier stays True, or the
  ID repeats. Verification: `test_tgi_2_response_id_unique_across_turns`.
- **TGI-2-AC7.** Precondition: an agent built with `init_agent`; the test
  thread called `agent._begin_tool_response()`, which returned R1; a
  declaring generation callback pauses on a `threading.Event` after entry;
  a wrapper around the real `_close_tool_response_locked` records
  `"R1 close"` before it delegates, only when it finds R1 open. The R2
  begin's no-op close of the already closed R1 records nothing. Action:
  1. Worker thread W calls `agent._fire_tool_gen_started(0, name,
     call_id="id-a", response_id=R1)`; the callback pauses.
  2. Thread E calls `agent._end_tool_turn()` while the callback is paused.
  3. The test thread releases the callback as described below and joins W
     and E.
  4. The test thread calls `agent._begin_tool_response()`, which returns R2,
     then `agent._fire_tool_gen_started(0, name, call_id="id-b",
     response_id=R2)`.
  5. The test thread calls `agent._fire_tool_gen_started(1, name,
     call_id="id-c", response_id=R1)`.
  Result: the recorded order is R1 callback return, R1 close, R2 begin,
  R2 generation. Step 5 causes no callback. Failure: retirement
  overtakes delivery, a deadlock, or the stale generation reaches the
  consumer. Verification: `test_tgi_2_generation_delivery_serializes_retirement`.
  Synchronize the competing lock acquisition with a recording wrapper around
  the real RLock. The wrapper first tries a non-blocking acquire. If that
  acquire fails, the wrapper records that it blocked, sets an Event, and then
  makes a blocking acquire. The test thread releases the paused callback
  only after that Event is set or the competing close has completed. The
  test asserts that the competing acquire blocked. Do not use sleeps to
  arrange the race.
  Use bounded Event waits only to fail a hung test. The TRB-2 regression
  named below checks the same failure through real CLI bookkeeping.

### Tests (6)

- `test_tgi_2_each_request_attempt_gets_new_response_id` — first acceptance
  fixture. Why: a request retry is a new response; P2 retry case.
- `test_tgi_2_turn_exit_closes_open_response_on_every_exit` — third
  acceptance fixture, parameterized over the three exits; also asserts that
  an unknown outcome raises `ValueError` and the response stays open
  (fifth acceptance fixture). Why: a late worker event after the
  turn must not find or open a response.
- `test_tgi_2_stream_helper_retry_gets_new_response_id` — second acceptance
  fixture. Why: P2 retry-inside-response case; slots restart at 0.
- `test_tgi_2_response_id_unique_across_turns` — two turns on one agent give
  `resp-1` and `resp-2`, and the second turn's agent-thread begin clears the
  barrier. Why: a later turn must not match an earlier turn.
- `test_tgi_2_agent_without_requests_has_no_response_id` — a new agent, and
  an `AIAgent.__new__` agent, have `_tool_response_id is None`; the
  `__new__` agent's declaring generation callback receives no `identity`
  (fourth acceptance fixture). Why: TGI-3 and TGI-4 must not invent an ID.
- `test_tgi_2_generation_delivery_serializes_retirement` — the final
  acceptance fixture. Why: an old response must never reach a consumer after
  a later response starts, even when a worker pauses after guard admission.

---

## Implementation order

Approve TGI and TRL before implementing their shared order-1 work.

1. Implement TGI-1's schema and response outcomes.
2. Implement this spec's TGI-2 state, lifecycle, and serialization contract
   (TRL-T1). Verify only the criteria that need no TGI-3/4 code.
3. Implement TGI-3 and TGI-4 against that state; the TGI-3 critical section
   must land with identity delivery, before any consumer declares `identity`.
4. Verify all six lifecycle tests (TRL-T2), then TGI's producer regressions
   (TGI-T4). TGP, TRB, and TRF remain order 2; their later review uses the
   implemented producers.

Implementation requires an explicit user request after approval.

This table is the execution list for TRL. TGI's table owns tasks TGI-T0
through TGI-T4, including the shared regression baseline and rerun.

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| TRL-T1 | TGI-2-AC3, TGI-2-AC5, TGI-2-AC6 | TGI-T1 | State, lifecycle methods, attempt-loop begin, stream-helper retry begin, interrupt bar, turn-exit `finally`, and the response lock | complete | `test_tgi_2_turn_exit_closes_open_response_on_every_exit` and `test_tgi_2_response_id_unique_across_turns` pass | Four cases pass; `order-1-verification/trl-t1.log`. |
| TRL-T2 | TGI-2-AC1 through TGI-2-AC7 | TRL-T1, TGI-T2, TGI-T3 | None; verification only | complete | All six TRL tests pass with single-test syntax | All six named tests pass; `order-1-verification/acceptance.log` and `final.log`. |

## Verification procedure

The user authorized order 1 on 2026-10-15. The implementation follows
the procedure below; the evidence table records its results.

1. TGI task TGI-T0 runs the regression baseline before code changes.
2. Run each of this spec's six tests with pytest single-test syntax (TRL-T1
   for its subset, TRL-T2 for all six). Run every pytest check through
   `scripts/run_tests.sh` (`docs/spec-template.md`, "Verification
   evidence").
3. TGI task TGI-T4 reruns the regression set and reports new failures,
   existing failures, and skips separately.
4. After TGP and TRB are implemented, run TRB-2's
   `test_trb_2_generation_of_closed_response_is_dropped`, including its
   delayed-generation cases across multiple closes and a new turn.
   Lifecycle acceptance remains unverified for that consumer integration
   until the named regression runs; approval alone supplies no evidence.
5. Record IC-D5 (`docs/tool-call-identity-concept.md`, "IC-D — Delivery and
   retirement invariants") as unverified. No named check covers cross-owner
   lock order or the liveness precondition in "Delivery and retirement",
   including the CLI shutdown scenario there.

## Verification evidence

The header's `Acceptance` value follows the template's derivation rule.

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| TGI-2-AC1 | passed | Code tree `fd845f451965ee67c7fbad06786074af0bcdafe9`; baseline `75d8d899b1b` | Linux; Python 3.11.13; four workers; UTC | `test_tgi_2_each_request_attempt_gets_new_response_id` | [Order-1 evidence](order-1-verification/SUMMARY.md); 975 passed, zero failures or skips | No skipped scoped test |
| TGI-2-AC2 | passed | Code tree `fd845f451965ee67c7fbad06786074af0bcdafe9`; baseline `75d8d899b1b` | Linux; Python 3.11.13; four workers; UTC | `test_tgi_2_stream_helper_retry_gets_new_response_id` | [Order-1 evidence](order-1-verification/SUMMARY.md); 975 passed, zero failures or skips | No skipped scoped test |
| TGI-2-AC3 | passed | Code tree `fd845f451965ee67c7fbad06786074af0bcdafe9`; baseline `75d8d899b1b` | Linux; Python 3.11.13; four workers; UTC | `test_tgi_2_turn_exit_closes_open_response_on_every_exit` | [Order-1 evidence](order-1-verification/SUMMARY.md); 975 passed, zero failures or skips | No skipped scoped test |
| TGI-2-AC4 | passed | Code tree `fd845f451965ee67c7fbad06786074af0bcdafe9`; baseline `75d8d899b1b` | Linux; Python 3.11.13; four workers; UTC | `test_tgi_2_agent_without_requests_has_no_response_id` | [Order-1 evidence](order-1-verification/SUMMARY.md); 975 passed, zero failures or skips | No skipped scoped test |
| TGI-2-AC5 | passed | Code tree `fd845f451965ee67c7fbad06786074af0bcdafe9`; baseline `75d8d899b1b` | Linux; Python 3.11.13; four workers; UTC | `test_tgi_2_turn_exit_closes_open_response_on_every_exit` | [Order-1 evidence](order-1-verification/SUMMARY.md); 975 passed, zero failures or skips | No skipped scoped test |
| TGI-2-AC6 | passed | Code tree `fd845f451965ee67c7fbad06786074af0bcdafe9`; baseline `75d8d899b1b` | Linux; Python 3.11.13; four workers; UTC | `test_tgi_2_response_id_unique_across_turns` | [Order-1 evidence](order-1-verification/SUMMARY.md); 975 passed, zero failures or skips | No skipped scoped test |
| TGI-2-AC7 | passed | Code tree `fd845f451965ee67c7fbad06786074af0bcdafe9`; baseline `75d8d899b1b` | Linux; Python 3.11.13; four workers; UTC | `test_tgi_2_generation_delivery_serializes_retirement` | [Order-1 evidence](order-1-verification/SUMMARY.md); 975 passed, zero failures or skips | No skipped scoped test; order-2 integration remains separate |

Implementation result (2026-10-15): all scoped acceptance criteria pass.
The [order-1 evidence](order-1-verification/SUMMARY.md) records the tested
code tree, commands, baseline, fixture repair, and deferred integration.
The pass-13 fixes received implementation tests; no further spec review ran.

## Rollout and recovery

Not applicable. The change adds in-process agent state and a lock. It
changes no deployment, configuration, or durable data; response IDs are not
persisted. A revert of the code commits restores the earlier behavior.

## Open decisions

None blocks TRL approval: the lifecycle behavior is fully specified.

1. Liveness precondition at CLI shutdown ("Delivery and retirement"): the
   TGP review must state how TGP-1 meets the precondition, including the
   guarded argument-delta callback's `call_from_thread` wait
   (`cli.py:12577-12583`). This item blocks TGP approval, not TRL
   approval. Owner: TGP. The completion plan records the gate as row FU-8.

## Change control

After a behavior change, follow `docs/spec-template.md`, "Change control",
for `Status`, `Implementation`, `Acceptance`, and evidence. The dependency
table below owns lifecycle invalidation; TGI's table owns schema and
producer invalidation. No lifecycle definition remains in TGI.

| Dependent spec | Lifecycle dependency |
|---|---|
| TGI | Response state, serialized identity delivery, and guarded argument-delta delivery used by TGI-3/4 |
| TGP | Response IDs and producer delivery ordering |
| TRB | State, close helpers, and delivery-before-retirement ordering |
| TRF | Begin, close, end, and bar methods |

A change to a listed dependency returns that spec to DRAFT.

## Test file layout

```python
# tests/agent/test_tool_response_identity_lifecycle.py
class TestResponseIdentity: ...   # 6 tests (historical issue TGI-2)
```

Tests use scripted clients, recording callbacks, threads, and Events.
The five pre-split TGI-2 test requirements move here; TGI's test file
keeps no lifecycle tests. These files remain unimplemented.
TRB owns the CLI regression described in the verification procedure.
