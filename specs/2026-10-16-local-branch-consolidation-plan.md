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
| BC-T2 | BC-AC2 | BC-T1 | Run a targeted runtime baseline. | complete | Canonical runner completes; record failures and skipped tests. | 658 passed in 71.25 seconds; no skips. |
| BC-T3 | BC-AC1, BC-AC2 | BC-T2 | Merge equivalent histories and archive ancestry without replacing current runtime code. | complete | `git diff d01abcd9f5c` has no runtime changes. | Dev, original identity, and archive histories merged with the current tree retained. |
| BC-T4 | BC-AC3 | BC-T3 | Merge webhook history, reuse the newer guide, and recover missing navigation links. | complete | Guide exists, navigation links resolve, website checks pass or have explicit limits. | Seven navigation links resolve. English build passes; remaining build stopped by user request. |
| BC-T5 | BC-AC1, BC-AC4 | BC-T4 | Verify, commit, and fast-forward dev to integration. | complete | Every local branch is an ancestor; checkout is clean on dev. | Dev promoted to db0750e5e9e; branch-union missing count is 0; working tree is clean. |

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

Runtime baseline command: `scripts/run_tests.sh
tests/agent/test_tool_call_identity.py
tests/agent/test_tool_response_boundaries.py
tests/agent/test_tool_response_identity_lifecycle.py
tests/cli/test_stream_partial_flush_integrity.py
tests/tui/test_invariants.py
tests/tui/test_tool_generation_identity_projection.py
tests/tui/test_file_result_model.py tests/tui/test_completion_context.py
tests/tui/test_frame_scheduler.py tests/tui/test_web_interpretation.py`.
Log: `/tmp/hermes-consolidation-runtime-baseline.log`.

Website baseline first fails because Docusaurus is absent. Installing from
the unchanged lockfile succeeds. The next baseline fails because generated
`src/data/skills.json` is absent; lifecycle scripts were disabled during
dependency installation. Run the existing prebuild explicitly for final
verification. Logs: `/tmp/hermes-consolidation-website-baseline.log` and
`/tmp/hermes-consolidation-website-install.log`.

The newer webhook guide owns the content. Reuse
`website/docs/guides/webhook-github-pr-review.md` instead of adding an older
duplicate. Retain existing sidebar entries, tool counts, and platform lists.

Final runtime verification: the same 658 tests pass in 71.26 seconds, with
no skips. Log: `/tmp/hermes-consolidation-runtime-final.log`.
The runtime tree still matches `d01abcd9f5c`. Only three website documents
and this plan differ. All local branch tips are ancestors of integration.
Seven integration navigation links resolve to existing documents.

The user requested stopping the website build and committing immediately.
The English build passes after explicit prebuild. The remaining locale
builds are unverified. Log: `/tmp/hermes-consolidation-website-final.log`.
No further build is authorized in this task.

Skill and memory hygiene: skipped. No runtime API, reusable skill method,
lasting correction, or project fact outside this tracked plan is introduced.
No TUI implementation is changed relative to the retained runtime baseline.

## Recovery

Recovery branches preserve the original dev tip and both observed identity
tips. Existing branch refs remain intact. Reverting integration commits is
the recovery path after promotion; no destructive reset is required.
