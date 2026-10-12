# Stage 3 failure ledger

Stage 3 is complete. All 20 recorded failures reproduce in isolated single-test
runs: 8 behavior defects and 12 stale fixtures. No environment failure or
unresolved classification remains. Production code and tests are unchanged.
Physical-terminal appearance and successful retry execution remain unverified.
The proposed corrections do not approve implementation or lifecycle policy.

## Evidence scope

The historical [failure record](assets/2026-10-08-tool-rendering/test-results.txt)
owns the 20 node IDs. Its summary lacks tracebacks. Current
[diagnostic results](assets/2026-10-08-tool-rendering-stage-3/results.json)
record one wrapper command, exit code, and result summary per node ID.
[Diagnostic excerpts](assets/2026-10-08-tool-rendering-stage-3/diagnostic-excerpts.txt)
retain selected traceback frames and errors. Local path prefixes are redacted.
Each numbered excerpt maps to the same numbered row below.

| Item | Value |
| --- | --- |
| Source | `250de6d71d6dcb13b3b499ed7a7fb4f53c3fd47f` |
| Branch | `feat/textual-migration` |
| Initial dirty paths | None |
| Tested-copy changes | Follow-up plan and report assets only |
| Test command | `scripts/run_tests.sh <exact-node-id> -q --tb=short` |
| Execution | 20 separate single-test runs; each reports one failure |
| Runtime dispatch | None; tests and probes use synthetic values and stubs |
| Search mount | Existing Textual `App.run_test`, 80 × 24 cells |
| Additional probe | [Probe](assets/2026-10-08-tool-rendering-stage-3/probe.py) and [results](assets/2026-10-08-tool-rendering-stage-3/probe-results.json) |

Observed results describe executed commands. Source-only statements describe
inspected branches. A stale fixture classification preserves the test's purpose;
it does not justify deleting the assertion or accepting missing behavior.

## Failure classifications

Each row has one classification. The evidence group below names its owner,
cause, proposed correction, and verification limits.

