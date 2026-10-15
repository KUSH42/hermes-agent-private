# Agent — Tool generation identity contract spec

**Status:** DRAFT
**Implementation:** not started <!-- not started | partial | complete -->
**Acceptance:** unverified <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-15
**Branch base:** `feat/textual-migration`
**Addresses:** TGI-1, TGI-3, TGI-4; TGI-2 moved to TRL; completion plan gaps P1 and P2 (vocabulary and producer side only)
**Test file:** `tests/agent/test_tool_call_identity.py`
**Estimated tests:** 15
**Related specs:** `spec_tool_response_identity_lifecycle.md` (TRL, lifecycle owner); `spec_tool_generation_identity_projection.md` (TGP, consumer), `spec_tool_response_boundaries.md` (TRB, consumer), `spec_tool_response_close_failures.md` (TRF, close-delivery failures), `spec_tool_generation_pairing.md` (GPR), `spec_tool_blocked_slot_identity.md` (SLI), `spec_tool_mount_order.md` (ORD)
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
none rejected.
Pass 7 (2026-10-15, fresh reviewer, TGI alone) found 1 HIGH, 0 MEDIUM,
and 0 LOW. The HIGH concerns delivery across retirement and a turn reset
(former TGI-2 line 399). All findings are applied; none rejected. TGI-2 is
split to `spec_tool_response_identity_lifecycle.md` (TRL), which owns the
reentrant-lock fix and regression. TGI-3 applies that contract. The split
and fix remain unreviewed; both specs stay DRAFT. Three passes remain before
the original 10-pass limit. No additional pass is authorized.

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

### Spec index

This file is the index for the split and the shared contract owner. It
retains schema, matching, and producer payloads. TRL owns response lifecycle
and delivery ordering. The split isolates the cross-thread lifecycle scope;
the pass-7 fix resolves the ordering defect rather than moving an unresolved
choice. Both scopes retain the original review allowance and remain DRAFT.
The "Implementation order" below owns their sequence.

| Scope | Owner | Requirement before implementation |
|---|---|---|
| Vocabulary, schema, matching, producer payloads | This file, TGI-1/3/4 | Approve TGI and TRL; start with TGI-1 |
| Response state, lifecycle, and serialized delivery | [Response identity lifecycle](spec_tool_response_identity_lifecycle.md), TRL (historical TGI-2) | Implement TGI-1 first; implement before TGI-3/4 |
| Consumer projection and response retirement | [Identity projection](spec_tool_generation_identity_projection.md), [response boundaries](spec_tool_response_boundaries.md), [close failures](spec_tool_response_close_failures.md) | Review against implemented TGI and TRL before order 2 |

### Concept recommendation

`docs/concept.md`, UX guarantee 8 and "PHASE transition model", owns fixed
placement and view-state transitions. Those clauses do not define the
agent-to-CLI identity protocol. Response/call vocabulary, lifecycle ownership,
and delivery-before-retirement rules apply across TGI, TRL, TGP, TRB, and
TRF, beyond one implementation change.

Recommend `docs/tool-call-identity-concept.md` for that shared protocol. Its
scope would cover response/call/slot vocabulary, agent and CLI ownership,
missing-ID policy, response lifecycle, and cross-thread delivery invariants.
The current spec owners retain those requirements until an explicitly
approved concept change transfers ownership. Do not copy their definitions
into another document during this review. Creating the concept requires
explicit authorization; no concept document changes here. The missing
concept alone does not block approval. Any unresolved behavior or ownership
still blocks approval under the adopted gate.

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

In scope: the identity schema, the matching rule, and the producer side of
the generation, start, and blocked callbacks. TRL owns response state and
delivery ordering; this spec consumes that contract.

Not in scope:

- CLI, ingress, and rendering-service use of the identity (TGP).
- The response-closed notification and its emission points after a response
  is received (TRB). TRL owns the open/closed state, the barrier, and the `"abandoned"` closes
  in TGI-2; TRB extends `_close_tool_response`.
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

## Response lifecycle dependency (TRL)

`spec_tool_response_identity_lifecycle.md` owns TGI-2, including state,
begin/close/end/bar, threading rules, and serialized identity delivery.
Every TGI-2 citation in this file refers to TRL; the issue ID is retained
from the split. TGI-3 applies TRL's "Delivery and retirement" contract.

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
   - Otherwise acquire the response lock as TRL, "Delivery and retirement",
     requires. Keep the lock through the following guard and callback.
     Apply the delivery guard: if
     `response_id != self._tool_response_id`, or
     `self._tool_response_open` is False, or `self._tool_response_barrier` is
     True, or `self._interrupt_requested` is True, log at debug level and do not call the callback. This drops late
     events from an abandoned worker, including after the turn ends
     (TGI-2 step 6).
   - Otherwise call `cb(idx, tool_name, identity=ToolCallIdentity(
     response_id, normalize_call_id(call_id)))`.
   Release the lock before the existing exception handling through
   `_stream_callback_failed`. TRL owns reentrancy and lock ordering.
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

Approve TGI and TRL before implementing order 1.

1. Implement TGI-1; every other issue imports its schema and keyword rule.
2. Implement TRL (TGI-2); TGI-3 and TGI-4 read its response state.
3. Implement TGI-3 and TGI-4 in either order. TGI-3 uses TRL's serialized
   delivery contract from its first identity-bearing dispatch.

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
2. Run the 15 tests in this spec's file and TRL's six lifecycle tests with
   the single-test syntax for each new or changed test.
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
| TRL | TGI-1 schema and response outcomes |
| TGP | Vocabulary, TGI-1, TGI-3, TGI-4 |
| TRB | Vocabulary, TGI-1, TGI-3, TGI-4 |

---

## Test file layout

```python
# tests/agent/test_tool_call_identity.py

class TestIdentitySchemaAndMatch: ...      # 7 tests (TGI-1)
class TestGenerationIdentityEmission: ...  # 5 tests (TGI-3)
class TestStartAndBlockedIdentity: ...     # 3 tests (TGI-4)
# Total: 15 tests; TRL owns six lifecycle tests in its separate file
```

All tests use stub streams, mock clients, and recording callbacks. No TUI app
runs.
