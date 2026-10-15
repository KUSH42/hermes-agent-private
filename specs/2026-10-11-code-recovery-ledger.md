# Code recovery ledger (Part 1: integration candidates, stashes, branches, audits)

Date: 2026-10-11
Branch: `feat/textual-migration`
Inspected HEAD: `8d33f8a5ca4` (Part 1); `b01518a47ee` (Parts 2 and 3)

## Scope and result

Recover dropped work or adapt its behavior. Gateway removal remains deferred.
This pass compares the four interceptor, compaction, and timeout candidates.
No production code changes, cherry-picks, stash application, or deletion ran.

A `git cherry` plus sign means the patch is absent. It does not establish
that the behavior is absent. Preserve every recovery source during this audit.

## Integration candidates

The dispositions below apply only to the named behavior. Unresolved means
that comparison or verification remains incomplete.

| Source commit | Disposition | Evidence or next action |
|---|---|---|
| `f87d1ac301a` | Adapted | `e6e872e48fa` restores raw response visibility. Prior targeted checks pass. |
| `cb9f23e8db6` | Adapted for code-only reuse | `e6e872e48fa` adds the `_reasoning_logs` reuse condition. Review any other changes separately. |
| `929f93ece8a` | Already present for production fixes | `b7cb4338259` preserves the system prompt; `04b6cd82e99` drops stored system messages from API messages. Current tests cover both. |
| `792e190ab2d` | Compared line by line 2026-10-11; recovered; start-of-worker expiry guard added 2026-10-11 | `625a9e73ba2` adds strict validation, stable expired results, and monotonic concurrent durations through current config ownership. |
| `e07327163b0` | Compared line by line 2026-10-11; recovered or superseded | `19615afbcc3`, `625a9e73ba2`, and `dcb1a2f6d5b` restore integration coverage, shared policy, configured poll verbosity, and epoch capture names. |
| `5400f6ae012` | Compared line by line 2026-10-11; recovered or superseded | Capture policy, failure clues, report fields, and sandbox verbosity survive. Benchmark stability and integration checks are missing. |
| `443cde838fd` | Recovered | `de19bc26ebe` restores the exact fixture whitespace rule. Attribute checks pass. |
| `5b1aff9f642` | Excluded 2026-10-11 | All 11 files are absent at HEAD (docs only, no code). They describe a different checkout with no `hermes_cli/tui/` (`specs/OPEN-WORK.md`), so their findings do not apply here. `tui_gateway/AGENTS.md` is Ink/gateway material (excluded by the Textual-only decision). `specs/WORKFLOW.md` conflicts with the project rule that specs live in `~/.hermes/` with `spec-template.md`. Reports and `recovery-inventory.json` are 2026-10-05 point-in-time evidence; the ledger replaces them. Source stays reachable at `5b1aff9f642`. |
| `eb1050359b0` | Superseded 2026-10-11 | HEAD `AGENTS.md` already holds the Textual-only policy (stronger wording), spec rules, testing workflow and commit rules. The added "Work and evidence" block links `specs/WORKFLOW.md`, `INDEX.md`, `OPEN-WORK.md`, `TEMPLATE.md`; none exist at HEAD (excluded with `5b1aff9f642`). No port. |
| `104921b3246` | Superseded 2026-10-11 | Source test `test_reasoning_prose_after_code_block_renders_below_block` run against HEAD: passes. HEAD covers this through `_reasoning_logs` sections. No port. |
| `7d6bf1764ac` | Unresolved | Test changes need comparison with current reasoning coverage. |
| `3e55688b501` | Recovered 2026-10-11 | Both skill copies already hold every added note. One stale name fixed: the note said `_prose_logs`; code uses `_reasoning_logs` (`message_panel.py:84`). The `rule-accent-dim-color` line in `skin-reference.md` is a removed token; the repo copy already lacks it. |

## Confirmed differences requiring recovery decisions

The table records differences from the initial audit. The two follow-ups below
resolve these listed gaps. Broader source-commit comparison remains incomplete.

| Current location | Difference from source | Required next check |
|---|---|---|
| `tools/process_registry.py:956` | `resolve_output_verbosity(verbosity or "summary")` forces summary when verbosity is omitted. Source honors the configured default. | Reproduce with a configured `full` default and omitted poll/wait verbosity. Check caller intent before adapting. |
| `tools/output_interceptor.py:210` | Capture filenames use local second-resolution `strftime`; source uses `time.time_ns()`. | Check same-text captures within one second and UTC filename requirements. |
| `tools/output_interceptor.py`, terminal/process schemas | `OUTPUT_VERBOSITIES`, shared defaults, and shared environment map are absent. Current schemas and config bridges repeat values. | Count importing test files and check blame before selecting the owner under AGENTS rule 7. Record unavoidable copies with comparison tests. |
| `scripts/output_interceptor_bench.py:126` | Source normalizes the capture path before measuring payload size. Current code measures host-dependent paths. | Restore a path-length independence check and verify a failing baseline before adapting normalization. |
| `tests/tools/test_output_interceptor_integration.py` | The source file is absent. No matching named tests appear in the current search. | Adapt the foreground/background verbosity contract check and real terminal capture recovery test to current APIs. |
| `agent/agent_init.py:1098` | Current config uses `agent.tool_call_timeout`; source uses `tools.call_timeout`. Current conversion accepts booleans, numeric strings, and positive infinity. | Preserve the current config owner. Decide validation compatibility with existing config tests before adapting strict validation. |
| `agent/tool_executor.py:373` | Current code permits late writes to replace timeout results before consumption. Source locks results and prevents expired-slot writes. | Add controlled synchronization coverage for late completion at the deadline; retain completed fast results. |
| `agent/tool_executor.py` | Deadline uses a monotonic clock; heartbeat and worker timing still use wall time. Source changes those interval measurements too. | Compare all affected durations before adapting monotonic timing. |

The current compactor retains a user-role continuity note while keeping the
system prompt unchanged. The older candidate removes the system note without
that replacement. Preserve the current continuity behavior.

## Other recovery sources

The current scan finds eight stashes, rather than the three in the original
handover. Stash numbers can move; use the object IDs below. Only file statistics
were inspected. Content equivalence remains unresolved.

| Stash at scan | Object ID | Scope from statistics |
|---|---|---|
| `stash@{0}` | `4991f9ba8585c95e75da94fc0a730ffe7ac97c18` | Session IO, pane lifecycle, and timer changes. |
| `stash@{1}` | `e31f6ddf0fac99b9f3086c442c6055f405f9c157` | App, response flow, notifications, skin, and service changes. |
| `stash@{2}` | `53bdd662a868f4bd39d668eb17006f1ed69ecada` | Composer history, paths, autocomplete, and context menu. |
| `stash@{3}` | `74e0d02b4e6a7c0af71c2e8880d04f690f75d135` | Theme, feedback, overlays, tests, and spec/backup deletions. |
| `stash@{4}` | `bb957ff4d5029773b5e674c920c5753653536c05` | Braille overlay, app, configuration, and tests. |
| `stash@{5}` | `281d6813ecd3cb92b0d99d03812e52a897118fd8` | Tracked diff is empty; inspect untracked entries before declaring empty. |
| `stash@{6}` | `2eade5f831b303ead1bc8538a93ad41bf7ef0e20` | Similar skin integration scope; compare before declaring duplicate. |
| `stash@{7}` | `1f03fa0f47b706b62f956207c6ddb0510504e4d0` | Similar skin integration scope; compare with stash 6 before declaring duplicate. |

The original handover also lists `6522baa6924`, `60180c0e464`,
`e9898e72220`, and `3b27726d195`. Those candidates are closed (checked 2026-10-12): `6522baa6924` adapted, `60180c0e464` present, `e9898e72220` and `3b27726d195` closed by later entries.
The 29 upstream gap candidates retain their original unverified triage status.
Do not exclude gateway changes because removal was previously proposed.

## Verification

Targeted audit checks pass: **464 passed in 59.53 seconds**, with no skips.

```bash
scripts/run_tests.sh tests/tools/test_output_interceptor.py tests/tools/test_output_interceptor_benchmarks.py tests/tools/test_output_interceptor_llm_eval.py tests/tools/test_mcp_image_content.py tests/agent/test_context_compressor.py tests/agent/test_context_compressor_summary_continuity.py tests/run_agent/test_run_agent.py -q
```

These checks exercise existing code. They do not reproduce every gap above.
The LLM-evaluation tests do not constitute a live model evaluation.
The full suite and manual UI checks did not run. This pass changes no code.
The single-test step is skipped because no test was added or changed.

## Next action

The follow-ups below recover the listed interceptor and timeout gaps.
Review the remaining contents of those source commits, then audit the remaining
branches, stashes, and upstream candidates.
Do not mark a whole commit recovered from one passing behavior test.

## Interceptor recovery follow-up

Recovery commit: `19615afbcc3` on `feat/textual-migration`.

The follow-up restores two integration checks from `5400f6ae012`, adapted to
the current APIs. Both schemas are checked against the existing `Verbosity`
type. A real local terminal command verifies that summary capture preserves
all 80 synthetic filenames and that full output matches the captured text.
The repeated schema definitions remain unresolved.

`scripts/output_interceptor_bench.py` now measures a fixed capture path while
retaining the real capture path for recovery checks. The new path-length test
failed before the fix: identical output measured 629 versus 744 payload
characters. The test passes after normalization and checks captured content.
The benchmark stability and missing integration-file rows above are closed.
The other interceptor rows and the whole source commit remain unresolved.

Verification: **467 passed in 58.42 seconds**, with no skips.
The command from the prior verification adds
`tests/tools/test_output_interceptor_integration.py`. The three new checks
also passed separately. Before the production edit, the interceptor subset
recorded 27 passes and the expected new path-length regression failure.

The default full-suite baseline was interrupted because the default command
includes the prohibited full TUI run. The full-suite verification was skipped
for the same reason. Targeted checks cover the changed behavior; they do not
verify the entire repository. No live model evaluation or manual UI check ran.

