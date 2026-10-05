# Specification workflow

This file owns the spec lifecycle for this fork. A spec defines observable
behavior. Code owns runtime values. Reports record evidence. The index and
open-work register link to those owners and do not redefine requirements.

## Choose the scope

Use a spec when a change introduces a behavior contract, crosses subsystem
boundaries, changes persistent data, or needs staged acceptance. A routine
fix to an existing contract can cite that contract and state its acceptance
criteria in the task. Do not create a spec solely to satisfy a file count.

Before drafting, find the owning contract through [INDEX.md](INDEX.md).
Read applicable area instructions, immediate callers, and shared utilities.
Check the real behavior and its history before calling a difference a bug.
State the source revision, symptom, affected users, scope, and non-goals.
Separate observed facts from assumptions and proposals.

## Bounded adoption of existing specs

Do not rewrite the spec archive to introduce this workflow. Existing specs
remain valid references without template conversion. Apply the workflow when
creating a contract, changing its behavior, or preparing it for implementation.

For the initial Textual adoption batch, use these limits:

- Inventory filenames and existing index entries without reading every spec.
- Select at most three primary specs for the next planned Textual work.
- Read at most two additional specs that own immediate dependencies.
- Edit only the three selected specs and required workflow or index entries.
- Preserve unrelated, implemented, and historical specs unchanged.

Prioritize contracts that block the next task or define its user-visible
behavior. Record other candidates as links with a reason for deferral. Do not
infer approval, implementation, or acceptance from a filename or index entry.
If a dependency requires more reading or an out-of-batch edit, record the
blocker and stop that contract's adoption. Do not expand the batch silently.

Use one working agent for the batch. A single review does not start subagents.
If the user requests a review loop, use fresh reviewers sequentially and cap
this initial batch at two passes. Stop earlier at zero unresolved findings.
If findings remain after two passes, keep affected contracts `DRAFT` and list
the remaining findings. The general review-loop maximum is not a target.
Do not start the next batch automatically.

## Files and ownership

Use these files for new work. Preserve stable requirement IDs after approval.

| File | Owns |
| --- | --- |
| `SPEC-<topic>.md` | One behavior contract, requirements, acceptance criteria |
| [TEMPLATE.md](TEMPLATE.md) | Starting structure for new contracts |
| [INDEX.md](INDEX.md) | Topic-to-owner links and dependency navigation |
| [OPEN-WORK.md](OPEN-WORK.md) | Incomplete work linked to requirement IDs |
| `reports/<topic>-YYYY-MM-DD.md` | Dated review or acceptance evidence |

Index each tracked design spec exactly once under its topic. Link related
contracts and state dependency direction in the owning spec. Do not copy
status into the index. The spec metadata is the status owner. Record a report
link in the spec and link remaining criteria from open work.

If another document contradicts a contract, check both documents' commit
dates. Follow the later document, explain the choice, and flag the older
text. An explicit user correction takes precedence. Mark superseded
requirements with replacement links; do not silently erase their history.

## Status and authorization

Track three independent fields in each new spec. The metadata date records
its last update. Evidence timestamps use UTC RFC 3339 with a `Z` suffix.

| Field | Values | Meaning |
| --- | --- | --- |
| `Status` | `DRAFT`, `APPROVED` | Whether the current contract passed review |
| `Implementation` | `not started`, `partial`, `complete` | Code coverage of the contract |
| `Acceptance` | `unverified`, `partial`, `passed`, `failed` | Evidence for the required criteria |

A new spec starts as `DRAFT`, `not started`, and `unverified`. A review with
zero unresolved findings sets `APPROVED`. Approval means the contract is
ready; it does not authorize implementation. Record the user's implementation
instruction in `Implementation authorization`. Never infer permission to deploy
or contact external services from spec approval.

Implement only an approved contract with explicit implementation authorization.
If the contract lacks approval, ask before implementation. Approval and
previous authorization remain valid across sessions while scope stays the
same. Do not ask again for actions already authorized within that scope.

If an approved behavior changes, return the spec to `DRAFT`, identify the
changed requirement IDs, and review the changed contract and dependencies.
Retain earlier evidence with its revision. Mark evidence for changed criteria
unverified; unaffected evidence can remain valid with an explicit reason.
Editorial corrections alone do not reset approval.

Historical specs can retain their original status syntax. On adoption, map
review, implementation, and acceptance from evidence. Never infer approval
from `implemented` or a skill changelog. Preserve the original source and
status in a provenance note.

## Draft behavior before implementation details

Give each requirement a stable ID, such as `R1`. State the actor, trigger,
preconditions, observable result, and prohibited side effects. Define state
transitions, failure handling, cancellation, restart, and concurrency when
applicable. Name the existing owner of each default, limit, schema, and path.

Describe API and data contracts where callers need them. Include input
validation, error results, compatibility, migration, and rollback where
applicable. State dependency order and the minimum implementation scope.
Keep suggested code separate from required behavior. Test names and proposed
helpers cannot replace the contract.