| No. | Exact node ID | Classification | Evidence group | Acceptance intent and proposed correction |
| --- | --- | --- | --- | --- |
| 1 | `tests/tui/test_render_search_overhaul.py::TestVirtualListNav::test_enter_opens_editor` | behavior defect | S | Preserve Enter-to-editor with the selected line number. |
| 2 | `tests/tui/test_render_search_overhaul.py::TestVirtualListNav::test_footer_shows_cursor_of_total` | behavior defect | S | Preserve cursor position and total line count in the footer. |
| 3 | `tests/tui/test_render_search_overhaul.py::TestVirtualListNav::test_footer_accessibility_ascii` | behavior defect | S | Preserve the ASCII footer separator under HERMES_NO_UNICODE=1. |
| 4 | `tests/tui/test_render_search_overhaul.py::TestStickyGroupHeader::test_sticky_header_shows_current_group` | behavior defect | S | Preserve the current group path in the sticky header. |
| 5 | `tests/tui/test_render_search_overhaul.py::TestStickyGroupHeader::test_sticky_header_hidden_when_header_visible` | behavior defect | S | Preserve hidden sticky state while the cursor is on a header. |
| 6 | `tests/tui/test_render_search_overhaul.py::TestStickyGroupHeader::test_sticky_header_updates_on_scroll` | behavior defect | S | Preserve sticky path updates when the cursor enters another group. |
| 7 | `tests/tui/test_render_search_overhaul.py::TestStickyGroupHeader::test_single_group_sticky_hidden` | behavior defect | S | Preserve hidden sticky state for a single group. |
| 8 | `tests/tui/test_tool_result_parse.py::test_web_result_open_url_shown_when_url_present` | stale fixture | U | Separate web_extract open_url gating from browser URL-artifact open_first acceptance. |
| 9 | `tests/tui/test_tool_error_recovery_contract.py::TestHeaderNoStderrwarnRemediation::test_header_no_remediation_segment` | stale fixture | R1 | Replace the source-text prohibition with scoped collapsed-error remediation assertions. |
| 10 | `tests/tui/test_tool_error_recovery_contract.py::TestHintRowDefersToFooter::test_recovery_hint_suppressed_when_footer_visible_with_chip` | behavior defect | R2 | Suppress retry and copy-error hints when corresponding footer actions are visible; retain hidden-footer recovery. |
| 11 | `tests/tui/test_reduced_motion_gate.py::TestL8ResolverAndAPI::test_resolve_precedence_config_wins` | stale fixture | M | Exercise mounted startup with config=True and env=0; assert reduced motion is enabled. |
| 12 | `tests/tui/test_reduced_motion_gate.py::TestL8ResolverAndAPI::test_resolve_precedence_env_used_when_no_config` | stale fixture | M | Exercise mounted startup with absent config and env=true; assert reduced motion is enabled. |
| 13 | `tests/tui/test_reduced_motion_gate.py::TestL8ResolverAndAPI::test_set_reduced_motion_posts_message` | stale fixture | M | Call MotionService.set_reduced_motion; preserve app flag, CSS class, and message assertions. |
| 14 | `tests/tui/test_theme_manager.py::TestLoadSkinFull::test_css_vars_matches_load_skin` | stale fixture | T1 | Replace removed-wrapper comparison with explicit semantic fan-out assertions on load_skin_full. |
| 15 | `tests/tui/test_theme_manager.py::TestThemeManagerLoad::test_load_dict_component_vars` | stale fixture | T2 | Use a valid six-digit cursor color; preserve component override and primary-value assertions. |
| 16 | `tests/tui/test_theme_manager.py::TestThemeManagerLoad::test_load_dict_does_not_mutate_caller` | stale fixture | T2 | Use valid six-digit colors and a deep-copy snapshot; preserve caller nonmutation. |
| 17 | `tests/tui/test_theme_manager.py::TestThemeManagerLoad::test_fallback_chain_first_wins` | stale fixture | T3 | Use a valid six-digit skin color; assert first existing path wins and later paths are not loaded. |
| 18 | `tests/tui/test_theme_manager.py::TestThemeManagerLoad::test_fallback_chain_second_wins` | stale fixture | T3 | Use a valid six-digit skin color; preserve missing-first fallback and winning color assertions. |
| 19 | `tests/tui/test_theme_manager.py::TestThemeManagerHotReload::test_reload_when_mtime_increases` | stale fixture | T4 | Use valid colors and an explicit st_mtime_ns increase; preserve refresh and updated-color assertions. |
| 20 | `tests/tui/test_theme_manager.py::TestThemeManagerHotReload::test_background_watcher_reloads_off_thread` | stale fixture | T4 | Use valid colors; queue call_from_thread callbacks for main-thread execution; preserve worker read and refresh assertions. |

## Evidence and bounded corrections

The groups identify the smallest correction supported by current evidence.
Stage 4 must turn the proposals into reviewed specs before implementation.

### S — Mounted search-list rendering

All seven tests fail during rendering before their intended assertions.
The representative command is:

```bash
scripts/run_tests.sh tests/tui/test_render_search_overhaul.py::TestVirtualListNav::test_enter_opens_editor -q --tb=short
```

The trace first reports `NoMatches` while querying the aborted screen.
The underlying error is `AttributeError: 'NoneType' object has no attribute
'color'` in Textual's `Monochrome.monochrome_style`. The styles cache applies
`ANSIToTruecolor` and `Monochrome` filters to the mounted list.

The owner is `body_renderers/search.py:296–324`. `on_mount` renders plain Rich
text into strips. `render_line` supplies an explicit style for cursor segments,
but returns other strips unchanged. Those strips can contain `style=None`.
The monochrome filter dereferences that missing style. The failure is a behavior
defect under a supported color filter, rather than evidence to remove the
mounted tests or disable monochrome mode.

Propose applying a defined Rich style to every returned segment, preserving
existing ANSI styling and cursor reversal. Verify the same mounted assertions
with monochrome filtering enabled. Also check the normal color path. The seven
original behavioral assertions remain unverified because mounting aborts.
No runtime patch or filter bypass was used to report those assertions as passing.

This correction concerns the body renderer and visual channel. It changes no
PHASE, KIND, or DENSITY vocabulary or resolver policy.

