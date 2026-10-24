# [Area] — [Name] Spec

**Status:** DRAFT
**Implementation:** not started <!-- not started | partial | complete -->
**Acceptance:** unverified <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** YYYY-MM-DD
**Branch base:** `<branch>`
**Source revision:** `<commit used to check source locations>`
**Concept owners:** `<document and clause IDs, or none with reason>`
**Addresses:** [Issue IDs or feature refs]
**Test file:** `tests/<area>/test_<name>.py`
**Estimated tests:** N

---

## Summary

One paragraph: what this spec does and why. No implementation details here.

## Scope and owners

Name the affected surfaces, exclusions, dependencies, and superseded clauses.
Cite shared definitions from their owning concepts. If no concept applies,
explain whether the change needs a shared contract. Record any required
concept amendment without changing the concept through this spec.

---

## [ISSUE-ID] — [Short title]

### Problem

What is broken or missing. Include file path and line numbers where relevant.

```python
# current code showing the issue
```

### Fix

Exact change required. Diff-style or prose + snippet. Include all edge cases.

```python
# replacement code
```

### Behavior table (if applicable)

| Input | Condition | Expected |
|-------|-----------|----------|
| ...   | ...       | ...      |

### Acceptance criteria

Give each criterion a stable ID, such as `ISSUE-ID-AC1`. Keep the ID when
wording changes. Each entry states all five:

- Precondition and concrete input or fixture.
- Action through the real entry point (not a private helper).
- Observable result, including state and side effects.
- Failure condition or a measurable pass threshold.
- Verification: method, environment, evidence location.

If the criterion depends on ANSI ordering, resize signals, focus escapes, or
scrollback, Pilot (`run_test`) cannot prove it. Name a real PTY check (tmux
where available) and record terminal type, size, and OS. Otherwise mark the
criterion unverified.

### Tests (N)

- `test_name` — what it asserts, and why the behavior matters
- `test_name` — what it asserts, and why the behavior matters

---

## [ISSUE-ID] — [Short title]

<!-- repeat section for each issue -->

---

## Implementation order

Use one execution list for this scope. Record bounded, independently
verifiable tasks below. If a separate plan owns execution across child specs,
replace the task table with a link to that plan. Keep acceptance criteria and
evidence in their owning specs. Task order can change when evidence requires
it; update dependencies and the reason in the same change.

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| ISSUE-ID-T1 | ISSUE-ID-AC1 | None | Describe one reviewable change. | pending | Name an exact command or procedure; cite the criterion's expected result. | Not run; name the next action. |

Use `pending`, `in-progress`, `blocked`, or `complete` for task state.
If a task is blocked, state the cause and next action. Before marking a task
complete, link its result and disposition for any incomplete verification.
A complete task does not imply passed acceptance.

If a task runs in a git worktree, add a merge task as one of the last
tasks. It merges the worktree commits into the spec's branch base, reruns the
targeted tests there, and removes the worktree. If the worktree holds no
commits, the task records that and removes the worktree. Evidence measured in
the worktree names the worktree revision.

## Verification evidence

Account for every acceptance criterion in this table. Keep expected behavior
in the criterion; record observed behavior here. A report can own detailed
logs and measurements. Link the report instead of copying its results.

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| ISSUE-ID-AC1 | unverified | Not run | Not recorded | Name the check. | No evidence yet. | Name the missing check. |

Use `unverified`, `passed`, `failed`, or `deferred` for each result. A deferred
result must cite the user decision; deferral does not count as passing.
Derive the header's `Acceptance` field from all criterion results using the
first matching rule below. A deferred criterion remains unresolved.
Never infer acceptance from task state or spec approval.

| Criterion results | Header acceptance |
| --- | --- |
| At least one criterion fails. | failed |
| At least one criterion exists, and every criterion passes. | passed |
| At least one criterion passes, and another remains unverified or deferred. | partial |
| No criterion passes or fails, including when no criteria exist yet. | unverified |

Record the exact tested commit and any uncommitted changes. After a relevant
change, mark affected evidence unverified and name the checks to renew.
Record baseline failures separately from new failures. Follow
[project testing rules](../AGENTS.md#testing-workflow) for test selection,
baseline runs, focused checks, and excluded suites. Use
`scripts/run_tests.sh` for pytest checks. Record terminal type, dimensions,
and OS for a real PTY check; record provider and model for a provider check.
Exclude credentials and personal data from evidence.

## Rollout and recovery

If deployment or durable data changes, name rollout prerequisites, stop
conditions, recovery steps, and operational checks. State irreversible
effects before the steps. Otherwise explain why this section does not apply.

## Open decisions

List unresolved behavior or ownership and the decision required before
approval. If no decisions remain, write `None`. Planning and approval do not
authorize implementation.

---

## Change control

If an `APPROVED` or `IMPLEMENTED` spec changes required behavior, set `Status`
back to `DRAFT`. Name the changed issue IDs and mark their evidence unverified.
Reassess `Implementation` against the revised requirements: use `not started`
when no required changes exist in code, `partial` when only part exists, and
`complete` when all required changes exist. Derive `Acceptance` from the
[criterion results](#verification-evidence). Editorial fixes preserve approval
and valid evidence. Review and explicit implementation authorization are
required before implementing the revised behavior.

---

## Test file layout

```python
# tests/<area>/test_<name>.py

class TestIssueA: ...   # N tests
class TestIssueB: ...   # N tests
# Total: N tests
```

Match the affected module's test conventions. For Textual tests, prefer
`_FakeInput`, `types.SimpleNamespace`, or targeted mocks. Use a mounted app
only when the criterion requires one. A headless test cannot replace a
required real-terminal check.
