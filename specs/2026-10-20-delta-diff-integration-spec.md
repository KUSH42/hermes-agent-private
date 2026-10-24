# Diff renderer — Delta styling with Textual interaction

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-20
**Branch base:** `dev`
**Source revision:** `608a07cee4975ff68d45f81e125375defb4d0ac2`
**Concept owners:** `docs/native-tools-concept.md`, Diff renderer decision,
NT-I1 through NT-I4, NT-I6, NT-I9, NT-I11; `docs/concept.md`, renderer purity
and concurrency; `docs/renderers-concept.md`, instance contract and lifecycle
**Addresses:** DDI-1, DDI-2, DDI-3; DIFF_STYLE consumer adoption
**Test files:** `tests/native_tools/test_diff_style.py`,
`tests/tui/test_delta_diff_integration.py` (proposed)
**Estimated tests:** 15 parameterized cases

## Summary

Use delta to color completed diffs while Textual retains hunk widgets,
expansion, focus, copying, file statistics, and density behavior. Native work
runs outside the event loop. Missing or rejected native output keeps the
reference presentation available.

## Scope and owners

The [theme spec](2026-10-18-native-tools-styling-spec.md) owns exported themes,
`DiffStyleInput`, `DiffStyleResult`, source-line parity, and escape validation.
This child owns the DIFF_STYLE descriptor adapters, renderer style use, and
worker publication. The [registry spec](2026-10-18-native-tools-registry-spec.md)
owns selection, cancellation, limits, diagnostics, and fallback order.
The [bench spec](2026-10-18-native-tools-bench-spec.md) owns eligibility evidence.
The [set index](2026-10-18-native-tools-index.md) owns execution tasks.

Keep upstream delta unchanged. Exclude a Rust fork, structured-output extension,
standalone pager, line numbers, side-by-side layout, native hyperlinks, staging,
and streaming syntax colors. `supports_streaming` remains false. Existing
static single-line rendering remains under `FileRenderer`; this child changes
completed DiffRenderer bodies only. Do not add BodyRenderer ClassVars or axes.

The approved concepts already own this division. No concept amendment is
required for the integration; the theme child's palette amendment remains a
prerequisite. Preserve existing behavior, including existing limitations.
The declaration `truncation_bias = "hunk-aware"` alone does not prove that
all widget paths clamp correctly. Unrelated clamp repair needs its own scope.

## DDI-1 — Register complete diff style backends

### Problem

`hermes_cli/native_tools/descriptors.py:16` lists `diff_renderer` and `delta`.
Its `default_descriptors():93` supplies neither payload validators nor execution
adapters for this capability. Registry membership therefore does not prove
consumer support. `DiffRenderer.build():399` uses only reference colors.

### Fix

Add `hermes_cli/native_tools/diff_style.py` as the DIFF_STYLE descriptor owner.
Register functional adapters for both existing descriptor identities through
the current descriptor factory. Do not copy backend order or settings defaults.
Validate `DiffStyleInput` on the host plane before any execution. The reference
adapter returns unstyled copies of the canonical source lines; renderer code
then applies its existing skin and word styles. It needs no theme or binary.

The delta adapter sends the complete canonical diff once on standard input,
including file headers. Do not run one process per hunk or per source line.
Use the registry executor with argv, cancellation, and its existing default
job limits. Disable paging, terminal color queries, Git configuration, and
environment feature overrides. Request `--color-only`, `--paging=never`,
`--no-gitconfig`, `--true-color=always`, `--detect-dark-light=never`, and
`--max-line-length=0` and `--tabs=0`. Set `--minus-style=syntax`,
`--plus-style=syntax`, `--zero-style=syntax`, `--minus-emph-style=syntax`, and
`--plus-emph-style=syntax` to suppress native backgrounds and erase controls.
Pass the exported name with `--syntax-theme`. Use the theme owner's private
cache environment contract, including child-only `XDG_CACHE_HOME` on Linux;
`BAT_CACHE_PATH` alone does not select delta 0.20.1's cache. Clear inherited
native feature and pager overrides through that contract. Do not change the
parent environment. Validate these exact
options against the adopted binary before approving this child.

