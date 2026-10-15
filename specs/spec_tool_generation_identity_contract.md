# Agent — Tool generation identity contract spec

**Status:** DRAFT
**Implementation:** not started <!-- not started | partial | complete -->
**Acceptance:** unverified <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-15
**Branch base:** `feat/textual-migration`
**Addresses:** TGI-1..TGI-4; completion plan gaps P1 and P2 (vocabulary and producer side only)
**Test file:** `tests/agent/test_tool_call_identity.py`
**Estimated tests:** 20
**Related specs:** `spec_tool_generation_identity_projection.md` (TGP, consumer), `spec_tool_response_boundaries.md` (TRB, consumer), `spec_tool_response_close_failures.md` (TRF, close-delivery failures), `spec_tool_generation_pairing.md` (GPR), `spec_tool_blocked_slot_identity.md` (SLI), `spec_tool_mount_order.md` (ORD)
**Plan owner:** `specs/tool-placement-completion-plan.md`, "Spec outlines and dependencies", row "Identity contract"
**Recommended profile:** H; E if identity or recovery semantics remain disputed. The plan's "Recommended implementation order and model guidance" (order 1) owns the profile's model and reasoning effort. The profile approves nothing.

Review log: pass 1 (2026-10-15, reviewed with TGP and TRB) found 1 HIGH,
14 MEDIUM, 5 LOW across the three specs; all applied; none rejected.
Pass 2 (2026-10-15) found 2 HIGH, 12 MEDIUM, 6 LOW across the three specs;
all applied; none rejected. Finding 12 (GPR status) was resolved by the
user's decision of 2026-10-15 (option A); TGP and TRB record it.
Pass 3 (2026-10-15) found 3 HIGH, 6 MEDIUM, 5 LOW across the three specs;
all applied; none rejected.
Pass 4 (2026-10-15) found 4 HIGH, 5 MEDIUM, 1 LOW across the three specs;
all applied; none rejected.
Pass 5 (2026-10-15) found 2 HIGH, 10 MEDIUM, 6 LOW across TGI, TGP, TRB, and
TRF; all applied except part of finding 15 (rejected: `_declares_attempt` is
at `agent/tool_executor.py:56`, as cited).
Pass 6 (2026-10-15, TGI alone) found 2 HIGH, 7 MEDIUM, 6 LOW; all applied;
none rejected. By the user's 2026-10-15 instruction, no further review pass
starts.

---

## Summary

The display pairs a tool call's generation panel with its start by tool name
and slot index. SLI, "Pairing guarantee and limits," records that this
inference fails when a preview event is missing or the provider changes the
final call order. GPR-2, "Residual gaps," records that pending generations of
a rejected response can pair with a later response. This spec defines one
identity for a provider response and for a call inside it. The agent produces
the identity and offers it to display callbacks. Consumers that do not
declare the new keyword see no change. This spec changes no consumer; TGP and
TRB make the CLI use the identity.

### Vocabulary (owner: this spec)

Dependent specs use these terms and do not redefine them.

- **Response:** one provider request attempt. Two producers start one: each
  request of the conversation loop's attempt loop (TGI-2 step 3), and each
  retry inside the streaming helper (TGI-2 step 4).
- **Response ID:** an opaque string that the agent assigns to a response.
- **Slot:** the generation index that the agent already passes as `idx` to
  `tool_gen_callback`. A slot is unique only inside one response.
- **Provider call ID:** the tool-call identifier that the provider stream
  reports for a call. An empty or whitespace-only value means "absent."
- **Call identity:** the pair (response ID, provider call ID).
- **Identified generation:** a generation whose provider call ID is present.
- **Match decision:** the result of TGI-1's matching function: `matched`,
  `none`, or `unresolved`.
- **Open response:** a response whose ID `_begin_tool_response` allocated and
  that no close (`_close_tool_response_locked`, reached from
  `_close_tool_response`, `_begin_tool_response`, or `_end_tool_turn`) has
  closed.
- **Response outcome:** the reason a response closed: `"executed"`,
  `"rejected"`, `"no_tools"`, or `"abandoned"`. The module-level `frozenset`
  `RESPONSE_OUTCOMES` in `agent/tool_call_identity.py` defines them once.

### Rule ownership and concept citations

No concept clause owns adoption correctness. GPR-3 owns generation selection
(`select_generation_candidate`); this spec owns the identity rule that TGP adds
in front of it: a start must not adopt a generation that belongs to another
call identity.

