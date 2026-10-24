# Tool call identity concept

**Status:** APPROVED
**Version:** 0.2
**Date:** 2026-10-15
**Implementation:** not started
**Acceptance:** unverified
**Review:** 2 concept passes; 0 HIGH, 0 MEDIUM, 0 LOW remaining
**Source baseline:** `dev` at `687bdb84b9d`
**Scope:** the agent-to-CLI protocol for generation identity, call matching,
response retirement, and delivery ordering.

The intended protocol pairs calls with generations by unique, present provider
call IDs. Missing-ID fallback retains the limits in IC-M. Identity-bearing
generation delivery cannot change a later response's display after retirement.
These guarantees remain separate from tool execution and visual state.

## Authority and scope

This approved document owns the shared identity contract. The 2026-10-15
ownership reconciliation below maps each clause to its concrete spec owner.
The clauses below describe intended behavior, not implemented behavior.
Drafting this concept approves no spec and authorizes no implementation.

The concrete change owners are the [identity contract](../specs/spec_tool_generation_identity_contract.md)
(TGI), [response lifecycle](../specs/spec_tool_response_identity_lifecycle.md)
(TRL), [identity projection](../specs/spec_tool_generation_identity_projection.md)
(TGP), [response boundaries](../specs/spec_tool_response_boundaries.md)
(TRB), and [close failures](../specs/spec_tool_response_close_failures.md)
(TRF). Their headers own review counts and acceptance evidence.

This concept owns vocabulary, responsibilities, lifecycle rules, and
delivery invariants shared across those five specs. Exact schemas, callback
signatures, matching algorithms, lock types, emission sites, and acceptance
tests remain in their named specs.

Argument-delta routing, execution-result routing, archive-only removal, and
changes to provider normalization are outside this draft. Deltas keep the
slot as their routing key; IC-D3's rejection of retired work still covers
argument deltas. Gateway and Ink
consumers are outside scope. Textual remains the supported TUI.

## IC-V — Vocabulary and identity boundaries

This table owns shared vocabulary. TGI-1 owns its concrete representation
and canonicalization; the specs cite this table rather than redefine terms.

| Term | Meaning and boundary |
| --- | --- |
| Turn | One invocation of `AIAgent.run_conversation`; a turn can make several provider requests. |
| Response | One provider request attempt, including each retry inside the streaming helper. |
| Response ID | An opaque agent-assigned token, unique during one `AIAgent` lifetime. Consumers compare IDs only for equality. |
| Slot | The generation index passed as `idx`. A slot belongs to one response; indices can be sparse or nonzero. |
| Provider call ID | The provider's call identifier, in the canonical form owned by TGI-1's `normalize_call_id`. |
| Call identity | The pair of response ID and provider call ID. An absent provider call ID leaves the particular call unresolved. |
| Identified generation | A generation with a present provider call ID. |
| Generation selection | The decision to adopt one pending generation, or to adopt none. |
| Response close | Retirement of a provider request attempt. A close prevents further identity-bearing generation delivery for that response. |

A slot is not an executor loop ordinal. A provider call ID alone does not
identify a response. Response IDs have no ordering meaning and must not enter
durable transcript or session storage.

Other identifiers keep their existing owners:

| Identifier | Owner and purpose |
| --- | --- |
| Execution `attempt` | Existing start/completion protocol; distinguishes executions, including user retries. TGI-4 preserves this protocol. |
| `StreamEvent.preview_key` | Existing preview identity in `services/stream_ingress.py`; [SLI scope](../specs/spec_tool_blocked_slot_identity.md#scope-and-contract-owners) cites this owner. |
| Selected generation record | [ORD-3](../specs/spec_tool_mount_order.md#ord-3--a-generation-panel-has-no-order-key); identifies the admitted generation and its mounting boundary. |
| Archive anchor and order | ORD-3 and the transcript path; preserve placement after unload and reload. |

Call identity chooses which generation belongs to a start or blocked call.
It does not replace execution attempts, preview keys, or archive anchors.

## IC-O — Ownership across the protocol

Each layer makes one kind of decision. A downstream layer must preserve an
upstream decision rather than infer call identity again.

| Layer | Responsibility | Detailed owner |
| --- | --- | --- |
| Agent request lifecycle | Allocate response IDs; open, bar, and close responses; prevent retired workers from becoming current. | TRL, TGI-2 |
| Provider generation producers | Capture the response ID and offer the provider call ID at generation. | TGI-3 |
| Executor | Offer the batch response identity on start and blocked notifications. Preserve execution attempts. | TGI-4 |
| Shared identity module | Define the identity representation, canonical call ID, and match decision. | TGI-1 |
| CLI | Record pending identities; select a slot for starts and blocked calls; retire response bookkeeping. | TGP-1, TRB-2 |
| Ingress admission | Apply the shared generation selector and preserve the selected generation's mounting boundary. | TGP-2, ORD-3 |
| Rendering service | Project the admitted selection; adopt or discard the exact generation under existing compatibility rules. | TGP-2, GPR-1/3, ORD-3 |
| Close-failure handling | End the affected turn safely and preserve the next turn. | TRF-1 |

The agent owns response validity. The CLI's last-closed-response check is
defensive; it cannot establish validity after an old producer passes its
delivery guard. IC-D defines the required ordering.

The intended path is:

```mermaid
flowchart TD
    A[Agent opens response] --> B[Producer captures response ID]
    B --> C[Guarded generation callback]
    C --> D[CLI records pending identity and slot]
    D --> E[Start or blocked callback]
    E --> F[Shared identity match]
    F --> G[CLI selects exact slot or no slot]
    G --> H[Ingress applies shared selector]
    H --> I[Service projects admitted selection]
    A --> J[Agent closes response]
    J --> K[CLI retires remaining generations]
```

The diagram shows responsibilities. IC-D supplies ordering between competing
threads; the arrows do not imply a second queue or a new event format.

## IC-L — Response lifecycle

TRL owns the lifecycle mechanics. TRB owns explicit close notifications and
their emission sites. This clause states the shared lifecycle intent.

### Opening and retries

Each provider request attempt gets a new response ID. A streaming-helper
retry is also a new response, because generation slots can restart there.
Opening the next response closes an open predecessor as abandoned first.

A stream worker captures the response ID before producing generations.
A worker must not read the current agent response ID at each generation
and use that value to relabel old work.

An interrupt bars workers before the agent leaves its streaming wait.
Turn exit bars workers and closes an open response. A later turn can open a
response, but that action must not authorize an earlier worker to reopen or
replace the response. TRL defines the checks for worker-initiated retries.

### Closing and retirement

TGI-1 owns `RESPONSE_OUTCOMES`; TRB defines when the agent reports each
outcome. Outcome labels describe response disposition, not tool success.
In particular, an executed close does not claim that every tool succeeded.

A close changes the response state before notifying the consumer. Closing
an already closed response sends no additional notification. A response
with no explicit close on its processing path closes as abandoned at the
next begin or turn exit.

The CLI applies the same pending-generation cleanup for every outcome.
An executed close follows the batch's start and blocked notifications.
Any generation still pending then has no final call that adopted it.

Only unstarted generations participate in response retirement. Retirement
does not cancel started tools, remove their results, or move surviving
blocks. [GPR-1](../specs/spec_tool_generation_pairing.md#gpr-1--generation-panels-whose-call-never-starts-stay-mounted)
owns generation discard and resource release. Turn-end cleanup remains a
backstop when immediate retirement fails.

## IC-D — Delivery and retirement invariants

This clause owns the shared invariants. TRL's "Delivery and retirement"
section owns their concrete serialization contract.

1. **IC-D1 — Validate before effects.** A rejected generation reaches no
   consumer callback. A current response ID alone is insufficient; open,
   worker-bar, and interrupt state also participate in the guard owned by TGI-3.
2. **IC-D2 — Serialize full delivery.** Admission by the guard and the
   synchronous generation callback form one serialized operation with response
   lifecycle changes. Retirement on another thread cannot occur between those
   actions.
3. **IC-D3 — Reject retired work.** After retirement, later generation attempts
   and argument deltas from that response produce no consumer effects,
   including after a new turn's CLI reset or multiple intervening closes.
   TGI-3 owns the generation-start guard and, in its step 5, the
   argument-delta guard (completion plan row FU-9).
4. **IC-D4 — Preserve same-thread lifecycle calls.** A generation callback can
   invoke lifecycle methods on its own thread. The next generation must pass
   the delivery guard again.
5. **IC-D5 — Keep lock order consistent.** Agent response serialization
   precedes CLI generation-state protection. The CLI releases its
   generation-state lock before dispatching to Textual. TRL and TGP-1 own the
   concrete lock rules.
6. **IC-D6 — Preserve UI ownership.** Agent serialization protects protocol
   state.
   Visual state changes still cross ingress and run on the Textual event
   loop, as required by `docs/concept.md`, "Concurrency invariants".

For a generation competing with retirement, one operation completes first:

| First operation | Required result |
| --- | --- |
| Admitted generation delivery | The synchronous callback finishes before another thread changes lifecycle state. |
| Close, worker bar, or turn exit | The generation guard rejects the retired or barred producer. |
| Opening a later response | An earlier producer fails the response-ID check. |

Synchronous delivery means that the callback completes its protocol work.
It does not promise a completed terminal paint. Ingress keeps its existing
admission and projection order.

The following checks trace each invariant to its verification owner. Named
identity checks are planned in the linked specs; runtime results remain
unverified. These references do not create another acceptance checklist.

| Invariant | Observable violation | Verification owner and named check |
| --- | --- | --- |
| IC-D1 | A rejected generation invokes its callback. | [TGI-3 tests](../specs/spec_tool_generation_identity_contract.md#tgi-3--generation-callbacks-receive-no-provider-call-id), `test_tgi_3_stale_or_interrupted_generation_is_not_delivered`. |
| IC-D2 | Retirement overtakes a callback admitted by the guard. | [TRL tests](../specs/spec_tool_response_identity_lifecycle.md#tests-6), `test_tgi_2_generation_delivery_serializes_retirement`. |
| IC-D3 | A retired generation or argument delta changes CLI state after a close or turn reset. | [TRB-2 tests](../specs/spec_tool_response_boundaries.md#tests-5), `test_trb_2_generation_of_closed_response_is_dropped`. Argument deltas: [TGI-3 tests](../specs/spec_tool_generation_identity_contract.md#tgi-3--generation-callbacks-receive-no-provider-call-id), `test_tgi_3_stale_or_interrupted_args_delta_is_not_delivered`. |
| IC-D4 | A callback deadlocks on a lifecycle call or the next generation bypasses the guard. | [TGI-3 acceptance criteria](../specs/spec_tool_generation_identity_contract.md#acceptance-criteria-1), `test_tgi_3_stale_or_interrupted_generation_is_not_delivered`, including its lifecycle variants. |
| IC-D5 | Lock inversion or a lifecycle wait blocks delivery permanently. | [TRL threading rules](../specs/spec_tool_response_identity_lifecycle.md#threading-rules) and [TGP-1 fix](../specs/spec_tool_generation_identity_projection.md#fix) own the lock rules. No dedicated cross-owner lock-order check is named; verification remains an open gap. |
| IC-D6 | A worker changes Textual visual state directly. | [Tool block concurrency invariants](concept.md#concurrency-invariants) own the rule. `tests/tui/test_invariants.py::test_worker_thread_marshalling` checks worker reactive assignments only; full identity-path verification remains an open gap. |

## IC-M — Matching and missing IDs

TGI-1's `match_generation` owns the complete ordered algorithm and its
`matched`, `none`, and `unresolved` results. TGP-1 owns compatible-name and
repair checks. Consumers must use those definitions rather than copy them.

The shared intent is:

- Match only within the target response.
- Prefer a unique provider call ID match, regardless of slot order.
- Refuse to guess when the matching provider call ID occurs more than once.
- Restrict unresolved fallback to the slots returned by the matcher.
- Prevent unresolved fallback from consuming an identified generation.
- If no compatible slot is selected, keep other pending generations intact.

An absent provider call ID differs from an absent identity keyword. A call
with an identity and no provider call ID remains response-scoped. A callback
without an identity uses the legacy path described in IC-C.

TGI's "Known limits" owns three unresolved cases: streams without provider
call IDs, IDs arriving after the generation name, and empty final call IDs.
The proposed fallback uses same-response name and slot inference for eligible
unidentified generations. That fallback does not prove correct pairing when
previews are missing or final call order changes.

The [completion plan](../specs/tool-placement-completion-plan.md#follow-up-specs-from-drafting-2026-10-15),
FU-1, owns the pending user decision: accept those limits or request a slot
binding follow-up. This draft makes neither choice. It must not be cited as
evidence that P1 is closed.

## IC-P — Projection and stable placement

TGP projects the CLI's identity decision rather than carrying the identity
object through every rendering layer. The decision names one exact slot or
no slot. For identity events, `exact_only` prevents downstream name fallback
from overriding that decision. TGP-2 owns the flag and its propagation.

Ingress applies the shared selector, including widget compatibility, then
records the selected generation for projection. ORD-3 owns that admission
record and the inherited anchor. Production projection uses the admitted
decision; it must not search independently for another generation.

If the admitted generation is absent or no longer GENERATED during
projection, preserve ORD-3's logged projection failure. Do not select another
generation or construct a fresh panel. Fresh construction applies only to an
admission decision with no selection.

If a start has no selected generation, the display creates a fresh panel at
the start boundary. If a blocked call has no selected generation, the CLI
sends no generation cancellation. A blocked call with a selected slot uses
SLI's generation-only cancellation path, never a runtime-ID cancellation.

Adoption preserves the generation panel's admitted position. Identity does
not add a PHASE, change a PHASE edge, or authorize panel movement.
[Tool block concept](concept.md#ux-guarantees-the-contract-these-intents-create),
UX guarantee 8, owns placement stability. Its "PHASE transition model" owns
view lifecycle. ORD owns durable ordering after reload; response IDs remain
ephemeral.

[Streaming concept](streaming-concept.md#invariants), I-1 through I-4, keeps
paragraph delivery and ordering ownership. [Renderers concept](renderers-concept.md#swap-semantics-_swap_renderer-in-tool_panel_completionpy)
keeps renderer lifecycle and swap ownership. Neither surface becomes an
identity matcher.

## IC-F — Delivery failures

TRF-1 owns handling at each close emission point. A required close-delivery
failure must not become a provider retry or allow another provider request
in the affected turn. Before turn exit, the defined result is an interrupted
turn. At turn exit, handling preserves the turn result and clears the
delivery-induced interrupt so the next turn can run.

Agent response state is already closed when notification delivery fails.
CLI bookkeeping is already cleared when cancellation dispatch fails.
Immediate panel cleanup can therefore remain incomplete. GPR's turn cleanup
and reset remain backstops; the failure must stay visible through the
logging and propagation rules in TRB and TRF.

The preceding rules apply to required delivery errors. TGI and TRB retain
the existing callback handler for other exceptions; this concept does not
turn every callback exception into a required delivery error.

## IC-C — Compatibility and adoption

TGI-1 owns callback capability detection. A callback receives `identity`
only when it explicitly declares that keyword-only parameter. A generic
`**kwargs` parameter does not opt in. Legacy callbacks keep their existing
arguments and dispatch behavior.

The following boundaries prevent partial adoption from changing unrelated
protocols:

| Case | Required boundary and detailed owner |
| --- | --- |
| Producers implemented before consumers | New identity fields remain inert until consumers opt in. TGI owns producer compatibility. |
| Generation or start without identity | Preserve GPR selection and boundary behavior. TGP and TRB own the legacy branches. |
| User retry of a finished tool | Keep the existing execution attempt; do not offer generation identity or consume a pending generation. TGI-4 and TGP-1 own retry exclusions. |
| Completion callback | Keep existing call-ID and execution-attempt routing. TGI-4 adds no identity keyword. |
| Argument delta | Keep existing slot routing. TGI-3 changes no delta callback signature; its step 5 guard (IC-D3) stays inert until the generation consumer declares `identity`. |
| Non-streaming or Codex Responses path | No generation event exists today. Identity-bearing starts cannot select a nonexistent generation. TGI defines this scope. |
| Direct helper call without response allocation | Preserve legacy fixture behavior; do not invent a response ID. TRL owns this compatibility case. |

The identity protocol supplements the existing display path. It does not
claim that legacy callbacks have the identity-bearing delivery guarantee.
Removing a legacy branch requires a separate authorized change.

## User scenarios and contract checks

These scenarios connect user-visible outcomes to the shared clauses and
existing spec checks. All identity-path runtime checks remain unverified.

| Scenario | Shared clauses | Observable outcome | Spec check owner |
| --- | --- | --- | --- |
| Two same-name calls with unique IDs start in a different order from generation. | IC-M, IC-P | Each start adopts its own compatible generation panel. | [TGP-1 tests](../specs/spec_tool_generation_identity_projection.md#tests-7), `test_regression_tgp_1_reordered_same_name_calls_keep_own_slots`. |
| A call with a present ID starts without its preview; another call has an identified preview. | IC-M, IC-P | The missing preview does not consume the other call's panel. | [TGP-1 tests](../specs/spec_tool_generation_identity_projection.md#tests-7), `test_regression_tgp_1_missing_preview_does_not_consume_other_slot`. |
| A call lacks a provider ID while an identified generation is pending. | IC-M | Fallback excludes the identified generation; exact pairing remains unproved for eligible unidentified generations. | [TGP-1 tests](../specs/spec_tool_generation_identity_projection.md#tests-7), `test_tgp_1_unresolved_fallback_skips_identified_slots`. |
| One identified call is blocked before another starts. | IC-M, IC-P | Cancellation removes only the blocked generation; the survivor keeps its anchor. | [TGP-1 tests](../specs/spec_tool_generation_identity_projection.md#tests-7), `test_tgp_1_blocked_identity_cancels_only_its_slot`; [TGP-3 tests](../specs/spec_tool_generation_identity_projection.md#tests-2), `test_tgp_3_identity_start_after_blocked_call_keeps_survivor_anchor`. |
| A retired worker delivers after the next turn resets CLI state. | IC-D2, IC-D3 | The old generation changes neither current bookkeeping nor TUI dispatches. | [TRB-2 tests](../specs/spec_tool_response_boundaries.md#tests-5), `test_trb_2_generation_of_closed_response_is_dropped`, next-turn variant. |
| A required close notification fails before turn exit. | IC-F | The turn ends interrupted without another provider request. | [TRF tests](../specs/spec_tool_response_close_failures.md#tests-3), `test_trf_begin_close_delivery_failure_ends_turn_interrupted` and `test_trf_close_delivery_failure_ends_turn_interrupted`. |
| A required close notification fails during turn exit. | IC-F | The completed turn keeps its result, and the next turn can run. | [TRF tests](../specs/spec_tool_response_close_failures.md#tests-3), `test_trf_turn_exit_close_failure_does_not_interrupt_next_turn`. |

## Review and ownership reconciliation

The user requested this concept review loop on 2026-10-15. The loop checks
the shared protocol across all five identity specs, including the pass-7
lifecycle fix. Runtime acceptance remains unverified.

Concept pass 1 found 0 HIGH, 3 MEDIUM, and 0 LOW issues. All three findings
are applied; none are rejected. The fixes bound the opening guarantee,
preserve ORD-3's failed-projection boundary, and trace invariants and user
scenarios to named spec checks. Dependent spec review allowances remain
unchanged.

Concept pass 2 found 0 HIGH, 0 MEDIUM, and 0 LOW issues. The concept is
APPROVED as a proposed contract at that revision. The ownership
reconciliation below transfers shared prose without changing those approved
rules. The specs' stopped review loops remain stopped.
Concept approval accepts neither the missing-ID limit nor runtime behavior.

Document checks use `dev` at `0ac8a8ff34e` plus this concept's review edits
on Linux with Python 3. `git diff --check` passes. A Python standard-library
check resolves all 27 local links and heading anchors. Runtime suites and
single-test verification are skipped because no code or tests change.

### Ownership reconciliation record

The user requests continuation from the handover on 2026-10-15. The next
step is ownership reconciliation. This record transfers shared definitions
to the already approved clauses; it adds no behavior or review pass.
The five specs keep their DRAFT status, review allowances, implementation
details, acceptance criteria, and evidence ownership.

The following mapping records the shared owner and retained concrete owner.
References to concrete rules in the concept remain citations, not second
definitions of those rules.

| Shared owner | Retained concrete owner |
| --- | --- |
| IC-V: response, slot, and call vocabulary | TGI-1 schema and canonicalizer; TRL state representation |
| IC-O: protocol responsibilities | TGI-3/4 producer payloads; TGP-1/2 consumer changes; TRB-1/2 notifications and bookkeeping |
| IC-L: response lifecycle and retirement intent | TRL TGI-2 methods and retry integration; TRB-1 emission points and outcomes; TRB-2 cleanup |
| IC-D1 through IC-D6: delivery invariants | TGI-3 guard predicates; TRL lock and threading contract; TGP-1 lock sites; TRB-2 stale-delivery regression |
| IC-M: matching boundaries and bounded guarantee | TGI-1 ordered matcher; TGP-1 compatible-name and fallback algorithm; TGI "Known limits" |
| IC-P: preserve the admitted selection and placement | TGP-2 flag propagation; ORD-3 admission record and projection-failure behavior; SLI generation-only cancellation |
| IC-F: failed-delivery boundaries | TRB-1 callback handler; TRB-2 cancellation failure; TRF-1 per-emission handling |
| IC-C: adoption and compatibility boundaries | TGI-1 capability detection; TGI-3/4 callback signatures; TRL direct-helper fixture behavior; TGP/TRB legacy branches |

The reconciliation resolves document ownership. The dispositions below keep
user decisions and runtime acceptance separate from that transfer.

| Item | Disposition and remaining gate |
| --- | --- |
| Shared definitions | Replaced duplicate vocabulary and shared delivery prose with the clause citations above. Concrete algorithms, signatures, lock details, and tests remain in specs. |
| Missing-ID limits | FU-1 remains open and unaccepted. IC-M cites TGI's three cases; the bounded guarantee is unchanged. |
| Implemented GPR behavior | FU-2 remains required: after TGP and TRB approval, amend GPR-2/3 and re-review GPR before projection implementation. No GPR amendment occurs here. |
| Retirement integration | TRL's synchronized delivery test and TRB-2's real CLI regression cover closes, multiple closes, and a turn reset in their planned assertions. Runtime result: unverified; run both during authorized implementation. |
| Failure integration | TRF-1 maps attempt-loop begin, stream-helper begin, rejected/executed/no-tools closes, and turn exit to three parameterized tests. Runtime result: unverified; implement TRB-1 with TRF and run every case. |

IC-D5's cross-owner lock-order check and IC-D6's full identity-path UI check
remain verification gaps in their invariant table. Reconciliation closes
neither gap. The completion plan's IR tasks own document execution evidence.

Approval of the concept does not approve its dependent specs. The existing
review allowances remain unchanged. After approval, implementation still
requires an explicit user request and the sequence owned by the completion
plan: TGI-1, TRL, TGI-3/4, then TGP and TRB/TRF with the GPR gate.

The concept stays in one document because vocabulary, lifecycle, selection,
and retirement define one protocol. Concrete changes remain split by owner
in the five specs.

## Changelog

This log records changes to the shared contract and its ownership.

- 2026-10-15: Draft the shared identity boundaries and invariants. Preserve
  existing spec ownership, missing-ID limits, and stopped review loops.
- 2026-10-15: Apply concept pass 1. Bound the pairing guarantee, preserve
  IC-P's failed-projection behavior, and add IC-D1 through IC-D6 check
  references and representative user scenarios.
- 2026-10-15: Approve the proposed concept after pass 2 returns zero issues.
  Preserve existing spec authority and record document-only verification.
- 2026-10-15: Reconcile shared ownership with TGI, TRL, TGP, TRB, and TRF.
  Preserve approved behavior, DRAFT spec statuses, stopped reviews, FU-1,
  FU-2, and unverified integration gates. No version change.
- 2026-10-15: Version 0.2. User decision (FU-9, option B): IC-D3 covers
  argument deltas from a retired response; delta routing stays outside
  scope. A follow-up spec owns the guard. No review pass; status unchanged.
- 2026-10-15: Owner pointers only, no version change. By user request,
  TGI-3 step 5 owns the argument-delta guard instead of a follow-up spec.
  IC-D3 text, its check row, and the argument-delta boundary row name
  TGI-3. No invariant changes.