All eight stash object IDs remain present. No stash application or deletion ran.
The existing silent `except Exception` in the benchmark chart fallback remains
unchanged. Skill and memory writes are skipped: no matching user-authored
domain skill or new fact outside code and this ledger requires an update.


## Interceptor policy and timeout recovery follow-up

Recovery commits: `625a9e73ba2` and `dcb1a2f6d5b` on
`feat/textual-migration`. Overall recovery remains incomplete.

The listed interceptor gaps are resolved:

- `ProcessRegistry.poll()` honors the configured default when callers omit
  verbosity. Explicit overrides still apply. The new parameterized check
  covers poll and wait with a configured `full` default.
- `persist_raw_output()` uses epoch nanoseconds from `time.time_ns()`.
  Repeated captures within one local clock second preserve separate files.
  The regression checks both paths and their contents.
- `tools/output_interceptor_config.py` owns `Verbosity`, `OUTPUT_VERBOSITIES`,
  `INTERCEPTOR_DEFAULTS`, and `INTERCEPTOR_ENV_MAP`. The prefixed config-set
  map derives from that owner. Runtime readers, terminal/process schemas,
  config defaults, CLI startup, gateway startup, and config-set import the
  shared definitions. Source-inspection tests now read shared map expansions.
  The existing `Verbosity` import through `tools.output_interceptor` remains
  available.

The current defaults agree across the former copies. No conflicting default
requires a rule-7 choice. The older source's fixed 50,000-character threshold
is not restored. The current threshold remains owned by
`tools.tool_output_limits.get_max_bytes()`, with an explicit environment
variable override. Existing threshold tests remain unchanged.

The listed timeout gaps are resolved through `agent.tool_call_timeout`:

- Initialization accepts finite positive numeric values. Zero, negative values,
  booleans, strings, infinity, NaN, and numeric overflow disable the limit.
  Compatibility change: quoted numeric strings and `true` no longer enable
  a timeout. Twelve parameterized initialization cases verify the policy.
- Concurrent worker publication and slot expiry share a lock. Expired slots
  retain the timeout result when workers finish before result consumption.
  Published fast results survive even when worker cleanup remains pending.
- Concurrent worker durations and heartbeat intervals use a monotonic clock.
  Controlled tests reject wall-clock calls in the concurrent executor.
  Sequential timing remains outside this recovered source change.

Assumption: recover the source's strict timeout validation while preserving
current config ownership. No `tools.call_timeout` alias or migration is added.
The timeout ends the batch wait; running tools can still produce side effects.

Baseline checks, before production edits: **91 interceptor/process tests**,
**98 config tests**, and **350 executor/agent tests** pass, with no skips.
The new interceptor regressions fail twice before the fixes; three cases pass.
The initial timeout regressions fail six times before the fixes; eight cases
pass. Failures cover numeric-string/bool/infinity/overflow acceptance, late
result replacement, and wall-clock interval measurement.

New interceptor checks pass separately: **7 passed**. Initial timeout checks
pass separately: **14 passed**. The expanded controlled completion check
passes all **4 cases**, including pending fast-worker cleanup.

Broader verification: **671 passed in 67.36 seconds**, with no skips.

```bash
scripts/run_tests.sh tests/tools/test_output_interceptor.py tests/tools/test_output_interceptor_benchmarks.py tests/tools/test_output_interceptor_llm_eval.py tests/tools/test_output_interceptor_integration.py tests/tools/test_process_registry.py tests/tools/test_terminal_config_env_sync.py tests/hermes_cli/test_config.py tests/hermes_cli/test_set_config_value.py tests/gateway/test_config_env_bridge_authority.py tests/run_agent/test_run_agent.py tests/agent/test_tool_executor_attempt_token.py tests/run_agent/test_tool_executor_contextvar_propagation.py tests/tools/test_terminal_tool.py tests/tools/test_mcp_image_content.py tests/agent/test_context_compressor.py tests/agent/test_context_compressor_summary_continuity.py -q
```

Final schema review finds one remaining copied terminal-schema default. Commit
`dcb1a2f6d5b` imports that default from the shared owner and extends the schema
contract assertion. Its single check passes. Final affected-file verification
passes **35 tests in 1.82 seconds**, with no skips:

```bash
scripts/run_tests.sh tests/tools/test_terminal_tool.py tests/tools/test_output_interceptor.py tests/tools/test_output_interceptor_integration.py -q
```

The full-suite baseline and verification are skipped because the default
command includes the prohibited full TUI run. The non-TUI full suite, manual
UI checks, and live model evaluation remain unverified. These targeted results
close the listed gaps; they do not establish complete source-commit recovery.

Existing unrelated silent catches remain unchanged. Examples include
`agent/agent_init.py:279`, `agent/tool_executor.py:269`, `cli.py:956`,
`gateway/run.py:930`, `hermes_cli/config.py:74`,
`tools/process_registry.py:923`, and `tools/terminal_tool.py:1279`.
The integer-parser fallback in `tools/output_interceptor.py:88` also remains
unchanged. The chart-fallback logging fix already exists in `9483c9d1ab6`.

All eight recorded stash object IDs remain present. No stash application,
deletion, push, or remote change runs. Skill and memory writes are skipped:
no matching user-authored domain skill or new durable fact outside the code
and this ledger requires an update. No TUI implementation changes occur.

Next: compare the remaining contents of the interceptor and timeout source
commits, then continue branch, archived-commit, and stash recovery. The nine
pre-existing TUI failures remain a separate task.

## Source comparison and scroll recovery follow-up

Recovery commits: `de19bc26ebe` and `1a5e9bd4ebb`. Overall recovery remains
incomplete. The full suite, manual UI checks, and live model evaluation remain
unverified. All eight recorded stash object IDs remain present.

### Interceptor and timeout comparison

The 16 raw fixtures introduced by `e07327163b0` match HEAD exactly. The final
manifest and evaluator tests from `5400f6ae012` also match exactly. The benchmark
diff contains the recovered stable-path behavior and improved traceback logging.
The evaluator now matches `5400f6ae012` exactly after restoring two exception
comments. Runtime behavior does not change in `de19bc26ebe`.

The runbook again explains stable capture-path measurements and cites the
script as the endpoint-default owner. Its existing `venv` commands remain.
The timeout example already uses `agent.tool_call_timeout`; its comments now
state strict validation and monotonic measurement. The defining function is
`agent.agent_init.init_agent`; `1a5e9bd4ebb` corrects the function name added
in the preceding documentation commit. No `tools.call_timeout` alias is added.

`443cde838fd` is fully recovered. `git check-attr whitespace` returns
`-blank-at-eol` for the raw Git diff fixture and `unspecified` for the pytest
fixture. `git diff --check` passes.

Affected interceptor checks: **32 passed in 17.03 seconds**, no skips.
The baseline and single-test steps are skipped for these attribute and comment
changes. The default full suite includes the prohibited full TUI run; neither
that suite nor the non-TUI full suite runs.

The broader interceptor integration diffs still include later terminal,
process, and sandbox changes. Do not replace those files with source versions.
Whole-commit recovery of `e07327163b0` and `5400f6ae012` remains unresolved.
Existing unrelated silent catches in the changed files remain unchanged.

### Branch dispositions

| Source | Disposition | Evidence |
|---|---|---|
| `60180c0e464` | Already present | Ancestor `6b95bc37f8b` differs from the source only by 36 extra invariant-test lines. Current parsing has later improvements. Do not cherry-pick the older parser. |
| `6522baa6924` | Adapted | `1a5e9bd4ebb` restores user-origin scroll tracking, stale-follow cancellation, layout-clamp protection, paused user echo, archive Space resume, and the shared wheel default. |
| `e9898e72220` | Closed 2026-10-11 (see later entries: gutter restored, timing hooks adapted, high-contrast dropped by user) | The old monolithic ToolPanel and five original test files are absent. Compare behavior with the current package owners before adapting. |
| `3b27726d195` | Closed 2026-10-11 (item 4 disproved) | The old ToolPanel and ToolBlocks files are absent. Compare completion dispatch, density, and renderer-swap accounting with current owners. |

The scroll patch needs one conflict resolution in `scroll_end_if_pinned()`.
The recovered implementation checks generation, PINNED state, user-animation
state, and archive live-edge state after both layout callbacks.

The source patch also creates a second `action_scroll_end()` definition that
would override current archive navigation. The adaptation keeps one definition
and preserves `TranscriptService.return_to_live()` for archive End. The new
`test_end_restores_archive_tail_instead_of_stopping_at_page_bottom` checks
that dispatch and prevents a local-page-only scroll. Other user routes use
`_scroll_by_user()`. This is an adaptation for newer archive behavior, not a
wholesale branch replacement. The mount contract remains owned by
`docs/reference_output_panel_mount_order.md`; no concept clauses change.

### Scroll verification

The first baseline was invalidated by edits while source-inspection tests were
running: 429 passed, 17 failed. Discard that result as baseline evidence.
An unchanged detached checkout at `de19bc26ebe` supplies the valid baseline:
**436 passed, 10 failed in 22.24 seconds**, no skips.

The recovered stale-follow single test passes both parameter cases.
The added archive End single test passes. Final verification records
**459 passed, the same 10 failed in 27.27 seconds**, no skips.
JUnit comparison finds zero new failures and zero resolved failures.

```bash
scripts/run_tests.sh tests/tui/test_mouse_ux.py tests/tui/test_scroll_integration.py tests/tui/test_transcript_window.py tests/tui/test_tool_call_state_machine.py tests/tui/test_tool_call_lifecycle_regression.py tests/tui/test_invariants.py -q --tb=short
```

The ten baseline failures remain outside the scroll recovery:

- `tests.tui.test_mouse_ux.TestE1DoubleClick::test_scb_double_click_copies_code`
- `tests.tui.test_mouse_ux.TestB1MiddleClickPaste::test_middle_click_inserts_primary_selection`
- `tests.tui.test_mouse_ux.TestE1DoubleClick::test_tool_header_double_click_copies_summary`
- `tests.tui.test_mouse_ux.TestB1MiddleClickPaste::test_middle_click_silent_when_xclip_absent`
- `tests.tui.test_mouse_ux.TestF2ContextMenuPosition::test_show_context_menu_at_method_exists`
- `tests.tui.test_mouse_ux.TestF2ContextMenuPosition::test_show_context_menu_for_focused_uses_widget_center`
- `tests.tui.test_mouse_ux.TestB2CtrlClickInvert::test_app_handler_copies_on_plain_click`
- `tests.tui.test_mouse_ux.TestB2CtrlClickInvert::test_app_handler_opens_on_ctrl_click`
- `tests.tui.test_mouse_ux.TestD2CopyButtonTooltip::test_copy_btn_class_has_tooltip`
- `tests.tui.test_invariants::test_il8_justification_specificity`

### Stash comparison

No stash is applied or deleted. Object comparison and added-text checks are
triage evidence, not proof of behavior equivalence.

| Stash object prefix | Comparison result and next action |
|---|---|
| `4991f9ba858` | Three tracked files match exactly. Most added lifecycle blocks survive; app, IO, session-widget, and invariant differences need behavior checks. |
| `e31f6ddf0fa` | One tracked file matches exactly. Seventeen differ. Compare notification, OSC, skin, service, and response changes separately. |
| `53bdd662a86` | All seven files differ, but slash suffix retention, history rollback, deferred path promotion, logical paths, and mode-before-completion logic survive in current implementations. Verify the current composer behavior before closing the stash. |
| `74e0d02b4e6` | Thirteen current files differ; nine paths are absent. Compare overlay, feedback, theme, and test changes. Do not replay spec or backup deletions without a scope decision. |
| `bb957ff4d50` | Three tracked paths differ and four old paths are absent. Config additions survive; compare the replacement braille implementation and migrated tests. |
| `281d6813ecd` | Three untracked files match exactly: reasoning panel tests, modal common environment, and persistent shell. The bridge test differs: current code routes late reasoning and initializes the stream stack. Do not restore the older suppression assertion. |
| `2eade5f831b` / `1f03fa0f47b` | Added text in CLI, command registry, and dependency file is identical between stashes. Test paths differ. Current `/effects` keeps `/easteregg` as an alias and pins the optional dependency. Compare semantics before declaring either stash fully recovered. |

Reasoning stash audit checks record **31 passed, 5 failed in 1.28 seconds**,
no skips. Three bridge lifecycle fixtures lack `_collapser`; two panel tests
compare skin-aware ANSI values with literal strings. No affected runtime or
test files change in that audit. Leave these baseline failures for separate
repair; they are additional to the earlier nine recorded TUI failures.

TUI skill updates record follow generations, user-animation tokens, archive
End preservation, callback-aware tests, and source-inspection baseline timing.
No source-skill copy replacement runs. Memory writes are skipped because code,
commits, the skill, and this ledger record the findings and recovery choices.
No push, remote change, stash removal, or unsupported UI restoration runs.

Next: finish semantic checks for the lifecycle and composer stashes, then
compare the two historical ToolPanel candidates with current package owners.
Instruction/report commits and the 29 upstream candidates remain unresolved.


## Lifecycle/composer and historical ToolPanel audit: 2026-10-11

The audit runs against unchanged `1a5e9bd4ebb`. No stash is applied, removed,
or rewritten. Source comparison is separate from behavior verification.

### Lifecycle stash `4991f9ba858`

Current owners contain the intended additions: TimerHandle rejects new timers
while unmounting; app teardown clears hook wiring, closes the lag handler,
removes service references, and ignores late workspace updates. HeadlessSession
closes its writer in a nested finally block and separates index-read errors
from notification-send errors. PaneManager redistributes the remaining width
deficit. SessionsService stops the poll timer and drains the index before exec.
SessionBar guards deferred rebuilds with a generation; notifications cap the
queue and stop their timer before a session switch. IOService dispatches queue
insertion and overflow accounting together on the event loop.

Do not replay the complete stash. Its SessionBar edit replaces session-button
routing with notification-button routing and removes the _WorktreeSessionRow
class boundary. Current code retains the correct class and button routes.
Its IO edit also deletes flush, abort, effects, working-directory, and lifecycle
methods. Current owners retain those methods with later stream-ingress changes.
The invariant change reduces one historical IO allowlist count; current
`test_il8_justification_specificity` still fails. Do not copy the old count.

Disposition: intended production additions are present by source inspection.
Behavior verification is partial because the audit includes failures and skips.
The mount contract remains `docs/reference_output_panel_mount_order.md`.

### Composer stash `53bdd662a86`

Source inspection confirms slash suffix preservation, ZWJ/ZWNJ preservation,
subcommand navigation mode, deferred path-overlay promotion, logical path
construction with absolute(), mode calculation before autocomplete, context
menu dismissal guard, and tooltip offset calculation before mount.
History rollback survives in the later generation-aware asynchronous writer.
The old synchronous rollback fixtures lack `_history_write_gen`.

Picker rollback remains unresolved. The source stash explicitly dismisses a
partially mounted picker when opening returns False. Current widget.py:583
routes through `_resolve_assist_to_none()`. That helper calls
`_resolve_assist(NONE)` while the outer resolver has not yet written PICKER.
The NONE-to-NONE early return can bypass pending-path cancellation; teardown
also reads the prior assist state. Two rollback tests fail on the pending flag.
The direct-dismiss source inspection test also fails. A real-widget regression
must establish partial-mount cleanup and late-batch cancellation before adapting
this behavior. The relevant contract is `docs/composer-concept.md`, ASSIST
single write site and cross-surface couplings. Do not restore direct assist
writes from the old stash.

Disposition: most source behavior is present; picker rollback remains open.
Passing source assertions do not close the failed runtime checks.

### Historical ToolPanel candidates

| Source | Present or superseded | Remaining recovery evidence |
|---|---|---|
| `e9898e72220` | PerfRegistry retains a bounded sample deque and statistics. Current reduced-motion rules and policy gates replace old widget-specific rules. | Historical `measure_v3`, the v3 counter catalogue, classifier/mount/swap/detail timing hooks, high-contrast class detection and overrides, and OutputPanel stable scrollbar gutter are absent from current owners. These require adaptation to current widgets, not replay of retired selectors or the monolithic panel. Five original test files are absent. |
| `3b27726d195` | Services/tools.py dispatches `set_result_summary_v4`; StreamingToolBlock.complete no longer collapses its body at the old threshold. | Current category limits are FILE 15, SHELL 10, CODE 6, SEARCH 10, WEB 10, UNKNOWN 6, rather than the historical values. Current renderer swap can replace `_block`, while completion density rereads `_body_line_count()` afterward. The historical pre-swap count and plain-line fallback are absent. Prove the replacement path before adapting content accounting. |

Current PHASE/KIND/DENSITY owners and user overrides follow `docs/concept.md`,
not the retired detail-level API. The category thresholds are a changed policy,
not proof of dropped code. No threshold changes run. No concept clauses change.
The renderer-swap accounting concern is a source finding, not a reproduced
runtime regression. Historical performance and accessibility recovery remains
incomplete.

### Audit verification

Two targeted discovery runs execute once each. No production code or test
changes run, so no post-change or added-test run applies. The full repository
suite remains unverified. The project prohibits running the full TUI directory.
No manual application smoke test runs.

Lifecycle/composer: **163 passed, 14 failed, 7 skipped in 11.27 seconds**.
ToolPanel: **495 passed, 16 failed, 1 skipped in 74.06 seconds**.
All failures occur on unchanged code. Do not add these counts to prior reports:
the selected tests overlap earlier checks. Archive preflight failures precede
most ToolPanel integration failures; those checks do not establish recovery
behavior. One performance fixture references removed `_CPYTHON_FAST_PATH`.

Commands and exact failed/skipped test IDs follow. JUnit reports remain at
`/tmp/recovery-lifecycle-composer.xml` and `/tmp/recovery-toolpanel.xml`.

#### Lifecycle/composer report

```bash
scripts/run_tests.sh tests/tui/test_aud2_al_app_lifecycle.py tests/tui/test_session_widgets.py tests/tui/test_session_service.py tests/tui/test_headless_session.py tests/tui/test_pane_manager.py tests/tui/test_polish_composer.py tests/tui/test_composer_polish.py tests/tui/test_slash_completion_regression.py tests/tui/test_composer_rollback_races.py -q --tb=short --junitxml=/tmp/recovery-lifecycle-composer.xml
```