Pass stdout through the theme owner's `validate_diff_styles`. Keep stderr out
of the transcript and source content out of logs. Inherit accepted exit codes
and output/time budgets from the descriptor and executor owners; define no
second limits. Extend the executor's per-job environment contract only if the
current API cannot isolate these values. That interface decision blocks
approval until resolved below.

Preserve the registry's existing selection and bench rules. Without eligible
bench evidence, `auto` can retain `diff_renderer`; this work does not promise
that delta is faster. A configured delta call can fall back to reference
styling. Disabled registry settings start no native work.

### Behavior table

Selection remains distinct from rendering.

| Condition | Expected result |
| --- | --- |
| Reference selected or registry disabled | Existing reference presentation; no delta process. |
| Delta selected and valid theme available | One bounded invocation for the complete diff. |
| Empty source | Empty style result; no process. |
| Missing theme | Reference presentation; no delta process. |
| Missing delta, rejected output, nonzero exit, or timeout | Registry diagnostics and reference presentation. |
| Cancellation | Executor cleanup; no later publication from that request. |

### Acceptance criteria

- **DDI-1-AC1:** Call `Registry.call("DIFF_STYLE", Request(...), Context.host(...))`
  from a worker with exact reference and delta overrides. Assert typed results,
  one stdin job per nonempty diff, isolated environment, no pager, and matching
  source lines. A second process for another hunk or inherited user options
  fails. Verify fake-executor tests and the adopted real binary on Linux;
  record argv and versions without source content under
  `specs/native-tools-verification/delta/`.
- **DDI-1-AC2:** Through the configured registry path, exercise disabled
  registry, empty input, missing theme/binary, nonzero exit, timeout, overflow,
  parse rejection, and cancellation. Assert the behavior table, registry-owned
  diagnostics, and child cleanup. No stale result may publish. Verify adapter
  tests with controlled executors in the same evidence directory.

### Tests (5)

Use fixture parameterization for backend and failure families.

- `test_complete_diff_uses_one_delta_job` — Multiple hunks share full language
  context without multiplying process startup.
- `test_reference_adapter_needs_no_native_theme` — Reference diffs remain
  available without the binary or palette.
- `test_delta_job_ignores_user_pager_and_features` — User settings cannot
  change output structure or take control of the terminal.
- `test_diff_failures_keep_reference_presentation` — Failed styling cannot
  remove readable content.
- `test_cancelled_diff_job_finishes_cleanup` — Cancellation releases the
  child and prevents publication.

## DDI-2 — Apply validated colors without replacing widgets

### Problem

`diff.py:277` owns `_HunkHeader` expansion and copying.
`diff.py:424` builds the widget tree; `build():399` builds Rich output.
Neither path accepts native spans. Replacing either output with a delta text
blob would lose the interactive structure or create two presentations.

### Fix

Add a renderer-local `apply_diff_styles(result)` entry point. Keep the existing
constructor contract. It accepts only a previously validated result for the
renderer source. Track source-line indices in both existing rendering paths;
use indices rather than substring search, because identical lines can occur
in several files or hunks. Do not add a second diff parser.

For body content, project native foreground colors onto the existing Rich
text spans after removing the source diff prefix. Keep native background and
bold/dim attributes out of the merge. Existing reference backgrounds, gutters,
context dimming, word emphasis, headers, summaries, and copy data retain their
current owners. Reference style results add no spans. A native color must not
change characters or geometry. Synthetic headers use reference presentation.

Update existing Static content in place, including cached collapsed-hunk body
text. Keep every mounted widget, focus target, expanded flag, and scroll
position. A density rebuild uses the latest accepted style data without a new
native job. `build()` and `build_widget()` use the same accepted line styles.
If validation or merging fails, log a traceback and retain reference styles
for the whole diff. Do not repair unrelated reference-renderer differences.

### Acceptance criteria

- **DDI-2-AC1:** Through real completed-tool rendering and direct `build()`,
  compare native-on and native-off fixture diffs. Assert identical text,
  statistics, widget identities, raw copy values, and existing word emphasis.
  Use repeated lines in separate files and mixed added/deleted/context lines.
  Assert syntax foreground spans change in both presentations. Any text,
  widget, or copy change fails. Verify targeted renderer integration tests;
  save assertions under `specs/native-tools-verification/delta/`.
