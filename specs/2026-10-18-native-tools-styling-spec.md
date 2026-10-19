# Native tools — Theme bridge and validated diff styles

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-18
**Updated:** 2026-10-20
**Branch base:** `dev`
**Source revision:** `608a07cee4975ff68d45f81e125375defb4d0ac2`
**Concept owners:** `docs/native-tools-concept.md`, NT-I2, NT-I3, NT-I4,
NT-I6, NT-I11, and Diff renderer decision; `docs/concept.md`, renderer
purity and concurrency; `docs/renderers-concept.md`, lifecycle;
`docs/project_skin_palette_spec.md`, SYN-1 and SYN-2
**Addresses:** NT-T; DIFF_STYLE shared style validation; opaque palette
**Test file:** `tests/native_tools/test_styling.py` (proposed)
**Estimated tests:** 12 parameterized test functions

## Summary

Derive native syntax colors from the active skin and validate native styles
before a renderer receives them. Textual retains diff structure and interaction.
The [delta integration spec](2026-10-20-delta-diff-integration-spec.md) owns
backend invocation, worker publication, and renderer use.

## Scope and owners

This spec owns a proposed `hermes_cli/native_tools/styling.py` module for theme
export and a validated style result. It uses `SkinColors` and its syntax
palette; it does not create another skin palette or change Rich Syntax.

The [set index](2026-10-18-native-tools-index.md) owns execution tasks. The
native-tools concept is APPROVED v0.6. This child remains DRAFT. Drafting
permits neither a concept amendment nor implementation. The delta integration
child replaces this draft's earlier renderer integration wording; NT-T-AC1
through NT-T-AC3 retain their IDs with the bounded meanings below.

No new concept is needed for this consumer. The existing palette owner needs
an approved Base16 mapping amendment before theme implementation. The proposal
and unresolved decisions remain here; no concept file changes in this task.

## NT-T — Theme export and validated style data

### Problem

`hermes_cli/tui/body_renderers/_grammar.py:223` resolves the existing syntax
palette. It provides token colors, but no approved Base16 exchange mapping.
`hermes_cli/tui/theme_manager.py:798` refreshes consumers after a successful
skin apply. `hermes_cli/tui/ansi.py:35` owns ANSI stripping, but stripping is
not an allowlist for native output. The previous 60-line delta observation
cannot prove text preservation across all supported inputs.

### Fix

Define the proposed shared adapter in `hermes_cli/native_tools/styling.py`.
Its request receives an immutable snapshot of resolved skin colors and syntax
colors. Capture the snapshot on the event loop; export files in a worker.
The palette owner defines all Base16 roles. Until that amendment is approved,
missing, incomplete, or invalid mappings select reference styling.

Define frozen `PaletteSnapshot(generation, base16, syntax_scopes)` and
`ExportedTheme(generation, name, cache_path)` records here. Palette and scope
entries are immutable tuples; the palette amendment owns their keys and roles.
`name` identifies the resolved palette, and `cache_path` names its private bat
cache directory. The application theme owner retains the directory; a worker
borrows it until executor cleanup returns. No descriptor owns deletion.

Define `prepare_theme(snapshot) -> ExportedTheme | None` as the worker-only
producer. Missing or invalid mappings return `None` before any subprocess.
A descriptor becomes available only after its `.tmTheme` and compiled bat
theme cache are complete in a private staging directory and a consumer can
resolve its name. Partial preparation publishes nothing, logs a traceback
without palette or source text, removes unused staging assets, and selects
reference styling. The exact cache preparation API and adopted bat version
remain approval blockers below; do not guess a cache binary format.

Export a bat-compatible syntax theme with only opaque `#RRGGBB` colors.
The generated theme name identifies the resolved palette; it is not a bundled
native theme name. Keep generated assets in a private temporary directory
owned by the application. Remove that directory after its workers finish at
shutdown. Do not modify user bat caches or Git configuration. Consumers share
one resolved palette; fzf export remains a later consumer under its own spec.

