# Reported test failure repair plan

The user requests repairs for the 32 failures recorded in the
[registry report](native-tools-verification/repairs/registry/report.md).
The scope includes those failures, their owners, and regression checks.
Existing working-tree edits stay outside the repair commit.

## Acceptance

RF-AC1: All 32 recorded failing cases pass with the canonical test runner.
RF-AC2: The default suite has no new failures caused by this repair. Record
all failures, skips, and incomplete coverage without claiming full acceptance.
RF-AC3: Preserve existing working-tree changes and commit only this repair.

## Execution

| Task | Owner | Depends on | Bounded change | State | Verification | Evidence and next action |
| --- | --- | --- | --- | --- | --- | --- |
| RF-T1 | RF-AC1 | None | Diagnose recorded traces and current baseline. | complete | Default runner before edits. | `failure-repair-verification/baseline.log`; xdist ends with exit 3. |
| RF-T2 | RF-AC1 | RF-T1 | Repair source defects and stale test fixtures. | complete | Each changed test alone, then affected files. | [Repair evidence](failure-repair-verification/report.md): 32 reported cases and 684 affected cases pass. |
| RF-T3 | RF-AC2 | RF-T2 | Verify the final default suite once. | complete | Default runner after edits. | 13,465 passed, 3 baseline failures, 14 skips; acceptance remains partial. |
| RF-T4 | RF-AC3 | RF-T3 | Review scoped diff, hygiene, and commit. | complete | Diff and status checks. | Staged scope contains only 15 repair files; Git records the resulting commit. |

## Environment and limits

The source base is `beb5833b291` on the current branch. The test runner uses
Python 3.11.13 with four workers. The installed ACP package is 0.8.1; the
tracked optional dependency requires 0.9.0. Correcting the local package does
not require a dependency declaration change. No deployment or durable data
migration occurs; recovery uses a separate revert after authorization.

## Diagnosis checkpoint

The targeted baseline on Python 3.11.13 reports 24 failures and 215 passes
without skips (`targeted-baseline.xml`). This selection covers the recorded
owner files; ACP server cases remain in the full baseline. The two reported
main-model cases pass in isolation, which points to process-global provider
health state. The suite reset fixture does not clear that state.

The current fork retains pip installation detection and its update caller.
Restore the missing PyPI helper rather than remove those current contracts.
The Slack registry assigns `q` to `queue`. Canonical names fill the
50-command capacity before that alias. Test alias inclusion with a bounded
registry fixture, while the existing capacity test checks the full registry. File tokens use `shlex.quote`; test shell round trips
rather than a specific quote character. Banner branding comes from the
active skin; give the banner test explicit synthetic branding.

`docs/motion-concept.md` owns the BANNER startup lifecycle. The context
warning fixture bypasses initialization, so supply the missing event and
prelaunch flag in that fixture. No startup lifecycle behavior change is
required. The status formatter must read compression count before either
width branch, so wide status rows retain background task counts.

## Baseline result

The default run ends with exit 3 after 1,048.24 seconds: 507 failed,
28,582 passed, 76 skipped, and 13 errors. Pytest reports an xdist internal
error while a TUI worker finishes. The attempted stop occurs after pytest
has already exited and changes nothing. The run covers about 68% of the
42,337 collected cases. Other work adds an unrelated TUI test during the
run, which limits broad-suite attribution. Full coverage remains unverified.

## Final acceptance

RF-AC1 passes: the exact 32-case selection passes, and the 684-case
regression gate passes without skips. RF-AC2 remains partial: all three
final failures also occur in the baseline, but full coverage remains
unverified. RF-AC3 passes through the scoped 15-file commit; unrelated edits remain outside it. The
[verification report](failure-repair-verification/report.md) records source
changes from other work, the differing baseline console/XML counts,
checks, skips, and hygiene results.
