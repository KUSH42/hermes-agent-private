# Agent — Tool response identity lifecycle spec (TRL)

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-15 (split from TGI after review pass 7)
**Branch base:** `dev` at `fe443235839`
**Addresses:** TGI-2; completion plan gap P2, response state and delivery ordering
**Test file:** `tests/agent/test_tool_response_identity_lifecycle.py`
**Estimated tests:** 6
**Depends on:** `spec_tool_generation_identity_contract.md`, TGI-1 schema and response outcomes
**Related specs:** TGI-3/4 in `spec_tool_generation_identity_contract.md`; `spec_tool_generation_identity_projection.md` (TGP); `spec_tool_response_boundaries.md` (TRB); `spec_tool_response_close_failures.md` (TRF)
**Plan owner:** `specs/tool-placement-completion-plan.md`, "Spec outlines and dependencies", row "Response identity lifecycle"
**Recommended profile:** H; E if recovery semantics remain disputed. Implementation order 1, together with TGI.

Review log: inherits the TGI-2 review history through TGI pass 7; the split
is not a new review allowance. TGI pass 7 (2026-10-15) found 1 HIGH here,
0 MEDIUM, and 0 LOW. The HIGH is applied: serialize identity delivery and
retirement with a reentrant response lock. No finding is rejected. The
split and fix have not had a fresh review. Three passes remain before the
original 10-pass limit. Do not start another pass without a user request.

## Summary

This spec owns response state, response ID allocation, begin/close/end/bar
methods, and ordering between generation delivery and retirement. TGI owns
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
the mid-tool-call retry after text was delivered (lines 1782-1830), and the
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
   `_bar_tool_workers`, and identity generation delivery acquire it when
   it is not `None`. TGI-3 applies this spec's "Delivery and retirement"
   contract. Reentrancy lets a declaring generation callback call a
   lifecycle method on the same thread, as TGI-3's guard fixture requires.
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
   with TRF, `StreamDeliveryError`, TRF row 2) raised by that call, store it in a new
   `result["begin_error"]`, and return without a provider request. After the
   join loop and before `if result["error"] is not None:` (line 2065), raise
   `InterruptedError("tool response begin failed")` from
   `result["begin_error"]` when it is set. The streaming call runs inside the
   attempt-loop `try` (`agent/conversation_loop.py:1010`), so its
   `except InterruptedError` (`agent/conversation_loop.py:1719`) ends the
   attempt as interrupted. Every producer in this function passes
   `response_id=response_holder["id"]` to `_fire_tool_gen_started` (TGI-3).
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
   events that it checks after that point, because no response is open.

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
  generation events.
- The delivery guard and the declaring generation callback run in one
  response-lock critical section. "Delivery and retirement" below owns
  the ordering guarantee; TRB-2's last-closed-response field is only a
  defensive check. A turn-start reset cannot make a retired producer valid.
- `_tool_response_lock` serializes begin, close, end, bar, and identity
  generation delivery. TRB's display notification runs inside
  `_close_tool_response_locked` while the lock is held. Close notifications
  therefore follow state changes and completed generation deliveries.
- A producer captures its response ID once (step 4); it never reads
  `agent._tool_response_id` when a generation fires.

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

This rule covers the pass-7 failure at the former contract line 399. An R1
generation cannot pass the guard, pause, and then mutate the CLI after R1
closes and R2 starts. Retirement either runs before the guarded delivery,
which drops R1, or waits until that delivery finishes. The rule does not
compare response IDs by order or retain a set of historical IDs.

### Behavior table

The table describes competing threads for one initialized agent.

| First operation under the response lock | Competing operation | Result |
|---|---|---|
| Admitted R1 generation callback | Close, bar, or end R1 | Callback returns before the competing operation changes state |
| Close, bar, or end R1 | R1 generation delivery | Guard drops the event before consumer side effects |
| Begin R2 | Delayed R1 generation delivery | Response-ID mismatch drops R1 |
| R1 callback reenters begin on its own thread | Next R1 generation | Reentrant begin succeeds; the next R1 generation is dropped |

### Acceptance criteria

- Precondition: an agent built with `init_agent` with a stream consumer set;
  `run_agent.AIAgent._create_request_openai_client` patched to return a
  scripted client, as `tests/run_agent/test_streaming.py:65` does. The
  scripted client's first streaming request raises
  `openai.InternalServerError` before any chunk (not transient for the
  helper, lines 1878-1880); its second request streams a tool call; its
  third request returns text only. The scripted client's `create` records
  `agent._tool_response_id` on each call. Action: run one turn through
  `AIAgent.run_conversation`. Result: the three recorded IDs differ; every
  start of the turn carries the second. Failure: repeated IDs, or a start
  that carries another ID. Verification: unit test with the recording
  client and a recording start callback.
- Precondition: `agent._begin_tool_response()` returned R1; a stub chat
  stream delivers a tool-call-only chunk with a name, then raises
  `httpx.ConnectError`, then succeeds on the helper's retry
  (`HERMES_STREAM_RETRIES=2`). Action: run `interruptible_streaming_api_call`
  with a declaring generation callback. Result: the first generation
  carries R1, the re-streamed generation carries R2 ≠ R1, and
  `agent._tool_response_id == R2` afterward. Failure: equal IDs.
  Verification: unit test.