- `docs/concept.md` UX guarantee 8 (Placement stability, line 244): related,
  not owning. A wrong adoption leaves panels in place but shows one call's
  output in another call's panel.
- `docs/concept.md` §"PHASE transition model" (line 782): this spec adds no
  PHASE value or edge. It changes only which GENERATED view a start selects.
- `docs/concept.md` changelog v3.6.1: exact `gen_index` preference stays. An
  identity decision produces an exact index or no index; TGP owns that use.

### Scope

In scope: the identity schema, the matching rule, response ID allocation,
the threading rules of the producers, and the producer side of the
generation, start, and blocked callbacks.

Not in scope:

- CLI, ingress, and rendering-service use of the identity (TGP).
- The response-closed notification and its emission points after a response
  is received (TRB). This spec owns the open/closed state, the barrier, and
  the `"abandoned"` closes in TGI-2; TRB extends `_close_tool_response`.
- Argument-delta routing. Deltas keep the slot as their only key.
- Persisting the identity in the transcript or session database. Cold reload
  uses the ORD mounting anchors, which this spec does not change.
- Codex Responses and non-streaming paths emit no generation events today.
  Their starts still carry an identity; TGI-1 then decides `none` or
  `unresolved` with no candidate, which selects nothing.
- Gateway and Ink consumers. They do not declare the keyword and stay
  unchanged.

### Known limits (open, not accepted)

Each case below leaves the generation or the start without a provider call ID.
TGI-1 then returns `unresolved`, and TGP falls back to GPR name/slot inference
inside the same response. TGI-1 still prevents that fallback from taking an
identified generation. P1 stays open for these cases:

1. The stream sends no provider call ID.
2. The Chat Completions stream sends the ID in a later delta than the name.
   Generation fires when the name arrives
   (`agent/chat_completion_helpers.py:1538-1541`), so it carries
   `call_id=None` although the final call has an ID.
3. The final call has an empty ID. The deterministic fill in
   `build_assistant_message` (`agent/chat_completion_helpers.py:667`) writes
   only the persisted message dictionary; the executor's `tc.id` stays empty,
   so the start's `call_id` normalizes to `None`.

Closing these limits would need the generation slot to survive response
normalization, or a deferred identity update. Chat normalization rebuilds
each call as a new `ToolCall` (`agent/transports/chat_completions.py:579-586`):
`id` and `extra_content` carry over (`:578`, `:581`), but any other attribute
added to the streamed call object is lost unless it travels in
`provider_data` (plan row FU-1). The user must decide
whether to accept these limits or to request a follow-up spec. This spec
does not decide it. The completion plan's row FU-1 ("Follow-up specs from
drafting") holds the follow-up outline.

---

## TGI-1 — No shared identity schema or matching rule exists

### Problem

The CLI keys pending generations by tool name and slot
(`cli.py:3061`, `cli.py:12573`). The shared selector
`select_generation_candidate` (`hermes_cli/tui/services/tools.py:334-375`)
keys by slot and name. Neither key separates two responses or two same-name
calls whose preview arrived out of order. No module defines a call identity.

### Fix

Create `agent/tool_call_identity.py`. It is the single owner of the schema,
the provider call ID canonical form, the matching rule, and the
keyword-declaration test. It imports nothing from `hermes_cli`.

```python
import logging
from dataclasses import dataclass
from typing import Literal, Mapping, Optional

@dataclass(frozen=True)
class ToolCallIdentity:
    response_id: str
    call_id: Optional[str]

def normalize_call_id(value) -> Optional[str]:
    """Canonical form: a non-empty stripped str, else None."""

@dataclass(frozen=True)
class GenerationMatch:
    decision: Literal["matched", "none", "unresolved"]
    slot: Optional[int] = None
    fallback_slots: frozenset = frozenset()

def match_generation(candidates: Mapping[int, ToolCallIdentity],
                     target: ToolCallIdentity) -> GenerationMatch: ...

def declares_keyword_only(callback, name: str, *,
                          log: Optional[logging.Logger] = None) -> bool: ...

RESPONSE_OUTCOMES = frozenset({"executed", "rejected", "no_tools", "abandoned"})
```

