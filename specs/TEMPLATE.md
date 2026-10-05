# Specification: <topic>

This template defines the structure for a new behavior contract. Replace
placeholders and follow [WORKFLOW.md](WORKFLOW.md). Remove template guidance
before approval. Mark inapplicable sections with a reason.

Status: DRAFT
Implementation: not started
Acceptance: unverified
Updated: <YYYY-MM-DD>
Source revision: <commit reviewed>
Implementation authorization: <not given, or user instruction and date>

## Contract and scope

State the problem, affected user, observable goal, and contract owned here.
List included behavior and non-goals. Link other owners instead of repeating
requirements. Identify the current behavior and its source evidence.

## Dependencies and decisions

Link prerequisites and dependent contracts. State dependency direction and
implementation order. Record assumptions, rejected alternatives, and reasons.
Resolve every behavior-changing question before approval.

## Requirements

Write one observable behavior per stable ID. Define the actor and trigger.

**R1. <Behavior and reason>.** Given <preconditions>, when <trigger>,
<actor> must <result>. <Side-effect and failure constraints>.

## States, interfaces, and failures

Define valid transitions, inputs, outputs, validation, error precedence,
concurrency, cancellation, teardown, persistence, restart, and compatibility.
Name existing code owners of defaults, limits, paths, and schemas.
State migration and rollback needs, or explain why they do not apply.

## Acceptance criteria

Map every requirement to at least one criterion. Each result must be
observable through the actual entry point. Copy the row for each criterion.

| ID | Requirements | Given / when / then | Method and environment | Pass condition |
| --- | --- | --- | --- | --- |
| AC1 | R1 | Given <fixture>, when <action>, then <result and side effects> | <test or manual procedure; environment> | <measurable result and failure condition> |

Assess success, boundaries, invalid inputs, failure, recovery, concurrency,
cancellation, teardown, restart, and compatibility. State why omitted cases
do not apply. Assess Hermes invariants from the workflow. For Textual, specify
focus, key handling, lifecycle, resize, and any real-terminal evidence needed.

## Verification and rollout

State exact commands or procedures, fixtures, required environments, and
limitations. Identify automated, integration, terminal, and operator checks.
Define release gates and rollback. Do not equate code completion with
acceptance.

## Evidence and remaining work

Record results only after checks run. Link dated reports and the open-work
entry for every incomplete criterion. Keep evidence bound to a source revision.

| Criterion | Result | Source revision | Evidence | Remaining gap |
| --- | --- | --- | --- | --- |
| AC1 | unverified | <revision or none> | <report link or none> | <check required> |

## Review record

Record each review's scope, findings, fixes, rejected findings with reasons,
and unresolved counts. Follow the workflow's approval and review-loop gates.
