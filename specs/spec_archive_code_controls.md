# TUI — Archive Code Controls Spec

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-17
**Branch base:** `dev`
**Source revision:** `c633195590c`
**Concept owners:** [streaming concept AC-1](../docs/streaming-concept.md#ac-1--archive-code-controls-proposed); [output history C, Contract owners](../docs/output-history-c.md#contract-owners); `docs/concept.md`, DSR-3a
**Addresses:** ACC-1; ATM response-flow K3 collapse failure
**Test file:** `tests/tui/test_archive_code_controls.py`
**Estimated tests:** 10 new cases; ATM owns adaptations of existing tests
**Depends on:** Existing archive capture, replay, snapshot copy, and override persistence

## Summary

Restore archive code collapse with compact character-icon controls. Preserve
source text and full-source copy while the body is hidden or unloaded.
This spec drafts a product fix; it does not authorize implementation.
ATM acceptance stays partial and its final comparison stays unverified.

## Scope and owners

Assistant code entries are in scope. Tool density, reasoning controls,
parser classification changes, gateway support, and legacy widgets are excluded.
[AC-1](../docs/streaming-concept.md#ac-1--archive-code-controls-proposed)
owns the shared behavior; this spec owns its implementation and acceptance.
[ATM](spec_archive_only_test_migration.md) owns all existing test migration.
One product subsystem changes, with fewer than 35 estimated tests; no split
is required. Existing output-history storage and resource limits remain owners.

## ACC-1 — Preserve code controls on archive entries

### Problem

At `c633195590c`, `HistoricalEntry.compose` in
`hermes_cli/tui/transcript/replay.py:443-464` mounts a text copy button for
code. Its button handler at lines 392-420 toggles only reasoning entries.
No code collapse control exists.

The adapted archive test finds both source lines, then fails on the missing
collapse control. [Failure log](aod-verification/response-flow-controls.log)
and [retained trial](aod-verification/response-flow-controls-attempt.patch)
record the failure. The unchanged response-flow baseline passed 51 tests.
That baseline does not prove archive control acceptance.

The legacy `StreamingCodeBlock.can_toggle` at
`hermes_cli/tui/widgets/code_blocks.py:525-527` permits completed multi-line
code collapse. `CopyableBlock.on_mouse_enter` at
`hermes_cli/tui/widgets/renderers.py:509-526` uses `ICON_COPY` and `[Copy]`
in accessibility mode. These are the existing behavior and visual references.

### Fix

Extend `HistoricalEntry` code composition and button dispatch to implement
AC-1. Use a single compact row with borderless, one-row buttons sized to
content, no default minimum button width, and no separate action footer.
Keep the code title or language visible beside the controls. Normal labels
contain only the imported glyphs; accessibility labels use `[Copy]`,
`[Collapse]`, or `[Expand]`. Tooltips name the action on every button.

Use metadata `projection_kind`, falling back to descriptor `kind`, as
`HistoricalEntry.compose` already does. Offer collapse only when the entry
is sealed and its complete projected code contains more than one logical
line. Use the projection's existing line metadata; bounded segment loading
must not change eligibility. A trailing newline alone is not a second line.
A sealed interrupted entry uses the same line rule. An unavailable or
unsupported-format entry keeps its existing diagnostic and gains no toggle.

Read callers in `TranscriptWindowController._admit_view` and the existing
reasoning override path before edits. Use `local_collapse`, `toggle_entry`,
`service.defer(service.update_overrides, ...)`, and reconciliation through
their existing owners. Update local state immediately so two successive
activations toggle twice before persistence finishes. Never hide the row
while hiding the body. Preserve focus through reconciliation; if a control
is replaced, restore focus to its equivalent for that entry.

Each entry has one control row, including a view that starts at a later
segment. Revisions and remounts use the entry's existing override. Do not
add a second state store or an archive format. On an override-write failure,
use the existing service error path with traceback logging, preserve source,
and show failure feedback; persisted state remains the last successful value.

Route copy through `archive_copy(..., code_only=True)`. Keep snapshot,
resource, retry, and error behavior in `transcript/copy.py`; do not assemble
clipboard text from mounted segments. Copy activation must not toggle.

### Behavior table

| Entry | Initial controls | Toggle result |
| --- | --- | --- |
| Unsealed code, any length | Copy | No toggle exists |
| Sealed empty or single-line code | Copy | No toggle exists |
| Sealed multi-line code, expanded | Copy and down triangle | Body hides; row remains; right triangle appears |
| Sealed multi-line code, collapsed | Copy and right triangle | Body returns; row remains; down triangle appears |
| Unavailable or unsupported code | Existing diagnostic and copy behavior | No new toggle |
| Other entry kinds | Existing controls | Existing behavior |

### Acceptance criteria

All mounted checks use the real archive app, producer receipts, and
`produce`/`settle` helpers. Record Python, Textual, OS, tested revision,
command, and skips in `specs/acc-verification/` during implementation.

- **ACC-AC1:** Given sealed two-line Python code, click collapse and expand
  at 80×24. Both source lines return exactly once; the row stays visible
  and glyphs follow AC-1. Any missing, duplicated, or lost control fails.
- **ACC-AC2:** Given a collapsed multi-segment entry, activate copy through
  the real button. Capture the clipboard boundary; assert exact complete
  source without fences, gutters, or ANSI escapes. Inject clipboard failure;
  assert failure feedback and no success indicator. Any partial copy fails.
- **ACC-AC3:** Given collapsed code, unload and remount the entry, then
  resume the session. Assert that the body stays collapsed and copy remains
  usable. Activate twice before the override write completes; assert the
  final state equals the starting state. Any stale toggle or lost override fails.
- **ACC-AC4:** Given empty, single-line, unsealed, interrupted, unavailable,
  and unsupported-format entries, verify the behavior table through mounted
  controls. A toggle on an ineligible entry or missing eligible toggle fails.
- **ACC-AC5:** At 80×24 and 160×48, use pointer and keyboard to activate
  both controls in default and mono skins. Assert one row, imported glyph
  labels, action tooltips, readable accessibility labels, and retained focus.
  Record a Textual tmux session with OS, terminal type, and size for visible
  geometry and focus. Missing terminal evidence leaves this criterion unverified.

### Tests (10 cases)

Each test name states the user requirement that it protects.

- `test_archive_code_controls_restore_hidden_source_without_duplicates`
- `test_collapsed_code_copy_includes_unloaded_source_without_display_marks`
- `test_archive_code_copy_failure_never_reports_success`
- `test_code_collapse_survives_unload_and_session_resume`
- `test_rapid_code_toggles_preserve_the_last_user_choice`
- `test_single_line_code_has_copy_without_collapse` — include empty and trailing-newline inputs.
- `test_unsealed_code_keeps_copy_without_premature_collapse`
- `test_sealed_interrupted_code_retains_reversible_collapse`
- `test_unavailable_code_keeps_diagnostics_without_collapse`
- `test_compact_code_controls_keep_keyboard_focus_and_accessible_names` — parameterize sizes, skins, and accessibility mode.

## Implementation order

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence or next action |
| --- | --- | --- | --- | --- | --- | --- |
| ACC-T1 | ACC-AC1..AC5 | Review and implementation authorization | Record source owners and baseline for affected files. | blocked | Canonical wrapper on relevant files; record all outcomes. | Draft only; obtain review and implementation instruction. |
| ACC-T2 | ACC-AC1..AC4 | ACC-T1 | Add code controls and reuse archive override/copy owners. | pending | Run each new test alone; expected assertions above. | No code written. |
| ACC-T3 | ACC-AC5 | ACC-T2 | Verify compact geometry, focus, and accessibility. | pending | Mounted matrix and real Textual tmux procedure. | No runtime evidence. |
| ACC-T4 | ACC-AC1..AC5 | ACC-T3 | Record final acceptance and update the TUI skill. | pending | One final affected-file pass and `test_invariants.py`; no new failures, skips, or xfails. | Then return to ATM-T2; ATM owns migration. |

## Verification evidence

| Criterion | Result | Revision and changes | Environment | Procedure | Evidence | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| ACC-AC1 | unverified | Draft at `c633195590c` | Not run | Mounted toggle | Existing K3 log proves absence only. | Implement after authorization. |
| ACC-AC2 | unverified | Draft only | Not run | Clipboard boundary | None | Run copy cases. |
| ACC-AC3 | unverified | Draft only | Not run | Remount and resume | None | Run persistence cases. |
| ACC-AC4 | unverified | Draft only | Not run | Eligibility matrix | None | Run entry cases. |
| ACC-AC5 | unverified | Draft only | Not run | Mounted and tmux matrix | None | Record terminal evidence. |

Tests do not run during drafting. During implementation, use
`scripts/run_tests.sh tests/tui/test_archive_code_controls.py` and targeted
archive window, copy, and response-flow files selected from affected callers.
Record the exact selection before baseline. Run changed tests individually
between baseline and final checks. The whole TUI suite is excluded by
project policy. ATM's combined comparison remains separate and unverified.

## Rollout and recovery

No deployment or durable data change occurs during drafting. The planned
fix uses existing override fields and archive formats. Revert only the
product-fix commit if controls lose source, focus, or copy behavior; preserve
archives and existing overrides. Reverting reopens the ATM K3 blocker.

## Open decisions

None for the confirmed control failure. Remaining response-flow K3 rows are
unclassified product questions, owned by ATM. This spec does not claim that
restoring collapse resolves parser, language, or widget-identity assertions.

## Change control

Follow [the spec template](../docs/spec-template.md#change-control).
A review and explicit implementation instruction are required. Drafting
neither resumes ATM nor starts AOD deletion.