- **DDI-2-AC2:** Mount a multi-hunk diff, focus a collapsed hunk, expand it,
  copy it, and then deliver styles. Assert the same focus, expansion, scroll
  offset, and raw copy value. Cycle density and expand another hunk; assert
  accepted colors persist and no new invocation starts. Verify Pilot tests
  and the DDI-3-AC2 real-terminal procedure.

### Tests (5)

These tests preserve behavior rather than internal helper shapes.

- `test_native_foregrounds_preserve_diff_text_and_word_emphasis` — Syntax
  colors cannot alter existing text or emphasis.
- `test_repeated_lines_receive_styles_from_their_source_indices` — Equal
  text in different hunks cannot exchange syntax styles.
- `test_late_colors_preserve_hunk_focus_expansion_and_copy` — Styling cannot
  interrupt an active hunk interaction.
- `test_density_rebuild_reuses_accepted_styles` — Layout changes do not
  launch another process or lose accepted colors.
- `test_build_and_widget_paths_share_validated_foregrounds` — Both renderer
  entry points use one accepted style result.

## DDI-3 — Publish styles through the existing completion lifecycle

### Problem

`tool_panel/_completion.py:343` constructs final renderers on the event loop.
`tool_panel/_footer.py:426` initially builds renderer widgets synchronously;
its slow-render fallback does not make a first native invocation safe.
`services/theme.py:67` provides skin invalidation registration.

### Fix

Add a controller in `hermes_cli/tui/services/diff_styles.py`. The completion
owner schedules it after a DiffRenderer becomes current. Scheduling captures
the immutable source and palette on the event loop. Mount reference output
immediately; never wait for delta before making the completed diff readable.
Run `Registry.call` in a Textual thread worker, with a top-level exception log.
The controller does not select a renderer or mutate an axis.

Keep at most one active style request per renderer and at most one waiting
replacement for it. A newer source, palette, or backend setting cancels the
old request. Start its replacement after executor cleanup. Use a controller
request token, the renderer object, canonical source, settings snapshot, and
palette generation to validate publication on the event loop. All must still
match the mounted completed renderer. A replaced, unmounted, cancelled, or
error-locked body rejects publication. Workers never read widgets or CSS.

Use `app.call_from_thread` to publish through `apply_diff_styles`; no renderer
swap, remount, or global app refresh belongs to this path. Store only the
latest accepted result on the renderer. Density and width changes reuse it.
Keep no persistent diff cache and perform no speculative work for unmounted
history blocks. On unmount, cancel pending work and release retained results.
At shutdown, cancel workers and finish executor cleanup before removing themes.

Register the controller through the existing skin consumer list. Successful
skin application clears old native spans to the new reference presentation
and schedules a current-palette request for mounted completed diffs. Failed
application starts no request. On settings change, invalidate the captured
setting before any publication; disabling native work immediately restores
reference styles. Controller-owned callbacks must unregister at teardown.

### Acceptance criteria

- **DDI-3-AC1:** Through the real completion entry point, hold the fake delta
  executor while mounting the diff. Assert readable reference content before
  releasing it, and zero probes or executions on the event-loop thread.
  Replace the block, cancel it, reload the skin, and change backend settings
  in separate gated cases. Release old results and assert no stale repaint.
  Assert one running request and one pending replacement per renderer, with
  cleanup before replacement. Verify integration and invariant tests;
  record event ordering under `specs/native-tools-verification/delta/`.
- **DDI-3-AC2:** In a real Textual PTY, render a fixture diff with the adopted
  delta binary, navigate hunks, copy, resize, change density and skin, then
  close the app during pending styling. Assert intact text, focus, expansion,
  terminal restoration, and no remaining owned child or raw backend writes.
  Record OS, terminal type, dimensions, binary version, source revision,
  procedure, and observations. Verify dispatch to Textual; an Ink session
  or a headless result cannot pass this criterion.

### Tests (5)

Use gated executors to make stale-result ordering deterministic.

- `test_reference_diff_mounts_before_native_completion` — Styling cannot
  delay readable completed-tool output.
- `test_diff_native_work_stays_off_the_event_loop` — Input remains schedulable
  while probes and native jobs are blocked.
- `test_replaced_or_cancelled_renderer_rejects_late_styles` — Old work cannot
  repaint another block or revive a cancelled one.
