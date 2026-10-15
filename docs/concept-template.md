# [Surface] concept

**Status:** DRAFT
**Version:** 0.1
**Date:** YYYY-MM-DD
**Source baseline:** `<branch>` at `<commit>`
**Scope:** `<shared surface or protocol>`
**Authority:** proposed; existing owners retain authority until an approved
ownership transfer.

State the problem, the users affected, and the intended result in one
paragraph. A concept owns shared vocabulary, boundaries, lifecycle rules,
and invariants. Concrete changes, execution tasks, and acceptance evidence
belong to their linked specs and plans.

## Purpose and scope

Explain why the surface needs a shared contract. Name the included surfaces,
exclusions, and user-visible outcomes. Cite neighboring contracts whose
responsibilities remain separate.

## Authority and related contracts

Name the current owner of each shared rule. If this draft transfers
ownership, state which clauses transfer and how dependent specs will cite
the new owner. Approval alone must not imply that the transfer is complete.

| Contract or fact | Current owner and clause | Proposed relationship or transfer | Unresolved decision |
| --- | --- | --- | --- |
| `<shared fact>` | `<document and clause>` | Retain ownership or name the exact transfer. | Name the decision, or write `None`. |

## Vocabulary and boundaries

Define each term once. Give terms precise boundaries and exclusions. Cite
existing definitions instead of copying them. Keep wire schemas and exact
signatures in their detailed owner unless this concept already owns them.

| Term | Meaning and boundary | Owner |
| --- | --- | --- |
| `<term>` | State what the term includes and excludes. | This clause or another named owner. |

## Model and responsibilities

Describe the smallest model that explains the surface. Use axes only when
independent state dimensions help explain behavior. Define valid combinations
and forbidden couplings. Use a diagram only when it adds useful information.

| Component or actor | Owns | Receives from | Must preserve |
| --- | --- | --- | --- |
| `<component>` | Name one responsibility. | Name the producer or owner. | Cite the relevant invariant. |

## Lifecycle and interactions

Describe creation, active use, completion, cancellation, retries, and cleanup
where applicable. Name the actor for each transition. State ordering,
concurrency, restart, and stale-event rules when those rules cross owners.
If the surface has no lifecycle, explain why and omit the transition table.

| Current state | Event and condition | Responsible actor | Next state and observable effect | Rejected or stale event behavior |
| --- | --- | --- | --- | --- |
| `<state>` | `<event and condition>` | `<actor>` | State the result. | State the bounded behavior. |

## Invariants

Give each shared rule a stable, surface-prefixed clause ID. State its scope,
condition, required behavior, and observable violation. Cite enforcement or
verification owners. If no check exists, label the gap explicitly.

| Clause ID | Condition and required behavior | Observable violation | Enforcement or verification owner |
| --- | --- | --- | --- |
| SURFACE-I1 | State one rule shared by the named owners. | State how a violation appears. | Cite a check or record an open gap. |

## Failure and recovery

State how each failure affects user work, data, and service state. Name the
recovery actor and safe next action. Preserve error visibility under the
[project error-handling rules](../AGENTS.md#code-quality).

| Failure ID | Trigger | Observable failure and risk | Recovery actor and action | Contract or verification owner |
| --- | --- | --- | --- | --- |
| SURFACE-F1 | Name a concrete failure. | State the effect. | State the safe action. | Cite the owner or an open gap. |

## Compatibility and adoption

State which guarantees existing consumers retain during adoption. Name
ordering dependencies and behavior before all consumers adopt the contract.
Record rollout and recovery owners when deployment or durable data changes.
Link exact migration steps from the relevant change spec.

## User scenarios and contract checks

Show representative user actions and observable outcomes. Link each scenario
to shared clauses and an owning spec or check. Include failure and recovery
scenarios when applicable. Avoid a second acceptance checklist here.

| Scenario | Shared clauses | Observable outcome | Spec or check owner |
| --- | --- | --- | --- |
| `<action and condition>` | SURFACE-I1 | State the expected user result. | Cite the owner or an open gap. |

## Known drift and open decisions

Separate intended behavior from observed implementation. Label each entry as
an observation, assumption, or unknown. Record the source revision and the
decision or evidence required. Unresolved behavior or ownership blocks
approval; a missing implementation check remains an explicit evidence gap.

| ID and kind | Source or evidence | Gap or unresolved question | Required disposition and owner |
| --- | --- | --- | --- |
| SURFACE-D1, unknown | Cite a document, revision, or report. | State the question. | Name the next action and actor. |

## Review and change control

Follow [project concept rules](../AGENTS.md#spec-structure-and-concepts) and
the existing owner's approval requirements. Record review findings and
ownership reconciliation here. A template does not approve the resulting
concept, start a review loop, or authorize implementation. Keep review
allowances with their existing owners.

Before adoption, reconcile transferred definitions and dependent citations.
Concept approval does not approve dependent change specs or prove runtime
acceptance. Link the execution plan and evidence from their owning specs.

## Changelog

Record changes to the shared contract and the affected clause IDs.

- YYYY-MM-DD: Draft the shared contract; record existing owners and open
  decisions.
