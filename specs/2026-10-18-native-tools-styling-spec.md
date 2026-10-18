# Native tools — Native theme bridge and diff colors

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-18
**Branch base:** `dev`
**Source revision:** `10be9bed33d47f9fbc0228e900ea43a94f1215ec`
**Concept owners:** `docs/native-tools-concept.md`, NT-I3, NT-I4, NT-I11, Diff
renderer decision; `docs/concept.md`, renderer purity and concurrency;
`docs/renderers-concept.md`, lifecycle and FM-R-1;
`docs/project_skin_palette_spec.md`, SYN-1 and SYN-2
**Addresses:** NT-T; DIFF_STYLE; NT-F4, NT-F5; opaque palette and skin reload
**Test file:** `tests/native_tools/test_styling.py` (proposed)
**Estimated tests:** 7

## Summary

Add optional syntax colors to the existing diff renderer without changing its
widgets, text, or lifecycle.

## Scope and owners

Own the native palette adapter, output sanitization, and DIFF_STYLE integration.
Depend on registry and bench. Preserve PHASE × KIND × DENSITY and BodyRenderer
ClassVars. Rich Syntax remains the code-highlighting owner; bat does not replace
it.

The [set index](2026-10-18-native-tools-index.md) owns cross-spec execution and
coverage. The native-tools concept remains DRAFT. This spec proposes concrete
changes; existing owners keep authority until the required approvals and
explicit implementation instruction. Source locations describe the cited
revision; unrelated dirty TUI files are not acceptance evidence.

## NT-T — Native theme bridge and diff colors

### Problem

`hermes_cli/tui/body_renderers/diff.py:355` owns DiffRenderer.
`hermes_cli/tui/theme_manager.py:179` owns syntax-theme configuration and `:798`
applies skins. `docs/project_skin_palette_spec.md:14` documents syntax palette
work, but provides no Base16 exchange mapping. The concept's single 60-line
observation does not prove line mapping for every diff shape.

### Fix

Keep structural diff parsing, word emphasis, line numbers, focus, collapse,
summaries, and copy text in DiffRenderer. Request native styles outside renderer
render/build calls that run on the event loop. Publish completed styles through
the owning event-loop handoff only when block identity, request generation, and
palette revision still match. Cancelled or stale results cannot repaint a reused
block.

The palette owner must approve a complete base00..base0F role mapping before
implementation. The bridge reads that mapping; it never defines a competing
palette. It writes only opaque #RRGGBB values. Use the same resolved palette for
delta/bat-format theme input and fzf colors; do not hardcode theme names. A
missing or invalid palette selects reference styling. A successful skin apply
invalidates native theme/style caches; a failed skin apply preserves the
previous valid palette.

Accept delta styles only when stripped output has exactly the original text and
one-to-one input-line mapping. The fixture set includes added/deleted files,
rename-only diffs, empty diffs, no-newline markers, Unicode, long lines,
malformed hunks, and binary markers. Otherwise retain reference styling for the
whole diff. Sanitize native output before Rich parsing: allow SGR and supported
OSC 8 links, strip other control sequences, and never write backend output
directly to the terminal while Textual owns it. Keep OSC 52 in its own clipboard
owner; it is not a native renderer escape. The bridge's generated files are
derived cache artifacts, keyed by palette revision and backend identity. No new
BodyRenderer dispatch field or axis is introduced.

### Behavior table

The following cases define this scope's proposed outcomes.

| Input or condition | Expected result |
| --- | --- |
| Equal text and line mapping | Merge accepted native colors into existing diff presentation. |
| Text changed, invalid escape, timeout, or bad line mapping | Use reference colors; log the backend failure. |
| Palette missing | Use reference colors without changing the skin. |
| Skin changes during work | Discard stale result; next request uses the new palette. |

### Acceptance criteria

Each criterion remains unverified until implementation evidence exists.

- **NT-T-AC1:** Through DiffRenderer.build_widget with fixture diffs, compare
  native-on and native-off output. Assert identical text, hunk widgets, copy
  data, density behavior, and line mapping. Any structural change fails. Verify
  diff regression tests and the required tool-rendering invariant tests; save
  comparisons. Evidence: `specs/native-tools-verification/styling/`.
- **NT-T-AC2:** Through the skin apply entry point, switch a valid palette while
  a native worker is pending, then apply an invalid skin. Assert opaque
  generated colors, stale-result rejection, and preservation of the last valid
  skin. Verify theme-manager tests and save cache-generation traces. Evidence:
  `specs/native-tools-verification/styling/`.
