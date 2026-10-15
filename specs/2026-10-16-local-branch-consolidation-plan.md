# Local branch consolidation

The user authorized consolidation into `dev` on 2026-10-16 and authorized
aborting the existing archive merge. This plan tracks integration only.
It does not authorize new product behavior or change spec approval states.

## Acceptance

- BC-AC1: Every local branch tip is reachable from `dev` after integration.
- BC-AC2: Runtime source matches `d01abcd9f5c`; obsolete archive code stays
  retired. Preserve equivalent commits without replaying their patches.
- BC-AC3: The webhook guide and its navigation links survive, with existing
  navigation retained. Relevant checks have recorded results.
- BC-AC4: The checkout ends clean on `dev`. No branches are deleted or pushed.

## Execution

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence or next action |
| --- | --- | --- | --- | --- | --- | --- |
| BC-T1 | BC-AC1, BC-AC2 | None | Save recovery refs and compare branch histories. | complete | `git cherry HEAD dev` reports every unique dev patch as equivalent. | All 137 dev patches are equivalent; web-renderer tip is already an ancestor. |
| BC-T2 | BC-AC2 | BC-T1 | Run a targeted runtime baseline. | in-progress | Canonical runner completes; record failures and skipped tests. | Run identity, streaming, completion, and renderer checks. |
| BC-T3 | BC-AC1, BC-AC2 | BC-T2 | Merge equivalent histories and archive ancestry without replacing current runtime code. | pending | `git diff d01abcd9f5c` has no runtime changes. | Archive has 11 conflicts against retired structures; retain current tree. |
| BC-T4 | BC-AC3 | BC-T3 | Merge webhook documentation and preserve current navigation. | pending | Guide exists, navigation links resolve, website checks pass or have explicit limits. | Three website files conflict. |
| BC-T5 | BC-AC1, BC-AC4 | BC-T4 | Verify, commit, and fast-forward dev to integration. | pending | Every local branch is an ancestor; checkout is clean on dev. | No push or branch deletion. |

## Evidence

Initial environment: Linux, Git 2.43.0. Runtime baseline: `d01abcd9f5c`.
The starting worktree is clean after the authorized `git merge --abort`.
All 137 commits exclusive to `dev` have equivalent patches in the baseline.
The web-renderer branch is already an ancestor of the baseline.
Archive completion regexes and performance registry exist in current code;
current motion and scrollbar rules supersede archive implementations.
The archive modifies deleted monolithic tool modules, so replaying it would
restore retired structures. Its history will remain reachable.

Full-suite verification is excluded because repository instructions prohibit
the full TUI suite. Targeted checks cover the retained runtime tree.
No new test is written, so the separate single-test step does not apply.
No deployment or durable application-data change occurs.

## Recovery

Recovery branches preserve the original dev tip and both observed identity
tips. Existing branch refs remain intact. Reverting integration commits is
the recovery path after promotion; no destructive reset is required.
