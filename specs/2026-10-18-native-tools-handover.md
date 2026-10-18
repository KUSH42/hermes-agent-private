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


## Tool-count repair plan

The user requests repair of the two remaining state tests. Success requires the two stale tests to follow the current counter contract
while preserving chat-message counts. Counter contracts conflict across test
files; caller and history evidence resolve that conflict before edits. Preserve unrelated schema/TUI work in `hermes_state.py`.

| Task | Criterion | Dependencies | Bounded change | State | Verification and expected result |
| --- | --- | --- | --- | --- | --- |
| NT-COUNT-1 | Reproduce and resolve counter semantics | None | Inspect append/rewrite owners, callers, competing tests, and defining history. | complete | Both failures reproduce. Each contract has one test file; the April 20 defining lines are newer than March 7, so WR-004.7 selects the existing call-plus-result counter. |
| NT-COUNT-2 | Align counter regression checks | NT-COUNT-1 | Align only the two stale test names, reasons, and assertions with the unchanged owner. | complete | Both renamed tests pass; the complete state and counter-contract modules pass within 323 wider cases, with no skips. |
| NT-COUNT-3 | Verify and record | NT-COUNT-2 | Run state/native checks; record the already-started broad baseline and explain omitted checks for this test-only patch. | complete | Both focused cases and all 323 wider cases pass without skips. The broad baseline is recorded below; no broad final runs for this test-only patch. |

The default full suite is excluded because project rules prohibit a full TUI
directory run. The baseline broad command is
`timeout 1200 scripts/run_tests.sh --ignore=tests/tui`, with output in
`native-tools-verification/install/tool-count-baseline.log`. No production edit
starts before baseline collection loads the unchanged owner code.


### Counter ownership decision

The two contracts each have one defining test file. The conflicting tests in
`tests/test_hermes_state.py` date to `3b43f7267a1f` on 2026-03-07. The defining
lines in `tests/hermes_state/test_session_db.py` and the current append logic
date to `77933c78e16d` on 2026-04-20. WR-004.7 selects that newer contract.
The archived `tui-history-session-ux-spec.md` section C10 records the same
implemented branch behavior; its DRAFT status does not authorize new runtime
work. This patch implements no archived proposal.

`append_message` counts user/assistant messages toward `message_count`, call
entries toward `tool_call_count`, and each tool-result message toward
`tool_call_count`. The persisted name is misleading: this is not a count of
unique tool executions. `replace_messages` also derives counters differently.
A uniform unique-call metric needs a separate behavior decision and migration
scope; this patch does not silently change either owner.

The two renamed tests now verify one standalone result contributes one tool
activity and no chat message, while two call entries plus two results contribute
four tool activities and one assistant message. They preserve all message rows
and leave production code, existing counters, and concurrent schema/TUI work
unchanged. The superseded March expectations are removed rather than blended
with the newer contract.


### Tool-count verification

The focused baseline reproduces both failures as `assert 1 == 0` and
`assert 4 == 2`. The two corrected tests pass by exact node ID. The canonical
wider run reports 323 passed, zero failures, and zero skips:

```bash
scripts/run_tests.sh tests/test_hermes_state.py tests/hermes_state/test_session_db.py tests/native_tools/test_registry.py tests/native_tools/test_install.py tests/test_model_tools_async_bridge.py::TestVisionDispatchLoopSafety::test_vision_dispatch_keeps_loop_alive tests/test_model_tools_async_bridge.py::TestVisionDispatchLoopSafety::test_two_consecutive_vision_dispatches
```

The original two test identities are renamed to state the selected behavior:
`test_tool_response_increments_tool_count_without_adding_chat_message` and
`test_tool_call_count_includes_call_and_result_entries_for_activity_totals`.
No assertion is removed without a replacement: the tests assert counter totals
and additionally assert that tool results do not inflate chat-message counts.

Structured evidence: [`tool-count-followup.json`](native-tools-verification/install/tool-count-followup.json).
Raw logs use `tool-count-focused-baseline.log`, `tool-count-focused.log`, and
`tool-count-final.log` in the same directory. All raw logs remain local.
Lint retains the same three existing unused-import diagnostics; there are no
new diagnostics. Diff checks pass. The non-TUI broad baseline finishes with 172 failed, 13 errors, 25,909 passed, 73 skipped. No second broad run is required for this test-only repair;
no production file is changed or committed by this task.

The two tool-count failures are resolved under the current contract. The prior
318-pass/two-failure schema check remains historical evidence. The unresolved
vision broad-run context still blocks a repository-wide acceptance claim.
Skill and memory hygiene remains skipped: code, test history, and this decision
record own the finding; no additional lasting fact needs a second owner.

The broad baseline above includes the original two failures. It is not a
post-fix suite result. All 323 targeted post-fix cases pass, including both
renamed tests and the independent current-contract tests. Publication uses
commit subject `test(tests): align tool counters with the current contract`
on `dev`, followed by a normal push to its configured `private/dev` upstream.