`normalize_call_id` returns `value.strip()` when `value` is a `str` and the
result is not empty. It returns `None` for every other input. Every identity
producer and consumer calls it; no identity production or matching code
strips or compares raw call IDs. Existing code outside identity is
unchanged, for example the ID handling in `build_assistant_message`
(`agent/chat_completion_helpers.py:660-668`) and the Ollama slot logic that
compares raw `delta_id` (lines 1475, 1484).

`match_generation` does not mutate its inputs; its only side effect is the
warning in rule 3. `candidates` maps
a pending slot to the identity recorded at generation. Apply the rules in
order:

1. Keep only candidates whose `response_id` equals `target.response_id`.
2. If `target.call_id` is `None`, return `unresolved` with
   `fallback_slots` = every kept slot whose `call_id` is `None`.
3. If exactly one kept candidate has `call_id == target.call_id`, return
   `matched` with that slot. If more than one has it, return `none` and log
   one warning that names all duplicate slots; a duplicate provider ID is a
   producer defect, and no guess is safe.
4. If no kept candidate has `call_id is None`, return `none`.
5. Otherwise return `unresolved` with `fallback_slots` = every kept slot whose
   `call_id` is `None`.

`fallback_slots` never contains an identified generation. A consumer that
falls back must restrict its search to `fallback_slots`.

`declares_keyword_only(callback, name)` returns True only when
`inspect.signature(callback)` has a parameter with that exact name and kind
`KEYWORD_ONLY`. A `**kwargs` parameter does not count. If `inspect.signature`
raises `ValueError` or `TypeError`, log at debug level with `exc_info=True`
on `log` (default: the module logger of `agent/tool_call_identity.py`) and
return False. This is the rule that `_declares_attempt`
(`agent/tool_executor.py:56-66`) applies today. Change `_declares_attempt` to
`return declares_keyword_only(callback, "attempt", log=logger)`, where
`logger` is `agent/tool_executor.py`'s module logger (line 53), so the
debug record stays on `agent.tool_executor`, where
`tests/agent/test_tool_executor_attempt_token.py:38` expects it. The rule
has one owner. Keep the name `_declares_attempt` for its existing callers.

### Behavior table

| Kept candidates (slot: call ID) | Target call ID | Decision | slot | fallback_slots |
|---|---|---|---|---|
| 0: `a`, 1: `b` | `b` | matched | 1 | — |
| 0: `a`, 1: `b` | `c` | none | — | — |
| 0: `a`, 1: None | `c` | unresolved | — | {1} |
| 0: None, 1: None | None | unresolved | — | {0, 1} |
| 0: `a`, 1: None | None | unresolved | — | {1} |
| 0: `a`, 1: `a` | `a` | none (warning) | — | — |
| (none kept: other response) | `a` | none | — | — |

### Acceptance criteria

- Precondition: the module exists. Action: call `match_generation` with each
  behavior-table row. Result: the returned `GenerationMatch` equals the row,
  and `candidates` is unchanged. Failure: any field differs or the mapping
  changes. Verification: unit tests in the test file.
- Precondition: `agent/tool_executor.py` delegates. Action: run the
  regression files in "Verification procedure." Result: no new failure
  against the baseline. Failure: any test that passed in the baseline fails.
  Verification: targeted pytest run; record the command and counts in the
  implementation note.

### Tests (7)

- `test_tgi_1_match_by_provider_call_id_ignores_slot_order` — row 1 and the
  reordered case `0: b, 1: a`. Why: P1 reordered final calls must keep their
  own panels.
- `test_tgi_1_identified_mismatch_returns_none` — row 2. Why: a call without a
  preview must not take another call's panel.
- `test_tgi_1_unresolved_excludes_identified_generations` — rows 3, 4,
  and 5.
  Why: a fallback must never take a panel that belongs to a known call.
- `test_tgi_1_other_response_candidates_are_ignored` — last row (row 7). Why: P2,
  a later response must not adopt an earlier generation.
- `test_tgi_1_duplicate_provider_id_returns_none_and_warns` — row 6 and a
  three-duplicate case with `caplog`; the warning names every slot. Why: a
  producer defect must be visible and must not guess.
- `test_tgi_1_normalize_call_id_canonical_form` — `None`, `""`, `"  "`, `5`,
  and `" x "` map to `None`, `None`, `None`, `None`, `"x"`. Why: one
  canonical form prevents false mismatches.
