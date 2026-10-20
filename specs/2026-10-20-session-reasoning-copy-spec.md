# Session replay — complete reasoning copy

**Status:** IMPLEMENTED
**Implementation:** complete
**Acceptance:** passed
**Date:** 2026-10-20
**Branch base:** `dev`
**Source revision:** `1a37dbd9298`
**Concept owners:** `docs/output-history-c.md`, Contract owners;
`docs/output-history-b.md`, Owners and behavior;
`docs/streaming-concept.md`, proposed AC-1 permissions and feedback boundary.
**Addresses:** RC-1, the copy requirement separated from rendering SR-2.
**Test file:** proposed `tests/tui/test_session_rendering.py`.
**Estimated tests:** Six functional cases and the shared four-setting PTY check.

## Summary

Copy one complete selected reasoning source while its body is collapsed or
partly unloaded. Preserve source bytes, including code fences, and freeze the
selected history boundary so later commits cannot enter the result.

## Scope and owners

This child owns the region copy target, source validation, snapshot execution,
and export. The [presentation child](2026-10-20-session-rendering-regions-spec.md),
SR-2, owns placement, visibility, focus, and accessibility labels. The
[rendering index](2026-10-20-session-rendering-spec.md) owns review history and
integration. The series index owns the only execution list.

Extend existing `CopySnapshot`, `TranscriptStore`, and `SessionDB` owners.
Do not add a separate copy engine, durable schema, or persisted selection.
Tool and code entry copy retain their current contracts; code copy excludes
fences. Concept documents remain unchanged. Recommend an output-history C
amendment for the new action-local target; write it only with authorization.

## RC-1 — Freeze one reasoning source independently of entry pages

### Problem

`transcript/snapshot.py:73–96` freezes entry, turn, or endpoint targets.
`hermes_state.py:919–951` clamps entry copies to entry publication and ranges.
A reasoning root does not contain its separately stored descendant bodies.
Prose projection copy also omits code fences. These routes cannot implement
complete reasoning copy by passing only the root's entry mapping.

`ui_sources.recovery_entry_id` is a moving recovery cursor, not root ownership.
`parser.py:181–195` changes the source's current entry when it creates a child.
`hermes_state.py:697–705` updates the recovery cursor on projection. Source
close retains the final child. Do not validate root ownership with that field.

### Fix

Add one optional reasoning-source target to `CopySnapshot`. Make it mutually
exclusive with entry, turn, code-only, and selection-endpoint targets. The
immutable target retains viewing session/generation, root identity, source
session, source ID, selected read token, effective source cutoff, and extent.
Capture generation and the page's selected read token when the user activates
copy. Resolve the remaining metadata in the existing bounded worker before
any clipboard success. Invalidate the operation after session replacement.

`TranscriptStore` exposes target resolution through `SessionDB`. Use the
selected-history cutoff owner for the page token and inherited lineage;
never substitute the latest viewing cutoff or the root publication cutoff.
Resolve source identity from a bounded source reference in the selected root
revision, or a loaded selected child's reference and direct parent relation.
For a root-only page, use the root revision's own reference. Validate that
both entries belong to the selected source session and capture, the parent
is the selected reasoning root, and the referenced source belongs to that
session/capture with source type reasoning. The selected root itself needs
no child-parent check. Never use the recovery cursor as root identity.

Resolve root/source validation and the maximum committed source end at or
before the effective cutoff in one database read snapshot. Do not enumerate
all descendants or load unseen bodies to find the endpoint. Bound reference
reads and decoded metadata by existing policy and ledger owners. If there is
no unique valid selected source reference, disable region copy; readable
child copy remains available under SR-1. Report capacity refusal through the
existing archive copy feedback instead of publishing an incomplete target.