Define `DiffStyleInput` with `source_text` and `theme` fields. `source_text`
is the output of the existing `strip_ansi(payload.output_raw or "")` call.
`theme` is the immutable exported-theme descriptor, or `None` for reference
styling. Define `DiffStyleResult.lines` as a tuple of Rich `Text`
objects, one per `source_text.splitlines()` entry after full-text validation.
Each result owns fresh `Text` objects; mutating one result cannot change
another result or retained adapter state. The tuple is immutable; its `Text`
objects remain mutable. An empty input returns an empty tuple. This module
owns both types; consumers import them.

Define `validate_diff_styles(source_text, native_bytes)` as the single native
style validation entry point. Decode UTF-8 strictly. Tokenize escapes through
an allowlist in the existing ANSI utility module; add no competing stripping
regex. Define SGR support as `ESC [` plus semicolon-separated decimal parameters
and final `m`; an empty parameter means `0`. Accept reset `0`; attributes
`1`–`9`, `22`–`29`; foreground `30`–`37`, `39`, `90`–`97`; background
`40`–`47`, `49`, `100`–`107`; and `38`/`48` followed by `5;n` or
`2;r;g;b`, with each channel in `0`–`255`. Reject other parameters, incomplete
color groups, colon forms, private prefixes, and intermediate bytes.
Consume OSC 8 open and close forms (`ESC ] 8 ; params ; URI`) terminated
by BEL or `ESC \`, without retaining links. Parameter and URI contents
must contain no C0/C1 controls; the terminator is the sole exception. Reject
other escapes, malformed sequences, invalid UTF-8, and unexpected control
bytes. Outside escape sequences, accept HT, LF, and CR only when the complete
plain-text parity check preserves them. Reject other C0 controls, DEL, and
C1 controls. Treat Unicode separators as text and preserve them exactly.
Never send native bytes to a terminal writer.

First collect the complete plain text from the validated token stream.
Compare complete strings before Rich decoding, `splitlines()`, or prefix
slicing. Accept exact equality, or one string equal to the other plus one
final LF or CRLF when the shorter string has no final CR or LF. No other
normalization applies. Internal separators, standalone CR, Unicode, tabs,
markers, order, and repeated trailing terminators must remain exact.
Construct result lines from the source boundaries; native newline handling
must not remove CR, expand tabs, or discard blank lines during Rich decoding.
Each resulting `Text.plain` must equal the corresponding source line.
A mismatch at either comparison rejects the whole result. Do not use
permissive escape stripping as the parity test.
Raise the registry's `ExecutionError("parse_error")` on rejection, without
input or output text in diagnostics. The registry owns logging and fallback.

The application owns one theme bridge with `commit_palette(colors)`,
`current_snapshot()`, `current_theme()`, and `subscribe_ready(callback)`
operations. Subscription returns an unsubscribe function. Accessors read
committed state only; they never resolve `app.get_css_variables()` on demand.

In `ThemeManager.apply()`, after `refresh_css()` succeeds and before
`refresh_skin_consumers()`, capture `SkinColors.from_app(app)` plus its resolved
syntax palette and pass them to `commit_palette`. This is the sole snapshot
write site. Compare immutable palette and scope tuples with the last committed
snapshot. Changed tuples advance the generation and clear the available theme;
unchanged tuples keep the generation. Missing mappings commit an unavailable
theme for that generation, so new requests cannot reuse an older palette.
If CSS application fails, do not call `commit_palette`. Stored but unapplied
ThemeManager variables must never enter new requests. Before the first
successful startup apply, accessors return `None` and diffs use reference
styling. Startup must use the same successful apply path; add no second capture
site. If snapshot capture fails after CSS succeeds, log a traceback, advance the
generation unconditionally, and commit an unavailable state before consumer
callbacks. This state has no palette tuples; `current_snapshot()` and
`current_theme()` return `None`. Cancel prior preparation, discard its queued
replacement, and invalidate previous-generation styling tokens. An old worker
cannot publish against this generation. The next successful capture advances
the generation again and resumes preparation. Failed CSS application itself
still leaves the prior generation unchanged.

The bridge schedules `prepare_theme` in a worker after a changed valid commit.
Keep one active preparation and one latest waiting snapshot per application;
identical generations share preparation. Replacement waits for old executor
cleanup. Publish an exported descriptor on the event loop only if its
snapshot generation still matches committed state. Stale preparation results
release their assets without publication. `current_theme()` returns only a
ready descriptor for the current generation, otherwise `None`.

The delta controller captures `current_theme()` for `DiffStyleInput.theme`.
While preparation is pending, it mounts reference presentation. The controller
subscribes to bridge readiness; publication invokes subscribers on the event
loop so mounted completed diffs can request current styles. A failed
preparation leaves reference presentation until a new palette commit or app
restart; it starts no automatic retry. Skin invalidation still uses the
existing skin consumer list. Commit precedes that walk, so registration order
cannot expose an older generation. The integration child owns repaint
scheduling. Callbacks unsubscribe at teardown.

Retain each generation's assets until all preparation and styling workers
using it finish executor cleanup. Cancellation alone never releases a borrow.
Shutdown rejects new work, cancels preparation and styling, joins cleanup,
then deletes the application's temporary directory. No worker reads widgets.

### Behavior table

The adapter accepts only styles that preserve the source presentation.

| Condition | Expected result |
| --- | --- |
| Valid opaque palette and matching native text | Return validated Rich lines. |
| Missing or invalid palette | Use reference styling; start no delta process. |
| Invalid bytes, escapes, or text mismatch | Reject the whole native result with `parse_error`. |
| Supported OSC 8 | Consume link controls; return colors without native links. |
| Successful apply with changed palette | Commit generation before callbacks; prepare once in a worker. |
| Successful apply with unchanged palette | Reuse generation and preparation. |
| Preparation pending or failed | Keep reference presentation; publish no incomplete theme. |
| Failed skin apply | Retain the last valid snapshot and generation. |

### Acceptance criteria

Every criterion requires implementation evidence in
`specs/native-tools-verification/styling/`; none passes from drafting.

- **NT-T-AC1:** Pass matching and mismatching fixture outputs through
  `validate_diff_styles`. Assert exact source-line equality for accepted
  results and whole-result rejection for changed lines. Fixtures cover added
  and deleted files, rename-only and empty diffs, no-newline and binary
  markers, malformed hunks, Unicode, tabs, CRLF, and long lines. Any accepted
  text mutation fails. Include internal CRLF/LF substitutions, Unicode
  separator substitutions, standalone CR, and repeated trailing terminators.
  Verify parameterized adapter tests on Linux.
- **NT-T-AC2:** Through the real skin apply entry point, apply valid palette A,
  valid palette B, then an invalid skin while an A worker remains pending.
  Assert opaque exports, a new generation for B, unchanged generation after
  failure, and no deletion of A assets before worker cleanup. Reverse callback
  registration order and assert requests capture the committed generation.
  Force CSS apply failure after loaded variables change; assert later requests
  keep the previous snapshot. In a separate case, let CSS B apply successfully
  but fail palette capture while A preparation remains held. Release A and
  assert the unavailable generation prevents A descriptor and style publication.
  Gate startup and reload preparation; assert reference presentation while
  pending, one preparation per generation, current-only readiness publication,
  failure without automatic retry, and asset deletion after cleanup. Resolve
  the prepared theme name through a real adopted native consumer and assert
  its exported palette colors. Verify adapter and theme-manager tests on Linux;
  record generated theme metadata without diff data.
- **NT-T-AC3:** Pass SGR, OSC 8, OSC 52, cursor motion, reset, malformed escape,
  and invalid UTF-8 fixtures through `validate_diff_styles`. Assert the
  allowlist outcomes above and zero terminal writes. Include every SGR
  group, invalid parameters/channels, both OSC terminators, and control bytes
  inside OSC fields. Verify adapter tests;
  the integration child's PTY criterion proves screen behavior.

### Tests (12)

Use parameterization for each fixture family.

- `test_theme_bridge_emits_only_opaque_colors` — Every exported color obeys
  the palette contract, so native tools cannot reinterpret alpha.
- `test_style_validation_preserves_source_lines` — Accepted styles preserve
  every visible source character, so raw diffs remain reliable.
- `test_native_control_sequences_are_sanitized` — Rejected controls cannot
  enter terminal output or Rich links.
- `test_skin_reload_invalidates_native_style_cache` — Only the current
  successful palette generation supplies new native styles.
- `test_missing_palette_keeps_reference_diff_colors` — Missing theme data
  never disables a readable diff.
- `test_diff_style_failure_declines_to_reference` — A parse failure rejects
  the complete native result rather than applying partial colors.
- `test_theme_assets_outlive_worker_cleanup` — In-flight workers retain
  their theme files until executor cleanup completes.
- `test_exported_theme_is_resolvable_by_native_consumer` — A real adopted
  consumer resolves the prepared theme name from its private cache, so valid
  XML alone cannot pass export acceptance. This is part of NT-T-AC2.
- `test_skin_callbacks_capture_published_generation_in_either_order` —
  Callback order cannot send an old palette to integration workers.
- `test_failed_css_apply_cannot_change_committed_native_palette` — Loaded
  but unapplied variables cannot enter a later diff request.
- `test_preparation_publishes_only_current_complete_theme` — Startup and
  reload share one worker per generation and reject stale preparation.
- `test_capture_failure_retires_previous_generation_before_callbacks` —
  Applied CSS with no captured palette cannot revive old native styles.

## Implementation order

Use NT-STYLING-1 and NT-STYLING-2 in the
[central execution table](2026-10-18-native-tools-index.md#execution-plan).
The delta child depends on these tasks. No second task list belongs here.

## Verification evidence

Drafting records no runtime evidence. Source locations refer to the header
revision and require renewal before implementation.

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| NT-T-AC1 | unverified | Not run | Not recorded | `scripts/run_tests.sh tests/native_tools/test_styling.py` | No implementation evidence | Approve mapping and review this draft. |
| NT-T-AC2 | unverified | Not run | Not recorded | Adapter tests plus `tests/tui/test_theme_manager.py` and `tests/tui/test_skin_palette.py` | No implementation evidence | Run baseline and final targeted checks during authorized implementation. |
| NT-T-AC3 | unverified | Not run | Not recorded | Parameterized adapter escape fixtures | No implementation evidence | Implement canonical allowlist after approval. |

## Rollout and recovery

Generated assets are temporary and contain no source diff. Retain reference
styling until the integration gates pass. Select `diff_renderer` through
`native_tools.diff_style`, or disable the registry, to return to reference
presentation. No database migration applies.

## Open decisions

The palette owner must approve a complete Base16 role mapping and the matching
syntax scopes for the exported theme. The amendment must name one mapping
owner and its tests. This blocks NT-STYLING-1; this draft does not invent
missing colors or amend `docs/project_skin_palette_spec.md`.
That document points to a missing file; its archived equivalent is
`SUPERSEDED`. The approval must identify a current authoritative document
with exact palette keys, syntax-scope assignments, and tests.

The theme producer also needs an adopted bat version and exact cache
preparation API, verified with a real native consumer. The descriptor fields
above define the handoff, but `.tmTheme` output alone does not satisfy it.
Resolve this prerequisite with the installation and delta integration owners
before approval.
Record the adopted pin-manifest entry, cache preparation procedure, isolated
cache environment, and real-consumer verification command in this spec before
the next review.

The user approves rejection with whole-diff reference fallback on 2026-10-20.
The amended NT-F4 in `docs/native-tools-concept.md` owns this policy.

## Change control

Changes to required behavior return an approved spec to DRAFT and invalidate
its affected evidence. Review and explicit implementation authorization remain
separate gates. This revision supersedes earlier NT-T integration wording;
no runtime evidence is invalidated because its criteria were unverified.

## Review record

Pass 1 on 2026-10-20 reports four HIGH and one MEDIUM finding; the fixed
draft has 260 lines. Full-text parity, concrete escape grammar, shared type
fields, and callback ordering
are clarified. No findings are rejected. The NT-F4 conflict and complete
native-cache preparation remain blocked on owner decisions. Base16 mapping
remains an external approval prerequisite. No implementation or tests run.
Pass 2 reports two additional HIGH findings; the fixed draft has 298 lines.
Preparation scheduling lacks an owner, and failed CSS apply can expose uncommitted colors. The bridge now owns
preparation and readiness publication; the successful CSS apply path owns the
sole palette commit. No findings are rejected. The user approves the NT-F4
amendment on 2026-10-20. Mapping and cache preparation decisions still block
approval.

Pass 3 reports one HIGH finding; the fixed draft has 313 lines. Capture failure
has no generation invalidation rule. Capture failure now advances the generation, clears the snapshot and
ready theme, and invalidates previous workers before consumer callbacks. A
gated acceptance case checks that held A work cannot publish after B capture
fails. No findings are rejected. A fresh pass checks this fix and shared
contracts.

Pass 4 reports zero new HIGH, MEDIUM, or LOW findings against the 313-line
draft. The final document check adds explicit lifecycle assertions to NT-T-AC2;
a fresh pass checks that acceptance text before the loop ends. The Base16 mapping and
adopted bat/cache preparation API remain unresolved approval prerequisites;
Status remains DRAFT and all runtime acceptance remains unverified. No
implementation is authorized by this review.

Pass 5 reports HIGH 0, MEDIUM 0, and LOW 0 against the 341-line draft.
NT-T-AC2 covers the revised lifecycle and agrees with the shared contracts.
The loop ends after five fresh reviewer passes; the two approval prerequisites
remain explicit. This review record adds no runtime evidence.

Documentation checks run on Linux against `5ced09a83dbe91425c45a46461fa00f8c2b36120`
plus this task's two-document diff. `git diff --check` passes. A Python path
check resolves all 11 relative link targets across both documents; another
check confirms 12 distinct planned tests and all three acceptance IDs.
Baseline, individual-test, and final runtime runs are skipped because this
task changes documents only. Skill and memory updates are skipped: the spec
and approved concept amendment contain the lasting decisions; no new fact
outside source and history needs another owner.

Pass 6 on 2026-10-20 uses a fresh reviewer for NT-T-AC2 and shared contracts.
It reports no new findings and two existing HIGH approval blockers: the
Base16 mapping and adopted bat/cache preparation API. MEDIUM and LOW counts
are zero. No findings are rejected. The open decisions now name the required
owner evidence and the broken palette-owner pointer. The fixed draft has
367 lines. Review stops pending owner decisions; neither blocker is resolved.
Status remains DRAFT, implementation remains not started, and all three
acceptance criteria remain unverified. Resume review after the owner decisions.

Pass 6 document checks use Linux at `a1e5324a28c19830109855365e32a1f06920ec1c`
plus this spec and index diff. `git diff --check` and a Python check pass:
47 relative link targets exist, 12 test names remain distinct, and all three
criteria remain unverified. Runtime checks, skill updates, and memory updates
are skipped for this spec-only review; this record owns the findings.

## Test file layout

Keep the twelve proposed test functions in `tests/native_tools/test_styling.py`.
Extend the existing skin tests only for behavior owned by NT-T-AC2.
