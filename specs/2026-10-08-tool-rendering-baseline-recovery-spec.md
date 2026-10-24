# Tool rendering — Recovery hints and restricted header fixtures spec

**Status:** IMPLEMENTED
**Date:** 2026-10-08
**Branch base:** `feat/textual-migration`
**Addresses:** B-R1, B-R2
**Test file:** `tests/tui/test_tool_error_recovery_contract.py`
**Estimated tests:** 4 changed/new

## Summary

Recovery hints and restricted header fixtures closes the bounded issues below. Deferred work has explicit blockers.
An approved header covers only the included fixes, not deferred policy choices.

## Scope and evidence

Stage 4 is specification work only. Implementation requires a separate user
message. Source references use repository HEAD `10bfb2a8546`. Stage 1–3 notes
under `docs/reports/` own observations and their execution limits. Physical
appearance and real tool execution remain unverified.

Use `scripts/run_tests.sh` for the named owner files before and after an
implementation. Run a changed test by its exact node ID between those runs.
Never run the entire TUI directory. Include `test_invariants.py` for production
changes to tool rendering. Preserve baseline failures outside the selected
scope. Use synthetic data, temporary HOME/HERMES_HOME, and recording stubs.

The current renderer uses `build_widget`; the concept's `render` reference is
stale. Keep the concept and instruction files unchanged. The remediation
restriction remains active despite the historical Spec C status header.

## B-R1 — Replace the obsolete remediation-removal assertion

### Problem

`test_tool_error_recovery_contract.py:178–184` forbids a remediation segment.
The restricted owner `_header.py:260–272,584–586` implements collapsed-error
remediation. Stage 3 finds 14 test files naming that owner versus one naming
removal. Follow the more-tested owner; do not remove its field or table.

### Fix

Replace the source-text prohibition with a parameterized behavior assertion for
collapsed known-category errors, expanded errors, non-errors, and unknown
categories. Call `ToolHeader._refresh_remediation_hint` with a panel/view fixture and
inspect `_remediation_hint`. For the known case use the existing TIMEOUT
category and assert the hint from `_REMEDIATION_BY_CATEGORY`; do not copy
the map or its strings.
The behavior cases already owned by
`test_ux_audit_c_affordance.py::TestC1RemediationHint` provide the assertions.
Keep unrelated stderr-warning, exit-chip, drop-order, and footer assertions.
The passing drop-order check is outside this correction; do not rewrite it.
The concept's exact-two-error-chips conflict stays open. Fixture maintenance
must not approve a new header contract or lift the remediation restriction.

### Behavior table

Current restricted behavior owns these expected results.

| Header state | Expected remediation |
| --- | --- |
| Collapsed error with known category | Current owner's hint |
| Expanded, non-error, or unknown category | None |

### Tests (1)

Replace the failing test with
`test_restricted_remediation_remains_available_only_for_collapsed_known_errors`.
Assert the four cases above against `_remediation_hint`, not source text.

## B-R2 — Suppress recovery hints duplicated by visible footer actions

### Problem

`tool_panel/_actions.py:839–845` inserts primary retry before checking visible
footer actions. Stage 3 observes retry duplicated despite a visible retry chip.

### Fix

Read `_visible_footer_action_kinds()` before constructing primary hints.
Insert primary retry only when the error category permits retry and `retry`
is absent from the visible footer action kinds. Keep the existing contextual
retry deduplication and copy-error visibility gate. Keep hidden-footer recovery,
streaming hints, non-error copy, and edit-args eligibility unchanged.

### Behavior table

The visibility method remains the owner of which footer actions are visible.

| Error/visibility | Expected hints |
| --- | --- |
| Eligible; footer retry and copy_err visible | Neither retry nor stderr duplicate |
| Eligible; footer hidden | Retry and available stderr recovery remain |
| Category forbids retry | No retry regardless of footer visibility |

### Tests (3)

Keep `test_recovery_hint_suppressed_when_footer_visible_with_chip` and its
retry/copy-error assertions. Add
`test_hidden_footer_keeps_error_recovery_discoverable` and
`test_forbidden_retry_stays_hidden_when_footer_disappears`, asserting the table
through `_build_hint_text` with category-controlled fixtures.

## Implementation order and verification

B-R1 and B-R2 are independent. Change only the identified fixture and hint
insertion. Run `test_tool_error_recovery_contract.py`,
`test_ux_audit_c_affordance.py`, `test_tool_panel.py`, and `test_invariants.py`
for baseline and verification. Run the fixed visible-footer node separately.
Remediation production files remain unchanged.

## Review record

Current-session review: one MEDIUM issue (header assertion API was unnamed).
Fixed with `_refresh_remediation_hint`, its field, and the canonical map.
Zero remaining included-scope issues. Scope APPROVED. The concept/header
contract conflict remains deferred; no restricted production change is approved.
No production changes or tests run during review.