## Acceptance criteria

Give each criterion a stable ID, such as `AC1`, and link its requirement IDs.
Every requirement must have evidence planned. A criterion must contain:

- Preconditions and concrete input or fixture.
- Action through the actual entry point.
- Observable result, including state and side effects.
- Failure condition or a measurable pass threshold.
- Verification method, environment, and evidence location.

Use Given/When/Then for behavior. For a performance target, state the metric,
workload, measurement method, hardware constraints, and threshold. Do not write
"fast," "works correctly," or a required count of tests as acceptance.
A test must fail when the required behavior breaks, including its effect on
users or data. Use behavior checks, not source-text scans or helper-name tests.

Include success, boundary, invalid input, failure, and recovery cases when
applicable. Add cancellation, teardown, concurrent events, restart, and
compatibility checks where the contract crosses those boundaries. Mark an
inapplicable category with a reason instead of inventing extra requirements.

For Hermes changes, assess these invariants and cite the root or area owner:

- Stable conversation prompts and toolsets, with cache-aware state changes.
- Valid message role ordering and no injected mid-loop user messages.
- Profile isolation through two homes in an A→B→A sequence.
- Session-scoped surface availability without process-env assumptions.
- Existing configuration UX, secret handling, and the capability footprint.
- Real imports and real paths for filesystem, network, and resolution changes.

## Textual acceptance

Textual is the primary terminal UI. Read `tui-development` and verify its
framework version and source paths against the checkout. Historical Textual
references remain useful design evidence; their code snippets and old test
commands are not current implementation authority. Do not use Ink.

For each affected UI flow, define input, focus owner, visible result, and
focus after completion or cancellation. Cover printable keys inside text
entry, Escape behavior, modal interruption, and selection preservation when
applicable. Include streaming completion, errors, session changes, mount and
unmount, timer and worker cleanup, and resize where the flow depends on them.

Use Textual `run_test` and Pilot to check mounted widget behavior. Specify
small and large terminal dimensions, themes, Unicode handling, reduced
motion, and content sizes when they affect the requirement. Choose concrete
values in the owning spec; do not import historical dimensions blindly.

Use a real pseudo-terminal (PTY), with tmux where available, for terminal
probes, signal-driven resize, focus escape sequences, ANSI ordering, and
scrollback behavior. Record terminal type, dimensions, OS, and reproduction
steps. Headless tests cannot establish those criteria. Run a focused terminal
pass after headless checks; report disagreements and blocked checks.

If source or a required harness is absent, mark acceptance unverified and
record the gap in [OPEN-WORK.md](OPEN-WORK.md). Do not restore source, add a
framework, or switch UI implementations during a spec-only task.

## Review

A single review uses the current session. A review loop starts only on the
user's request. Each loop pass uses a fresh reviewer with no earlier-pass
context. Give the reviewer the spec, owning contracts, relevant instructions,
and verification context. The reviewer reads and reports; the parent edits.
Do not start additional agents outside the user's authorization.

Review scope, ownership, dependency conflicts, state transitions, failures,
acceptance coverage, realistic verification, and completion claims. Report
each finding with severity, section or requirement ID, the problem, and the
required correction. Use these severities:

- HIGH: contradiction or behavior an implementer must guess.
- MEDIUM: ambiguous or unverifiable text with clear intent.
- LOW: wording or format issue that does not change behavior.

Fix HIGH, then MEDIUM, then LOW. Reject a finding only with a recorded
one-sentence reason. Rejected findings do not count as unresolved.
Record each pass's findings, fixes, rejections, and remaining counts.
Stop at zero unresolved findings of every severity or after five passes.
At five passes with remaining findings, keep `DRAFT` and report the blockers.
Do not label a spec approved because the pass limit was reached.

Spec review changes the requested spec only. When the user also authorizes
workflow or index maintenance, update those documents within that scope.
Never write production code or tests from a review request alone.

## Implementation and completion

Before implementation, record the approved revision and authorization.
Follow the root and area test rules. Link each requirement and acceptance
criterion to its implementation and verification evidence. Evidence must
identify the source revision tested; results from another checkout do not
prove this checkout passes.

Record the exact command or manual procedure, environment, result, skips,
and evidence location. Distinguish mocks, local integration, real terminal,
remote service, and operator checks. A green unit suite cannot replace a
required integration or terminal check.

Set `Implementation: complete` only when all required code exists. Set
`Acceptance: passed` only when every mandatory criterion passes for the
reported revision. A blocked mandatory check prevents acceptance from
passing. Keep separate release or operator gates open until their evidence
exists. Report partial completion and the specific remaining criterion IDs.

Before handoff, check local links, requirement coverage, metadata, ownership,
and open-work entries. Update affected user docs when behavior changes.
Commit verified work under the root git rules. Report what changed, evidence,
remaining gaps, and skipped checks.
