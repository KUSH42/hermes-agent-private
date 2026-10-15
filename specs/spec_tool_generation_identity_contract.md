# Agent — Tool generation identity contract spec

**Status:** IMPLEMENTED
**Implementation:** complete <!-- not started | partial | complete -->
**Acceptance:** passed <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-15
**Branch base:** `dev`
**Source revision:** `94de3cd1ce0` (citations checked in review pass 13; no `.py` change since `98b4ae43285`)
**Concept owners:** `docs/tool-call-identity-concept.md` IC-V, IC-M, IC-P, IC-D (TGI-3), IC-C; `docs/concept.md` UX guarantee 8 (related, not owning)
**Addresses:** TGI-1, TGI-3, TGI-4; TGI-2 moved to TRL; completion plan gaps P1 and P2 (vocabulary and producer side only); plan row FU-9 (IC-D3 argument-delta guard, TGI-3 step 5)
**Test file:** `tests/agent/test_tool_call_identity.py`
**Estimated tests:** 17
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
(former TGI-2, `fe443235839:specs/spec_tool_generation_identity_contract.md:396-400`).
All findings are applied; none rejected. TGI-2 is
split to `spec_tool_response_identity_lifecycle.md` (TRL), which owns the
reentrant-lock fix and regression. TGI-3 applies that contract.
Pass 8 (2026-10-15, fresh reviewer, TGI with TRL; user-requested loop) found
0 HIGH, 6 MEDIUM, and 6 LOW across both files; TGI holds 4 MEDIUM and 4 LOW.
All are applied; none rejected. The pass confirms the pass-7 fix: retirement
cannot overtake an admitted delivery.
Pass 9 (2026-10-15, fresh reviewer, TGI with TRL) found 0 HIGH, 6 MEDIUM,
and 6 LOW unique findings; TGI holds 5 MEDIUM and 3 LOW. All are applied;
none rejected. The template task, evidence, rollout, and open-decision
sections are added.
Pass 10 (2026-10-15, fresh reviewer, TGI with TRL) found 1 HIGH, 4 MEDIUM,
and 6 LOW; TGI holds 1 MEDIUM and 2 LOW, and finding 1 (HIGH, task cycle)
also covers TGI's task rows. All are applied except the location part of
finding 5 (rejected: a review loop edits only the specs under review, so
the TGP gate is recorded in TRL and the handover, not in TGP or the plan).
After the user allowed plan edits (2026-10-15), plan rows FU-8 and FU-9
record the TGP gate and the argument-delta residual.
The original 10-pass limit is reached. The pass-10 fixes are not
re-reviewed, so both specs stay DRAFT. Further passes need a user request
(at most 5 per request).
Fold (2026-10-15, user request "fold guard into tgi, then up to 5 more
review passes"): TGI-3 step 5 now guards argument deltas (IC-D3, plan row
FU-9), with TGI-3-AC4/AC5 and two tests. TRL's lock and liveness text
names the guarded delta. Passes 11-15 follow.
Pass 11 (2026-10-15, fresh reviewer, TGI with TRL) found 0 HIGH, 2 MEDIUM,
and 6 LOW; TGI holds 1 MEDIUM and 3 LOW. All are applied; none rejected.
TGI-3-AC4 gains part (c), a concurrent delta-serialization check.
Pass 12 (2026-10-15, fresh reviewer, TGI with TRL) found 0 HIGH, 2 MEDIUM,
and 9 LOW; TGI holds 1 MEDIUM and 4 LOW, both specs share 2 LOW, and plan
context holds 1 LOW. All are applied; none rejected.
Pass 13 (2026-10-15, fresh reviewer, TGI with TRL; user request "continue
handover") found 0 HIGH, 2 MEDIUM, and 4 LOW; TGI holds 2 MEDIUM and
1 LOW, TRL holds 2 LOW, and plan context holds 1 LOW. All are applied;
none rejected. TGI-3-AC2's test now covers all three producers, and
"Verification procedure" step 1 adds every `run_conversation(` caller
under `tests/agent/` and `tests/run_agent/` plus the SLI CLI test. The
pass confirms the TGI-3 step 5 guard, TGI-3-AC4/AC5, and TRL's lock,
threading, and liveness text against the source. The user said "do not
start a pass 14" (2026-10-15), so the pass-13 fixes are not re-reviewed;
2 of the 5 requested passes remain unused.
Approval (2026-10-15, user decision "approve"): Status is APPROVED by user
override of the 0 HIGH / 0 MEDIUM gate. No pass met the gate. Passes 11-13
each found 0 HIGH and 2 MEDIUM, and the pass-13 MEDIUM findings concerned
test scope only. The pass-13 fixes remain unreviewed; TGI-T0 and the new
tests verify them during implementation. Approval does not authorize
implementation.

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

This file is the split index and the concrete identity implementation owner. It
retains schema, matching, and producer payloads. TRL owns response lifecycle
and delivery ordering. The split isolates the cross-thread lifecycle scope;
the pass-7 fix resolves the ordering defect rather than moving an unresolved
choice. Both scopes retain the original review allowance. Their headers record
implementation and acceptance separately.
The "Implementation order" below owns their sequence.

| Scope | Owner | Requirement before implementation |
|---|---|---|
| Shared vocabulary and protocol invariants | [Identity concept](../docs/tool-call-identity-concept.md), IC-V through IC-C | Approved shared contract; dependent specs still require approval |
| Schema, matching algorithm, producer payloads | This file, TGI-1/3/4 | Approve TGI and TRL; start with TGI-1 |
| Response state, lifecycle, and serialized delivery | [Response identity lifecycle](spec_tool_response_identity_lifecycle.md), TRL (historical TGI-2) | Implement TGI-1 first; implement before TGI-3/4 |
| Consumer projection and response retirement | [Identity projection](spec_tool_generation_identity_projection.md), [response boundaries](spec_tool_response_boundaries.md), [close failures](spec_tool_response_close_failures.md) | Review against implemented TGI and TRL before order 2 |

### Shared concept owner

`docs/concept.md`, UX guarantee 8 and "PHASE transition model", owns fixed
placement and view-state transitions. Those clauses do not define the
agent-to-CLI identity protocol. Response/call vocabulary, lifecycle ownership,
and delivery-before-retirement rules apply across TGI, TRL, TGP, TRB, and
TRF, beyond one implementation change.

The [shared identity concept](../docs/tool-call-identity-concept.md) is
APPROVED (2026-10-15) at `5be9a33ef48` (v0.1). This spec cites the current
v0.2 at `289cb2a7d26` (IC-D3 argument deltas, user decision; no review
pass, status unchanged) with owner pointers updated at `94de3cd1ce0`. Its
[ownership reconciliation](../docs/tool-call-identity-concept.md#ownership-reconciliation-record)
assigns shared vocabulary, responsibilities, lifecycle, and delivery
invariants to the concept. This spec retains the concrete schema, ordered
matching algorithm, capability detector, producer payloads, and known limits.
The concept's review log owns its review evidence; runtime acceptance remains
unverified. Concept approval resets no review allowance, approves no dependent
spec, and starts no additional spec review. Open behavior and ownership
questions remain subject to the adopted approval gate.

### Vocabulary references

The [identity concept, IC-V](../docs/tool-call-identity-concept.md#ic-v--vocabulary-and-identity-boundaries),
owns shared terms. TGI-1 owns `GenerationMatch` and `RESPONSE_OUTCOMES`.
TRL's TGI-2 Fix steps 1-2 own the concrete open-response state and methods.
Dependent specs cite these owners rather than redefine their terms.

### Rule ownership and concept citations

The identity concept's IC-M and IC-P own shared matching and projection
boundaries. GPR-3 owns `select_generation_candidate`; TGI-1 owns the ordered
identity matcher that TGP uses before that selector.

- `docs/concept.md` UX guarantee 8 (Placement stability, line 244): related,
  not owning. A wrong adoption leaves panels in place but shows one call's
  output in another call's panel.
- `docs/concept.md` §"PHASE transition model" (line 782): this spec adds no
  PHASE value or edge. It changes only which GENERATED view a start selects.
- `docs/concept.md` changelog v3.6.1: exact `gen_index` preference stays. An
  identity decision produces an exact index or no index; TGP owns that use.

### Scope

In scope: the identity schema, the matching rule, the producer side of
the generation, start, and blocked callbacks, and the delivery guard for
argument deltas (TGI-3 step 5). TRL owns response state and delivery
ordering; this spec consumes that contract.

Not in scope:

- CLI, ingress, and rendering-service use of the identity (TGP).
- The response-closed notification and its emission points after a response
  is received (TRB). TRL owns the open/closed state, the barrier, and the
  `"abandoned"` closes in TGI-2; TRB extends `_close_tool_response_locked`
  (TRL, TGI-2 Fix step 2).
- Argument-delta routing. Deltas keep the slot as their only key; TGI-3
  step 5 changes delivery admission only.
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

Argument deltas are not a known limit. IC-D3
(`docs/tool-call-identity-concept.md` v0.2, "IC-D — Delivery and retirement
invariants") covers them (user decision 2026-10-15, FU-9 option B). TGI-3
step 5 guards their delivery (user request 2026-10-15 folds plan row FU-9
into TGI-3). Deltas still keep the slot as their only routing key. The
guard is active only when the generation callback declares `identity`, so
before TGP a retired stream worker can still deliver buffered deltas, as it
does today.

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
import inspect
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
`tests/agent/test_tool_executor_attempt_token.py:39-47` expects it. The rule
has one owner. Keep the name `_declares_attempt` for its existing callers.

`agent/tool_call_identity.py` calls `inspect.signature` through
`import inspect`; it must not use `from inspect import signature`.
`agent/tool_executor.py` keeps `import inspect` (line 17) after the
delegation, although its own code no longer calls it. Reason:
`tests/agent/test_tool_executor_attempt_token.py:43` patches
`"agent.tool_executor.inspect.signature"`. That target replaces `signature`
on the shared `inspect` module, so the patch reaches the new module only
through these two forms.

A callback that declares `identity` must declare it as keyword-only with the
default `None` (`*, identity=None`). Producers call a declaring callback
without `identity` when no response ID exists (TGI-3 Fix step 1; TGI-4
behavior-table row 3). `declares_keyword_only` does not check the default.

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

- **TGI-1-AC1.** Precondition: the module exists. Action: call
  `match_generation` with each behavior-table row. Result: the returned
  `GenerationMatch` equals the row, and `candidates` is unchanged. For a
  duplicate provider ID, one warning names every duplicate slot. Failure:
  any field differs, the mapping changes, or the warning is missing or omits
  a slot. Verification: the first five TGI-1 tests below; evidence in
  "Verification evidence".
- **TGI-1-AC2.** Precondition: `agent/tool_executor.py` delegates. Action: run
  the regression files in "Verification procedure." Result: no new failure
  against the baseline. Failure: any test that passed in the baseline fails.
  Verification: the targeted pytest run in "Verification procedure", steps 1
  and 3; record the command and counts in "Verification evidence".
- **TGI-1-AC3.** Precondition: the module exists. Action: call
  `normalize_call_id` with the inputs in its test, and
  `declares_keyword_only` with keyword-only, positional, `**kwargs`, and
  uninspectable callbacks. Result: the canonical forms and declaration
  results in those tests; `**kwargs` does not count as a declaration.
  Failure: any other result. Verification:
  `test_tgi_1_normalize_call_id_canonical_form` and
  `test_tgi_1_declares_keyword_only_matches_attempt_rule`.

### Tests (7)

- `test_tgi_1_match_by_provider_call_id_ignores_slot_order` — row 1 and the
  reordered case `0: b, 1: a`. Why: P1 reordered final calls must keep their
  own panels.
- `test_tgi_1_identified_mismatch_returns_none` — row 2. Why: a call without a
  preview must not take another call's panel.
- `test_tgi_1_unresolved_excludes_identified_generations` — rows 3, 4, and 5.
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

Argument deltas have no delivery guard. `_fire_tool_gen_args_delta`
(`run_agent.py:3177-3191`) calls `cb(idx, tool_name, delta, accumulated)`
with no admission check, and the chat producer
(`agent/chat_completion_helpers.py:1521-1526`) passes no response ID.
After an interrupt, a retired stream worker can deliver buffered deltas to
a later response's pending generation in the same slot, which IC-D3
forbids (plan row FU-9).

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
     True, or `self._interrupt_requested` is True, log at debug level and do
     not call the callback. This drops late events from an abandoned worker,
     including after the turn ends (TGI-2 step 6).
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
5. Argument deltas (IC-D3; folded from plan row FU-9 by user request
   2026-10-15). Change the signature to `_fire_tool_gen_args_delta(self,
   idx: int, tool_name: str, delta: str, accumulated: str,
   response_id=None)`. The delta callback keeps its signature
   `cb(idx, tool_name, delta, accumulated)`. Deltas carry no identity, and
   the slot stays their only routing key; this step guards delivery only.
   - If `response_id` is `None`, or `self.tool_gen_callback` is `None`, or
     `declares_keyword_only(self.tool_gen_callback, "identity")` is False,
     call `cb(idx, tool_name, delta, accumulated)` exactly as today. Reason:
     the delta guard follows the generation consumer's opt-in. It stays
     inert until TGP declares `identity`, and a legacy consumer receives
     every delta of every generation it receives.
   - Otherwise acquire the response lock as in step 1 and apply the step-1
     delivery guard. If the guard rejects, log at debug level and do not
     call the callback. Otherwise call `cb(idx, tool_name, delta,
     accumulated)` under the lock. Release the lock before the existing
     exception handling through `_stream_callback_failed`.
   - Put the step-1 guard predicate in one private method,
     `_tool_response_admits(self, response_id) -> bool` (the caller holds
     the lock). Steps 1 and 5 both call it; neither copies the predicate.
   - Chat Completions: pass `response_id=response_holder["id"]` in the delta
     call at `agent/chat_completion_helpers.py:1521-1526`. That call is the
     only argument-delta producer; the Anthropic and Bedrock paths fire no
     deltas.

The final call ID must equal the streamed ID for identity matching to work.
Code facts: the chat stream builds each final call with `id=tc["id"]`
(`agent/chat_completion_helpers.py:1587`); chat normalization keeps `id=tc.id`
(`agent/transports/chat_completions.py:581`); Anthropic normalization uses
`id=block.id` (`agent/transports/anthropic.py:112`); Bedrock uses
`id=current_tool["toolUseId"]` (`agent/bedrock_adapter.py:814`). Cases without
an ID are listed under "Known limits."

### Acceptance criteria

- **TGI-3-AC1.** Precondition: `agent._begin_tool_response()` returned R; a
  stub stream for each of the three producers emits two calls with the same
  name and provider IDs `id-a` (slot 0) and `id-b` (slot 1). Action: run the
  producer through `interruptible_streaming_api_call`
  with a callback that declares `identity`. Result: the callback receives
  `(0, name, identity=(R, "id-a"))` and `(1, name, identity=(R, "id-b"))`,
  where R is the current response ID; the final calls carry the same IDs.
  Failure: a missing, swapped, or different ID. Verification:
  `test_tgi_3_chat_stream_generation_carries_provider_call_id`,
  `test_tgi_3_anthropic_stream_generation_carries_block_id`, and
  `test_tgi_3_bedrock_stream_generation_carries_tool_use_id`.
- **TGI-3-AC2.** Precondition: each of the three TGI-3-AC1 producer stubs
  (chat, Anthropic, Bedrock) with a callback `cb(idx, name)`. Action: the
  same run, once per producer. Result: for each producer, the callback
  receives two positional arguments and no keyword. Failure: `TypeError` or
  an extra argument on any producer. Verification:
  `test_tgi_3_legacy_generation_callback_receives_no_identity`,
  parameterized over the three producers.
- **TGI-3-AC3.** Precondition: an agent built through `AIAgent(...)`, so
  that `init_agent` sets `_tool_response_lock` to a `threading.RLock` (an
  `AIAgent.__new__` agent has no lock and cannot detect a non-reentrant lock);
  `agent._begin_tool_response()` returned R; a stub chat
  stream whose single chunk carries two tool-call deltas with names (slots 0
  and 1), so the stream loop's interrupt check (lines 1424-1425) cannot run
  between them; a declaring generation callback that calls
  `agent.interrupt()` when it receives slot 0. Action: run
  `interruptible_streaming_api_call`. Result: the callback receives slot 0
  only. Repeat with a callback that calls `agent._begin_tool_response()` (a
  newer response) instead of interrupting, with one that calls
  `agent._end_tool_turn()`, and with one that calls
  `agent._bar_tool_workers()` and then `agent.clear_interrupt()`: again only
  slot 0 arrives. In the interrupt variant, `interruptible_streaming_api_call`
  can raise `InterruptedError` (join loop,
  `agent/chat_completion_helpers.py:2064`) or return, depending on whether
  the worker exits before the join loop's first `t.is_alive()` check
  (line 1997). The test accepts either outcome and asserts only the
  delivered slots. Failure: a slot-1 callback call. Verification:
  `test_tgi_3_stale_or_interrupted_generation_is_not_delivered`.
- **TGI-3-AC4.** Precondition: an agent built through `AIAgent(...)`; a
  generation callback that declares `*, identity=None`; a recording
  argument-delta callback `cb(idx, name, delta, accumulated)`. Action, part
  (a), on the test thread in this order: `_begin_tool_response()` returns
  R1; fire a delta with `response_id=R1`; `_begin_tool_response()` returns
  R2; fire a delta with R1, then one with R2; call `_bar_tool_workers()`
  and fire a delta with R2; `_begin_tool_response()` returns R3; call
  `_end_tool_turn()` and fire a delta with R3; `_begin_tool_response()`
  returns R4; call `agent.interrupt()` and fire a delta with R4. Result
  (a): the callback receives exactly two calls, the first R1 delta and the
  R2 delta fired before the bar, each with four positional arguments and no
  keyword. Precondition, part (b): a new `AIAgent(...)` instance with the
  full TGI-3-AC3 precondition (`_begin_tool_response()` returned R; the
  generation callback declares `identity`), the TGI-3-AC3 chat stub with
  argument text in both tool-call deltas, and a generation callback that
  calls `agent.interrupt()` when it receives slot 0. Action, part (b): run
  `interruptible_streaming_api_call`. Result (b): the delta
  callback receives slot 0's delta only. The stream fires a slot's delta
  before its generation (`agent/chat_completion_helpers.py:1521` precedes
  line 1541), so slot 0's delta is admitted before the interrupt. As in
  TGI-3-AC3, the helper can raise `InterruptedError` or return; the test
  asserts only the delivered deltas. Action, part (c), on a new
  `AIAgent(...)` instance whose `_begin_tool_response()` returned R1, with
  part (a)'s declaring generation callback: the delta callback pauses on a
  `threading.Event` after entry, and a wrapper around the real
  `_close_tool_response_locked` records `"R1 close"` only when it finds
  the response open.
  Worker thread W fires a delta with `response_id=R1`; while it is paused,
  thread E calls `_end_tool_turn()`. Synchronize with the recording RLock
  wrapper and release rule of TGI-2-AC7 (TRL), then join W and E and fire
  a second delta with R1. Result (c): the competing acquire blocked; the
  recorded order is delta callback return, then R1 close; the second delta
  causes no callback. Failure: a delta callback call for a retired, barred,
  ended, or interrupted response; an extra argument; or an R1 close
  recorded before the paused delta callback returns. Verification:
  `test_tgi_3_stale_or_interrupted_args_delta_is_not_delivered`.
  Parts (a) and (c) call `_fire_tool_gen_args_delta` and the lifecycle
  methods directly, because `run_conversation` cannot arrange these
  retirement sequences or the paused race.
- **TGI-3-AC5.** Precondition: the part (a) sequence of TGI-3-AC4, once with
  a generation callback `cb(idx, name)` and once with no generation
  callback. Action: the same calls. Result: the delta callback receives all
  six deltas, in order, with four positional arguments. Failure: a dropped
  delta or an extra argument. Verification:
  `test_tgi_3_legacy_args_delta_delivery_unchanged`.

### Tests (7)

- `test_tgi_3_chat_stream_generation_carries_provider_call_id` — chat stub;
  also asserts final `tool_calls[i].id` equals the generation ID. Why: the
  match key must be the same value at generation and start.
- `test_tgi_3_anthropic_stream_generation_carries_block_id` — Anthropic stub;
  same assertion against the normalized final call. Why: same reason.
- `test_tgi_3_bedrock_stream_generation_carries_tool_use_id` — Bedrock stub;
  same assertion. Why: same reason.
- `test_tgi_3_legacy_generation_callback_receives_no_identity` — parameterized
  over the chat, Anthropic, and Bedrock stubs, each with a two-parameter
  callback. Why: the gateway and existing tests must not break on any
  producer whose callback call TGI-3 changes.
- `test_tgi_3_stale_or_interrupted_generation_is_not_delivered` — third
  acceptance fixture. Why: a late worker event must not open a panel for a
  retired response.
- `test_tgi_3_stale_or_interrupted_args_delta_is_not_delivered` — TGI-3-AC4
  fixture, parts (a)-(c). Why: IC-D3; a retired worker's buffered deltas
  must not write into a later response's pending generation in the same
  slot, even when a delta pauses after guard admission.
- `test_tgi_3_legacy_args_delta_delivery_unchanged` — TGI-3-AC5 fixture.
  Why: the guard must stay inert until a consumer declares `identity`; the
  CLI registers a legacy generation callback today.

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
   function_args)`: after its existing `callback is None` return, compute
   `_call_identity(agent, tool_call_id)` and pass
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

- **TGI-4-AC1.** Precondition: an agent whose mock client returns two
  same-name calls; a plugin blocks the first. Callbacks declare `identity`.
  Action: run one turn through `run_conversation` on both executor paths.
  Result: the blocked callback receives the first call's identity, and the
  start callback receives the second call's identity; both carry the same
  response ID. Failure: a missing identity, a swapped call ID, or two
  response IDs. Verification:
  `test_tgi_4_start_and_blocked_carry_same_response_identity`, parameterized
  over both executors.
- **TGI-4-AC2.** Precondition: callbacks without the keyword, a declaring
  callback with `_tool_response_id is None`, and a declaring callback on the
  user-retry start path. Action: run the behavior-table rows 2, 3, and 5.
  Result: each call matches its behavior-table row; no call receives
  `identity`. Failure: an extra keyword, a `TypeError`, or a retry start
  with `identity`. Verification:
  `test_tgi_4_legacy_start_and_blocked_callbacks_unchanged` and
  `test_tgi_4_user_retry_start_carries_no_identity`.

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

This table is the execution list for TGI. TRL's table owns task TRL-T1.

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| TGI-T0 | TGI-1-AC2 | Approval and implementation request | Run the step-1 regression baseline | complete | "Verification procedure" step 1; counts recorded | `75d8d899b1b`: 928 passed, 6 failed, no skips in 33 files. See `order-1-verification/baseline.log` and `regression-files.txt`. |
| TGI-T1 | TGI-1-AC1, TGI-1-AC3 | TGI-T0 | Add `agent/tool_call_identity.py`; delegate `_declares_attempt` | complete | Seven TGI-1 tests pass | All seven named tests pass (15 parameter cases); `order-1-verification/tgi-1.log`. |
| TGI-T2 | TGI-3-AC1 through TGI-3-AC5 | TGI-T1, TRL-T1 | Producer payloads, guarded identity dispatch, and the argument-delta guard | complete | Seven TGI-3 tests pass | All seven named tests pass; `order-1-verification/acceptance.log` and `final.log`. |
| TGI-T3 | TGI-4-AC1, TGI-4-AC2 | TGI-T1, TRL-T1 | Start and blocked identity | complete | Three TGI-4 tests pass | All three named tests pass; `order-1-verification/acceptance.log` and `final.log`. |
| TGI-T4 | TGI-1-AC2 | TGI-T2, TGI-T3, TRL-T2 | Rerun the regression set | complete | "Verification procedure" step 3; no new failure | 969 passed, six unchanged failures, no skips; `order-1-verification/regression.log`. User requested repair in TGI-T5. |
| TGI-T5 | User request 2026-10-15: fix six LLM provider errors | TGI-T4 comparison | Give the six batch/usage callback tests an isolated provider fixture and verify their callback assertions | complete | Six named tests pass; regression set has zero failures | Six single-test checks pass; final run: 975 passed, zero failures or skips. See `order-1-verification/provider-fixtures.log` and `final.log`. |

---

## Verification procedure

1. Before any change, run a baseline of these files under `tests/agent/`:
   `test_tool_executor_attempt_token.py`, `test_tool_blocked_callback.py`,
   `test_wave5_callbacks_port.py`, `test_tool_gen_args_delta.py`, and
   `test_bedrock_adapter.py`; and under `tests/run_agent/`:
   `test_streaming.py`, `test_stream_interrupt_retry.py`,
   `test_stream_drop_logging.py`, `test_run_agent.py`,
   `test_repair_tool_call_name.py`,
   `test_empty_response_recovery_persistence.py`, and
   `test_openai_client_lifecycle.py` (streaming helper on an
   `AIAgent.__new__` agent); and `tests/cli/test_surrogate_sanitization.py`
   (`run_conversation` through the forwarder). Also include the executor
   and `run_conversation` callers: `tests/agent/test_tool_batch_callback.py`,
   `tests/test_denial_retry_policy.py`, `tests/tools/test_interrupt.py`
   (`MagicMock` agent), and under `tests/run_agent/`:
   `test_tool_call_guardrail_runtime.py` (legacy positional start
   callback), `test_concurrent_interrupt.py` (`_Stub` agent without
   response state), `test_tool_executor_contextvar_propagation.py`,
   `test_dict_tool_call_args.py`, and `test_context_token_tracking.py`.
   Also include every file under `tests/agent/` and `tests/run_agent/`
   that calls `run_conversation(`; list them with
   `grep -l "run_conversation(" tests/agent/*.py tests/run_agent/*.py`
   (16 files at the source revision, including
   `test_run_agent_codex_responses.py` for the Codex path and
   `test_real_interrupt_subagent.py` for TRL step 6's forwarder). Also
   include `tests/tui/test_tool_blocked_slot_identity.py`, which runs the
   TGI-4 start and blocked callbacks through both executors into the real
   CLI handlers. Record the resolved file list with the baseline counts.
   Run every pytest check in this procedure through
   `scripts/run_tests.sh` (`docs/spec-template.md`, "Verification evidence").
2. Run the 17 tests in this spec's file with the single-test syntax for each
   new or changed test. TRL's "Verification procedure" owns the run of its
   six lifecycle tests.
3. Run the step-1 files again. No new failure against the baseline is
   allowed. Report skips and pre-existing failures separately.

---

## Verification evidence

The header's `Acceptance` value follows the template's derivation rule.

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| TGI-1-AC1 | passed | Code tree `fd845f451965ee67c7fbad06786074af0bcdafe9`; baseline `75d8d899b1b` | Linux; Python 3.11.13; four workers; UTC | Seven TGI-1 tests | [Order-1 evidence](order-1-verification/SUMMARY.md); 975 passed, zero failures or skips | No skipped scoped test |
| TGI-1-AC2 | passed | Code tree `fd845f451965ee67c7fbad06786074af0bcdafe9`; baseline `75d8d899b1b` | Linux; Python 3.11.13; four workers; UTC | "Verification procedure" steps 1 and 3 | [Order-1 evidence](order-1-verification/SUMMARY.md); 975 passed, zero failures or skips | No skipped scoped test |
| TGI-1-AC3 | passed | Code tree `fd845f451965ee67c7fbad06786074af0bcdafe9`; baseline `75d8d899b1b` | Linux; Python 3.11.13; four workers; UTC | Canonical-form and declaration tests | [Order-1 evidence](order-1-verification/SUMMARY.md); 975 passed, zero failures or skips | No skipped scoped test |
| TGI-3-AC1 | passed | Code tree `fd845f451965ee67c7fbad06786074af0bcdafe9`; baseline `75d8d899b1b` | Linux; Python 3.11.13; four workers; UTC | Three producer tests | [Order-1 evidence](order-1-verification/SUMMARY.md); 975 passed, zero failures or skips | No skipped scoped test |
| TGI-3-AC2 | passed | Code tree `fd845f451965ee67c7fbad06786074af0bcdafe9`; baseline `75d8d899b1b` | Linux; Python 3.11.13; four workers; UTC | Legacy generation test | [Order-1 evidence](order-1-verification/SUMMARY.md); 975 passed, zero failures or skips | No skipped scoped test |
| TGI-3-AC3 | passed | Code tree `fd845f451965ee67c7fbad06786074af0bcdafe9`; baseline `75d8d899b1b` | Linux; Python 3.11.13; four workers; UTC | Stale or interrupted generation test | [Order-1 evidence](order-1-verification/SUMMARY.md); 975 passed, zero failures or skips | No skipped scoped test |
| TGI-3-AC4 | passed | Code tree `fd845f451965ee67c7fbad06786074af0bcdafe9`; baseline `75d8d899b1b` | Linux; Python 3.11.13; four workers; UTC | Stale or interrupted argument-delta test | [Order-1 evidence](order-1-verification/SUMMARY.md); 975 passed, zero failures or skips | No skipped scoped test |
| TGI-3-AC5 | passed | Code tree `fd845f451965ee67c7fbad06786074af0bcdafe9`; baseline `75d8d899b1b` | Linux; Python 3.11.13; four workers; UTC | Legacy argument-delta test | [Order-1 evidence](order-1-verification/SUMMARY.md); 975 passed, zero failures or skips | No skipped scoped test |
| TGI-4-AC1 | passed | Code tree `fd845f451965ee67c7fbad06786074af0bcdafe9`; baseline `75d8d899b1b` | Linux; Python 3.11.13; four workers; UTC | Same-response identity test | [Order-1 evidence](order-1-verification/SUMMARY.md); 975 passed, zero failures or skips | No skipped scoped test |
| TGI-4-AC2 | passed | Code tree `fd845f451965ee67c7fbad06786074af0bcdafe9`; baseline `75d8d899b1b` | Linux; Python 3.11.13; four workers; UTC | Legacy and retry start tests | [Order-1 evidence](order-1-verification/SUMMARY.md); 975 passed, zero failures or skips | No skipped scoped test |

Implementation result (2026-10-15): all scoped acceptance criteria pass.
The [order-1 evidence](order-1-verification/SUMMARY.md) records the tested
code tree, commands, baseline, fixture repair, and deferred integration.
The pass-13 fixes received implementation tests; no further spec review ran.

## Rollout and recovery

Not applicable. The change adds in-process callback keywords only. It
changes no deployment, configuration, or durable data; the identity is not
persisted. No consumer declares `identity` until TGP, so a revert of the
code commits restores the earlier behavior.

## Open decisions

None blocks TGI approval: the item below leaves the behavior to build fully
specified. It needs a user decision or a later spec. The argument-delta
decision is closed; "Known limits" records it.

1. Known limits 1-3 (no provider call ID): accept them, or request the
   follow-up in plan row FU-1. Owner: the user.

---

## Change control

After a behavior change, follow `docs/spec-template.md`, "Change control",
for `Status`, `Implementation`, `Acceptance`, and evidence.

Dependency map (owner: this section; TRL, TGP, and TRB cite it). A change to
a listed TGI part returns the dependent spec to `DRAFT`:

| Dependent spec | TGI parts it depends on |
|---|---|
| TRL | TGI-1 schema and response outcomes; TGI-3 guard predicates and producer `response_id`; TGI-4 start identity |
| TGP | TGI-1, TGI-3, TGI-4 |
| TRB | TGI-1, TGI-3, TGI-4 |

---

## Test file layout

```python
# tests/agent/test_tool_call_identity.py

class TestIdentitySchemaAndMatch: ...      # 7 tests (TGI-1)
class TestGenerationIdentityEmission: ...  # 7 tests (TGI-3)
class TestStartAndBlockedIdentity: ...     # 3 tests (TGI-4)
# Total: 17 tests; TRL owns six lifecycle tests in its separate file
```

All tests use stub streams, mock clients, and recording callbacks. No TUI app
runs.