- `test_tgi_1_declares_keyword_only_matches_attempt_rule` — keyword-only,
  positional, `**kwargs`, and an uninspectable builtin. Why: the existing
  attempt rule and the new identity rule must stay one rule.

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
   `agent._tool_response_lock = threading.Lock()`. The class-level defaults
   keep `__new__` fixtures working; code reads the attributes directly.
2. **Methods** in `run_agent.py`, next to `_fire_tool_gen_started`
   (line 3162). `_tool_response_lock` is a plain `threading.Lock`; only
   `_close_tool_response`, `_begin_tool_response`, `_end_tool_turn`, and
   `_bar_tool_workers` acquire it (when it is not `None`), and they never
   call one another while holding it:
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

The ID is unique for the life of one `AIAgent`. It is not unique across
processes or sessions, and no consumer may persist it. A consumer must treat
it as opaque and compare it only for equality.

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
- The delivery guard (TGI-3) is a best-effort check: it reads the state
  without the lock, because the callback it then calls can itself call
  `_begin_tool_response`. A generation that passes the guard just before
  `_bar_tool_workers` or `_end_tool_turn` can reach the consumer after the
  close. The consumer-side cover is TRB-2, which drops generations of the
  last closed response (`_last_closed_response_id`).
- `_tool_response_lock` serializes begin, close, end, and bar. TRB's
  display notification runs inside `_close_tool_response_locked` while the
  lock is held, so the order of close notifications matches the order of
  state changes.
- A producer captures its response ID once (step 4); it never reads
  `agent._tool_response_id` when a generation fires.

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

### Tests (5)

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

---

## TGI-3 — Generation callbacks receive no provider call ID

### Problem

`AIAgent._fire_tool_gen_started(idx, tool_name)` (`run_agent.py:3162-3175`)
calls `tool_gen_callback(idx, tool_name)`. The three producers know the
provider call ID but drop it:

- Chat Completions stream: `entry["id"]` (`agent/chat_completion_helpers.py:1493-1501`)
  when the name arrives and the agent fires generation (line 1541).
- Anthropic stream: `block.id` of the `tool_use` block (lines 1673-1681 fire
  with `_ant_idx` and `tool_name` only).
- Bedrock stream: `current_tool["toolUseId"]` (`agent/bedrock_adapter.py:778`)
  is set before `on_tool_start(current_tool["name"])` (line 783), which
  passes the name only. The helper's `_on_tool(name)`
  (`agent/chat_completion_helpers.py:1273-1277`) fires generation.

### Fix

1. Change the signature to `_fire_tool_gen_started(self, idx: int,
   tool_name: str, call_id=None, response_id=None)`.
   - If `response_id` is `None` or the callback does not declare
     `identity` (`declares_keyword_only(cb, "identity")`), call
     `cb(idx, tool_name)` exactly as today.
   - Otherwise apply the delivery guard: if
     `response_id != self._tool_response_id`, or
     `self._tool_response_open` is False, or `self._tool_response_barrier` is
     True, or `self._interrupt_requested` is True, log at debug level and do not call the callback. This drops late
     events from an abandoned worker, including after the turn ends
     (TGI-2 step 6).
   - Otherwise call `cb(idx, tool_name, identity=ToolCallIdentity(
     response_id, normalize_call_id(call_id)))`.
   Keep the existing exception handling through `_stream_callback_failed`.
2. Chat Completions: pass `call_id=entry["id"]` and
   `response_id=response_holder["id"]` at line 1541.
3. Anthropic: pass `call_id=getattr(block, "id", None)` and
   `response_id=response_holder["id"]` at line 1681.
4. Bedrock: in `stream_converse_with_callbacks`, call
   `on_tool_start(current_tool["name"],
   tool_use_id=current_tool["toolUseId"])` only when
   `declares_keyword_only(on_tool_start, "tool_use_id")` is True; otherwise
   keep `on_tool_start(current_tool["name"])`. Change the helper's `_on_tool`
   to `_on_tool(name, *, tool_use_id=None)` and pass `call_id=tool_use_id`
   and `response_id=response_holder["id"]`. Existing adapter tests that pass
   a one-argument callback stay valid.
5. Do not change `_fire_tool_gen_args_delta`. Deltas carry no identity.

The final call ID must equal the streamed ID for identity matching to work.
Code facts: the chat stream builds each final call with `id=tc["id"]`
(`agent/chat_completion_helpers.py:1587`); chat normalization keeps `id=tc.id`
(`agent/transports/chat_completions.py:581`); Anthropic normalization uses
`id=block.id` (`agent/transports/anthropic.py:112`); Bedrock uses
`id=current_tool["toolUseId"]` (`agent/bedrock_adapter.py:814`). Cases without
an ID are listed under "Known limits."