- SKIPPED: `tests.tui.test_session_widgets::test_merge_overlay_strategy_buttons`: R3 Phase B: folded into InterruptOverlay; see test_interrupt_overlay.py
- SKIPPED: `tests.tui.test_session_widgets::test_new_session_overlay_show_overlay`: R3 Phase B: folded into InterruptOverlay; see test_interrupt_overlay.py
- SKIPPED: `tests.tui.test_session_widgets::test_new_session_overlay_dismiss`: R3 Phase B: folded into InterruptOverlay; see test_interrupt_overlay.py
- SKIPPED: `tests.tui.test_session_widgets::test_new_session_overlay_empty_branch_error`: R3 Phase B: folded into InterruptOverlay; see test_interrupt_overlay.py
- SKIPPED: `tests.tui.test_session_widgets::test_new_session_overlay_create_calls_app`: R3 Phase B: folded into InterruptOverlay; see test_interrupt_overlay.py
- SKIPPED: `tests.tui.test_session_widgets::test_merge_overlay_show_for`: R3 Phase B: folded into InterruptOverlay; see test_interrupt_overlay.py
- SKIPPED: `tests.tui.test_session_widgets::test_merge_overlay_dismiss`: R3 Phase B: folded into InterruptOverlay; see test_interrupt_overlay.py
- FAILURE: `tests.tui.test_headless_session::test_output_writer_ring_cap`
- FAILURE: `tests.tui.test_polish_composer::test_m8_picker_rollback_calls_dismiss`
- FAILURE: `tests.tui.test_polish_composer::test_m9_assist_overlay_not_set_before_first_batch`
- FAILURE: `tests.tui.test_polish_composer::test_m9_assist_overlay_set_on_first_batch`
- FAILURE: `tests.tui.test_polish_composer::test_m11_history_rollback_on_oserror`
- FAILURE: `tests.tui.test_polish_composer::test_m11_history_rollback_restores_promoted_entry`
- FAILURE: `tests.tui.test_polish_composer::test_m12_accept_slash_preserves_suffix`
- FAILURE: `tests.tui.test_polish_composer::test_m12_accept_slash_no_suffix_adds_space`
- FAILURE: `tests.tui.test_slash_completion_regression::test_slash_commands_populated_after_mount`
- FAILURE: `tests.tui.test_composer_rollback_races.TestCO3SaveRollback::test_save_to_history_mkdir_failure_rolls_back`
- FAILURE: `tests.tui.test_composer_rollback_races.TestCO4PickerRollback::test_skill_picker_rollback_clears_path_overlay_pending`
- FAILURE: `tests.tui.test_composer_rollback_races.TestCO4PickerRollback::test_late_path_batch_after_rollback_does_not_reopen_overlay`
- FAILURE: `tests.tui.test_composer_rollback_races.TestCO6ModePrecedence::test_compute_mode_precedence_bash_when_no_overrides`
- FAILURE: `tests.tui.test_composer_rollback_races.TestCO7Reentrant::test_set_input_locked_reentrant_does_not_corrupt_pre_lock_disabled`

#### ToolPanel report

```bash
scripts/run_tests.sh tests/tui/test_tool_panel.py tests/tui/test_tool_output_integration.py tests/tui/test_density_cycle_completion.py tests/tui/test_perf_instrumentation.py tests/tui/test_perf_instrumentation_gaps.py tests/tui/test_perf_instrumentation_gaps2.py tests/tui/test_reduced_motion_gate.py tests/tui/test_tool_call_lifecycle_regression.py tests/tui/test_invariants.py -q --tb=short --junitxml=/tmp/recovery-toolpanel.xml
```

- FAILURE: `tests.tui.test_tool_output_integration::test_tool_block_mount_order_before_duo`
- FAILURE: `tests.tui.test_tool_output_integration::test_completed_block_copy_via_context_menu`
- FAILURE: `tests.tui.test_perf_instrumentation_gaps.TestQueueDepthProbe::test_io_service_calls_probe_on_queue_full`
- SKIPPED: `tests.tui.test_tool_panel::test_action_copy_html_copies_content_not_path`: action_copy_html had no rich content to copy
- FAILURE: `tests.tui.test_tool_output_integration::test_open_creates_block_in_output_panel`
- FAILURE: `tests.tui.test_tool_output_integration::test_open_stores_in_active_dict`
- FAILURE: `tests.tui.test_tool_output_integration::test_append_line_increments_richlog`
- FAILURE: `tests.tui.test_tool_output_integration::test_close_removes_from_active_dict`
- FAILURE: `tests.tui.test_invariants::test_il8_justification_specificity`
- FAILURE: `tests.tui.test_tool_output_integration::test_close_shows_duration_in_header`
- FAILURE: `tests.tui.test_tool_output_integration::test_close_stops_spinner`
- FAILURE: `tests.tui.test_tool_output_integration::test_collapse_hides_body_after_many_lines`
- FAILURE: `tests.tui.test_tool_output_integration::test_expand_shows_body`
- FAILURE: `tests.tui.test_tool_output_integration::test_two_concurrent_blocks_tracked_independently`
- FAILURE: `tests.tui.test_tool_output_integration::test_interrupt_mid_stream_clears_active_dict`
- FAILURE: `tests.tui.test_tool_output_integration::test_interrupt_mid_stream_block_stays_in_dom`
- FAILURE: `tests.tui.test_tool_output_integration::test_overwrite_on_second_open_same_id`


### Next recovery action and hygiene

Reproduce picker rollback with current widget state, then adapt the stash fix
through the ASSIST owner. Check post-swap line counts and copy/preview content
with the current renderer path. Adapt the missing historical instrumentation
and accessibility behavior to current owners in separate changes. Keep the
baseline test repairs separate from recovery changes.

Skill updates are skipped: no TUI implementation changes run, and the audit
findings remain in this ledger. Memory writes are skipped: no additional fact
outside the ledger or git evidence needs storage. No repository file changes,
commit, push, remote action, or unsupported UI restoration runs. All eight
stashes remain preserved. The repository working tree remains clean.


## Picker rollback implementation: 2026-10-11

Recovered the unresolved picker rollback behavior from `53bdd662a86` by
adapting the current resolver. Failed opening clears the path batch key and
pinned directory, dismisses the partial picker, and forces NONE cleanup before
publishing PICKER. The resolver remains the single ASSIST write site under
`docs/composer-concept.md` CC-12. Forced rollback skips repeated teardown.

A registered picker can still have `is_mounted=False`. The modal dismiss API
returns in that state. Defer dismissal with `call_after_refresh` for pending
mounts; keep immediate dismissal for mounted pickers. Mounted regressions
verify removal, restored input focus, invalidated pending path state, and
rejected stale batches from NONE, GHOST, and OVERLAY.

Baseline command: `scripts/run_tests.sh tests/tui/test_composer_rollback_races.py tests/tui/test_composer_assist_consolidation.py tests/tui/test_composer_assist_write_site.py tests/tui/test_polish_composer.py -q --tb=short`.
Baseline: **57 passed, 19 failed**, no skips. The verification pass with the
same selection: **61 passed, 18 failed**, no skips. Two new verification
failures exposed outdated resolver stubs. After adapting keyword forwarding
and path state, both individual tests pass. No third broad run runs.
The remaining 16 failed test IDs were all present in the baseline.
Reports: `/tmp/picker-baseline.txt` and `/tmp/picker-verification.txt`.

The mounted regression passes all three initial states. The rollback group
and teardown helper check pass: **6 passed**, no skips. Recovery remains
incomplete: renderer-swap accounting, historical timing hooks, accessibility,
and other candidate dispositions remain open. The full repository suite and
manual application smoke test remain unverified. Targeted Textual tests replace
the prohibited full TUI directory run.

The TUI skill and its changelog record the pending-mount API behavior and
resolver stub requirements. No source-skill copy replacement runs. Memory
updates are skipped because source, tests, the skill, and this ledger record
the findings. User-authored skill updates under Codex skill roots are skipped:
no matching TUI skill is found there. All eight stashes remain intact.
No push or remote change runs. Concept clauses remain unchanged. The composer
concept's older ASSIST summary contradicts its CC-12 single-write contract;
this implementation follows CC-12 and leaves document cleanup for separate work.


# Part 2: upstream gap commits (merged 2026-10-11 from the disposition table)

## Disposition table: 29 upstream gap commits

Date: 2026-10-11. HEAD `b01518a47ee`. Branch `feat/textual-migration`.

### Method

1. Take the upstream test files that the 29 commits touch, at upstream ref
   `edb2d910577`.
2. Run them against `HEAD` code in a scratch worktree (no change to the main tree).
   Command: `pytest -n0 --continue-on-collection-errors` on 17 test files.
3. Result: 393 passed, 42 failed, 1 collection error. Log:
   `$CLAUDE_JOB_DIR/tmp/gap-tests.log` (deleted with the job; the failure names
   are copied below).
4. A line-presence scan overstates loss. `HEAD` holds `_SLACK_RESERVED_COMMANDS`
   in another form, for example. Use a failing upstream test as the evidence of
   a behavior gap. A commit with no upstream test stays `unresolved` until a
   reader compares behavior.

Dispositions: already present, gap confirmed, moot (candidate), unresolved.
"Moot (candidate)" means the code path is classic prompt_toolkit CLI. Nobody has
yet shown that the Textual path does not need the behavior.

### Messaging menus: `hermes_cli/commands.py`

| Commit | Behavior | Disposition | Evidence |
|---|---|---|---|
| `a717199bbf` | Slack reserved names excluded | already present | `_SLACK_RESERVED_COMMANDS` at commands.py:1131; no failing test |
| `e2cea6eeba` | external_dirs skills in menus | already present | no failing test |
| `8825e9044c` | Discord /skill autocomplete, caps | already present | no failing test |
| `5eac6084bc` | warn on 32-char clamp collision | **gap confirmed** | `test_clamp_collision_emits_warning_naming_both_skills`, `..._with_reserved_name_emits_distinct_warning` fail |
| `5d5b8912be` | `cmd_key` kept through clamp | **gap confirmed** (same file, same two failures) | same |
| `c4c0e5abc2` | clamp refactor | already present (closed 2026-10-11) | HEAD `_clamp_command_names` (commands.py:767) already takes 2- and 3-tuples and keeps `cmd_key` |
| `86e64c1d3b` | hide required-arg commands from Telegram | **gap confirmed** (superseded by `9b2488af2a`) | see next row |
| `9b2488af2a` | include arg-taking commands in Telegram menu | **gap confirmed** | `test_includes_builtin_commands_with_required_args`: `background` missing |
| `bc961c13f3` | kanban slash subcommands match parser | already present | `test_kanban_cli.py` passes |
| `99faac212e` | no trailing space in picker completions | moot (closed 2026-10-11) | only classic `cli.py:16330` uses `SlashCommandCompleter`; Textual path (`input_population.py`) does not. HEAD holds an unused `_PICKER_COMMANDS` (commands.py:1361). Verified 2026-10-11: `tests/tui/test_picker_command_enter_submit.py` types `/model` and presses Enter; the picker opens (no bug in Textual) |

Extra failures in `test_commands.py`, not tied to one of the 29 commits:

