# Repository acceptance repair plan

The user requests repair of the three failures, fourteen skips, and incomplete
coverage in the [previous report](failure-repair-verification/report.md).
This plan owns execution. Existing working-tree changes stay preserved.

The user narrows repair scope after the full baseline exposes more than
1,300 failure markers: "Fix the reported cases; record the backlog."
Repair the three named failures and fourteen recorded skips. Record newly
exposed failures without changing their owners.

The user then requests repair of the two affected-file baseline failures.
`specs/archive/spec-ps-unify.md` PS-UN-2 owns paste remainder insertion;
`specs/archive/spec-dd-policy.md` DD-PL-1 owns configured folder globs.
Both specs are `IMPLEMENTED`. `docs/composer-concept.md`'s relay table owns
the `parse_dragged_file_paste` to `FilesDropped` boundary. Restore those two
behaviors and verify the current event relay. Other backlog items stay deferred.

## Acceptance

AR-AC1: The three named failing cases pass with the canonical runner.
AR-AC2: Each of the fourteen recorded skips executes successfully, or has an
explicit unresolved prerequisite recorded. Removing a skip is not evidence.
AR-AC3: The default runner reaches completion. Record every failure, skip,
exclusion, and unexecuted test; do not infer acceptance from an early stop.
The wider failure backlog is explicitly outside repair scope.
AR-AC4: Commit only verified repair changes on the current branch. Preserve
unrelated edits and push nothing.
AR-AC5: Both affected-file failures pass. Paste remainder reaches the input
cursor through `FilesDropped`; folder globs require the configured opt-in.

## Execution

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence or next action |
| --- | --- | --- | --- | --- | --- | --- |
| AR-T1 | AR-AC1, AR-AC2, AR-AC3 | None | Diagnose current full baseline and recorded skips. | complete | `scripts/run_tests.sh -q -ra --junitxml=specs/acceptance-repair-verification/baseline.xml`. | Baseline stalls at 98%; interrupted after 130 seconds without progress. XML records 2,921 failures, 184 errors, 111 skips. Final verification needs thread timeouts. |
| AR-T2 | AR-AC1 | AR-T1 | Repair confirmed source defects and stale test inputs. | complete | Run each changed test alone, then affected files; zero failures. | Named cases pass. Corrected parameterized test passes four cases. `repaired-gate.xml` records 312 passes without skips. |
| AR-T3 | AR-AC2 | AR-T1 | Resolve skip prerequisites without weakening assertions. | complete | Execute recorded skipped cases and record results. | All 49 selected checks pass without skips in `previous-skips.xml`; includes expanded plugin discovery and Matrix cases. |
| AR-T4 | AR-AC3 | AR-T2, AR-T3, AR-T6 | Verify the supported default selection after repairs. | complete | Canonical runner with thread timeouts completes; account for all outcomes. | All 42,112 cases have terminal outcomes. Exit 1: 2,628 failures, 28 errors, 97 skips, one xfail. [Report](acceptance-repair-verification/report.md) records exclusions and 144 unattributed changed outcomes. |
| AR-T5 | AR-AC4 | AR-T4 | Review diff, update evidence and hygiene, commit scoped changes. | complete | Diff checks and scoped commit; unrelated edits remain. | Verified exact 16-file scope, privacy, hashes, and links. Only the owned app relay line enters the commit; Git records the resulting revision. |
| AR-T6 | AR-AC5 | AR-T1 | Restore PS-UN-2 cursor insertion and DD-PL-1 directory globs with current fixtures. | complete | Both named cases and a real event relay check pass. | Four focused cases pass in `two-existing.xml`; mounted drop-echo test passes in `drop-echo.xml`. `repaired-gate.xml` records 312 passes. |

## Environment and evidence

The starting commit is `8e09f8afb7a`. The canonical runner selects four
workers and excludes integration and end-to-end directories. Those exclusions
remain outside default-suite acceptance. Raw evidence stays local because it
can contain machine paths. A tracked report will record sanitized summaries.

The baseline starts against existing uncommitted CLI and TUI edits. Concurrent
changes can limit attribution; record that limit with final evidence.

## Criterion evidence

Each criterion has its own evidence; broader project acceptance stays partial.

| Criterion | Result | Evidence |
| --- | --- | --- |
| AR-AC1 | passed | Six final-run variants cover all five requested failure records, including AR-AC5. |
| AR-AC2 | passed | All 49 expanded prior-skip checks pass both focused and broad verification. |
| AR-AC3 | passed | Every one of 42,112 collected cases starts and has a terminal outcome; exclusions remain unverified. |
| AR-AC4 | passed | The commit containing this plan records the verified 16-file scope; the pre-edited app contributes only the relay line. Unrelated edits remain outside that scope. |
| AR-AC5 | passed | Both folder opt-in values and cursor event relay pass; repaired-file gate passes 312 cases without skips. |

The [verification report](acceptance-repair-verification/report.md) links the
case backlog, outcome counts, source hashes, command, environment, and limits.
