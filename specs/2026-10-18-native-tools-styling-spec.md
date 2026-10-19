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
**Estimated tests:** 7 parameterized cases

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

Export a bat-compatible syntax theme with only opaque `#RRGGBB` colors.
The generated theme name identifies the resolved palette; it is not a bundled
native theme name. Keep generated assets in a private temporary directory
owned by the application. Remove that directory after its workers finish at
shutdown. Do not modify user bat caches or Git configuration. Consumers share
one resolved palette; fzf export remains a later consumer under its own spec.

Define `DiffStyleInput` with `source_text` and `theme` fields. `source_text`
is the output of the existing `strip_ansi(payload.output_raw or "")` call.
`theme` is the immutable exported-theme descriptor, or `None` for reference
styling. Define `DiffStyleResult.lines` as an immutable sequence of Rich `Text`
objects, one per `source_text.splitlines()` entry. Returned objects are private
copies: consumers cannot mutate a cached result. An empty input returns an
empty sequence. This module owns both types; consumers import them.

Define `validate_diff_styles(source_text, native_bytes)` as the single native
style validation entry point. Decode UTF-8 strictly. Tokenize escapes through
an allowlist in the existing ANSI utility module; add no competing stripping
regex. Permit SGR color and attribute sequences. Consume supported OSC 8
sequences without retaining their links for this color-only consumer. Reject
other escapes, malformed sequences, invalid UTF-8, and unexpected control
bytes. Tabs and line separators already present in the source remain data.
Never send native bytes to a terminal writer.

Decode accepted SGR to Rich text and require exact line-by-line text equality
with the source. A difference in whitespace, tabs, Unicode, markers, line
order, or line count rejects the whole native result. Permit only the presence
or absence of one final line terminator to differ. Compare before slicing
away diff prefixes. Do not use permissive escape stripping as the parity test.
Raise the registry's `ExecutionError("parse_error")` on rejection, without
input or output text in diagnostics. The registry owns logging and fallback.

Register one idempotent skin consumer through
`services/theme.py:register_skin_consumer`. A successful apply advances the
style generation and makes old results ineligible. A failed apply preserves
the last valid snapshot. The integration child owns repaint scheduling.
Keep assets alive while an in-flight worker uses them; cancellation does not
permit deletion before the executor finishes cleanup.

### Behavior table

The adapter accepts only styles that preserve the source presentation.

| Condition | Expected result |
| --- | --- |
| Valid opaque palette and matching native text | Return validated Rich lines. |
| Missing or invalid palette | Use reference styling; start no delta process. |
| Invalid bytes, escapes, or text mismatch | Reject the whole native result with `parse_error`. |
| Supported OSC 8 | Consume link controls; return colors without native links. |
| Successful skin apply | Advance generation and retire old theme data after use. |
| Failed skin apply | Retain the last valid snapshot and generation. |

### Acceptance criteria

Every criterion requires implementation evidence in
`specs/native-tools-verification/styling/`; none passes from drafting.

- **NT-T-AC1:** Pass matching and mismatching fixture outputs through
  `validate_diff_styles`. Assert exact source-line equality for accepted
  results and whole-result rejection for changed lines. Fixtures cover added
  and deleted files, rename-only and empty diffs, no-newline and binary
  markers, malformed hunks, Unicode, tabs, CRLF, and long lines. Any accepted
  text mutation fails. Verify parameterized adapter tests on Linux.
- **NT-T-AC2:** Through the real skin apply entry point, apply valid palette A,
  valid palette B, then an invalid skin while an A worker remains pending.
  Assert opaque exports, a new generation for B, unchanged generation after
  failure, and no deletion of A assets before worker cleanup. Verify adapter
  and theme-manager tests; record generated theme metadata without diff data.
- **NT-T-AC3:** Pass SGR, OSC 8, OSC 52, cursor motion, reset, malformed escape,
  and invalid UTF-8 fixtures through `validate_diff_styles`. Assert the
  allowlist outcomes above and zero terminal writes. Verify adapter tests;
  the integration child's PTY criterion proves screen behavior.

### Tests (7)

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
styling until the integration gates pass. Select `diff_renderer` through `native_tools.diff_style`, or disable the
registry, to return to reference presentation. No database migration applies.

## Open decisions

The palette owner must approve a complete Base16 role mapping and the matching
syntax scopes for the exported theme. The amendment must name one mapping
owner and its tests. This blocks NT-STYLING-1; this draft does not invent
missing colors or amend `docs/project_skin_palette_spec.md`.

## Change control

Changes to required behavior return an approved spec to DRAFT and invalidate
its affected evidence. Review and explicit implementation authorization remain
separate gates. This revision supersedes earlier NT-T integration wording;
no runtime evidence is invalidated because its criteria were unverified.

## Test file layout

Keep the seven proposed test functions in `tests/native_tools/test_styling.py`.
Extend the existing skin tests only for behavior owned by NT-T-AC2.
