# TUI — Archive Code Controls Spec

**Status:** APPROVED
**Implementation:** IMPLEMENTED (`a1111e3990e`, `d30a64696e8`)
**Acceptance:** passed (scoped; provider and CLI-launch integration untested)
**Date:** 2026-10-17
**Branch base:** `dev`
**Source revision:** `c633195590c`
**Concept owners:** [streaming concept AC-1](../docs/streaming-concept.md#ac-1--archive-code-controls-proposed); [output history C, Contract owners](../docs/output-history-c.md#contract-owners); `docs/concept.md`, DSR-3a
**Addresses:** ACC-1; ATM response-flow K3 collapse failure
**Test file:** `tests/tui/test_archive_code_controls.py`
**Estimated tests:** 14 new cases; ATM owns adaptations of existing tests
**Depends on:** Existing archive capture, replay, snapshot copy, and override persistence

## Summary

Restore archive code collapse with compact character-icon controls. Preserve
source text and full-source copy while the body is hidden or unloaded.
This spec defines a product fix; it does not authorize implementation.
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

Update `replay.py::projected_widget_count` with composition. Its reservation
must equal the mounted subtree count, including the row, title, copy button,
and eligible toggle in expanded, collapsed, diagnostic, and later-segment
views. Keep `TranscriptPolicy` limits unchanged.

Each entry has one control row, including a view that starts at a later
segment. Revisions and remounts use the entry's existing override. Do not
add a second state store or an archive format. Persist code-collapse choices
for entries owned by the viewing session, including earlier captures.
Inherited ancestor entries keep copy and diagnostics but gain no toggle.
Use descriptor source-session identity to establish ownership; a missing
identity is not proof of ownership. On an override-write failure,
use the existing service error path with traceback logging, preserve source,
and show failure feedback. Before reconciliation, restore the body, icon,
and `local_collapse` to the last successfully persisted choice. Keep focus
on the toggle. Remount and resume use that saved choice. Do not show save
success or retain a separate unsaved-choice cache. Test both admission
failure and asynchronous writer failure through
`TranscriptService.defer`, `_writer_failed`, and `_show_failure`. Preserve
the existing storage-failure stop behavior; add no automatic retry.

Extend `TranscriptService.update_overrides` for earlier-capture code in the
viewing session. Keep generic `update_metadata` capture restrictions.
`SessionDB.transcript_append` also rejects cross-capture revisions at
`hermes_state.py:588-589`; removing the service guard alone is insufficient.
The database transaction must permit only an inherited `revision` for a
sealed same-session code entry, with no new segments or source ranges,
unchanged sealed state, and metadata differing only in
`user_collapse_override`. All other cross-capture writes retain rejection.
Use the current capture writer and existing operation sequencing; preserve
entry capture identity, source, projection, and lineage cutoffs. Re-read
the committed descriptor through `TranscriptStore` before forming the next
revision. Before that read, await the previous accepted override receipt
on the existing deferred-admission path, outside the UI event loop. Use
the existing writer capacity and deferred ordering; add no separate queue
or unbounded pending-state map. A failed receipt stops further override
admission and rolls back to the last committed choice. UI activations
still update local presentation immediately. Reuse existing metadata
limits and revision checks.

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
| Inherited ancestor code | Existing copy and diagnostics | No toggle or override write |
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
  final state equals the starting state. Then resume again, change the
  choice, and resume a third time; assert the second choice persists.
  For earlier-capture code, hold the first write
  receipt until after the second activation. Then release it and assert
  ordered committed revisions and the final choice after resume. Any stale
  toggle, revision conflict, or lost override fails.
- **ACC-AC4:** Given empty, single-line, unsealed, interrupted, unavailable,
  and unsupported-format entries, verify the behavior table through mounted
  controls. A toggle on an ineligible entry or missing eligible toggle fails.
- **ACC-AC5:** At 80×24 and 160×48, use pointer and keyboard to activate
  both controls in default and mono skins. Assert one row, imported glyph
  labels, action tooltips, readable accessibility labels, and retained focus.
  Record a Textual tmux session with OS, terminal type, and size for visible
  geometry and focus. Missing terminal evidence leaves this criterion unverified.
- **ACC-AC6:** Inject override admission and asynchronous writer failures.
  Assert failure feedback, traceback logging, unchanged source, and
  body/icon/local state restored to the last committed value before
  reconciliation, retained focus, no save success, and the same value
  after remount and resume.
- **ACC-AC7:** Compare `projected_widget_count` with the actual mounted
  subtree for expanded, collapsed, diagnostic, and later-segment code views.
  Assert exact equality and unchanged policy limits.
- **ACC-AC8:** Mount inherited ancestor code with the same multi-line
  content as a same-session entry. Assert copy remains usable, no toggle
  exists, and no override write occurs. At the database boundary, accept
  the permitted earlier-capture same-session collapse revision; reject
  foreign-session targets, other metadata changes, new source ranges or
  segments, changed sealed state, and non-code cross-capture revisions.
  Compare ancestor descriptors at their recorded cutoff before and after;
  they remain identical.

### Tests (14 cases)

Each test name states the user requirement that it protects.

- `test_archive_code_controls_restore_hidden_source_without_duplicates`
- `test_collapsed_code_copy_includes_unloaded_source_without_display_marks`
- `test_archive_code_copy_failure_never_reports_success`
- `test_code_collapse_survives_unload_and_session_resume`
- `test_rapid_code_toggles_preserve_the_last_user_choice`
- `test_code_override_write_failure_restores_saved_choice_without_source_loss`
- `test_code_controls_reserve_every_mounted_widget_within_archive_limits`
- `test_inherited_code_keeps_copy_without_mutating_ancestor_history`
- `test_resumed_code_override_cannot_change_content_or_cross_session_boundaries`
- `test_single_line_code_has_copy_without_collapse` — include empty and trailing-newline inputs.
- `test_unsealed_code_keeps_copy_without_premature_collapse`
- `test_sealed_interrupted_code_retains_reversible_collapse`
- `test_unavailable_code_keeps_diagnostics_without_collapse`
- `test_compact_code_controls_keep_keyboard_focus_and_accessible_names` — parameterize sizes, skins, and accessibility mode.

## Implementation order

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence or next action |
| --- | --- | --- | --- | --- | --- | --- |
| ACC-T1 | ACC-AC1..AC8 | Review and implementation authorization | Record source owners and baseline for affected files. | complete | Canonical wrapper on relevant files; record all outcomes. | User authorizes implementation on 2026-10-17. Baseline selection: transcript replay, window, store, copy, panel integration, response flow, and invariants. |
| ACC-T2 | ACC-AC1..AC4, ACC-AC6..AC8 | ACC-T1 | Add code controls, exact widget accounting, and archive override/copy integration. | complete | Run each new test alone; expected assertions above. | Focused logs in `specs/acc-verification/`; final run `final-3.log`. |
| ACC-T3 | ACC-AC5 | ACC-T2 | Verify compact geometry, focus, and accessibility. | complete | Mounted matrix and real Textual tmux procedure. | 8 of 8 tmux cases pass on the fixed tree (`terminal-2.log`). |
| ACC-T4 | ACC-AC1..AC8 | ACC-T3 | Record final acceptance and update the TUI skill. | complete | One final affected-file pass and `test_invariants.py`; no new failures, skips, or xfails. | `final-head.log`: 478 passed, 1 pre-existing flake. ACC closed 2026-10-18. |

## Verification evidence

| Criterion | Result | Revision and changes | Environment | Procedure | Evidence | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| ACC-AC1 | pass | `7d56ba3dcf6` (ACC code in `a1111e3990e`, `d30a64696e8`) | Python 3.11.13, Textual 8.2.8, Linux 6.8.0-146-generic; `scripts/run_tests.sh` | Mounted toggle: `test_archive_code_controls.py` (toggle, rapid toggle, sealed/unsealed cases). | `specs/acc-verification/final-head.log`: 478 passed, 1 failed. The failure is a flake: `test_regression_live_user_message_keeps_its_text_when_the_page_moves_on` fails 6 of 10 alone at parent `128f49c5bb3` and 9 of 10 at `7d56ba3dcf6`. | Provider and CLI-launch integration not tested. |
| ACC-AC2 | pass | `7d56ba3dcf6` (ACC code in `a1111e3990e`, `d30a64696e8`) | Python 3.11.13, Textual 8.2.8, Linux 6.8.0-146-generic; `scripts/run_tests.sh` | Clipboard boundary: copy success/failure and collapsed-source copy cases. | `specs/acc-verification/final-head.log`: 478 passed, 1 failed. The failure is a flake: `test_regression_live_user_message_keeps_its_text_when_the_page_moves_on` fails 6 of 10 alone at parent `128f49c5bb3` and 9 of 10 at `7d56ba3dcf6`. | Provider and CLI-launch integration not tested. |
| ACC-AC3 | pass | `7d56ba3dcf6` (ACC code in `a1111e3990e`, `d30a64696e8`) | Python 3.11.13, Textual 8.2.8, Linux 6.8.0-146-generic; `scripts/run_tests.sh` | Unload and session-resume collapse cases; resumed override cannot change content. | `specs/acc-verification/final-head.log`: 478 passed, 1 failed. The failure is a flake: `test_regression_live_user_message_keeps_its_text_when_the_page_moves_on` fails 6 of 10 alone at parent `128f49c5bb3` and 9 of 10 at `7d56ba3dcf6`. | Provider and CLI-launch integration not tested. |
| ACC-AC4 | pass | `7d56ba3dcf6` (ACC code in `a1111e3990e`, `d30a64696e8`) | Python 3.11.13, Textual 8.2.8, Linux 6.8.0-146-generic; `scripts/run_tests.sh` | Eligibility cases: single-line, unavailable, unsealed, interrupted. | `specs/acc-verification/final-head.log`: 478 passed, 1 failed. The failure is a flake: `test_regression_live_user_message_keeps_its_text_when_the_page_moves_on` fails 6 of 10 alone at parent `128f49c5bb3` and 9 of 10 at `7d56ba3dcf6`. | Provider and CLI-launch integration not tested. |
| ACC-AC5 | pass | `7d56ba3dcf6` (ACC code in `a1111e3990e`, `d30a64696e8`) | Python 3.11.13, Textual 8.2.8, Linux 6.8.0-146-generic; `scripts/run_tests.sh` | Mounted focus/label case plus 8 of 8 tmux cases (`terminal-head.log`, run on `7d56ba3dcf6`). | `specs/acc-verification/final-head.log`: 478 passed, 1 failed. The failure is a flake: `test_regression_live_user_message_keeps_its_text_when_the_page_moves_on` fails 6 of 10 alone at parent `128f49c5bb3` and 9 of 10 at `7d56ba3dcf6`. | Provider and CLI-launch integration not tested. |
| ACC-AC6 | pass | `7d56ba3dcf6` (ACC code in `a1111e3990e`, `d30a64696e8`) | Python 3.11.13, Textual 8.2.8, Linux 6.8.0-146-generic; `scripts/run_tests.sh` | Override write-failure rollback case; failure restores saved choice, source unchanged. | `specs/acc-verification/final-head.log`: 478 passed, 1 failed. The failure is a flake: `test_regression_live_user_message_keeps_its_text_when_the_page_moves_on` fails 6 of 10 alone at parent `128f49c5bb3` and 9 of 10 at `7d56ba3dcf6`. | Provider and CLI-launch integration not tested. |
| ACC-AC7 | pass | `7d56ba3dcf6` (ACC code in `a1111e3990e`, `d30a64696e8`) | Python 3.11.13, Textual 8.2.8, Linux 6.8.0-146-generic; `scripts/run_tests.sh` | Widget reservation case across archive limits. | `specs/acc-verification/final-head.log`: 478 passed, 1 failed. The failure is a flake: `test_regression_live_user_message_keeps_its_text_when_the_page_moves_on` fails 6 of 10 alone at parent `128f49c5bb3` and 9 of 10 at `7d56ba3dcf6`. | Provider and CLI-launch integration not tested. |
| ACC-AC8 | pass | `7d56ba3dcf6` (ACC code in `a1111e3990e`, `d30a64696e8`) | Python 3.11.13, Textual 8.2.8, Linux 6.8.0-146-generic; `scripts/run_tests.sh` | Inherited-ancestor and database-boundary cases. | `specs/acc-verification/final-head.log`: 478 passed, 1 failed. The failure is a flake: `test_regression_live_user_message_keeps_its_text_when_the_page_moves_on` fails 6 of 10 alone at parent `128f49c5bb3` and 9 of 10 at `7d56ba3dcf6`. | Provider and CLI-launch integration not tested. |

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

None for ACC. On 2026-10-17, the user selects persistence for resumed
same-session entries, keeps inherited ancestor entries read-only, and
authorizes the AC-1 boundary amendment. This resolves ACC-D1.

Remaining response-flow K3 rows are
unclassified product questions, owned by ATM. This spec does not claim that
restoring collapse resolves parser, language, or widget-identity assertions.

## Change control

Follow [the spec template](../docs/spec-template.md#change-control).
A review and explicit implementation instruction are required. Drafting
neither resumes ATM nor starts AOD deletion.

## Review log

The 2026-10-17 loop reviews ACC and its ATM handover against AC-1,
output-history C's contract owners, and `docs/concept.md` DSR-3a.
Each pass uses a fresh reviewer and returns findings only.

| Pass | Findings | Disposition | Remaining | Line count |
| --- | --- | --- | --- | --- |
| 1 | 1 HIGH, 2 MEDIUM, 0 LOW | Widget accounting and write-failure outcomes gain criteria and named tests. | ACC-D1 pending at pass end. | 232 |
| 2 | 1 new HIGH; ACC-D1 remains | Replace unsaved-state retention with rollback; user resolves ACC-D1 and approves its concept amendment. | Fixes await pass 3. | 258 |
| 3 | 1 HIGH, 0 MEDIUM, 0 LOW | Serialize earlier-capture writes through committed receipts; extend the rapid-toggle case. | Fix awaits pass 4. | 269 |
| 4 | 0 HIGH, 0 MEDIUM, 0 LOW | Shared contracts and fix diff agree; set ACC to APPROVED. | No review findings; implementation not authorized. | 275 |

Review evidence: source `8869034805c` plus this documentation diff; four
fresh findings-only reviewers on 2026-10-17. Static checks cover AC-1,
output-history C contract owners, DSR-3a, and the immediate archive owners.
Link and whitespace checks verify documentation only. Runtime checks,
baseline, individual tests, final tests, and terminal acceptance do not run
for this documentation-only change. Controls remain unimplemented.
Skill and memory updates are skipped: this task changes no runtime API,
and its decisions and evidence remain in these tracked documents.
The catalog refresh is deferred under the spec-only edit boundary; this
spec's header owns its approval state.
ATM acceptance stays partial; its final combined comparison remains unverified.

## Implementation checkpoint — 2026-10-17

The user authorizes implementation, then requests handover before final
verification completes. The working diff is uncommitted; nothing is pushed.
Baseline: `specs/acc-verification/baseline.log` records 444 passed, no skips.
New focused tests pass after the retained failures are corrected. Final
verification collects 473 cases and writes `acc-verification/final.log`.
The terminal procedure passes all eight cases and writes
`acc-verification/terminal-results.json` plus 32 painted captures. The final
473-test run has at least one failure and is still running at handover.
The failing node and final totals remain unknown. Do not claim final acceptance.
See [the handover](../.handoff/HANDOVER.md#acc-implementation-handover--2026-10-17)
for commands, running sessions, changed owners, and remaining evidence gaps.
All acceptance rows above remain unverified until reconciled with final
results. The full repository suite is not run because project instructions
select affected TUI files. Skill links pass `agents-links check`.