- `TestSlackNativeSlashes::test_includes_aliases_as_first_class_slashes`:
  alias `q` is missing from Slack slashes. Cause not read.
  DEFERRED 2026-10-12 (gateway out of scope). Likely cause, not verified: the 50-entry cap `_SLACK_MAX_SLASH_COMMANDS` (commands.py:1202) is reached before `q`, because the fork has more commands than upstream. `q` is an alias of `/queue` (commands.py:125), is not Slack-reserved.
- `TestGatewayKnownCommands::test_includes_gateway_commands`: `/history` is a
  fork command that is not in `GATEWAY_KNOWN_COMMANDS`. This is fork drift, not
  upstream loss. Decide whether `/history` is `cli_only`.

### Non-UI code

| Commit | Behavior | Disposition | Evidence |
|---|---|---|---|
| `4aec25bc44` | Windows msys paths; one-time cwd and tirith warnings | **gap confirmed** (local.py); tirith partly present | `test_local_env_windows_msys.py` import error: `_msys_to_windows_path` missing; `_warn_once` exists in `tirith_security.py:113` |
| `ebf2ea584a` | `docker_extra_args`, `display.timestamps` | recovered 2026-10-11 | the 3 `terminal_tool.py` lines added; 2 tests in `test_docker_environment.py`; `display.timestamps` still open (see end of file) |
| `5b6d413476` | surface title errors from `/new <name>` | recovered 2026-10-11 (CLI, with `f720751d796`); gateway not ported (gateway removal deferred) | `new_session(title=)`, `_apply_new_session_title`, `args_hint="[name]"`; `test_cli_new_session.py` 7 pass; `tests/gateway/test_title_command.py` not run |
| `5f234d4057` | skin YAML hardening for bad section types | moot (closed 2026-10-11, user approved): YAML skins were removed; only DESIGN.md loads. Test replaced by `test_unknown_user_skin_falls_back_to_hermes`. Evidence before closing: | `test_load_user_skin_invalid_section_types_fall_back_to_defaults`: `ValueError: dictionary update sequence element #0 has length 3` |

### Banner

| Commit | Behavior | Disposition | Evidence |
|---|---|---|---|
| `6051fba9dc` | title links to latest release | gap confirmed in `banner.py` | `get_latest_release_tag` missing; 2 banner tests fail |
| `9fc9c15b4a` | correct update status on nix | unresolved | no upstream test; nix files are out of scope |
| `384ec9684e` | PyPI update check | gap confirmed in `banner.py` | `check_via_pypi`, `_version_tuple` missing; 4 tests fail |
| `b6e07417c5` | YOLO warning in banner and status bar | recovered 2026-10-11 (banner line; status bar already present) | `test_banner.py` 2 new tests; Textual app has its own YOLO state (`tui/app.py:410`, `:1666`) |

Open question for the banner group (user said 2026-10-11 they do not know what it
means): the banner is the startup header. Upstream made its title a link to the
latest GitHub release (`6051fba9dc`) and added an "update available" check
against PyPI (`384ec9684e`). **User decision 2026-10-11: skip both unless low effort and worth it.** Mark `6051fba9dc`, `384ec9684e`, `9fc9c15b4a` as intentionally excluded. Earlier recommendation: the fork does not
publish to PyPI and is a hard fork, so mark `6051fba9dc`, `384ec9684e`, and
`9fc9c15b4a` as intentionally excluded unless the user asks for update checks.
Do not recover them until the user answers. Explain the question in these words.

### Skin