- `test_skin_and_backend_changes_reject_old_styles` — Styles belong to the
  successful current palette and settings.
- `test_density_and_resize_do_not_restart_style_work` — Presentation changes
  reuse one job, and teardown releases its resources.

## Implementation order

The central execution table owns DDI tasks and dependencies. Implement the
shared theme adapter before the descriptors, descriptors before renderer span
use, and span use before lifecycle publication. Run cross-spec checks last.
The set's registry repair and bench gates remain prerequisites.

## Verification evidence

No implementation runs during drafting. Every criterion remains unverified.
Evidence belongs under `specs/native-tools-verification/delta/`.

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| DDI-1-AC1 | unverified | Not run | Not recorded | Adapter tests and real pinned delta invocation | No runtime evidence | Resolve executor and version decisions. |
| DDI-1-AC2 | unverified | Not run | Not recorded | Parameterized registry failure tests | No runtime evidence | Approve child and implement adapters. |
| DDI-2-AC1 | unverified | Not run | Not recorded | Renderer parity fixture tests | No runtime evidence | Implement source-index projection. |
| DDI-2-AC2 | unverified | Not run | Not recorded | Mounted hunk interaction and density checks | No runtime evidence | Implement in-place style application. |
| DDI-3-AC1 | unverified | Not run | Not recorded | Gated completion lifecycle tests | No runtime evidence | Implement worker publication. |
| DDI-3-AC2 | unverified | Not run | Not recorded | Real Textual PTY procedure above | No terminal evidence | Run after automated integration checks. |

Use `scripts/run_tests.sh` for the proposed files and existing
`tests/tui/test_render_diff_overhaul.py`, `tests/tui/test_diff_affordance.py`,
`tests/tui/test_tool_body_renderer_regression.py`,
`tests/tui/test_renderer_registry_streaming.py`, and
`tests/tui/test_invariants.py`. Include theme tests from the theme child.
Follow resource controls and baseline/final rules in AGENTS.md. Run changed
tests individually between those passes. Do not run the entire TUI directory.
The spec does not set a performance claim from historical startup timings;
measure end-to-end adapter cost through the bench owner.

## Rollout and recovery

Retain the existing disabled registry default. Opt in through the existing
`native_tools.diff_style` setting after scoped acceptance passes. Automatic
selection requires current bench eligibility. On text, focus, copy, or terminal
regression, select `diff_renderer` or disable the registry. Cancel pending
native jobs and restore reference styles without changing the source payload.
No database, durable diff data, or user native-tool configuration changes.

## Open decisions

Approval requires the following decisions and evidence.

1. The theme child's SYN-N1 mapping and cache contract are APPROVED after
   user approval and review pass 7 on 2026-10-20. This prerequisite is resolved;
   this integration retains the following adoption and acceptance gates.
2. Draft and approve a bounded registry API amendment for isolated child
   environments. `execution.py:132` has no environment argument, and
   `descriptors.py:68` gives `Job` no environment field. The amendment must
   define inheritance, removals, validation, and launcher propagation before
   DDI-1 approval. Do not bypass the executor with another subprocess call.
3. Select the exact delta version and verify the stated flags, private theme
   lookup, and release assets through the installation owner. Local 0.20.1
   remains assessment evidence, not an approved managed pin.
4. Verify the implemented registry repair acceptance remains applicable, and
   resolve the bench prerequisite named by the set index. Its broad acceptance
   remains partial; this draft does not convert that result to passing.

The estimate is 3–5 developer days after those prerequisites, for one developer.
It includes targeted automated checks and one real-terminal acceptance pass.
It excludes palette design, registry API repair, packaging new release assets,
line numbers, side-by-side layout, and upstream contribution time. No timing
measurement validates this estimate.

## Change control

Keep DRAFT until a requested review resolves all findings and open decisions.
Approval does not authorize implementation. Changed requirements invalidate
affected acceptance evidence and return an approved child to DRAFT.

## Test file layout

Put the five DDI-1 functions in `tests/native_tools/test_diff_style.py`.
Put the ten DDI-2/DDI-3 functions in
`tests/tui/test_delta_diff_integration.py`. Extend existing invariant checks
only when a shared invariant needs enforcement. Add no test framework.