### U — URL-action fixture uses the browser branch

The failure receives `copy_body` without `open_url`. The owner is
`tool_result_parse.py:749–808`. The fixture's default name is `browser_scroll`.
`web_result_v4` dispatches browser tools to `_browser_result_v4`, which reads a
structured `url` or start argument and emits URL artifacts with `open_first`.
The HTTP branch separately gates `open_url` on a body URL at lines 880 and 906.

The probe observes three cases with the synthetic `example.invalid` URL:

| Tool and input | Actions | URL artifact |
| --- | --- | --- |
| `browser_scroll`, plain URL text | `copy_body` | None |
| `web_extract`, plain URL text | `open_url`, `copy_body` | None |
| `browser_scroll`, structured `url` | `open_first`, `copy_body` | Exact supplied URL |

Classify the old HTTP-action assertion on a browser fixture as stale. Propose
using `web_extract` for HTTP URL-token gating and adding browser assertions for
structured URL artifacts and `open_first`. Retain the no-URL and copy assertions.
This classification does not approve raw-text URL extraction for browser output.
If raw browser text must expose URL actions, Stage 4 must state that policy
explicitly rather than silently removing the old discoverability intent.

### R1 — Header remediation restriction

The source-text test forbids any remediation segment. Current
`tool_blocks/_header.py:260–272,584–586` implements the later collapsed-error
remediation surface. The repository instructions restrict changes to that
surface. Removing the field or table to satisfy the old assertion is prohibited
outside Spec C's scope.

The pattern check counts 14 test files naming `_remediation_hint` or
`_REMEDIATION_BY_CATEGORY`, against one file naming the removal assertions.
Both removal assertions are in `test_tool_error_recovery_contract.py`.
The removal test dates to `d41bb0009da4` on 2026-04-26. The remediation segment
dates to `351361ec15ae` on 2026-04-28. Follow the more-tested field/table pattern
and flag the older source-text prohibition for correction.

Propose behavior assertions for collapsed errors with known categories, expanded
headers, non-errors, and unknown categories. Retain the prohibition on unrelated
stderr-warning segments. `test_ux_audit_c_affordance.py::TestC1RemediationHint`
already names these category/visibility cases. Those tests were inspected by
search, not executed during this stage. The restricted surface stays unchanged.

The instruction/spec status conflict remains open. Classification follows the
current restriction; it does not lift the freeze or amend the concept's
exact-two-error-chips clause. Stage 4 must isolate any policy decision about
visible remediation from test-fixture maintenance.

### R2 — Duplicate recovery hints

The observed hint text contains `r retry` while the fixture records a visible
footer retry action. The owner is `tool_panel/_actions.py:810–868`.
`_collect_hints` adds retry to the primary list at lines 839–841 before reading
visible footer actions at line 845. The later contextual branch checks footer
visibility, but cannot remove the already-added primary retry hint.

Propose reading visible footer actions before building primary recovery hints.
Apply the existing visibility gate to primary retry insertion. Preserve recovery
when the footer is hidden and preserve error-category eligibility. Keep the
copy-error suppression assertion. This change belongs to the hint pipeline;
it does not require a remediation field/table change.

### M — Motion ownership moved to the service

The first two fixtures fail on the absent `HermesApp._resolve_reduced_motion`.
The third fails on the absent `HermesApp.set_reduced_motion`. These missing APIs
alone do not establish acceptance. The inspected startup at `app.py:1079–1087`
reads the environment and config, then calls `MotionService.set_reduced_motion`.
The setter owner is `services/motion.py:80–110`.

The probe observes that the service setter enables the app flag, adds
`reduced-motion`, and posts `ReducedMotionChanged(enabled=True)`. Preserve these
assertions through the service API. Replace resolver-only fixtures with mounted
startup checks for their exact config/environment cases. Those startup cases
remain source-only in this stage. The old config=True case does not establish
config=False precedence over env=true; that separate policy remains outside
these assertions and requires an explicit decision if proposed.

### T1 — Removed skin-loader wrapper

The fixture imports absent `skin_loader.load_skin` before it can compare CSS
values. The current owner is `skin_loader.load_skin_full` at line 66. The probe
observes semantic `accent` fan-out to both `primary` and `accent`.