- **NT-T-AC3:** Feed SGR, OSC8, cursor motion, and terminal-reset fixtures
  through the real native style adapter. Assert allowed Rich styles and no raw
  escape writes. Verify adapter tests and a real Textual PTY check with OS,
  terminal type, size, resize, and focus restoration recorded. Evidence:
  `specs/native-tools-verification/styling/`.

### Tests (7)

The proposed test file exercises public adapters and consumer entry points.

- `test_theme_bridge_emits_only_opaque_colors` — Native themes cannot
  reinterpret alpha as terminal palette indices.
- `test_delta_line_mapping_preserves_diff_widgets` — Syntax styling cannot
  change hunks or copied plain text.
- `test_native_control_sequences_are_sanitized` — Only approved styling and
  hyperlink data enter Rich Text.
- `test_skin_reload_invalidates_native_style_cache` — A new diff uses the
  current palette.
- `test_missing_palette_keeps_reference_diff_colors` — A skin without Base16
  still renders correctly.
- `test_diff_style_failure_declines_to_reference` — Malformed delta output
  cannot break a tool block.
- `test_native_styling_never_runs_on_event_loop` — Native color work cannot
  block transcript input.

## Implementation order

The [central execution table](2026-10-18-native-tools-index.md#execution-plan)
owns task state and dependencies. This child does not maintain another task
list.

## Verification evidence

No implementation or runtime check runs during drafting. The following commands
are planned checks, not recorded passing results.

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| NT-T-AC1 | unverified | Not run; source anchor `10be9bed33d4` only | Not recorded | `scripts/run_tests.sh tests/native_tools/test_styling.py` plus the criterion procedure | `specs/native-tools-verification/styling/`; no runtime evidence | All acceptance checks; resolve open decisions, review, then request implementation. |
| NT-T-AC2 | unverified | Not run; source anchor `10be9bed33d4` only | Not recorded | `scripts/run_tests.sh tests/native_tools/test_styling.py` plus the criterion procedure | `specs/native-tools-verification/styling/`; no runtime evidence | All acceptance checks; resolve open decisions, review, then request implementation. |
| NT-T-AC3 | unverified | Not run; source anchor `10be9bed33d4` only | Not recorded | `scripts/run_tests.sh tests/native_tools/test_styling.py` plus the criterion procedure | `specs/native-tools-verification/styling/`; no runtime evidence | All acceptance checks; resolve open decisions, review, then request implementation. |

Before implementation, identify the relevant existing tests and record the
required baseline. Run changed tests individually between discovery and
verification. Use `scripts/run_tests.sh`; do not run the entire TUI directory.
For renderer changes, include `tests/tui/test_invariants.py` and the targeted
renderer tests required by AGENTS.md. A PTY criterion needs a real terminal; a
headless Textual test does not prove terminal restoration or escape ordering.

Run the existing targeted regression checks with the same source revision:

```bash
scripts/run_tests.sh tests/tui/test_render_diff_overhaul.py tests/tui/test_diff_affordance.py tests/tui/test_theme_manager.py tests/tui/test_skin_palette.py tests/tui/test_tool_body_renderer_regression.py tests/tui/test_renderer_registry_streaming.py tests/tui/test_invariants.py
```

## Rollout and recovery

Default to reference styling until parity and PTY checks pass. Stop on changed
text, broken hunk focus, or raw terminal escapes. Disable DIFF_STYLE and discard
generated caches to recover. Generated themes contain no durable user data.

## Open decisions

Approve Base16 roles and ownership as a separate palette concept amendment.
Confirm how native worker completion attaches to the existing diff build
lifecycle without a new renderer ClassVar. This draft recommends the amendment
and does not edit any concept.

All candidate versions, release assets, runtime dependencies, and platform
claims require fresh upstream evidence before adoption. This draft performs no
package installation, downloads, benchmarks, or runtime adoption.

## Change control

Behavior changes return an approved spec to DRAFT and invalidate affected
evidence. The concept owns shared contracts; this child owns only its change and
acceptance criteria. Approval does not authorize implementation.

## Test file layout

Keep the 7 proposed cases in `tests/native_tools/test_styling.py`. Consumer
integration assertions belong in the relevant existing targeted test files. Do
not add a new test framework. Final test count can change after a reviewed
decision; update this estimate and retain the acceptance IDs.