- Precondition: an agent mid-turn with an open response. Action: let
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
  succeeds. Verification: unit test.
- Precondition: an agent built with `AIAgent.__new__` as in
  `tests/agent/test_wave5_callbacks_port.py:25-42`. Action: run
  `interruptible_streaming_api_call` with a stub stream. Result: no
  `AttributeError`; generations carry no identity. Failure: an
  `AttributeError`, or a generation callback that receives `identity`.
  Verification: the existing tests in that file pass unchanged
  (Verification procedure).
- Precondition: an agent built with `init_agent` and an open response.
  Action: call `agent._close_tool_response("unknown")`. Result: `ValueError`;
  `_tool_response_open` stays True. Failure: no exception, or a closed
  response. Verification: `test_tgi_2_turn_exit_closes_open_response_on_every_exit`.
- Precondition: an agent built with `init_agent` whose first turn ended
  (`_tool_response_barrier` is True). Action: run a second turn through
  `AIAgent.run_conversation` with a scripted text-only response. Result: the
  second turn's agent-thread begin sets `_tool_response_barrier` to False and
  allocates `resp-2` after `resp-1`. Failure: the barrier stays True, or the
  ID repeats. Verification: `test_tgi_2_response_id_unique_across_turns`.

- Precondition: an initialized agent with R1 open; a declaring generation
  callback pauses on a `threading.Event` after entry. A second thread
  requests turn exit while the callback is paused. Action: release the
  callback, finish turn exit, begin R2, and deliver its generation. Result:
  the recorded order is R1 callback return, R1 close, R2 begin, R2 generation.
  Then deliver another R1 generation: no callback occurs. Failure: retirement
  overtakes delivery, a deadlock, or the stale generation reaches the
  consumer. Verification: `test_tgi_2_generation_delivery_serializes_retirement`.
  Synchronize the competing lock acquisition with an Event in a recording
  wrapper around the real RLock; do not use sleeps to arrange the race.
  Use bounded Event waits only to fail a hung test. The TRB-2 regression
  named below checks the same failure through real CLI bookkeeping.

### Tests (6)

- `test_tgi_2_each_request_attempt_gets_new_response_id` — first acceptance
  fixture. Why: a request retry is a new response; P2 retry case.
- `test_tgi_2_turn_exit_closes_open_response_on_every_exit` — third
  acceptance fixture, parameterized over the three exits; also asserts that
  an unknown outcome raises `ValueError`. Why: a late worker event after the
  turn must not find or open a response.
- `test_tgi_2_stream_helper_retry_gets_new_response_id` — second acceptance
  fixture. Why: P2 retry-inside-response case; slots restart at 0.
- `test_tgi_2_response_id_unique_across_turns` — two turns on one agent give
  `resp-1` and `resp-2`, and the second turn's agent-thread begin clears the
  barrier. Why: a later turn must not match an earlier turn.
- `test_tgi_2_agent_without_requests_has_no_response_id` — a new agent, and
  an `AIAgent.__new__` agent, have `_tool_response_id is None`. Why: TGI-3
  and TGI-4 must not invent an ID.
- `test_tgi_2_generation_delivery_serializes_retirement` — the final
  acceptance fixture. Why: an old response must never reach a consumer after
  a later response starts, even when a worker pauses after guard admission.

---

## Implementation order

Approve TGI and TRL before implementing their shared order-1 work.

1. Implement TGI-1's schema and response outcomes.
2. Implement this spec's TGI-2 state, lifecycle, and serialization contract.
3. Implement TGI-3 and TGI-4 against that state; the TGI-3 critical section
   must land with identity delivery, before any consumer declares `identity`.
4. Verify the six lifecycle tests and TGI's producer regressions. TGP, TRB,
   and TRF remain order 2; their later review uses the implemented producers.

Implementation requires an explicit user request after approval.

## Verification procedure

This review task writes no implementation or tests and runs no runtime checks.
For a later authorized implementation, use the following procedure.

1. Run the regression baseline owned by TGI's "Verification procedure",
   step 1, before code changes.
2. Run each of this spec's six tests with pytest single-test syntax.
3. Run the regression set again and report new failures, existing failures,
   and skips separately.
4. After TGP and TRB are implemented, run TRB-2's
   `test_trb_2_generation_of_closed_response_is_dropped`, including its
   delayed-generation cases across multiple closes and a new turn.
   Lifecycle acceptance remains unverified for that consumer integration
   until the named regression runs; approval alone supplies no evidence.

## Change control

A behavior change returns this spec to DRAFT and its acceptance to unverified.
The dependency table below owns lifecycle invalidation; TGI's table owns
schema and producer invalidation. No lifecycle definition remains in TGI.

| Dependent spec | Lifecycle dependency |
|---|---|
| TGI | Response state and serialized identity delivery used by TGI-3/4 |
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