Propose replacing the obsolete wrapper comparison with explicit semantic-map
assertions for the same valid input. Keep component variables separate from CSS
variables. Do not add an unused compatibility wrapper solely to satisfy this
fixture. Compatibility with external callers was not audited during this stage.

### T2 — Invalid dictionary colors

The fixtures use `#gold` and `#abc`. `theme_manager.validate_skin_payload` calls
`_validate_hex` before updating manager state. The diagnostic errors name the
invalid `cursor-color` value. The owner is `theme_manager.py:154–159,719–745`.

With valid colors, the probe observes the component override, primary value,
and unchanged caller dictionary against a deep-copy snapshot. Propose valid
six-digit fixture colors while preserving these assertions. Retain separate
invalid-color rejection coverage; relaxing validation is not a supported fix.
The nonmutation observation covers this fixture, not every validator alias path.

### T3 — Fallback skins rejected before selection

The fixtures label `#aaa` and `#bbb` skins as valid. Strict validation rejects
both, so the fallback chain has no eligible skin. Missing-file warnings are
expected for the deliberate absent path; they are not the root failure.
The owner is `theme_manager.py:570–646` and `_load_path` at line 1049.

The valid-color probe observes success for both first-existing and second-existing
path orders. Propose valid colors and keep path-order assertions. Strengthen the
first-wins assertion to check the selected color and that later paths are not
loaded. No production fallback change follows from these failures.

### T4 — Reload fixture never loads its initial skin

Both tests start with invalid `#aaa`, then write invalid `#bbb`. Initial load
fails, leaving no source to watch. The polling fixture also writes unused
`_source_mtime`; the current owner stores `_source_mtime_ns`.
The owner is `theme_manager.py:891–990` and `_load_path` at line 1049.

With valid colors and an explicit nanosecond mtime increase, the probe observes
polling refresh with `#bbbbbb` and background refresh with `#cccccc`.
Worker callbacks enter a recording queue and execute on the main thread.
The first exploratory stub executed callbacks directly on the watcher thread;
that stub caused a thread-guard error. The saved probe corrects the stub.

Propose asserting successful initial load, advancing file `st_mtime_ns`, and
preserving refresh and updated-color assertions. Use a monotonic deadline for
watcher waits. Verify worker-thread file reads and main-thread callback execution
in the corrected acceptance tests. The probe uses an app stub; physical hot-reload
appearance and complete mounted consumer refresh remain unverified.

## Verification and skips

The diagnostic commands intentionally fail because Stage 3 changes no source
or tests. Each command records its exact node ID in `results.json`. No suite
rerun or flake claim is used. The representative mounted search failure is
reproduced; its assertions remain blocked by the render crash.

Run the additional synthetic probe from the repository root:

```bash
PYTHONPATH=. TZ=UTC LANG=C.UTF-8 venv/bin/python docs/reports/assets/2026-10-08-tool-rendering-stage-3/probe.py
```

The probe uses temporary state and skin files. Missing component-variable warnings
and the deliberate missing fallback path remain visible. No provider or tool
runtime is called. The probe owns supplemental observations; it does not replace
the failed tests or claim complete acceptance.

Full-suite baseline and verification runs are skipped because production code
and tests are unchanged. The whole TUI suite is prohibited. The changed-test
single run is skipped because no test changes. Physical-terminal checks and
actual retry execution remain outside this stage.

Skill updates are skipped: checked Codex domain skills are symlinks, `.system`
is excluded, and project `.codex` is a file. The implementation-only TUI skill
update rule does not apply to report assets. Memory updates are skipped because
the ledger and plan record the findings in git. No new external constraint or
user correction requires a memory entry. No npm formatting check applies to
this Textual evidence task. No subagent, push, or production fix is used.

## Next stage

Stage 4 can draft bounded specs from the Stage 1–3 evidence. Keep normalization,
lifecycle, and baseline corrections separate. Preserve the remediation
restriction and name any URL-action or motion-precedence policy choice explicitly.
No implementation is authorized. Physical appearance and successful retry
execution remain unverified.