### Acceptance criteria

- Precondition: `agent._begin_tool_response()` returned R; a stub stream for
  each of the three producers emits two calls with the same name and
  provider IDs `id-a` (slot 0) and `id-b` (slot 1). Action: run the producer
  through `interruptible_streaming_api_call`
  with a callback that declares `identity`. Result: the callback receives
  `(0, name, identity=(R, "id-a"))` and `(1, name, identity=(R, "id-b"))`,
  where R is the current response ID; the final calls carry the same IDs.
  Failure: a missing, swapped, or different ID. Verification: unit tests.
- Precondition: the same stubs with a callback `cb(idx, name)`. Action: the
  same run. Result: the callback receives two positional arguments and no
  keyword. Failure: `TypeError` or an extra argument. Verification: unit test.
- Precondition: `agent._begin_tool_response()` returned R; a stub chat
  stream whose single chunk carries two tool-call deltas with names (slots 0
  and 1), so the stream loop's interrupt check (lines 1424-1425) cannot run
  between them; a declaring generation callback that calls
  `agent.interrupt()` when it receives slot 0. Action: run
  `interruptible_streaming_api_call`. Result: the callback receives slot 0
  only. Repeat with a callback that calls `agent._begin_tool_response()` (a
  newer response) instead of interrupting, with one that calls
  `agent._end_tool_turn()`, and with one that calls
  `agent._bar_tool_workers()` and then `agent.clear_interrupt()`: again only
  slot 0 arrives. Failure: a slot-1
  callback call. Verification: unit test.

### Tests (5)

- `test_tgi_3_chat_stream_generation_carries_provider_call_id` — chat stub;
  also asserts final `tool_calls[i].id` equals the generation ID. Why: the
  match key must be the same value at generation and start.
- `test_tgi_3_anthropic_stream_generation_carries_block_id` — Anthropic stub;
  same assertion against the normalized final call. Why: same reason.
- `test_tgi_3_bedrock_stream_generation_carries_tool_use_id` — Bedrock stub;
  same assertion. Why: same reason.
- `test_tgi_3_legacy_generation_callback_receives_no_identity` — chat stub with
  a two-parameter callback. Why: the gateway and existing tests must not
  break.
- `test_tgi_3_stale_or_interrupted_generation_is_not_delivered` — third
  acceptance fixture. Why: a late worker event must not open a panel for a
  retired response.

---

## TGI-4 — Start and blocked callbacks receive no response identity

### Problem

The executor calls `tool_start_callback(tc.id, name, args, attempt=...)`
through `_invoke_tool_callback` (`agent/tool_executor.py:69-74`; call sites at
lines 231 and 705). `_notify_tool_blocked` (lines 77-88) calls
`tool_blocked_callback(tool_call_id, function_name, function_args)`. Neither
tells the consumer which response the call belongs to.

### Fix

1. Extend `_invoke_tool_callback(callback, *args, attempt, identity=None)`.
   Build the keyword dictionary from `attempt` (existing rule) and from
   `identity` when `identity` is not `None` and
   `declares_keyword_only(callback, "identity")` is True. Make one call.
2. At the two start sites, pass
   `identity=_call_identity(agent, tc.id)` (concurrent) and
   `identity=_call_identity(agent, tool_call.id)` (sequential).
   `_call_identity(agent, raw_id)` is a module-level helper in
   `agent/tool_executor.py`. It returns `None` when
   `agent._tool_response_id` is `None`; otherwise it returns
   `ToolCallIdentity(agent._tool_response_id, normalize_call_id(raw_id))`.
3. Extend `_notify_tool_blocked(agent, tool_call_id, function_name,
   function_args)`: compute `_call_identity(agent, tool_call_id)` and pass
   `identity=` only when it is not `None` and the callback declares it.
   Keep the existing failure handling.
4. Do not pass `identity` from the user-retry start path
   (`agent/agent_runtime_helpers.py:1535-1548`). A user retry is not a
   generated call; GPR-2 keeps the retry out of generation pairing.
5. Do not pass `identity` to `tool_complete_callback`. Completion keys by
   `tool_call_id` and `attempt` already.

