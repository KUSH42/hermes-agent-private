# Session replay — regions, controls, and fallback

**Status:** IMPLEMENTED
**Implementation:** complete
**Acceptance:** passed
**Date:** 2026-10-20
**Branch base:** `dev`
**Source revision:** `eff10328413`
**Concept owners:** `docs/streaming-concept.md`, I-1, I-2, and AC-1;
`docs/concept.md`, UX guarantee 8 and DSR-3a;
`docs/reference_output_panel_mount_order.md`, Order of prose and live widgets;
`docs/output-history-b.md`, Owners and behavior.
**Addresses:** SR-1 replay regions; SR-2 control alignment; SR-3 fallback.
**Test files:** proposed `tests/tui/test_session_rendering.py`; existing
`tests/tui/test_transcript_replay.py` and `tests/tui/test_transcript_window.py`.
**Estimated tests:** 26 functional cases and a four-setting PTY check.

## Summary

Render saved reasoning as a consistent panel when its root is outside the
loaded page. Keep actions in their header rows and preserve recorded
formatting and explicit fallback across resume, paging, and older captures.

## Scope and owners

`TranscriptWindowController` owns bounded region assembly and retirement.
`HistoricalEntry` owns passive controls; `HistoricalSegment` owns body rows.
`projected_widget_count` remains the single reservation-count owner.
`ArchiveParser` owns stored projections and fallback decisions. This change
does not move parsing into the paint path or rewrite saved source.

The [rendering index](2026-10-20-session-rendering-spec.md) owns the shared
review count. The [series index](2026-10-20-session-presentation-index.md) owns
execution and diagnosis. The [geometry child](2026-10-20-transcript-geometry-spec.md)
uses this child's composed structure. Tool PHASE × KIND × DENSITY keeps its
existing meaning. A reasoning region groups fragments of one reasoning
source; it must not group independent tool calls or move live tool blocks.
The current renderer contract in `docs/renderers-concept.md`, Lifecycle hooks,
continues to govern live body renderers; passive replay must not instantiate
live workers merely to match their appearance.

Recommend an amendment to output history B documenting page-local reasoning
regions and header ownership. This spec defines the change until that
amendment receives approval. No new shared axis or standalone concept is
required for this rendering repair. Concept files remain unchanged.

## SR-1 — Preserve a reasoning region across page boundaries

### Problem

`transcript/window.py:245–250` attaches reasoning children to their root only
when that root belongs to `page_entry_ids`. `replay.py:554–555` gives each
remaining child a `Reasoning (continued)` header. Long reasoning therefore
becomes separate labeled fragments when its root is outside the page.
`window.py:1320–1322` prepares only roots already in the descriptor page.
The diagnostic fixtures and limitations live in the series index.

### Fix

Resolve the parent descriptor through `TranscriptStore.lookup_entry`, using
the page's selected source identity, revision cutoff, and read token. Admit
one passive region for each contiguous run of a reasoning root on the page, whether
the root body is loaded or absent. Read root metadata only; never load its
unseen body or all intervening entries. Retain metadata, widget, and pending
worker reservations under the existing ledger before allocation.

Split a run at another root, unrelated entry, or fixed live-tool boundary.
Never reparent a live tool or move reasoning across that boundary. Adjacent
fragments with the same root and mounting gap share one region. Separate runs
keep the same root identity and collapse state; later runs use the continued
title even when the root is loaded elsewhere. This exception preserves
`docs/concept.md`, UX guarantee 8, and the mount-order reference.

Place each child inside its region in selected archive order. Give the
region one title and one collapse action. Suppress per-child continuation
labels inside it. When the root is outside the page, show one
`Reasoning (continued)` title for that region. When the root enters the page,
replace the region's title and ownership atomically; show no duplicate root
body, header, controls, or source rows during any eligible paint.

The region uses the same gutter, padding, text styling, and effective collapse
state as saved reasoning whose root is loaded. Effective collapse follows
the existing persisted override and local-override precedence. A click acts
on the root identity, retains focus on its control, and hides loaded bodies
and their nested entry controls in every run. The region header and its copy
and collapse controls remain mounted. Expanding restores the nested controls
and loads only the bounded page around the requested
location. Inherited roots keep existing read-only override rules.