| Commit | Behavior | Disposition | Evidence |
|---|---|---|---|
| `c323217188` | status bar skin-aware (prompt_toolkit) | moot (candidate) | `test_handle_skin_command_refreshes_live_tui` fails; `_BUILTIN_SKINS` was removed on purpose (skin_engine.py:721) |
| `6b09df39be` | macOS copy, theme polish (Ink part) | moot (closed 2026-10-11) | Skin part compared: it makes `prompt_symbol` a bare token with renderer-owned spacing for Ink. HEAD keeps `'❯ '` for Textual. `_pt_style` tests deleted (function never existed in this fork's `main.py`). |
| `50158a60f9` | charizard completion-menu contrast | moot (closed 2026-10-11; stale test deleted) | `test_charizard_skin_has_dark_ember_completion_menu` fails on colors |

13 more skin tests fail, mostly `'hermes' == 'default'`. The fork names its default
skin `hermes`. **User decision 2026-10-11: the default skin must be `hermes`.**
Do not rename it. Rewrite those tests to expect `hermes`, in a separate test-repair
commit, not in a recovery commit.

### Classic CLI: `cli.py`

| Commit | Disposition | Evidence |
|---|---|---|
| `76074d9ee6`, `e2b2d48610` | moot (candidate) | `test_cli_force_redraw.py` (4 failures), `test_resume_display.py` (1): prompt_toolkit redraw state |
| `054f568578` | unresolved | `test_destructive_slash_confirm.py` (9 failures): `_normalize_slash_confirm_choice` missing. Check whether the Textual app confirms destructive slash commands. |
| `eabd8c1fd1`, `cc9e788c14`, `1ccd063786`, `7696ddc59e` | moot (candidate) | no upstream test |
| `edbbc96b55` | already present | `test_process_loop_event_loop_warning.py` passes |

### Totals

- Already present: 6 (`a717199bbf`, `e2cea6eeba`, `8825e9044c`, `bc961c13f3`,
  `edbbc96b55`; `ebf2ea584a` partly).
- Gap confirmed by a failing upstream test: `5eac6084bc`, `5d5b8912be`,
  `86e64c1d3b`, `9b2488af2a`, `4aec25bc44`, `5b6d413476`, `5f234d4057`,
  `6051fba9dc`, `384ec9684e`.
- Unresolved: `c4c0e5abc2`, `99faac212e`, `9fc9c15b4a`, `b6e07417c5`,
  `6b09df39be`, `50158a60f9`, `054f568578`.
- Moot (candidate): `c323217188`, `76074d9ee6`, `e2b2d48610`, `eabd8c1fd1`,
  `cc9e788c14`, `1ccd063786`, `7696ddc59e`.

### Next actions

1. Recover `5f234d4057` (skin hardening) in its own commit.
2. Recover `4aec25bc44` (Windows msys paths) in its own commit.
3. Check the Textual path for destructive slash confirmation (`054f568578`).
4. Rewrite the 13 skin tests to expect the `hermes` default skin, in a separate
   test-repair commit.
5. Deferred (gateway out of scope, `AGENTS.md` commit `e09b3cf6ae6`): Discord
   clamp warnings, Telegram menu commits.

### User decision 2026-10-11 (scope)

Telegram is not in scope now. Defer `86e64c1d3b` and `9b2488af2a` (Telegram menu).
Defer the Discord clamp warnings (`5eac6084bc`, `5d5b8912be`) too; gateway support is out of scope per `AGENTS.md`. Put `5f234d4057` (skin hardening) and `4aec25bc44` (Windows
paths) first, in separate commits.


# Part 3: verified fixes, verification limits, gateway scan (merged from the follow-up report)

## Verified fixes

The Markdown-disabled response fix from `f87d1ac301a` is applied with a new
behavior test. Raw lines remain visible and copyable without replay buffering.

The code-only reasoning reuse bug from `cb9f23e8db6` is reproduced by a new
single test. The test fails before the fix and passes after the fix.
`MessagePanel.open_thinking_block()` now requires one `_reasoning_logs` section
before reusing an empty block.

The current implementation already preserves prose order across reasoning code
blocks. Its existing multiple-fence test passes, including resize and collapse.
Do not replace that implementation with the older branch implementation.

## Verification limits

The paragraph-delivery and invariant baseline has 282 passes and six failures.
The verification has 284 passes and five failures. The stale allowlist assertion
is fixed. These five failures remain unchanged:

- `TestEOPD3Ratchet.test_ratchet_skips_non_prose_tail`
- `TestEOPD2GlobalRing.test_ring_allows_shortcode_repeats`
- `TestEOPD2GlobalRing.test_ring_allows_section_rule_repeats`
- `TestEOPD2GlobalRing.test_ring_allows_dot_runs`
- `test_il8_justification_specificity`

The reasoning baseline has 36 passes and four failures. Verification has
37 passes and the same four failures:

- `test_app_reasoning_helpers`
- `test_titled_rule_shows_response_metrics_before_timestamp`
- `test_titled_rule_uses_brand_glyph_color_with_leading_space_label`
- `test_heading_in_reasoning`

Both new single tests pass. The complete repository suite and full TUI suite
were not run; project instructions require targeted Textual tests.
No manual application smoke test ran.

`docs/streaming-concept.md` I-1 permits explicit write-path exceptions. Its
seven-entry allowlist table is stale relative to the test-owned allowlist.
No concept clauses were edited. Existing fallback catches in `renderers.py`
remain unchanged; examples are selection-style and palette lookup failures.

## Gateway coupling scan

This is a text import scan, not a complete dependency graph or deletion plan.
`gateway/` contains 64 files, `cron/` contains three files, and
`plugins/kanban/` contains five files according to `rg --files`.

Gateway imports exist outside `gateway/` in agent initialization, compression,
prompt construction, approvals, terminal execution, process tracking, browser
and MCP tools, skills, profiles, setup, status, and command dispatch.
Cron imports exist in CLI, curator, gateway, tools, and Textual commands and
its cron overlay. Kanban or curator references occur in ten files across
`cli.py`, `run_agent.py`, `model_tools.py`, `toolsets.py`, and Textual.

Inference: deleting these directories first can break development-agent paths.
If gateway removal becomes an explicit task, its spec must name new owners
for shared utilities, exposure changes, and targeted regression tests.
Gateway removal is optional and deferred; recovery does not depend on it.
No gateway removal, upstream merge, remote change, or push ran.


# Part 4: branch and fork-ref scan (2026-10-11)

HEAD at scan: `b01518a47ee` or later on `feat/textual-migration`. Method:
`git cherry HEAD <ref>` for every ref under `refs/heads`, `refs/remotes/fork`,
and `refs/remotes/private`. A `+` means the patch is absent from `HEAD`. It does
not prove the behavior is absent (rule from Part 1). No ref changed.

## Result

About 500 refs scanned. About 360 show no absent patch (`0/N`), including
`main`, `private/main`, `fork/main`, `fork/feat/textual-migration`, and
`private/feat/textual-migration`. About 140 show absent patches. Dispositions
below are triage only. No behavior comparison ran.

## Branches with absent patches that carry only user commits

Counts are absent patches / total unmerged commits. The authors are `KUSH42`
unless noted. Tips date from 2026-02 to 2026-10.

| Group | Refs (absent patches) | Disposition |
|---|---|---|
| Reasoning and compaction | `feat/reasoning-block-rendering` (23), `dev` (23), `fix/compaction-feedback` (2), `fork/fix/compaction-feedback` (23), `fork/fix/global-tool-timeout-clean` (2) | unresolved. Compare with `cb9f23e8db6`, `104921b3246`, `7d6bf1764ac` and the compactor continuity note. Timeout branch likely overlaps `792e190ab2d`. |
| Theme and skin | `feat/theme-markdown-diff` (19), `feat/theme-syntax` (18), `feat/theme-skin-engine` (17), `feat/theme-ui-chrome` (8), `fork/feat/spinner-styles` (15) | unresolved. Likely superseded by the DESIGN.md skin engine. Check before any port. Do not restore YAML skin paths. |
| Markdown and rich renderers | `feat/markdown-block-rendering-v2` (12), `feat/markdown-stateful-blocks` (10), `fork/feat/markdown-block-rendering` (7), `feat/rich-output-renderer` (5), `feat/rich-diff-renderer` (5), `feat/tool-output-highlighting` (7), `fork/fix/markdown-code-span-bold-rendering` (16) | unresolved. Current `ResponseFlowEngine` and `body_renderers/` own this. Compare by behavior. |
| PR follow-ups | `pr-5084` (19, one commit by Lucas), `kush42/pr5084-followup` (20, one by Lucas), `pr-4582` (10), `pr-4513` (5), `pr-4504` (4), `pr-4471` (4), `pr-4470` (2), `feat/pr5-terminaltexteffects-easteregg` (10) | unresolved. Read each PR title first. Easter-egg work overlaps `/effects` in stash `2eade5f831b`. |
| Interceptor | `fork/feat/terminal-output-interceptor-tier-1` (2 by KUSH42, 1 by Marc) | SUPERSEDED 2026-10-11. All 23 branch files exist in HEAD. Branch-only lines are an older config layout: env readers now live in `tools/output_interceptor_config.py` (all 8 sampled env names present), plus a runbook defaults list. Capture filename resolution is the open item in Part 1. 30 interceptor tests pass. |
| Integration and archive | `private/integration/kush42-complete` (12), `feat/textual-migration-v3-archive` (2) | unresolved. Inspect first: the integration branch tip is 2026-10-06. |
| Single commits | `fix/output-scroll-lock` (1, 2026-10-10), `feat/crl-clear` (1), `fix/v4a-patch-hardening` (1) | `fix/output-scroll-lock` tip is `6522baa6924` (verified 2026-10-11), adapted by `1a5e9bd4ebb` (in HEAD). `feat/crl-clear` (`60180c0e464`) is in HEAD as `6b95bc37f8b` (clear() resets all 5 fields, ILCRL-1 gate, `PartialJSONCodeExtractor.reset`). `fix/v4a-patch-hardening` (`f16506a9`) is in HEAD as `0e939af7c20` (`read_file_raw`, validate-then-apply, unicode strategy). Both verified by symbol read 2026-10-11, no test run. |
| Build and docs | `fix/npm-ci-install` (26), `test/webhook-demo` (11), `docs/webhook-github-guide` (8) | Path check 2026-10-11: all 45 commits are KUSH42, none touch `ui-tui/` or `tui_gateway/`; not excluded. **npm ci** (`3fbd0e2b230` install.sh, `69e7db4d0e0` main.py/tools_config.py, `4ddfc3a0a96` whatsapp.py): none apply as patches, because HEAD refactored all sites (`_node_bin`, `shutil.which`, `WHATSAPP_NPM_INSTALL_TIMEOUT`). Intent is still valid: HEAD runs `npm install` at install.sh:1586 and :1686, main.py:1087 (TUI), whatsapp.py:~561, and lockfiles exist (root, `ui-tui/`, whatsapp-bridge). Needs a manual re-implementation; decision pending (`npm ci` fails on a lockfile out of sync). **Compaction** (`2fd7a7158de`, `949ed367fbe`): OBSOLETE. They extend context-pressure warnings, which upstream `fe12042e50c` (#11039) removed entirely; the `compacting context` line is already in HEAD (`agent/conversation_loop.py:3452`). **Webhook guide**: user 2026-10-11 says keep. Recover `website/docs/guides/webhook-github.md` and its links (quickstart, learning-path, homepage, sidebars) from the 8 docs commits (final state `2e823799836` on `test/webhook-demo`; `docs/webhook-github-guide` has the same 8 without the demo trigger). `ce8825c7dbf` (604-file stash snapshot) is obsolete. |

## Other refs

- `private/restore` (34,636 absent): a separate history, dated 2026-10-05. Needs a
  separate inspection. Do not run cherry-picks from it.
- `fork/*` refs not listed above (about 100 refs, 1 to 3 absent patches each,
  mostly `fork/hermes/hermes-*` and `fork/fix/*`, tips 2025-08 to 2026-04):
  unreviewed. The names suggest upstream contributor branches. Author check ran
  only on the table above. Run it on the rest before declaring them upstream.
- `private/dependabot/*` (5 refs, 1 patch each): CI action bumps. Candidate for
  exclusion; unreviewed.
- `fork/main` currency (last tip `da086a0154f`, 2026-05-09) remains unverified.
  No fetch ran.

## Next

1. Run the author check on the remaining `fork/*` refs.
2. Review the user-authored groups in the order: single commits, reasoning and
   compaction, interceptor, markdown and renderers, theme (likely exclude).
3. Ask the user to confirm exclusion of the build, docs, and dependabot groups.

No code, branch, stash, or remote change ran. Verification: scan only. No tests
ran because no code changed. Skill and memory writes are skipped: no code domain
was touched and the facts live in this ledger.


## Interceptor and timeout source comparison: 2026-10-11

Method: for each file of `e07327163b0`, `5400f6ae012` and `792e190ab2d`, list each added line that HEAD's version of the file lacks. Inspect each such line. Read-only; no code change, no test run beyond one benchmark measurement.

Result: no behavior gap in the two interceptor commits.
- Fixtures: all 16 match. `manifest.json` equals the `5400f6ae012` version byte for byte. The `expect_confidence` lines in `e07327163b0` are superseded by it.
- `tools/output_interceptor.py`: the missing lines are the `Verbosity`, `OUTPUT_VERBOSITIES`, `INTERCEPTOR_DEFAULTS` and `INTERCEPTOR_ENV_MAP` definitions (owner now `tools/output_interceptor_config.py`) and inline `_env_*` reads (now accessor functions). The three force/optional capture keys from `5400f6ae012` exist in the config owner and are read at `output_interceptor.py:797-817`. The git-status porcelain check, `_structured_pytest`, `_estimate_model_payload_chars` and `_prefer_derived_payload` exist.
- `tools/terminal_tool.py`: the source snapshots pre-truncation output for the interceptor. HEAD intercepts before truncation, so the full output already reaches it.
- Benchmarks: `5400f6ae012` already uses HEAD's thresholds (40, 45, 75, 70). HEAD's measured median reduction is 50.1%. `raw_recovery_rate_pct` was removed by `5400f6ae012`. HEAD's path-length test has a different name.
- Runbook: 8 lines say `source .venv/bin/activate`; the project directory is `venv`. HEAD keeps `venv`.

Result: timeout commit `792e190ab2d` is recovered through `agent.tool_call_timeout` (owner `agent.agent_init.init_agent`): deadline, results lock, `expired_indices`, monotonic clocks, `executor.shutdown(wait=not timed_out, cancel_futures=timed_out)`, example config. The `tools.call_timeout` key is not restored, by decision.

One gap, since fixed (see end of section): the source `_run_tool` returns at its start if its index already expired. HEAD has no start guard (`expired_indices` is read only before the result write, `tool_executor.py:312`). `f.cancel()` stops queued workers, so the guard only matters in a microsecond race where a worker starts just after expiry; the tool would then run and its result would be discarded. Heartbeat uses `futures.index(f)` instead of the source's `future_indices`; the result is the same.

Open: interceptor and timeout comparison is closed. Remaining: the two ToolPanel candidates, picker rollback, stash 1 to 7 checks, and the 29 upstream candidates.

Fix: `_run_tool` now returns at its start when its index is in `expired_indices` (checked under `results_lock`). New test `TestConcurrentToolExecution::test_expired_slot_worker_does_not_start_tool` holds a worker after the future is RUNNING, lets the deadline expire, then releases it. It failed before the fix (`['fast', 'late']`) and passes after. Baseline 366 passed; after 367 passed (`run_agent/test_run_agent.py`, `agent/test_tool_executor_attempt_token.py`, `run_agent/test_tool_executor_contextvar_propagation.py`). Ruff F841/F821/F811 on the two changed files: 2 existing errors, unchanged. Full suite not run (it includes the prohibited TUI run).


## Renderer-swap line accounting: 2026-10-11

Source item 4 of `3b27726d195` (post-swap `_body_line_count()` returns 0) does not apply. `_swap_renderer` keeps the same block (`replace_body_widget` at `_completion.py:~415`). The counters (`_total_received`, `_all_plain`) live on the block and survive the swap; a probe on a mounted `StreamingToolBlock` read 30 before and 30 after. Only the no-`replace_body_widget` branch replaces `_block`; no ToolBlock class takes it. No pre-swap count or plain-line fallback is needed. New test `test_body_line_count_survives_replace_body_widget` (`tests/tui/test_renderer_swap.py`) guards it. `test_renderer_swap.py`: 12 failed before and after (pre-existing, stale stubs, not repaired); the new test passes. Still open from `e9898e72220`: `measure_v3` timing hooks, high-contrast detection, stable scrollbar gutter.


## Stashes `2eade5f831b` / `1f03fa0f47b` (stash@{6}, stash@{7}): 2026-10-11

SUPERSEDED. Both add `/easteregg` (7 effects, `_handle_easteregg_command` in `cli.py`, `fun` extra `>=0.14.0,<1`). HEAD has `/effects` with `easteregg` as alias (`hermes_cli/commands.py:206`), `_handle_effects_command` (`cli.py:13587`) over `hermes_cli.tui.tte_runner.EFFECT_MAP` (more effects, `list` subcommand), the dependency pinned `==0.14.0` (`pyproject.toml:88`), and alias tests (`tests/tui/test_wire_settings_plugins_effects.py:415-425`). No port. Stashes not dropped; dropping needs user approval.


## Stash `281d6813ecd` (stash@{5}): 2026-10-11

CLOSED. The two reasoning test files exist at HEAD. Five stale tests failed (31 total). Fixed in tests only: `_make_nonstream_cli` lacked `_collapser = None` (3 tests; `cli.py:4820` reads it), and two panel tests compared a `_SkinAwareAnsi` object with a literal ANSI string (now `str(rs) == str(cli_mod._DIM)`). Result: 31 passed. `modal_common.py` and `persistent_shell.py` match HEAD exactly. Stash not dropped.


## Stash `53bdd662a86` (stash@{2}): 2026-10-11

SUPERSEDED. All 12 hunks (COMP-AUDIT-L1, M1, M2/M3, M4, M5, M8, M9, M10, M11, M12) exist at HEAD, most in a later form: `_CF_WHITELIST` (`input/_constants.py:28`), `_overlay_commands_only` and `_path_overlay_pending` (per-instance init in `input/widget.py:217`), `.absolute()` path base (`_path_completion.py:197`), mode-before-autocomplete order (`widget.py:1009`), M8 through `_resolve_assist_to_none()` -> `_dismiss_skill_picker()`, M11 as a main-thread `_rollback` with tail check, M5 in `tooltip.py:116`, M4 at `context_menu.py:326`. No port. No code or test change. Stash not dropped; dropping needs user approval.


## Stash `4991f9ba858` (stash@{0}): 2026-10-11

SUPERSEDED. Each useful hunk exists at HEAD: `TimerHandle` `_unmounting` guards (`_timer_handle.py:42,66`), `shutdown_lag_logger` (`app_utils.py:50`, called at `app.py:1242`), `_lifecycle_hooks_wired` reset, service `delattr` (`app.py:1424`), `on_workspace_updated` guard (`app.py:1469`), `HeadlessSession` writer close and split error handling (`headless_session.py:164-227`), `PaneManager` leftover-deficit logic (`pane_manager.py:168-177`), `SessionsService.teardown` poll-timer stop and pre-`execvp` index drain (`sessions.py:179,381`), `SessionBar._rebuild_gen` (`session_widgets.py:53`), `_NOTIFY_QUEUE_CAP`, notification timer stop. The stash's `services/io.py` and `SessionBar.on_button_pressed` hunks are a damaged snapshot: they delete `flush_output`, `_handle_turn_abort`, TTE helpers, and the add/switch button handlers that HEAD keeps. No port. No code or test change. Stash not dropped; dropping needs user approval.


## Stash `74e0d02b4e6` (stash@{3}): 2026-10-11

CLOSED, one open decision. Source hunks:
- Approval `__cancel__` sentinel: present (`overlays/_adapters.py:40-51,111,128,144`, `overlays/interrupt.py:336,367,370`). Superseded.
- `ThemeService.flash_hint` delegates to `app.feedback.flash("hint-bar", ...)`: present (`services/theme.py:478-480`). Superseded.
- PlanPanel `--active` display toggle: present (`widgets/plan_panel.py:745,826,841`). Superseded.
- `density-compact HermesInput:focus { border: none; }`: HEAD has `max-height: 3` and `outline: none` (`hermes.tcss:786-787`). Superseded by a changed design.
- `HintBarAdapter` saves the prior hint and restores it: ABSENT at scan; RESOLVED later the same day (see below). HEAD `restore()` set `bar.hint = ""` (`services/feedback.py:771-774`). After a flash, a contextual hint set before the flash is lost until the next hint update. Not a reproduced bug. The adapter is on the concept-doc owner path (`services/feedback.py`), so a change needs a user decision. Not ported.
- Stash test edits (`_svc_theme` patch targets, F1/`?` binding swap, ThinkingWidget display, OutputPanel scrollbar assertion) were written for the stash base. HEAD owns current tests. Not ported. The spec and backup deletions in the stash are not wanted. Not applied.
Stash not dropped; dropping needs user approval.

Resolution (user chose "restore"): `HintBarAdapter` now saves the resting hint on the first `apply`, and `restore` writes it back only if `bar.hint` still equals the flashed text. A newer hint is kept. A restore with no flash active still clears to `""` (lifecycle path). Four tests in `TestHintBarAdapterRestore` (`tests/tui/services/test_feedback_service.py`). Targeted run: 400 passed, 1 failed. The failure `TestSettledSuppressionReason::test_settled_exempt_tones_unaffected` also fails on HEAD (pre-existing, unrelated; not fixed).


## Stash `e31f6ddf0fa` (stash@{1}): 2026-10-11

SUPERSEDED. No port. No code or test change. Checked against HEAD:
- Present as in the stash: `Phase(StrEnum)`, `_CWD_RE` backreference, `AppService.teardown`, empty-LaTeX guard (`math_renderer.py:141`), `KiB/s` labels, `_do_commit`/`_commit_to_log` split (`response_flow.py:1291`), `_sniff_buffer` removal.
- Present in a different or later form: notification dedup (`desktop_notify.py:42`, window 10 s, not 5 s), OSC 52 length pre-slice (`osc52.py`), cached `getcwd` in `osc8.py:40-43`, `SessionIndex` thread lock (`RLock`, `session_manager.py:63`), `BashService.kill` PermissionError handling (clears `_running`; HEAD does not force-finalize the block), skin semantic collisions (warning plus sorted keys, `skin_loader.py:108-123`; no two keys share a target), Textual builtin-vars version warning (`build_skin_vars.py:101-106`), `_check_design_md_drift` (`build_skin_vars.py:563`).
- Not ported on purpose: TODO comments, the `_exec_*_body` refactors in `app.py` (no behaviour change), the `_mount_sources_bar(dropped)` signature (HEAD already captures the count before the deferred closure), and the `lru_cache` on `_normalise_trailing_emoji` and `_cached_classify` size 16 (performance tuning, no evidence of need).
Stash not dropped; dropping needs user approval.


## OutputPanel stable scrollbar gutter: 2026-10-11

Restored `scrollbar-gutter: stable` on `OutputPanel` (`hermes.tcss`), the D19 part of `e9898e72220`. New test `test_output_panel_content_width_stable_when_overflow_starts` fails without the rule and passes with it. Six related files: 17 failures before and after (pre-existing; the same set; `test_cprint_routes_to_queue` flaked once in the baseline run only). Still open from `e9898e72220`: `measure_v3` timing hooks and high-contrast detection.


## High-contrast detection (`e9898e72220`): 2026-10-11

NOT ADAPTED; needs a user decision. The source rule adds class `high-contrast` when `HERMES_THEME` or `display.theme` starts with `high-contrast-`. At HEAD no theme or skin has that prefix, and `display.theme` names a dashboard theme (`config.py:1274`). Three of the six override targets are gone (`ToolAccent`, `ToolPanelMini`, `ResultPill`). ToolPanel focus uses outline only by contract (H-GUT-1, `hermes.tcss:714,1155`). Detection with no trigger and no live targets would be dead code. Options: (a) drop the item; (b) design a new high-contrast mode (trigger, targets, concept clause).


## Timing hooks and high-contrast (`e9898e72220`): 2026-10-11

High-contrast: DROPPED by user decision (no trigger, targets gone; see the entry above). Timing hooks adapted with the existing `perf.measure()` (no `measure_v3`, no new registry): `content_classify_ms` / `content_classify_worker_ms` (split at 200 lines), `tool_panel_v3_mount_ms`, `renderer_swap_ms`. Not ported: `detail_level_cycle_ms` (`watch_detail_level` is gone; `detail_level` is a compat property over `collapsed`, density replaced the L0-L3 watcher) and `output_renderer_attach_ms`, `renderer_swap_count`, `TOOL_PANEL_V3_COUNTERS` (no consumer). `_swap_renderer` is now a timing wrapper over `_swap_renderer_impl`; the AUD7-JSON source gate in `test_invariants.py` reads `_swap_renderer_impl`. New file `tests/tui/test_perf_v3_hooks.py` (3 tests). Nine related files: 20 failures before, same set after, plus the one gate fixed. `e9898e72220` is closed.


## Stash `bb957ff4d50` (stash@{4}): 2026-10-11

SUPERSEDED. The stash is a 2026-04-20 snapshot of the old `drawille_overlay.py` (now `drawbraille_overlay.py`, `anim_engines/`, `widgets/anim_config_panel.py`). Every item exists at HEAD: the `drawbraille_overlay` config defaults (`config.py:1185`, same values), `sdf_crossfade_speed`, `sdf_bake_timeout_s`, `SDFBaker` timeout and `failed` event (`sdf_morph.py:96-142`), `AnimGalleryOverlay`, `/anim` subcommands (`services/commands.py`), `_anim_force`, `_anim_hint`, `_active_tool_name`, `signal()`, `contextual_text`, and the multi-colour render (moved into the renderer). Class and method diff: only the `DrawilleOverlay` to `DrawbrailleOverlay` rename. `test_anim_overlay.py`, `test_drawbraille_v2.py`, `test_drawbraille_overlay.py`, `test_anim_config_panel_split.py`: 230 passed. No port. Stash not dropped; dropping needs user approval.


## Batch 1 triage (messaging menus, `commands.py`) 2026-10-11

All 10 closed or deferred. Present: `a717199bbf`, `e2cea6eeba`, `8825e9044c`, `bc961c13f3`, `c4c0e5abc2`. Deferred (gateway out of scope): `5eac6084bc`, `5d5b8912be`, `86e64c1d3b`, `9b2488af2a`; also the Slack alias `q` and `/history` gateway failures. Moot: `99faac212e`. No code change. Next batch: non-UI (`4aec25bc44` already fixed by `645b10a949c`; `5f234d4057` skin hardening still open), then banner, skin, `cli.py`.

Note: `test_slash_command_overlays.py::test_model_overlay_shows_on_slash_model_no_args` fails on HEAD (pre-existing). Cause: a MagicMock CLI fails the archive preflight, so `permit_input` gates all input; its `ModelPickerOverlay` alias also does not match `ConfigOverlay`. Not repaired.

## Repair of `test_slash_command_overlays.py` 2026-10-11

Was 21 failed. Now 64 passed, 1 failed. Causes: (1) a MagicMock CLI fails the archive preflight and gates input (`_open_input_gate` in the factories); (2) stale API names (`app.ctx.dismiss_all_info_overlays`, `handle_clear_tui`, `/title` now returns True and persists through `_dispatch_title_worker`); (3) the unknown-command hint lives in `dispatch_input_submitted`; (4) `/status` is no longer gateway_only; `/sessions` keybind hint comes from the registry (`Ctrl+J`). One production fix: `/usage` called `add_class("--visible")` and skipped the modal stack, so Esc did not close it; it now calls `show_overlay()`.
Closed: `test_session_overlay_escape_restores_focus`. Cause: `HermesInput.on_key` dismissed the modal but did not stop the Esc event. Esc bubbled to the app key handler, which entered browse mode and disabled (blurred) the input. Fix: `event.stop()` after `dismiss_top_modal()` returns True. `SessionOverlay.can_focus` is False, so `self.focus()` in `open_sessions` does nothing; the "C3" comment there is wrong (not changed).
Decision 2026-10-11: user said do not start `5f234d4057` (skin hardening) after this repair.

## Non-UI and `cli.py` re-check 2026-10-11 (later session)

- `4aec25bc44` (Windows msys paths, tirith dedupe): already recovered in `645b10a949c`. `test_local_env_windows_msys.py`, `test_local_env_cwd_recovery.py`, `test_tirith_security.py`: 109 passed. The "gap confirmed" row above is stale. Closed.
- `054f568578` (slash confirm modal): classic CLI has `_normalize_slash_confirm_choice`. `tests/cli/test_destructive_slash_confirm.py` and `test_prompt_text_input_thread_safety.py`: 14 passed. The "9 failures" row above is stale. Textual path: `handle_tui_command` runs `/clear`, `/new`, `/undo` with no confirmation. `approvals.destructive_slash_confirm` is read only in `cli.py:12087`. **Open decision for the user:** add a Textual confirm (new feature) or accept no confirm. Not started.


`ebf2ea584a` (docker_extra_args) closed 2026-10-11: `terminal_tool.py` now reads `TERMINAL_DOCKER_EXTRA_ARGS` and passes `extra_args`. 39 passed in `test_docker_environment.py` and `test_terminal_tool.py`.
`display.timestamps` closed 2026-10-11: the Textual user echo bullet (`_EchoBullet`) shows dim `HH:MM` when the key is true. The assistant header (`TitledRule`) already shows `HH:MM` always, so it is unchanged. `test_echo_bullet_timestamp.py`: 3 passed.

## Moot-candidate verification (7 classic-CLI commits): 2026-10-11

Checked each diff against HEAD and the Textual path. Result: all seven are moot for the Textual app.
- `c323217188` skin-aware status bar: `_BUILTIN_SKINS` removed on purpose; Textual uses DESIGN.md skins.
- `76074d9ee6`, `e2b2d48610`: prompt_toolkit resize redraw; Textual has its own renderer.
- `eabd8c1fd1`: macOS kqueue stdin probe for prompt_toolkit; Textual uses its own driver.
- `cc9e788c14`: `getattr` guard for `_slash_confirm_state` (classic widget only).
- `1ccd063786`: `/yolo` print via `_cprint`. HEAD `_toggle_yolo` already uses `_cprint`. Textual flashes a hint in `app.py`.
- `7696ddc59e`: classic `_expand_paste_references` still uses `path.exists()` (TOCTOU) and the `process_loop` handler still prints; HEAD lacks both changes. The Textual path has no `Pasted text #` code. Optional 4-line port for the classic CLI; not done.
Destructive slash confirm (`054f568578`): deferred; spec `spec_tui_destructive_slash_confirm.md` is DRAFT.

## Status of Part 2 rows (2026-10-12)

The "Totals" list above is stale. Current state:
- Closed: `c4c0e5abc2`, `99faac212e`, `b6e07417c5`, `6b09df39be`, `50158a60f9`, `054f568578`, `5f234d4057`, `4aec25bc44`, `5b6d413476`, `ebf2ea584a`.
- Excluded by user: `6051fba9dc`, `384ec9684e`, `9fc9c15b4a` (banner update checks).
- Deferred (gateway out of scope): `5eac6084bc`, `5d5b8912be`, `86e64c1d3b`, `9b2488af2a`, Slack alias `q` failure.
- Moot (candidate, classic prompt_toolkit only; Textual need not shown): `c323217188`, `76074d9ee6`, `e2b2d48610`, `eabd8c1fd1`, `cc9e788c14`, `1ccd063786`, `7696ddc59e`.
- `/history` closed 2026-10-12: it is already `tui_only=True` (commands.py:98), which excludes it from the gateway. `test_includes_gateway_commands` passes. No change needed.
- The moot candidates were checked 2026-10-12 (see the section above).

## Stash dispositions (2026-10-12)

Method: per-file reverse-apply check, then a check of each added `def`/`class` name against HEAD, then a read of every missing name. Symbol-level, not line-by-line. All stashes stay in the stash list; nothing was dropped.

| Stash (object ID prefix) | Disposition | Evidence |
|---|---|---|
| `4991f9ba8585` | Superseded | 9 files; 4 reverse-apply (present); 0 added symbols missing from HEAD. |
| `e31f6ddf0fac` | Superseded | 4 missing names read. `_exec_git_poll_body`, `_exec_analyze_complexity_body`: moved to `services/watchers.py` (`_analyze_complexity_body`). `_is_rate_limited`: HEAD `desktop_notify.py` has `_DEDUP_WINDOW_S` dedup (SVC-M3). `_force_finalize_on_kill_failure`: HEAD `bash_service.py` kill() handles `PermissionError` inline (SVC-L1). The 5th name is a test. |
| `53bdd662a868` | Recovered (picker rollback, earlier entry) | see line "Recovered the unresolved picker rollback". |
| `74e0d02b4e6a` | Superseded, 2 tests unchecked | 9 of 22 files reverse-apply. Deletes old `specs/` and `*-bak` files on purpose. Missing names checked 2026-10-12: the two tests only swap the `ToolPanel` `f1`/`question_mark` assertions in `tests/tui/test_help_keybind.py` (F1 help, `?` menu). Superseded by `57a245003a8` (2026-05-20, WIRE-9/10): HEAD binds `?` to `show_help` and `ctrl+space` to `show_context_menu` in `tool_panel/_core.py:214-217`; F1 help is an app-level binding (`app.py:271`). Do not port. FINDING: HEAD `test_help_keybind.py` (the opposite assertions) fails 2 of 2 against HEAD code; stale test, not repaired. |
| `bb957ff4d502` | Superseded | 0 added symbols missing. `drawille_overlay.py` became `drawbraille_overlay.py`; later motion work owns it. |
| `281d6813ecd3` | Superseded | No tracked diff. 4 untracked files: `modal_common.py` and `persistent_shell.py` are identical to HEAD; the 2 reasoning tests differ only in `_DIM` string comparison (HEAD is newer). |
| `2eade5f831b3`, `1f03fa0f47b7` | Superseded (duplicates of each other) | Easter-egg command with `terminaltexteffects`. HEAD has `/effects` with alias `easteregg` (commands.py:206) and `fun = ["terminaltexteffects==0.14.0"]` in pyproject.toml. |

## Moot candidates checked against the Textual path (2026-10-12)

Read of each commit message and diff stat, plus a grep of HEAD. No code changed, no tests run.

| Commit | Disposition | Evidence |
|---|---|---|
| `c323217188` | Moot, closed | Skin-aware prompt_toolkit status bar. The Textual status bar takes colors from skin vars; `_BUILTIN_SKINS` was removed on purpose. |
| `76074d9ee6`, `e2b2d48610` | Moot, closed | prompt_toolkit resize redraw and banner scrollback. Textual owns resize and has no scrollback banner. Not tested live. |
| `eabd8c1fd1` | Moot on Linux, not in HEAD | macOS kqueue probe for prompt_toolkit stdin. No `KqueueSelector` in HEAD. Not verified that Textual avoids the same macOS fault. Port only if a macOS user reports `Errno 22` at startup. |
| `cc9e788c14` | Moot, closed | Test-fixture guards and an `AUTHOR_MAP` entry. Textual path does not read `_slash_confirm_state` (HEAD already guards it; `b370090d9a2`). |
| `1ccd063786` | Already present | HEAD `_toggle_yolo` (cli.py:11571) also sets `tui.yolo_mode` through `call_from_thread`. |
| `7696ddc59e` | Already present | HEAD `_expand_paste_references` (cli.py:4183) uses `try/except OSError` and logs a warning (#17666). |

## fork/main (2026-10-12)

`git fetch fork main` ran. Remote `main` is `da086a0154f` (2026-05-09, upstream author), unchanged from the local `fork/main` ref. It is an ancestor of HEAD: 0 commits behind, 0 unique by patch. Nothing to recover. Other `fork/*` branches were not fetched.