For this target, `snapshot_plan` yields one source record. `snapshot_text`
reads exactly `[0, frozen extent)` through
`TranscriptStore.read_source_bounded`, retaining source-page reservations.
Emit producer bytes once with no descriptor separators, projection transforms,
entry-publication clamp, or entry-range clamp. Include unloaded fragments and
code fences. Exclude other roots, sources, UI titles, notices, and controls.
All page-local runs of one root target the same selected source.

Reuse the frozen target for clipboard copy and streaming export. Later
commits, capture changes, and paging cannot expand it. Keep existing snapshot
cancellation, pending-worker charge, capacity refusal, clipboard error, export,
and success-feedback rules. A failed copy must not show success. Inherited
copy retains its effective cutoff and writes no override.

| Case | Required result |
| --- | --- |
| Root-only or descendant-only page | Same complete selected source, including unloaded fragments |
| Region collapsed | Region copy remains reachable; nested controls follow SR-2 |
| Multi-fragment source closed | A recovery cursor pointing at a child does not prevent copy |
| Later commits or inherited lineage | Frozen source extent excludes bytes beyond the selected cutoff |
| Missing or ambiguous source reference | Disable region copy; retain readable child actions |
| Capacity or clipboard failure | Existing failure feedback; no success; export retains the frozen target |

### Acceptance criteria

**RC-AC1:** Capture and close mixed prose/code reasoning through
`TranscriptService.reasoning` in a real temporary SessionDB. Produce enough
fragments to move the recovery cursor to a child and unload other children.
Resume through the supported flow at both terminal sizes. Activate region
copy from root-only and descendant-only pages while collapsed. The result
must equal the selected source bytes, including fences and unloaded fragments,
without separators or other-root bytes. Append a later commit after activation;
verify the frozen result and an inherited lineage cutoff. Refuse clipboard
capacity and export through the offered action; the export must use the same
frozen endpoint. A wrong byte, false success, ancestor write, late result after
session replacement, or leaked worker reservation fails. Use clipboard stubs,
mounted checks, and the parent's real PTY procedure; record source revision,
fixture, cutoff, and sanitized evidence.

### Tests (6 cases)

- `test_region_copy_freezes_the_complete_selected_reasoning_source` — five
  variants: root-only page, descendant-only page, concurrent later commit,
  inherited cutoff, and capacity-refused streaming export. Assert exact bytes,
  including unloaded fragments and fences, with no other roots or separators.
- `test_closed_reasoning_copy_uses_source_references_not_recovery_cursor` —
  real-service capture closes multiple fragments with the recovery cursor on a
  child; root-only and descendant-only copy still resolve the same full source.

## Implementation order

Execution lives in the [series index](2026-10-20-session-presentation-index.md#implementation-order),
SPR-T2-COPY and SPR-T6. Presentation defines the region control before this
child connects the action. Approval of either child does not authorize code.

## Verification evidence

RC-AC1 passes in the synthetic working tree at `291248b023e` plus the
rendering changes recorded by source hashes in
[verified evidence](session-presentation-verification/rendering/verified.json).
The [report](session-presentation-verification/rendering/SUMMARY.md) records
the 562-test owner selection and all four terminal settings. No skips occur.

| Criterion | Result | Revision and environment | Procedure and evidence | Missing check |
| --- | --- | --- | --- | --- |
| RC-AC1 | passed | Recorded working tree; Python 3.11.13, Textual 8.2.8, Linux | Root-only and descendant-only source snapshots, closed recovery cursor, exact bytes and fences, equal IDs across source sessions, inherited cutoffs, later commits, refused clipboard capacity, frozen export, and cancellation charges; mounted checks and PTY matrix | Clean-checkout and provider checks remain outside synthetic acceptance |

## Rollout and recovery

Recover by reverting the optional source-target extension and its region
binding together. Keep existing entry-copy behavior and stored data. Verify
source equality, generation invalidation, and reservation release before rollout.

## Open findings and change control

Review closes with zero remaining issues in pass 6. The rendering index
retains the pass count across both children.
Changes after approval return this child to DRAFT and invalidate affected
copy evidence. No concept amendment or implementation is authorized here.
