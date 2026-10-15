# Tool call identity concept

**Status:** DRAFT
**Version:** 0.1
**Date:** 2026-10-15
**Implementation:** not started
**Acceptance:** unverified
**Review:** no concept review pass has run
**Source baseline:** `dev` at `687bdb84b9d`
**Scope:** the agent-to-CLI protocol for generation identity, call matching,
response retirement, and delivery ordering.

The proposed protocol keeps each tool call with its own generation panel.
It also prevents an old response from changing a later response's display.
This concept separates those guarantees from tool execution and visual state.

## Authority and scope

This document proposes a shared contract. The current specs retain authority
until an approved ownership transfer reconciles their shared requirements.
The clauses below describe intended behavior, not implemented behavior.
Drafting this concept approves no spec and authorizes no implementation.

The existing owners are the [identity contract](../specs/spec_tool_generation_identity_contract.md)
(TGI), [response lifecycle](../specs/spec_tool_response_identity_lifecycle.md)
(TRL), [identity projection](../specs/spec_tool_generation_identity_projection.md)
(TGP), [response boundaries](../specs/spec_tool_response_boundaries.md)
(TRB), and [close failures](../specs/spec_tool_response_close_failures.md)
(TRF). Their headers own review counts and acceptance evidence.

This concept proposes vocabulary, responsibilities, lifecycle rules, and
delivery invariants shared across those five specs. Exact schemas, callback
signatures, matching algorithms, lock types, emission sites, and acceptance
tests remain in their named specs.

Argument-delta routing, execution-result routing, archive-only removal, and
changes to provider normalization are outside this draft. Gateway and Ink
consumers are outside scope. Textual remains the supported TUI.

## IC-V — Vocabulary and identity boundaries

The following vocabulary summarizes TGI's current definitions. TGI remains
the authoritative vocabulary owner during drafting.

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

The proposed path is:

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

TRL's "Delivery and retirement" section owns the concrete serialization
contract. These invariants state what every producer and consumer depends on.

1. **Validate before effects.** A rejected generation reaches no consumer
   callback. A current response ID alone is insufficient; open, worker-bar,
   and interrupt state also participate in the guard owned by TGI-3.
2. **Serialize full delivery.** Admission by the guard and the synchronous
   generation callback form one serialized operation with response lifecycle
   changes. Retirement on another thread cannot occur between those actions.
3. **Reject retired work.** After retirement, later generation attempts from
   that response produce no consumer effects, including after a new turn's
   CLI reset or multiple intervening closes.
4. **Preserve same-thread lifecycle calls.** A generation callback can invoke
   lifecycle methods on its own thread. The next generation must pass the
   delivery guard again.
5. **Keep lock order consistent.** Agent response serialization precedes CLI
   generation-state protection. The CLI releases its generation-state lock
   before dispatching to Textual. TRL and TGP-1 own the concrete lock rules.
6. **Preserve UI ownership.** Agent serialization protects protocol state.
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
| Argument delta | Keep existing slot routing. TGI-3 changes no delta signature; this draft makes no stale-delta guarantee. |
| Non-streaming or Codex Responses path | No generation event exists today. Identity-bearing starts cannot select a nonexistent generation. TGI defines this scope. |
| Direct helper call without response allocation | Preserve legacy fixture behavior; do not invent a response ID. TRL owns this compatibility case. |

The identity protocol supplements the existing display path. It does not
claim that legacy callbacks have the identity-bearing delivery guarantee.
Removing a legacy branch requires a separate authorized change.

## Review and ownership reconciliation

This draft has no approval or runtime evidence. No review loop starts from
drafting alone. The next review must check the shared protocol across all
five identity specs, including the pass-7 lifecycle fix.

The review must resolve these items before ownership transfers:

| Item | Required disposition |
| --- | --- |
| Shared definitions | Reconcile IC-V through IC-F with TGI, TRL, TGP, TRB, and TRF. Replace transferred shared prose with concept citations; retain implementation details in specs. |
| Missing-ID limits | Record the FU-1 user decision, or preserve the explicit open limit and the bounded guarantee. Approval must not imply acceptance of that limit. |
| Implemented GPR behavior | Preserve the FU-2 gate: after TGP and TRB approval, amend GPR-2/3 and re-review GPR before identity projection implementation. |
| Retirement integration | Check delayed generations across closes and turn resets through the real CLI bookkeeping, using TRL and TRB acceptance criteria. |
| Failure integration | Check every close emission point and next-turn behavior against TRF. |

Approval of the concept does not approve its dependent specs. The existing
review allowances remain unchanged. After approval, implementation still
requires an explicit user request and the sequence owned by the completion
plan: TGI-1, TRL, TGI-3/4, then TGP and TRB/TRF with the GPR gate.

The concept stays in one document because vocabulary, lifecycle, selection,
and retirement define one protocol. Concrete changes remain split by owner
in the five specs.

## Changelog

This log records changes to the proposed shared contract.

- 2026-10-15: Draft the shared identity boundaries and invariants. Preserve
  existing spec ownership, missing-ID limits, and stopped review loops.