The concurrent executor fires every start and blocked notification in its
disposition loop, before the workers run (SLI-1). The sequential executor
fires them in its loop. Both run on the agent thread after the stream worker
returned, so `agent._tool_response_id` names the response that produced the
batch (TGI-2, "Threading rules").

### Behavior table

| Callback | Declares `identity` | `_tool_response_id` | Call |
|---|---|---|---|
| start | yes | `resp-3` | `cb(id, name, args, attempt=t, identity=(resp-3, id))` |
| start | no | `resp-3` | `cb(id, name, args, attempt=t)` (unchanged) |
| start | yes | `None` | `cb(id, name, args, attempt=t)` |
| blocked | yes | `resp-3` | `cb(id, name, args, identity=(resp-3, id))` |
| retry start | yes | `resp-3` | `cb(id, name, args, attempt=t)` |

### Acceptance criteria

- Precondition: an agent whose mock client returns two same-name calls; a
  plugin blocks the first. Callbacks declare `identity`. Action: run one turn
  through `run_conversation` on both executor paths. Result: the blocked
  callback receives the first call's identity, and the start callback
  receives the second call's identity; both carry the same response ID.
  Failure: a missing identity, a swapped call ID, or two response IDs.
  Verification: unit test parameterized over both executors.

### Tests (3)

- `test_tgi_4_start_and_blocked_carry_same_response_identity` — the
  acceptance fixture, parameterized over both executors. Why: SLI's blocked
  call and the surviving call must be told apart by identity, not by order.
- `test_tgi_4_legacy_start_and_blocked_callbacks_unchanged` — callbacks
  without the keyword receive the existing arguments (behavior-table row 2),
  and a declaring callback receives no `identity` while
  `_tool_response_id` is `None` (row 3). Why: the gateway API
  server registers `tool_start_callback` (`gateway/platforms/api_server.py`)
  and must not break.
- `test_tgi_4_user_retry_start_carries_no_identity` — a retry through the
  retry helper with a declaring callback receives no `identity`. Why: a
  retry must never pair with a streamed generation.

---

## Implementation order

1. TGI-1 first — every other issue imports the schema and the keyword rule.
2. TGI-2 second — TGI-3 and TGI-4 read the response ID.
3. TGI-3 and TGI-4 in either order — independent producers.

No consumer declares `identity` after this spec. The new fields stay inert
until TGP is implemented. Implementation of this spec requires the user's
explicit request after approval.

---

## Verification procedure

1. Before any change, run a baseline of these files under `tests/agent/`:
   `test_tool_executor_attempt_token.py`, `test_tool_blocked_callback.py`,
   `test_wave5_callbacks_port.py`, `test_tool_gen_args_delta.py`, and
   `test_bedrock_adapter.py`; and under `tests/run_agent/`:
   `test_streaming.py`, `test_stream_interrupt_retry.py`,
   `test_stream_drop_logging.py`, `test_run_agent.py`,
   `test_repair_tool_call_name.py`, and
   `test_empty_response_recovery_persistence.py`.
2. Run the 20 tests in the test file with the single-test syntax for each
   new or changed test.
3. Run the step-1 files again. No new failure against the baseline is
   allowed. Report skips and pre-existing failures separately.

---

## Change control

If an `APPROVED` spec changes behavior, set `Status` back to `DRAFT`, name the
changed issue IDs, and mark their evidence unverified. Editorial fixes do not
reset approval. `Acceptance` stays `unverified` until evidence exists; do not
infer it from `IMPLEMENTED`.

Dependency map (owner: this section; TGP, TRB, and TRF cite it). A change to
a listed TGI part returns the dependent spec to `DRAFT`:

| Dependent spec | TGI parts it depends on |
|---|---|
| TGP | Vocabulary, TGI-1, TGI-2, TGI-3, TGI-4 |
| TRB | Vocabulary, TGI-1, TGI-2, TGI-3, TGI-4 |
| TRF | TGI-2 |

---

## Test file layout

```python
# tests/agent/test_tool_call_identity.py

class TestIdentitySchemaAndMatch: ...      # 7 tests (TGI-1)
class TestResponseIdentity: ...            # 5 tests (TGI-2)
class TestGenerationIdentityEmission: ...  # 5 tests (TGI-3)
class TestStartAndBlockedIdentity: ...     # 3 tests (TGI-4)
# Total: 20 tests
```

All tests use stub streams, mock clients, and recording callbacks. No TUI app
runs.