For collapse persistence, extend the existing override owner explicitly.
`services/transcript.py:1414–1418` currently sends non-code roots to generic
`update_metadata`, which rejects earlier captures at lines 1443–1445.
`hermes_state.py:596–609` permits cross-capture overrides only for sealed code.
Removing only the service guard cannot persist resumed reasoning collapse.

`TranscriptService.update_overrides` must admit a sealed reasoning root from
an earlier capture only when its source session is the viewing session.
Identify that root by entry kind `reasoning` and channel `reasoning`, including
a root whose first projection is code or fallback. Use the existing deferred
override path, current capture writer, committed-descriptor reread, prior
receipt ordering, metadata budget, and revision checks. For reasoning, accept
only a boolean collapse update; reject kind or other presentation changes.
Keep generic `update_metadata` capture restrictions and existing code behavior.

Extend `SessionDB.transcript_append`'s existing sealed-code override exception
to these sealed same-session reasoning roots. Permit only an inherited
`revision`, with no segments or source ranges, unchanged sealed state, and
metadata differing only in `user_collapse_override`. Keep entry capture,
source bytes, projection, and lineage cutoffs unchanged. Reject ancestor
writes and all other cross-capture record or metadata changes in the database
transaction as well as the service. This adds no schema or state store.

Follow [ACC-1](spec_archive_code_controls.md#acc-1--preserve-code-controls-on-archive-entries)
for deferred receipt ordering, writer capacity, failure reporting, and rollback.
Apply the local root choice to every run immediately. If admission or its
receipt fails, restore every run and its local override to the last committed
choice, keep focus on the activated region control, and use existing storage
failure feedback and stop behavior. Add no automatic retry. If the viewing
generation changes, never apply that rollback to the new session.

An earlier-capture unsealed root supports view-local collapse only. Keep that
choice through paging and unloading in the current view; reset it to the
recorded choice on session replacement or resume, and issue no storage write.
Current-capture roots retain the existing metadata path. Ancestor roots keep
copy and diagnostics without a collapse toggle. These cases define the
persistence boundary; the output-history B amendment remains a recommendation.

Retain earlier-capture unsealed choices through the existing `local_collapse`
owner, not a second state store. `window.py:1654` currently prunes that map to
loaded entries; preserve charged view-local roots when their views unload.
Before admitting a root's first local choice, reserve its identity and choice
metadata through `ResidentLedger`, including while the root is mounted. Bound
the retained root count by `policy.metadata_cache_entries`. Charge the larger
`encoded_size` of that identity with either boolean value, so repeated toggles
reuse one reservation. Keep reservations after view eviction. If either the
count bound or ledger admission fails, refuse the new toggle before changing
presentation; preserve earlier choices and focus and show capacity feedback.
Do not evict an earlier choice to admit a new one. Keep existing pruning for
other uncharged map entries. Release every retained-choice reservation once
on session replacement or close. No override write accompanies this state.

Bind ownership to source session, root identity, selected revision, and
viewing generation. Keep identical root IDs in different source sessions
separate. A retired seek, session switch, or close must not attach a late
region. Region removal uses the existing cancellation-safe removal path and
releases charges once. Do not evict an interaction-pinned region.

If parent metadata is missing, unsupported, or unreadable, retain child
content in one explicit incomplete region for that parent. Keep copy
available for readable source; disable actions that require unknown root
ownership. Readable child code and tool entries retain their own copy actions;
disable region copy when the complete source identity cannot be resolved.
Log an unexpected failure with its traceback. Do not silently
classify children as unrelated assistant prose.

If root metadata or the region subtree cannot fit, use output history B's
capacity outcome. Keep the current viewport and focus; show capacity feedback
and publish no partial replacement. Keep pending worker charges until the
worker finishes. Retry through the existing controller after capacity becomes
available; never bypass the ledger to satisfy the region requirement.

| Case | Required presentation |
| --- | --- |
| Root and children loaded | One root panel; source order; no child continuation headers |
| Root outside page | One continued panel per contiguous root run; bounded metadata lookup |
| Same root on both sides of a fixed live tool | Separate regions in their original gaps; shared collapse state |
| Root begins with code or fallback | Same reasoning region; body-specific actions stay inside it |
| Two reasoning roots in one turn | Separate regions; no merge by title or channel alone |
| User collapse, unload, and resume | Existing override semantics; one focused control |
| Sealed root in an earlier capture of this session | Persist only root collapse; resume applies it to every run |
| Unsealed root in an earlier capture of this session | View-local collapse; no write; resume uses recorded choice |
| Retained local-choice capacity is full | Refuse a new root's toggle; preserve prior choices and focus |
| Ancestor root | Copy and diagnostics; no collapse toggle or override write |
| Override admission or receipt fails | Roll back every run to committed state; retain focus; report storage failure |
| Parent unavailable | One explicit incomplete region; readable content remains |
| Region admission exceeds capacity | Current viewport and focus remain; feedback; no partial replacement |

### Acceptance criteria

**SR-AC1:** Seed a real temporary SessionDB with 300 reasoning fragments,
two roots, code between prose, and two captures. Resume through the supported
session flow, then page in both directions at 80×24 and 160×48. Each root has
one region and control row per contiguous run; loaded source appears once and
in archive order. Include a fixed live tool between two runs of one root;
neither the tool nor reasoning crosses the mounting boundary.
Root lookup reads metadata without loading its body. Collapse, expand,
resize, and a canceled seek preserve source and focus. Any duplicate, missing
row, leaked reservation, or late attachment fails. Verify with mounted tests
and the PTY procedure below; record revision, fixture, and frame evidence.

### Tests (16 cases)

- `test_cold_reasoning_page_keeps_one_panel_when_root_is_outside_page`
  — two terminal sizes; one continued region instead of one label per line.
- `test_reasoning_root_reentry_preserves_each_source_once` — two paging
  directions; no duplicated header or body when the root enters the page.
- `test_reasoning_collapse_survives_capture_and_resume` — overrides target
  a sealed root from an earlier capture. Collapse, switch sessions, and resume;
  every run restores the committed collapse choice and control focus survives
  reconciliation before the switch.
- `test_reasoning_identity_keeps_distinct_roots_separate` — two roots and
  inherited source identities cannot merge by title.
- `test_missing_reasoning_root_keeps_readable_children` — explicit incomplete
  region and safe action availability.
- `test_retired_reasoning_lookup_releases_its_reservation` — a late worker
  cannot publish after session replacement.
- `test_reasoning_regions_preserve_a_fixed_live_tool_boundary` — two runs
  share collapse state without moving the tool or changing source order.
- `test_reasoning_capacity_keeps_the_previous_view_and_focus` — metadata
  and widget admission failures publish no partial region and retain worker
  charges until completion.
- `test_unsealed_prior_reasoning_collapse_stays_view_local` — unload/remount
  retains local collapse; session replacement restores the recorded choice
  without an override write.
- `test_unloaded_reasoning_choices_refuse_growth_at_retained_capacity` —
  exhaust retained-choice capacity across unloaded roots; refuse the next
  toggle without losing earlier choices or focus. Session replacement and
  close release charges; repeated toggles reuse their root's charge.
- `test_reasoning_override_rejects_ancestor_and_unrelated_metadata` — ancestor
  ownership and forbidden-metadata variants fail at service and database
  boundaries; source, capture, and lineage remain unchanged.
- `test_reasoning_override_failure_restores_all_runs_and_focus` — reject an
  accepted receipt and verify rollback, storage feedback, and generation guards.

## SR-2 — Keep controls in the header row

### Problem

`replay.py:543–551` builds a compact code control row. The non-code tool path
at `replay.py:560–561` emits a standalone `Copy output` button. The reasoning
toggle at line 553 uses a third shape. Fallback and orphaned regions expose
these differences. Stored content must not decide action alignment.

### Fix

Use one compact header-row layout for each passive entry that offers actions.
The title occupies the flexible left area; copy and collapse actions occupy
the right area, in that order. Import canonical glyphs and accessibility
labels under the existing AC-1 contract. Retain semantic tool titles, phase,
and kind labels; do not replace recorded outcomes with runtime state.

Reasoning copy and collapse controls belong to the region, code controls to the code
entry, and tool-output copy controls to the tool entry. Do not duplicate an
action on every prose fragment. Region copy remains reachable while the region
is collapsed. Code copy remains reachable when only its code body is collapsed;
when its enclosing region is collapsed, the region copy action remains.
After fallback, preserve the same action ownership. Keyboard and pointer
activation use the same
source target. Update `projected_widget_count` for the exact composed tree.

Region copy uses the complete-source target and failure rules owned by
[reasoning copy](2026-10-20-session-reasoning-copy-spec.md), RC-1. This child
owns only action placement and visibility. The copy child owns source
resolution, frozen cutoffs, snapshot execution, and export. The parent index
requires integration review before either child can close the rendering scope.

At 80 columns, ellipsize the title before shrinking controls. Reserve each
action's complete label width and let the title use the remaining cells;
do not overlap body text. All controls keep tooltips and
keyboard focus indication. This does not change code-collapse eligibility
or inherited-history permissions owned by streaming AC-1.

### Acceptance criteria

**SR-AC2:** Seed prose, code, tool, and explicit fallback entries, including
collapsed and inherited entries. Resume and activate actions through Pilot
and keyboard input. At both terminal sizes and in accessibility mode,
actions stay on the right of their own single header row, remain reachable,
and copy the correct source. No descendant count exceeds its reservation.
Overlap, duplicate actions, hidden copy, or false copy success fails. Verify
cell coordinates, clipboard stubs, focus, and ledger counts in the named tests.

### Tests (6 cases)

- `test_saved_controls_stay_right_aligned_in_fallback` — prose/tool/code
  variants retain their own compact action row.
- `test_reasoning_controls_remain_reachable_after_collapse` — focus and
  copy survive collapsed bodies.
- `test_saved_control_labels_fit_accessibility_mode` — text actions remain
  usable at 80 columns.
- `test_saved_control_reservations_match_composed_tree` — actual descendants
  match the reservation owner for each variant.

## SR-3 — Preserve projection semantics and explicit fallback

### Problem

`parser.py:392–450` deliberately stores raw text when bounded formatting
state cannot fit. `replay.py:590–594` labels fallback segments while composing
each entry. A saved fallback is distinct from a replay failure. The screenshots
do not prove that every recorded fallback is necessary or correctly entered.

### Fix

Render saved annotations, language, projection kind, and source maps through
their current owners. Fallback changes body styling only; it must not remove
the reasoning region, move actions, reinterpret output as a new response,
or change source/copy identity. Show one fallback notice per contiguous loaded
fallback range within a region. A normal formatted range ends that notice's
scope; a later fallback range receives its own notice.

`ArchiveParser.accept` compares `_continuation_size()` with
`policy.descriptor_metadata_bytes // 2`. That sum includes pending input,
grammar buffers, replay text, correction state, and the deduplication ring.
A short line can enter capacity fallback when retained state reaches the
bound. Line length alone cannot classify the cause. Preserve this existing
admission rule; changing it requires a bounded parser issue and renewed review.
Do not raise limits to hide a failure.

Use a synthetic reasoning fixture with formatted prose and a completed code
block, followed by an oversized prose line outside any fence. Prose fallback
ends at newline; later formatted prose must recover. Also test fallback inside
an unclosed code fence: after losing the opening fence, the existing parser
keeps that source plain until source close. This case must not promise newline
recovery. Genuine capacity fallback remains explicit in both cases.
Old projections remain immutable. A future re-projection or archive repair
needs a separate reviewed migration and must not happen during paint.

### Acceptance criteria

**SR-AC3:** Use one synthetic reasoning stream containing formatted prose,
code, a deliberately oversized lexical unit, and formatted text after the
unit. Compare live capture with resumed display through the real service at
both widths. Source bytes, annotations outside fallback, language, and copy
endpoints match; explicit fallback retains one region and its actions. Any
silent plain-text downgrade or changed stored projection fails. Record the
fallback cause and byte bound with the test and PTY evidence.

### Tests (4 cases)

- `test_resume_preserves_formatted_reasoning_around_fallback` — two widths;
  bounded fallback does not remove surrounding formatting.
- `test_contiguous_fallback_notice_does_not_repeat_per_entry` — notice
  scope follows loaded ranges rather than descriptor boundaries.
- `test_replay_does_not_rewrite_old_projection_or_source` — rendering and
  actions leave stored bytes, revisions, and receipts unchanged.

The first test includes prose-newline recovery and the unclosed-code case;
only the former requires later formatting. The existing resource tests own
parser admission checks; this child owns presentation across those outcomes.

## Implementation order

Execution lives in the [series index](2026-10-20-session-presentation-index.md#implementation-order),
SPR-T2 and SPR-T6. The copy child owns RC-AC1 under SPR-T2-COPY. This child keeps no second task list.

## Verification evidence

All three criteria pass in the synthetic Linux working tree at
`291248b023e` plus the rendering changes recorded by source hashes in
[verified evidence](session-presentation-verification/rendering/verified.json).
The [report](session-presentation-verification/rendering/SUMMARY.md) records
562 passing owner tests, four passing terminal settings, resource limits,
prior failures, and exclusions. No test skips occur.

| Criterion | Result | Revision and environment | Procedure and evidence | Missing check |
| --- | --- | --- | --- | --- |
| SR-AC1 | passed | Recorded working tree; Python 3.11.13, Textual 8.2.8, Linux | Off-page roots, root reentry, equal IDs across source sessions, collapse, cancellation, capacity, fixed tools, paging, and resize; mounted checks and four PTY cases | Clean-checkout and provider checks remain outside this acceptance |
| SR-AC2 | passed | Same source hashes and environment | Header coordinates, accessible labels, descendant reservations, complete source copy, code-first eligibility, focused reveal, and collapsed controls | No additional synthetic criterion remains |
| SR-AC3 | passed | Same source hashes and environment | Both widths; prose recovery and unclosed-fence fallback; immutable bytes and projections; terminal fallback fixture | Exact historical fallback causes remain unknown under the boundary below |

### Fallback classification, 2026-10-20

At revision `1a37dbd9298`, a read-only archive query matches the index's
23 reasoning roots, 342 prose entries, and eight code entries in one session.
All 12 recorded fallback entries use prose projection. Their recorded consumed
ranges and line lengths do not prove the historical retained parser state.
No private text or identity belongs in this evidence.

A diagnostic uses the existing `make_capture` helper in a temporary SessionDB,
the default policy, and `TranscriptService.reasoning`. Append 48 lines, each
`f'line {i:03d} ' + 'x' * 192 + '\n'`, in separate calls. Instrument
`_enter_plain_fallback` before it resets state. One fallback occurs at 8,285
retained bytes against the measured 8,192-byte bound. The counted bytes are
404 pending-input bytes, zero block-buffer bytes, 6,633 ring bytes, 402 replay
plain bytes, 402 replay Rich bytes, and 444 remaining grammar/metadata bytes.
Each line has 202 bytes. A control repeats `line 000 ` for all 48 lines and
produces no fallback. Both writers finish and temporary databases are removed.

This synthetic short-line case classifies an existing capacity path; it does
not prove the cause of every historical fallback. The observed records remain
immutable. Their exact historical cause remains unverified. This unknown does
not block the presentation contract because SR-3 preserves parser admission
and defines presentation for either cause. If a below-bound parser defect is
found, record its exact counted state as a bounded issue here and return the
child to DRAFT before authorizing a parser change.

PTY checks use Linux, the production Textual dispatch, terminal types recorded
by the harness, both sizes, and default/mono skins. Capture every screen during
resume, paging, collapse, code copy, and resize. Store synthetic fixtures and
sanitized evidence under `specs/session-presentation-verification/rendering/`.

## Rollout and recovery

No archive migration or source rewrite belongs here. Recover by reverting
only the rendering change. Keep existing session data and overrides. Verify
source/copy equality and region reservations before accepting the rollout.

## Open decisions

No presentation decision remains open after review pass 6. The exact
historical fallback cause remains unverified under
the classification boundary above. Recommend the stated output-history B amendment;
do not edit that owner without authorization.
