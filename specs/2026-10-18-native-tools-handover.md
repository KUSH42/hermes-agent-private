# Native tools handover — 2026-10-18

The installer is committed in `eae01969e59`. This follow-up fixes three stale
schema expectations. Runtime schema migration and concurrent TUI changes remain
outside this patch. The current branch is `dev`; its upstream is `private/dev`.

## Execution plan

Success requires the three reported tests to pass against the schema constant
owned by `hermes_state.py`. Migration checks must still verify preserved data and
searchable legacy tool fields. Record checks and unresolved broad failures here,
commit only this follow-up, and push the current branch to `private`.

| Task | Criterion | Dependencies | Bounded change | State | Verification and expected result |
| --- | --- | --- | --- | --- | --- |
| NT-SCHEMA-1 | Reproduce the three failures | None | Run the exact three schema test identities before edits. | complete | `schema-baseline.log`: all three fail with `assert 12 == 11`. |
| NT-SCHEMA-2 | Assert the current schema contract | NT-SCHEMA-1 | Import the owning constant in the three tests; preserve historical fixture versions and data/search assertions. | complete | All three pass on working schema 12 and committed schema 11. Wider checks: 318 passed, two pre-existing tool-count failures, no skips. |
| NT-SCHEMA-3 | Record evidence and handover | NT-SCHEMA-2 | Link the installer owners, record remaining suite limits, and update the blocked task evidence. | complete | Follow-up JSON/report and index link preserve historical broad counts and name remaining failures. |
| NT-SCHEMA-4 | Commit and push | NT-SCHEMA-3 | Commit this patch on `dev`; push to its configured private upstream. | complete | Fix/handover commit `317a9dd234d` is pushed to `private/dev`; `git ls-remote --heads private refs/heads/dev` matches local HEAD. |

## Owners and remaining work

The [native-tools index](2026-10-18-native-tools-index.md) owns task state.
The [installation spec](2026-10-18-native-tools-install-spec.md) owns acceptance.
The [installer report](native-tools-verification/install/report.md) and
[results](native-tools-verification/install/results.json) preserve the earlier
broad run. Its historical result remains 172 failed, 13 errors, 25,909 passed,
and 73 skipped. Do not rewrite that result after targeted fixes.

Two vision identities fail in that broad run and pass in isolation. Their broad
cause remains unverified. Repository-wide acceptance remains partial. The full
TUI directory, integration, and end-to-end suites remain outside these checks.

## Verification evidence

The initial schema failures use the canonical runner with the three exact
identities named in the installer report. The raw log remains local at
`specs/native-tools-verification/install/schema-baseline.log`.
Final results, source revision, UTC check time, and push status follow below.


## Follow-up result

The three schema expectations use `hermes_state.SCHEMA_VERSION`. They retain
historical fixture versions and continue to verify preserved rows and searchable
legacy tool fields. No production code or concurrent TUI work enters this patch.

Base revision: `eae01969e59`. Structured source hash and UTC check time:
[`schema-followup.json`](native-tools-verification/install/schema-followup.json).
The canonical runner uses Python 3.11.13 and four workers on Linux x86_64.

| Check | Command or procedure | Result |
| --- | --- | --- |
| Baseline | `scripts/run_tests.sh` with the three exact schema identities from the installer report | Three failures: `assert 12 == 11`. |
| Focused | Same three identities after repair | Three passed; no skips. |
| Committed-source compatibility | Preload `git show HEAD:hermes_state.py` through a temporary pytest plugin; run the same three identities with the canonical runner | Three passed on committed schema 11; no skips. Temporary plugin and snapshot are removed. |
| Wider check | `scripts/run_tests.sh tests/test_hermes_state.py tests/native_tools/test_registry.py tests/native_tools/test_install.py tests/test_model_tools_async_bridge.py::TestVisionDispatchLoopSafety::test_vision_dispatch_keeps_loop_alive tests/test_model_tools_async_bridge.py::TestVisionDispatchLoopSafety::test_two_consecutive_vision_dispatches` | 318 passed; two pre-existing tool-count failures; no skips. |

The two unchanged failures are
`TestMessageStorage::test_tool_response_does_not_increment_tool_count` and
`TestMessageStorage::test_tool_call_count_matches_actual_calls`. Both already
occur in `baseline.log` and `final.log`. The three repaired schema identities
pass in this wider check. The 105 native cases and two isolated vision cases
also pass. The two vision broad-context failures remain unverified.

No new full-suite baseline or final run occurs: this patch changes tests and
handover only, with no production code change. The earlier full default suite
does not run because project rules prohibit the complete TUI directory. Its
broad substitute and exclusions remain documented in the installer report.

Lint comparison reports three unchanged F401 diagnostics: unused `Path`, a local
`time`, and a local `sqlite3`. The same code/message pairs occur in `HEAD`.
No new lint diagnostic is added. Task-path diff and handover/report link checks
pass.

## Next action and recovery

Resolve the two vision failures in their broad-run context before another
explicitly authorized broad comparison. Keep the native install task blocked
on that unresolved gate. The bench child remains DRAFT; no next implementation
starts under this follow-up. Preserve all concurrent schema/TUI edits and the
pending shared handover. Find the new handover through the native-tools index.

This patch changes no durable runtime data. Recovery requires no database
rollback. If a later patch reverts these tests, it restores the stale hardcoded
expectations and can reintroduce the three failures on a newer schema.

Skill hygiene is skipped: no user-authored schema-testing skill owns this patch,
and no reusable fact needs a second owner. Project and feedback memories are
skipped because the owner constant, test reasons, and handover record the cause.
User/reference memories are skipped because no new lasting preference or pointer
needs storage. No dependency changes or new exception handlers belong to this
patch; the changed test file contains no existing exception handler.

## Publication

The configured upstream is `private/dev`. Fetch confirms that it is an ancestor
of local `dev`; the branch is 15 commits ahead before this follow-up. The user
explicitly requests commit and push. Use a normal push; preserve all unrelated
working-tree changes. Publish the installer commit and its local ancestors with
this follow-up. Record the actual pushed commit below after read-back.

Publication check at 2026-10-18T19:59:19.943377Z:
`317a9dd234d` is pushed to `private/dev`; remote read-back matches. The installer
commit and its ancestors are included. This publication record follows as a
documentation commit on the same branch. All unrelated dirty files remain local.
