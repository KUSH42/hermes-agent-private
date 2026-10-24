# Transcript visibility and viewport stability spec

**Status:** DRAFT
**User approval:** 2026-10-18, including explicit implementation of resize tracing and visual acceptance.
**Implementation:** partial
**Acceptance:** partial (current visual matrix passes; TVR historical causal gate remains open)
**Date:** 2026-10-18
**Branch base:** `dev`
**Source revision:** `30a1a245af8ab8ce0916dec64f5a800f2d3a560d`
**Concept owners:** `docs/streaming-concept.md`, I-1 archive path and stream
preview; `docs/concept.md`, UX guarantees 4 and 8;
`docs/output-history-b.md`, Owners and behavior;
`docs/output-history-c.md`, Contract owners;
`docs/motion-concept.md`, M-3 and M-6 (DRAFT).
**Addresses:** TVV-1 replacement flicker; TVV-2 source-anchor drift;
TVV-3 remaining disappearance and layout reports.
**Test files:** proposed `tests/tui/test_transcript_frame_continuity.py`;
existing `tests/tui/test_transcript_anchor.py` and
`tests/tui/test_transcript_panel_integration.py`.
**Estimated tests:** 34 cases: TVV-1 15, TVV-2 14, TVV-3 5.

## Current verification state

Current visual verification reports 669 passed and 16 opt-in benchmark skips.
All 16 flow/settings cases and four real terminal settings pass their current
visibility, anchor, source-retention, and measured-geometry checks. The report
retains every paint, source snapshot, and ordered resize event. It records
14 transient follow-lag intervals outside completed valid geometry batches.
Actual terminal cells pass after the parent waits for resize delivery.
See [current visual acceptance](tvv-verification/remaining/visual-acceptance/SUMMARY.md).

The [pinned repair](2026-10-18-tvv-pinned-follow-spec.md) is IMPLEMENTED with
passing bounded acceptance. The [resize owner](2026-10-18-tvv-resize-diagnosis-spec.md)
completes tracing but retains TVR-AC3: the original upstream anchored-resize
trigger and its causal before/after repair proof remain unverified. Current
non-reproduction does not erase historical failures or unknown provenance.
Parent implementation and acceptance therefore remain partial.

TVV-T1's [separate pre-fix reconstruction](tvv-verification/remaining/provenance/pre-fix-14aa221/SUMMARY.md)
remains the before-fix evidence. Historical dirty baseline attribution and
the original upstream context-loss trigger remain unverified. No production
readiness or performance benchmark claim follows from this visual check.

The execution and criterion tables below record current progress. Dated
handover, diagnostic, and runtime checkpoints preserve historical results;
their earlier failures and pending approvals do not describe the current state.
The [runtime report](tvv-verification/runtime-followup/SUMMARY.md) records
commands, environment, and retained evidence.

## Summary

Keep existing transcript content visible while its archive revision changes.
Keep a scrolled-up reader on the same source row when output grows below it.
Investigate the remaining reports through painted frames and source identities,
without treating passing settled-state tests as proof of visual continuity.
Drafting this spec authorizes no runtime or test implementation.

## Scope and owners

This change covers archive-view replacement, source-anchor resolution, and a
bounded investigation of preview, paging, and follow behavior. It touches two
coupled owners: the transcript window and OutputPanel viewport integration.
The estimated test count stays below the project split threshold. Separate
issues and tasks permit independent verification without separate contracts.

| Owner | Responsibility and dependency |
| --- | --- |
| `transcript/window.py` | `reconcile`, `_admit_view`, `_drop`, `_mount_ordered`, preview retirement, anchor capture and restoration |
| `transcript/replay.py` | `historical_factory`, composed archive controls and segments, mount/unmount resources |
| `transcript/anchor.py` | The canonical source/projection map and anchor resolution |
| `transcript/snapshot.py::selected_projection` | Existing copy endpoint caller; TVV-2 preserves its behavior |
| `widgets/output_panel.py` | `ScrollState`, user scroll origin, automatic follow requests |
| `services/transcript.py` | Accepted source bytes, receipts, preview snapshots, resource and interaction pins |
| `animation.py::AnimationClock.apply_projection` | Existing projection scheduling; no new timer or frame owner |

The [mount-order reference](../docs/reference_output_panel_mount_order.md),
"Order of prose and live widgets," and `docs/concept.md`, UX guarantee 8,
own live-tool placement. TVV changes archive views around those tools.
PHASE, KIND, and DENSITY vocabulary and tool-generation identity stay intact.

[Output history B](../docs/output-history-b.md#owners-and-behavior) owns
reservations, interaction pins, and source anchors. [Output history C](../docs/output-history-c.md#contract-owners)
owns latest-request navigation and failure preservation.
[SL-1 and SL-2](2026-10-10-output-pane-scroll-lock-spec.md), as amended by
[SRJ-1](2026-10-17-scroll-rejoin-pinned-downward-spec.md#srj-1--a-downward-user-scroll-from-pinned-must-keep-pinned),
remain the follow-state owners. SL is DRAFT; TVV neither approves it nor
changes its behavior table. SRJ-2 retains ownership of the unresolved Space
resume report. TVV-3 links evidence to that issue if the same cause appears.

No archive schema, producer routing, persistent source, gateway, Ink, or
startup-banner change belongs to this spec. No new shared concept is needed.
Recommend an explicitly approved amendment to output history B documenting
replacement visibility and anchor-boundary ownership after this change is
reviewed. This draft does not edit that owner or the motion concept.

## TVV-1 — Preserve content across archive revision replacement

### Problem

`window.py:1236` awaits `_drop` before `_mount_ordered` at line 1253.
`_drop` removes an archive subtree through `_dispose` at lines 726–762.
Textual can paint between these asynchronous operations. A subsequent host,
generation, or capacity failure can also occur after the old view disappears.

The painted-frame probe in evidence E1 observed an existing code line missing
in 3 of 23 update frames. E2 reproduces missing code in both assistant and
reasoning channels. The final archive retains the synthetic code lines.
Neither observation proves permanent source loss or disappearance of all
reasoning prose.

### Fix

Make `TranscriptWindowController` own a prepare/commit/retire replacement
within `_admit_view`. Keep first admission and ordinary offscreen eviction
separate from replacement of a visible entry.

Route cached revision replacement (`reconcile`, lines 1026–1045) through the
same commit path. It must not drop the old view before candidate validation.
Apply the existing presentation eligibility check before either fresh or
cached replacement commits.

1. Retain the old subtree, its reservations, and its active mappings while
   reading and preparing the candidate. Reserve the candidate's full decoded
   payload, metadata, and descendant widgets through `ResidentLedger`.
2. Mount the candidate with `display=False` at the old subtree's sibling
   position. Await composition and mount acknowledgement. A staged candidate
   must neither replace active view mappings nor register runtime retry or
   body ownership before commit. Add explicit staged activation in
   `historical_factory`/`HistoricalEntry` rather than inferring it from CSS.
3. If replacing a reasoning root, prepare its currently mounted archive
   descendants as one replacement region. Retain the old descendants until
   commit; never move them out of the visible root during preparation.
   Reserve both regions until retirement. If any existing interaction pin
   prevents replacement, retain the complete old region and defer the update.
   Live `ToolPanel` and `SubAgentPanel` instances never enter this region.
4. Before commit, recheck session generation, navigation validity, revision,
   host attachment, header ownership, and interaction pins. If any check
   fails, dispose only the candidate. A superseded revision must not commit.
5. Commit in one synchronous `App.batch_update()` scope: activate candidate
   mappings and ownership, show the candidate, and hide the old region.
   Include every descendant mapping and reservation in the same commit.
   Do not await I/O, mount completion, animation, or refresh callbacks inside
   that scope. Textual's next layout must see exactly one displayed region.
6. Before yielding after commit, place the saved old region and its charges
   in a controller-owned pending-retirement collection. Retire it using the
   existing style-cache cleanup and reservation release rules. Retire by the
   saved old identities, never by looking up the newly committed entries
   in `self.views`.
   Release each old charge once, after its owning subtree detaches. Remove
   the pending record only after all its charges release. Retry pending
   records at the start of each reconciliation and during controller close.
   A failed close retains the records and charges for a repeated close; it
   reports incomplete cleanup rather than clearing the ledger.
7. Release preview ranges only when the committed replacement satisfies the
   existing `_release_painted_tail_for_view` checks. Retain the old preview
   coverage during preparation. Keep `_paint_tail` as its only writer.

Do not suppress painting across database reads or across an entire history
pass. If staging cannot fit, show the existing capacity feedback and retain
the old region. Do not increase policy limits or discard visible content to
make replacement fit. A non-`ok` body-page result also rejects a replacement
candidate: retain the old region, report existing failure feedback, and
release candidate charges.
Keep first-admission unavailable views unchanged. Preparation exceptions
preserve the old view and log a traceback through the existing redacted error
path. Cancellation releases candidate resources and propagates. Retirement
errors keep their charges until cleanup succeeds and log a traceback.

### Behavior table

| Condition | Visible result and ownership |
| --- | --- |
| Candidate reads, constructs, or composes | Old revision remains visible and owns its charges |
| Candidate is ready and current | One displayed revision changes to the candidate in one commit |
| Candidate capacity or preparation fails | Old content and source coordinates remain; existing feedback reports refusal |
| Navigation or session changes before commit | Candidate retires; no stale candidate appears in the destination |
| Focus, selection, modal, approval, or retry pin applies | Existing pin rules defer replacement; controls retain their owner |
| Reasoning root changes | Root and mounted archive descendants remain visible until region commit |
| Old subtree cleanup waits | New region stays visible; old charges remain accounted until detach |

### Acceptance criteria

- **TVV-1-AC1:** In a mounted 100×40 app, stream a Python fence containing
  `print(101)`, then append `print(102)` through `print(107)` and close it.
  Use `app.write_output` and the reasoning entry points in separate cases.
  Capture every actual paint during updates. Previously visible source rows
  that remain in the viewport occur exactly once in every frame; no empty
  replacement frame or duplicate displayed revision is permitted. Repeat at
  80×24, with effects disabled and enabled. Record frame traces under TVV-T1.
- **TVV-1-AC2:** With a visible old revision, inject a candidate read exception,
  a non-`ok` body-page result, capacity refusal, delayed mount acknowledgement,
  and stale navigation in
  separate cases. Drive the next revision through real stream admission.
  The old region remains until valid commit or intentional navigation;
  failed candidates never become active, and all candidate-owned charges
  release after cleanup. Retained old-region charges remain owned. Any
  optional cache or offscreen eviction accounts for its ledger reduction;
  aggregate ledger equality is not required. A delayed candidate commits only
  after readiness releases, with its new charges retained. A leaked charge or
  prematurely hidden old region fails.
- **TVV-1-AC3:** With a reasoning region containing prose and code, stream
  another revision while a sibling tool remains live. Repeat with existing
  interaction pins and with delayed old-region cleanup. Painted descendants
  remain continuous, live-tool parent and sibling order stay fixed, controls
  keep their effective target, and each charge has one owner. Inject one
  old-subtree removal failure, then retry reconciliation and close. Pending retirements remain tracked until detach; each old charge
  releases once. Check the committed mappings and ledger as well as pixels.
  Unload and reload the settled turn; source content and order remain exact.

### Tests (15 cases)

Proposed tests in `test_transcript_frame_continuity.py`:

- `test_existing_code_rows_survive_each_revision_paint` — 8 cases:
  two channels × two sizes × two effect settings; checks AC1 before settling.
- `test_failed_candidate_keeps_old_content_and_releases_charges` — 5 cases:
  read exception, non-`ok` body page, capacity refusal, delayed readiness, and
  stale navigation; AC2.
- `test_reasoning_region_commit_preserves_children_controls_and_live_tool` —
  one combined region, pin, and unload/reload case for AC3.
- `test_delayed_old_region_cleanup_keeps_new_view_and_ledger_owned` — one
  deterministic cleanup barrier, removal failure, and retry case for AC3.

## TVV-2 — Resolve source boundaries to the correct reading row

### Problem

`anchor.py:94–98` treats the end of each source run as inclusive.
`resolve_anchor` at lines 122–129 returns the first segment that matches.
Adjacent segments therefore both claim their shared source-byte boundary.
An anchor at the start of the later segment resolves to the earlier row.

E3 confirms the defect without streaming or layout mutation: three unchanged
capture/restore cycles change `scroll_y` from 16 to 15, 14, then 13.
E4 isolates it with two six-byte segments: source offset 6 and segment key 1
resolve to segment 0. E2 shows six rows of accumulated movement during both
assistant and reasoning code updates.

### Fix

Keep `anchor.py` as the only source-map owner. Add an explicit keyword
`include_end=True` to `projection_offset_at` and `segment_position`.
Preserve the current inclusive default for copy endpoints and existing callers.
With `include_end=False`, match each nonempty raw run using
`raw_start <= offset < raw_end`.

In `resolve_anchor`, request half-open matching for the exact-content lookup.
Continue searching all segments after an earlier run ends at the requested
offset. A later run starting there wins over the earlier run's endpoint.
Keep the existing inclusive nearest-range fallback only when no exact
half-open match exists. Keep its existing distance/segment/row tie-break.
This preserves source-end anchors and missing-page fallback without changing
copy selection. Empty runs have no exact content match.

Do not prefer `segment_key` over a valid source offset; segment keys can change
across revisions. Preserve source-free anchors, entry-header fallback,
transformed source maps, and mismatched-source behavior.

### Geometry follow-up from retained probes

`window.py:966` restores after offscreen removal. Removal can already yield
and paint changed geometry. Lines 1177–1194 change range spacers and page
controls after `hold()` at line 1166. The final `restore_anchor` at line 1219
waits for another refresh before applying the scroll correction. The retained
follow-up probes identify these two paths separately; see
[the diagnostic report](tvv-verification/diagnostic-followup/SUMMARY.md).

Extend the viewport part of TVV-2 without changing source-boundary matching:

1. Capture the logical source anchor and user-scroll counter at reconciliation
   start. Retain that record through removal, replacement, and range refill.
   Keep existing navigation/session validity checks and follow-state ownership.
2. Extract the post-layout source resolution and scroll calculation from
   `restore_anchor` into one synchronous helper. Keep the async method as its
   refresh-waiting caller. Both paths use the same source maps and user-scroll
   delta; do not duplicate anchor arithmetic or add a timer.
3. For each geometry change, enter one `App.batch_update()` scope covering
   the mutation, synchronous layout measurement, and helper compensation.
   Textual 8.2.8 `Screen._refresh_layout()` can paint synchronously outside
   that scope; avoiding awaits alone does not prevent an intermediate frame.
   Do not await inside the scope. For an optional view above the reader, hide
   its layout region, measure, and compensate inside the scope; then await
   removal and release charges after detachment. Apply the same scope to
   range spacers, page controls, and archive sibling ordering. For replacement,
   include measurement and compensation in the existing visibility commit.
   If first admission above the reader changes layout, mount it hidden, then
   publish, measure, and compensate inside one scope. Keep first admission
   separate from region replacement and preserve live-tool order.
4. Recheck the captured request before restoring. Preserve user-scroll rows
   admitted after capture with the existing counter delta. Pinned panes retain
   their existing follow owner; compensation must not select a new follow state.

These runtime changes pass review at pass 7. Implementation still requires
explicit authorization before any runtime edit.

### Candidate-page finding after authorized runtime fixes

The bounded follow-up probe identifies a separate cause in
`window.py::reconcile`, at the `cursor`, `direction`, and `selected` body-page
calculation. `_reader_page` selects forward index loading for an anchored
reader. Without an explicit `segment_target`, body loading also starts
forward from the entry start. The row budget can then exclude the anchor.
In the retained console observation, revision 121 loads segments 0–92 with
source bytes 10–930. The visible marker `print(93)` starts at byte 930.
The exact half-open lookup cannot find that row in the candidate page;
nearest-range restoration displays `print(92)` instead. The logical anchor
remains valid. This is candidate-page selection, separate from the corrected
removal/spacer paint ordering. The original upstream context-loss trigger
remains unknown.

The user authorizes the additional fix and one final pass. Pass 8 fixes
one exemption conflict; no further review pass runs. The following scope
applies to implementation:

1. Apply the locator and coverage safeguard only when the old anchored row
   has an exact mapped source match under the existing half-open
   `segment_position` lookup. If that entry's candidate needs a body read,
   resolve the saved source offset in that revision through
   `TranscriptStore.locate_segment` off the UI thread, using the existing
   bounded-read reservation and navigation/session checks. Keep explicit
   navigation and segment-page requests under their current owners.
2. Start that entry's bounded forward body page at the located segment,
   rather than at the entry start. Retain existing payload, widget, row,
   and presentation limits. Preserve the captured source row and the
   admitted user-scroll delta through the existing batched commit.
3. For that exact-old-content case, before replacing the old region, verify
   that the candidate contains the captured source content using the
   existing half-open `segment_position`
   lookup. A missing lookup, failed read, or page without that source row
   retains the old region, releases candidate charges, and reports existing
   failure feedback. Do not treat a nearest-range fallback as proof that
   the candidate contains the row. Keep source-end, copy, and legacy
   fallback behavior owned by the original boundary requirements. Source-free,
   final-source-end, and unmappable legacy anchors bypass this new safeguard;
   their existing restoration behavior applies.

| Condition | Proposed result |
| --- | --- |
| Candidate page contains the captured source row | Existing validated replacement commits with batched compensation |
| Forward page from entry start would omit the row | Read the bounded page from the located segment before commit |
| Locator/read fails or candidate still omits the row | Retain the old region and its charges; release candidate resources |
| Explicit seek or segment-page request | Existing navigation owner determines its destination |

Extend the existing two-channel
`test_stream_growth_below_reader_keeps_source_row_each_paint` cases to force
forward body loading across a revision and assert that each committed page
contains the captured source row. Keep the 120-line source and every-paint
marker assertion. Extend the existing read-failure candidate case with a
failed locator and omitted-source page: the old view remains displayed and
candidate charges release. Also verify that source-free, final-source-end, and legacy fallback anchors
do not block a valid replacement. These assertions extend existing cases.
TVV-T4 owns this follow-up; no new subsystem or execution list is introduced.

### Behavior table

| Source coordinate | Required resolution |
| --- | --- |
| Inside one mapped run | That run's mapped display row |
| Earlier run ends where a later run starts | Later run, including across adjacent segments |
| Final source end with no later run | Existing nearest-range endpoint fallback |
| Source range is absent from the loaded page | Existing nearest-range fallback |
| Hidden body or unmappable legacy transform | Existing entry-header fallback |
| Copy start/end lookup without the new keyword | Existing inclusive endpoint behavior |

### Acceptance criteria

- **TVV-2-AC1:** Resolve the two-segment E4 fixture through `resolve_anchor`.
  Offset 6 resolves to `(1, 1)` at width 80: segment 1 and its cumulative row.
  Offset 12 retains the final endpoint fallback. Repeat shared-boundary
  checks with UTF-8 and transformed runs. An earlier-segment exact match fails.
- **TVV-2-AC2:** In the E2 anchored assistant and reasoning fixtures, record
  one visible source marker and its viewport row after the user's scroll.
  Append eight code lines below it through the app entry points. With fixed
  width and no further user input, every painted frame retains that source
  marker at the same row. Also run ten unchanged capture/restore cycles:
  source identity, offset, `scroll_y`, and follow state remain unchanged.
  Zero rows of accumulated drift is the pass threshold.
- **TVV-2-AC3:** Exercise `selected_projection` with source start and end
  endpoints, final EOF, an absent range, a collapsed body, and a legacy
  transformed segment. Existing copy bytes and fallback choices remain exact.
  Run the existing anchor and snapshot suites; report any baseline failure.

### Tests (14 cases)

Extend `test_transcript_anchor.py` with:

- `test_shared_source_boundary_keeps_reader_on_later_segment` — 3 cases:
  ASCII, UTF-8, and transformed runs; AC1.
- `test_final_source_end_retains_nearest_row_fallback` — one case; AC1/AC3.
- `test_copy_endpoints_keep_inclusive_projection_behavior` — one case; AC3.
- `test_missing_or_hidden_source_retains_existing_fallback` — one case
  containing absent-range, collapsed-body, and legacy-transform assertions;
  AC3.

Extend frame/integration coverage with:

- `test_stream_growth_below_reader_keeps_source_row_each_paint` — 2 channel
  cases; AC2.
- `test_unchanged_anchor_roundtrip_cannot_move_reader` — 2 channel cases,
  ten cycles each; AC2.
- `test_refill_removal_above_reader_keeps_source_row_each_paint` — 2
  channel cases; hold revision growth, trigger removal above the captured
  source row, and assert AC2 before the first subsequent paint.
- `test_range_control_geometry_preserves_reader_and_new_scroll` — 2 channel
  cases; force a spacer-height and page-control change. Assert AC2 before
  the first paint; repeat after user movement during preparation and assert
  the captured source row plus the admitted scroll delta. Retain Textual's
  synchronous layout-to-compositor path so an unbatched measurement paints
  the displaced row and fails this test.

## TVV-3 — Classify remaining disappearance and layout reports

### Problem

The report also includes uncertain timing of reasoning/output disappearance,
scroll jumps, and layouts that appear briefly before settling. E1–E4 cover
code revisions and source-boundary drift, not every reported surface.
In E2, a `PINNED` pane also paints with a one- or two-row follow lag.
`output_panel.py:430–451` defers automatic follow twice. This is a lead,
not proof of the reported jump's cause. Old capacity errors in local logs
have no confirmed association with the user's event.

### Investigation and disposition

TVV-T1 records these four flows before either fix. TVV-T4 repeats the flows
after both fixes and compares the traces. Each run uses effects disabled
and enabled, at 80×24 and 160×48:

1. Stream partial reasoning prose, reasoning code, and assistant prose across
   generation/start/completion boundaries; finish the turn and start another.
2. Stream beyond three viewports while pinned; pause by scrolling up, append
   below the reader, and return to the live edge through actual user input.
3. Enter an unloaded range and return; collapse and expand reasoning/code;
   resize while anchored and while pinned.
4. Hold a storage receipt and candidate readiness separately; inject one
   capacity refusal. Observe recovery and retry without deleting source data.

Record accepted/projected/revealed source ranges, visible source markers,
entry/revision/host identities, replacement phase, logical anchor, scroll
origin, follow generation/state, scroll/max/virtual heights, and timestamps.
Use monotonic time for intervals and UTC RFC 3339 for artifact timestamps.
Read database state off the UI thread. Collect no prompt, credential, or
personal content; all flows use synthetic text and fake provider responses.

Sample compositor rows after the original `app._display` call. Sample every
paint from the first visible marker through completion. Do not call
`settle()` before intermediate assertions. Do not inject delays into the
unforced run or scan the full object graph. Use explicit barriers for fault
cases and label those runs forced. The implementation harness must save the
exact trace and invocation, not only the final summary.

Classify each finding as capture loss, projection delay, preview replacement,
revision replacement, page eviction, anchor drift, follow lag, or terminal-only
rendering. For each failing flow, record the first bad frame, source retention,
owning path, deterministic reproduction, and a concrete proposed change.
Return this spec to DRAFT with that change and named assertions before any
additional runtime fix. If ownership matches SRJ-2, link its owner instead
of creating a second requirement. An unobserved cause stays unconfirmed.

### Acceptance criteria

- **TVV-3-AC1:** Run the four flows and settings above with the frame recorder.
  Every flow has a retained trace and a disposition. Report zero unexplained
  missing visible source rows and zero unexplained anchored-row movement.
  Report every pinned lag interval and whether movement follows content
  growth, user input, or restoration. A passing final screen cannot close an
  intermediate failure. Any remaining failure blocks overall acceptance.
- **TVV-3-AC2:** Replay the streaming overflow, wheel rejoin, and resize paths
  once in a real pseudo-terminal (PTY), using the existing Textual harness
  and a fake provider. Pin the executable and module paths first. Record
  Linux, Textual version, `TERM`, sizes, settings, child readiness, terminal
  bytes, and cleanup. Compare with the headless frame trace. Terminal-only
  differences require a finding; missing PTY evidence remains unverified.
  Never use the unsupported Ink dispatch as Textual evidence.

### Context hardening proposal

The forced mount-only control reproduces the original `NoActiveAppError` in
code-control composition. Two unforced probes complete with valid context;
the original upstream context-loss path remains unconfirmed. Missing app
context is sufficient for this failure, but the probe does not identify its
natural trigger.

`window.py::_mount_ordered` must enter the attached parent's Textual
`App._context()` while registering each archive subtree and awaiting its
mount acknowledgement. Child message tasks then inherit app context before
`HistoricalEntry.compose` creates unattached `Horizontal` controls. Resolve
this app through the attached parent; preserve the existing attachment and
host checks. Keep placement decisions and `AnimationClock.apply_projection`
unchanged. The existing context around `TranscriptService._post` does not
cover every direct controller caller.

Add `test_archive_mount_retains_app_context_during_effect_projection`.
Run the real archive mount path from a task with an empty context, with effects
enabled. Controls must compose, reconciliation must finish within the existing
bounded diagnostic timeout, and resources must release on close. The probe's
forced mount-only failure is its before-fix evidence. A passing forced case
verifies this boundary, not the original upstream trigger; keep that trigger
open until an unforced trace identifies it.

This proposal passes review at pass 7. No runtime context change is
implemented by the diagnostic or review work.

### Tests (5 scenarios)

Proposed `test_transcript_frame_continuity.py` scenario names:

- `test_turn_boundaries_keep_reasoning_and_answer_visible`
- `test_overflow_pause_and_rejoin_preserve_user_viewport_intent`
- `test_paging_collapse_and_resize_have_explained_frame_changes`
- `test_storage_and_capacity_delays_preserve_visible_source`
- `test_archive_mount_retains_app_context_during_effect_projection`

The first four scenarios assert TVV-3-AC1 across its settings matrix. The
context case uses the forced setup defined above. The PTY procedure is separate.

## Implementation order

The user authorizes implementation on 2026-10-18. This table owns execution
progress. Baseline and acceptance artifacts live in `tvv-verification/`.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence or next action |
| --- | --- | --- | --- | --- | --- | --- |
| TVV-T1 | TVV-1-AC1; TVV-2-AC2; TVV-3-AC1 | Explicit implementation authorization | Add the frame recorder, failing regressions, and four-flow baseline | complete | Record actual paints before either fix; retain every TVV-3 baseline flow | [New pre-fix reconstruction](tvv-verification/remaining/provenance/pre-fix-14aa221/SUMMARY.md) uses runtime `14aa2214873` and retained harness `b87d5f20f8f`: 28 outcomes, 15 passes and 13 failures, zero skips. All 16 investigation cases retain traces and dispositions; one stops at the 12-second watchdog before teardown raises NoActiveAppError. Revision and unchanged-anchor regressions fail before the fixes. Five owner/harness hashes remain unchanged. Historical dirty-baseline attribution remains unverified; this new experiment supplies before-fix evidence without relabelling history. Runtime acceptance remains under TVV-T3/T4/T5. |
| TVV-T2 | TVV-2-AC1; TVV-2-AC3; boundary component of TVV-2-AC2 | TVV-T1 | Correct exact source-boundary matching | complete | Shared-boundary, endpoint, copy, and unchanged roundtrip checks pass; integrated AC2 growth remains under TVV-T4 | Boundary, copy, and integrated growth checks pass in the renewed 646-pass scoped run. Completion records only the boundary correction; TVV-T4 records broader trace failures. |
| TVV-T3 | TVV-1-AC1–AC3 | TVV-T1 | Prepare and commit archive replacement before old-view retirement | complete | Fault, region, pin, ledger, and frame checks meet AC1–AC3 | Replacement, faults, live-tool order, and frame checks pass in the renewed 669-pass scope; current visual report retains evidence. |
| TVV-T4 | TVV-3-AC1; integrated TVV-2-AC2 | TVV-T2; TVV-T3 | Repeat the four-flow baseline, diagnose geometry and context failures, and record dispositions | complete | Save each trace and record every failing path | All 16 current settings have traces and dispositions; 14 transient lag intervals are recorded. No unexplained blanks or anchor drift occur. Original upstream context loss and resize trigger remain unconfirmed under their owners. |
| TVV-T5 | TVV-3-AC2; all criteria | TVV-T4 | Run scoped integration and PTY acceptance | in-progress | Meet every criterion; preserve source and live-tool placement | Current integration: 669 passed, 16 benchmark skips. Four PTY settings pass actual cells, source bytes, resize, and cleanup. TVR-AC3 retains the historical causal gate; parent acceptance stays partial. |

Run the relevant default checks once before and once after implementation,
using `scripts/run_tests.sh` and the project's targeted TUI mapping. Do not
run `python -m pytest tests/tui/`. Between runs, select the changed test alone.
The implementation check set includes the three header test files plus
`test_archive_stream_effects.py`, `test_transcript_copy.py`,
`test_tool_mount_order.py`, `test_archive_code_controls.py`,
`test_scroll_integration.py`, `test_scroll_rejoin_pinned.py`, and
`test_invariants.py`. Confirm discovered filenames before execution.
If the project default suite cannot run, report that limit and the omitted
coverage rather than calling the scoped set a full suite.

## Verification evidence

### Draft investigation environment and procedures

E1 is the earlier session probe: a 100×40 mounted app with reduced motion,
typewriter disabled, and effect `none`. It samples the compositor after each
original `app._display` call. It streams a Python fence from `print(101)`
through `print(107)` through the app entry points. One visible line is absent
in 3 of 23 update frames, then returns. No delay enters the replacement path.

E2 is the four-flow probe run during this draft. It uses `make_store`,
`make_app`, `ready`, `produce`, and `settle` from the existing archive test
helpers, with a real temporary SQLite store. In Linux/Python 3.11.13/Textual
8.2.8, at 100×40, it streams `print(100)` through `print(149)` in a Python
fence. Assistant and reasoning channels each run pinned and anchored.
Anchored runs scroll upward eight rows, then select the middle painted code
marker. Each run appends `print(150)` through `print(157)`, pauses the Pilot
for 0.03 s between appends, closes the fence, and flushes/closes its channel.
The recorder adds no replacement delay.

| E2 flow | Observed result |
| --- | --- |
| Assistant, pinned | Existing code marker disappears in intermediate paints; follow remains pinned |
| Assistant, anchored | `print(126)` moves from row 17 to 23; scroll 16 becomes 10; state remains anchored |
| Reasoning, pinned | Existing code marker disappears in intermediate paints; follow remains pinned |
| Reasoning, anchored | `print(126)` moves from row 17 to 23; scroll 17 becomes 11; state remains anchored |

E3 uses E2's anchored assistant fixture without additional output. It runs
`capture_anchor` followed by `restore_anchor(mounted_cache=True, paint=False)`
three times. Scroll positions are 16 → 15 → 14 → 13. Source offsets move
109 → 98 → 87; the selected segment moves 9 → 8 → 7. This isolates drift
from replacement and streaming. Teardown closes the intentionally open fence.

E4 calls `resolve_anchor` with `line0\n` at source bytes [0,6) and `line1\n`
at [6,12), both from one source. `LogicalAnchor` has offset 6 and segment key
1. Width is 80. Current result is `(0, 0)`; TVV-2-AC1 requires `(1, 1)`.

E1–E4 outputs exist in this drafting session's tool results. The tables above
are retained summaries, not raw trace artifacts or a checked-in executable
harness. TVV-T1 must retain complete traces and the exact invocation before
using the probes as regression acceptance.

The source revision above has 20 pre-existing changed files during the
probes. The complete binary diff fingerprint before drafting was SHA-256
`8925bfac14ae790e221bf32e65a76fb2b9af9b6a71a8a2de9e8f002320ec4604`.
`window.py`, `anchor.py`, and `replay.py` were unchanged against HEAD.
`output_panel.py`, `services/transcript.py`, and other TUI files were changed.
Reproduce on the implementation baseline; do not attribute all symptoms to
those unrelated changes or claim evidence on a clean checkout.

| Criterion | Result | Revision/environment | Procedure and evidence | Missing check / next action |
| --- | --- | --- | --- | --- |
| TVV-1-AC1 | passed | Dirty working tree; renewed 646-pass scoped run | All 8 channel/size/effect revision cases pass within 40 frame cases; `tvv-verification/runtime-followup/SUMMARY.md` | Isolated `b87d5f20f8f` scope also passes; approval follow-up records evidence |
| TVV-1-AC2 | passed | Dirty working tree; renewed 646-pass scoped run | Fault cases, including failed location and omitted-source page assertions, pass; follow-up report | No claim of cancellation injection |
| TVV-1-AC3 | passed | Dirty working tree; renewed 646-pass scoped run | Region, pin, live-tool order, retirement retry, and reload checks pass; follow-up report | Other interaction pins retain existing owner coverage |
| TVV-2-AC1 | passed | Dirty working tree; renewed scoped run | Anchor file passes, including shared-boundary and endpoint cases | No new boundary change |
| TVV-2-AC2 | passed | Isolated `b87d5f20f8f`; renewed terminal procedure | Both 120-line growth cases, unchanged roundtrips, removal, and range/control cases pass; terminal anchored frames pass | Broader resize and delay findings remain under TVV-3-AC1 |
| TVV-2-AC3 | passed | Dirty working tree; renewed scoped run | Anchor/copy checks and replacement fallback assertions pass | Full default suite excluded by targeted TUI policy |
| TVV-3-AC1 | passed for current matrix | Captured `e53e999cce4` plus dirty patch | All 16 settings retain exact sources and stable mapped rows; 14 lag intervals have dispositions; current visual report | Historical upstream trigger remains unconfirmed; prior failing evidence is preserved |
| TVV-3-AC2 | passed | Captured runtime and final terminal harness patch | Four real terminal size/effect settings pass cell, source, rejoin, resize-receipt, readiness, and cleanup checks; current visual report | Original-size capture race is corrected in the harness; earlier captures remain diagnostic evidence |

Earlier session checks passed 130 order/identity tests and 102 archive
visibility/integration tests, with no skips. Those tests preceded this draft
and do not prove frame continuity. This spec-only task changes no runtime or
test file; no new production-suite baseline or verification run is claimed.

## Implementation handover and investigation findings

This section preserves the initial implementation handover before later
runtime fixes and fixture repair. Its failures, pending approvals, and
uncommitted state are historical; Current verification state owns progress.

The user authorizes implementation with `impl`, then requests `handover` on
2026-10-18. Runtime changes remain uncommitted. The single continuation
entry point is [the current handover](../.handoff/HANDOVER.md#tvv-implementation-handover--2026-10-18).
Its TVV section owns commands, results, blockers, and next actions. The original
review covers the two defined fixes. The continuation review covers diagnostic
work under TVV-3 for the unresolved acceptance findings. No additional runtime
fix is approved here. The diagnostic report separates confirmed local failure
mechanisms from the unconfirmed upstream context-loss trigger.

The initial baseline has 208 passed, 1 failed, and 16 opt-in benchmark skips.
The first final scoped run has 212 passed, 3 failed, and the same 16 skips.
Two new failures concern cache reuse and host rechecking; both pass focused
corrections. The third failure matches the baseline. A fresh third scoped
run has not run; its requested user approval remains unanswered.

The 17-case focused run after those corrections passes with no skips.
Fifteen anchor checks and two unchanged capture/restore cases also pass.
The expanded 120-line anchored-growth cases fail in both channels. The
assistant trace retains the marker's source range in the active view while
its row disappears. In `anchored-page-after/anchored-assistant.jsonl.gz`, the
first observed missing `print(93)` is frame 29 with revision 120 and loaded
source bytes 250–1220; the saved anchor has offset 930. This supports a
layout/anchor-restoration finding, not proven source loss or page eviction.
A trial restoration before retirement does not resolve the expanded cases;
that trial change is removed.

The four-flow after-fix matrix has 14 passed and 2 timeouts. A bounded task
probe records reconciliation waiting in `restore_anchor` while Textual
reports `NoActiveAppError` when composing code controls. The exact context
loss remains unconfirmed. The visible stack names `HistoricalEntry.compose`
and `Horizontal.__enter__`; do not claim a confirmed scheduler cause.

Follow-up investigation under TVV-T4, requiring review before execution:

- Identify each geometry change before the first missing anchored frame.
  Review synchronous layout and source-anchor restoration at replacement,
  range-spacer, ordering, and page-refill boundaries. Preserve user movement
  admitted during preparation and the existing follow-state owner.
  Keep `test_stream_growth_below_reader_keeps_source_row_each_paint` at
  120 starting lines in both channels. It must retain the source marker at
  its captured row through every paint, including pending page refill.
- Reproduce code mounting without an active Textual context. Review an
  explicit app context around archive subtree mounting in `_mount_ordered`.
  Add `test_archive_mount_retains_app_context_during_effect_projection`;
  code controls must compose and reconciliation must finish. Confirm the
  mechanism before approving this proposed fix. This investigation may add
  diagnostic probes after explicit implementation authorization. It must not
  change runtime mounting or restoration behavior. Record the confirmed owner,
  exact fix, and named assertions in this spec before requesting fix review.

The retained terminal probe finishes with exact synthetic source bytes,
`pinned` follow state, and scroll at the live edge after wheel input and
resize. Its intermediate anchored frames still fail acceptance. Artifacts
include terminal bytes, compositor frames, readiness, module/interpreter
metadata, and cleanup. Failed probe attempts remain separate. See
`tvv-verification/terminal-final/` and the current handover.

## Rollout and recovery

No deployment or durable-data migration is proposed. Implement the two fixes
as separately reviewable changes on the current branch. Before release, stop
if frame visibility, interaction ownership, source bytes, resource bounds,
or live-tool placement regress. Recover by reverting the specific runtime
change through the project's authorized Git workflow; retain archive data
and diagnostic traces. Never clear history to hide the symptom. Re-run
scoped checks and one readiness-verified PTY flow after recovery.

## Open decisions

This section preserves decisions before the runtime follow-up. Current
verification state and the execution table own remaining checks.

The geometry compensation and mounting-context boundary pass review at
pass 7 and receive implementation authorization. The user authorizes the candidate-page fix and one final pass; pass 8
findings are corrected, with no further review requested. The
original upstream context-loss trigger remains unconfirmed. The two unforced
context probes do not close that investigation. Runtime acceptance awaits the approved third scoped run; the user grants
that approval during this runtime continuation.

## Diagnostic continuation evidence

The user requests continuation after pass 5 and permits diagnostic artifact
reads beyond 25 files. The six bounded probes retain frames, geometry events,
results, sanitized process logs, and exact commands under
`tvv-verification/diagnostic-followup/`. The report owns observations,
provenance limits, and the rejected whole-scenario context control.

TVV-2-AC2 remains failed. TVV-3-AC1 and AC2 remain failed; this continuation
adds no passing runtime acceptance. The geometry and context proposals above
are unimplemented. Original boundary and replacement evidence remains evidence
for those unchanged components, not proof of the proposed runtime fixes.
The full suite, third scoped run, new automated regression tests, and PTY rerun
do not execute because this work changes only diagnostic tooling and tracking.

## Change control

Follow `docs/spec-template.md`, Change control. Keep requirements in their
owning TVV section and progress in the execution table above. A relevant
source change makes its probe evidence stale until reproduced. Planning,
review, and approval do not authorize implementation.

## Review record

The user requests a review loop on 2026-10-18. Review approval covers the
defined changes and investigation procedure; runtime acceptance requires
the separate evidence above. This review authorizes no additional runtime or
test implementation. The earlier `impl` authorization and its partial results
remain recorded in the implementation table.

| Pass | Findings | Disposition | Lines after fixes |
| --- | --- | --- | --- |
| 1 | 3 HIGH, 1 MEDIUM, 0 LOW | Fixed approval cycle, non-`ok` page preservation, retirement recovery ownership, and candidate-charge assertions. No findings rejected. | 475 |
| 2 | 0 HIGH, 1 MEDIUM, 0 LOW | Fixed baseline ordering: TVV-T1 records all four flows before either fix; TVV-T4 compares after-fix traces. No findings rejected. | 482 |
| 3 | 0 HIGH, 0 MEDIUM, 0 LOW | Fresh review finds no remaining issues. Set Status to APPROVED; Implementation and Acceptance retain their existing values. | 490 |
| 4 | 0 HIGH, 3 MEDIUM, 0 LOW | Fixed baseline completion evidence, bounded TVV-T2 completion, and historical verification wording. Clarified diagnostic-only follow-up approval. No findings rejected. | 571 |
| 5 | 0 HIGH, 0 MEDIUM, 0 LOW | Fresh review of the last fixes and shared contracts finds no issues. Set Status to APPROVED; implementation remains partial and acceptance remains failed. | 575 |
| 6 | 1 HIGH, 0 MEDIUM, 0 LOW | Require one batch scope for each geometry mutation, synchronous layout measurement, and compensation. Preserve the synchronous paint path in regression coverage. No findings rejected. | 680 |
| 7 | 0 HIGH, 0 MEDIUM, 0 LOW | Fresh review verifies the batch scope fix and shared contracts. Set Status to APPROVED; implementation remains partial and acceptance remains failed. | 692 |
| 8 | 1 HIGH, 0 MEDIUM, 0 LOW | Limit source-page safeguards to exact mapped old content. Add replacement assertions for fallback exemptions. The user requests this final pass; all findings are fixed, none rejected, and no further review runs. | 795 |

Historical pass-3 verification on 2026-10-18 uses the worktree based on
`3c315cb7b12`, with only this spec changed by the review. Existing runtime
edits remain outside this task. `git diff --check --` with this spec path
passes. A local Python document check confirms all five Markdown link
targets exist, all eight criteria have evidence rows, all five task rows are
unique, and the estimated test total matches the section totals. Runtime
baseline, focused tests, and final tests are skipped for this spec-only
change. At pass 3, PTY acceptance was unverified; the later implementation
records failed PTY acceptance above. Skill and memory updates are
skipped: this review adds no reusable facts outside the spec and its history.

### Continuation review verification

This snapshot records the earlier continuation, before the runtime follow-up.

The user requests `review-loop` on 2026-10-18 after the implementation
handover. Passes 4–8 are the continuation allowance; the count does not reset.
Runtime edits and third scoped-suite approval remain outside this review.
Pass 4 has three MEDIUM findings, compared with one in pass 2. Under the
review trend rule, subsequent passes cover the last fix diff and shared
contracts; stop after a pass with no HIGH or MEDIUM findings and fix LOW
findings without another pass. No finding is rejected.

Pass 5 closes the continuation at zero issues. Static verification on the
`dev` worktree based on `14aa2214873` confirms six local Markdown link
targets, eight criterion evidence rows, five unique tasks, and retained partial
implementation with failed acceptance. `git diff --check --` with this spec
path passes. Runtime baseline, focused tests, final tests, and PTY runs are
skipped for this spec-only task. No third scoped run executes. No formatter
runs because this edit changes Markdown only and uses the existing format.
Skill and memory updates are skipped: the spec owns the unresolved findings,
and this review adds no reusable fact outside the spec and Git history.
Handover and memory mirrors remain unchanged because spec-only review permits
edits only to this spec, resulting children, and their tracking plans.


### Diagnostic continuation checkpoint

This snapshot precedes runtime authorization and the later scoped runs.

After pass 5, the user requests `continue`. The approved investigation runs
six bounded probes without changing runtime source. TVV-2 geometry and
TVV-3 mounting-context requirements change, so Status returns to DRAFT.
Pass 6 finds one HIGH issue: synchronous layout measurement can paint before
compensation. The geometry proposal now requires one batch scope around each
mutation, measurement, and compensation. Fresh pass 7 verifies this fix and
the shared contracts with zero issues. Status returns to APPROVED.
The upstream context-loss trigger remains unconfirmed; third scoped-run
approval remains pending. The diagnostic report owns commands, results,
source-provenance limits, skipped checks, and next actions.

Passes 6–7 use fresh reviewers after the user's `converging? continue`
request on 2026-10-18. Static checks on `dev`, based on `71e05c87144`,
confirm seven local links, eight criterion evidence rows, five unique task
IDs, and the unchanged 34-case estimate. Scoped `git diff --check` passes.
Runtime baseline, single-test, scoped-suite, and PTY checks are skipped for
this spec-only review. No third scoped run executes. Runtime edits remain
unchanged and uncommitted. Skill, project-memory, feedback, role, and reference
updates are skipped: this review records no lasting fact outside tracked
owners and history. Spec-only scope keeps handover and memory mirrors unchanged.

### Authorized runtime follow-up — 2026-10-18

This sequence records implementation and verification before fixture repair.
Its pending approvals and failures are historical.

The user authorizes the pass-7 runtime fixes and separately approves the
third scoped run. TVV-T4 owns implementation and focused verification;
TVV-T5 owns scoped and PTY acceptance. These tasks retain their dependencies
and criterion owners. The original upstream context-loss trigger stays open.

Success requires the two 120-line anchored-growth cases and the four new
removal/range-control cases to retain the marker row at every paint. The
forced mount-only case must compose controls, complete within 12 seconds,
and release its resources. Existing source, pin, resource, and placement
contracts remain in force. The baseline runs before runtime edits. Run each
new regression alone between baseline and the approved third scoped run.
The full default suite is excluded by the project's targeted TUI policy.

Baseline and focused logs initially use `/tmp/tvv-runtime-followup/`;
retain sanitized evidence under `tvv-verification/runtime-followup/` before
completion. Scoped acceptance uses the saved seven-file command plus the
frame regressions and the spec's placement, controls, scroll, and invariant
checks. Preserve baseline failures and benchmark skips. No dependency,
deployment, or persistent-data change is proposed; Rollout and recovery
above applies. Runtime changes make geometry and context diagnostic traces
historical evidence; unchanged component results retain their stated limits.

The authorized boundary fixes now compile. Before runtime changes, both
anchored-growth cases fail; all five new removal/range/context cases fail.
After batched layout-cache invalidation and app-context mounting, both
removal cases, both range/control cases, and the context-free mount pass.
The context test checks archive-owned reservations on close, rather than
live-shell resource totals. Assistant growth still fails when a replacement
page omits source byte 930. A bounded probe confirms segments 0–92 and source
end 930 at revision 121. The unreviewed proposal above returns Status to DRAFT;
these observations do not authorize that additional runtime change. The
third scoped run is approved and remains available for verification.

The user authorizes the candidate-page fix and one final review pass. Pass 8
finds one HIGH exemption conflict. The scope now requires exact mapped old
content before enabling locator selection or candidate rejection. Source-free,
source-end, and legacy fallbacks retain their existing owners. No finding is
rejected and no further review pass runs. All reported findings are fixed;
this correction has no subsequent fresh review. Implementation is authorized;
runtime acceptance remains evidence-based and incomplete.

The candidate-page implementation now locates the captured source segment
before reading. `_contains_source_anchor` uses the existing source-map owner
for exact-old-content eligibility and candidate validation. Five focused
page/fallback/fault cases have four passes on their first run and one fixture
failure: the forced locator case leaves the pane pinned. The corrected
anchored fixture passes alone. Both 120-line growth cases pass. The real
terminal procedure passes its new assertions for every anchored-growth paint,
exact source bytes, pinned rejoin, resize, and cleanup.

The approved third scoped run starts once on the final runtime and test
sources, with 13 test files and 662 collected cases. Its compressed console
log is `tvv-verification/runtime-followup/scoped-third.log.gz`. No runtime or
test file changes during that run. The full default suite stays excluded
under the targeted TUI policy; no formatter or dependency change is needed.

### Runtime verification stopping point

This snapshot precedes fixture repair and commit `b87d5f20f8f`.
The current scoped result supersedes its failures and uncommitted state.

The third scoped run finishes with 643 passed, 3 failed, and 16 opt-in
benchmark skips. All 40 frame-continuity cases pass, including the 16
investigation settings. `test_ilex_2_no_untagged_swallows` passes alone after
three comments document existing full redacted traceback logging. No runtime
behavior changes after the scoped run; the scoped result remains 643/3/16.

Two scroll tests still fail before archive projection: startup preflight
logs a redacted `ValueError`, then streaming output is dropped before capture.
Their unchanged baseline is unverified because their file is outside the
25 files already read. Do not label them proven pre-existing failures. No
fourth suite runs. The full default suite remains excluded by TUI policy.

The [runtime report](tvv-verification/runtime-followup/SUMMARY.md) owns exact
commands, results, retained logs, terminal assertions, source-hash limits, and
next actions. The read limit also leaves complete investigation-trace review
and a publication scan of terminal payloads unverified. Runtime changes remain
uncommitted with earlier TVV prerequisites; their remaining ownership diffs
cannot be read within the limit. Keep Status APPROVED, Implementation partial,
and Acceptance failed. No deployment, dependency change, or push runs.

The canonical TUI skill and current handover record these results. Memory,
feedback, role, reference, and index writes are skipped: tracked owners contain
the facts and existing index targets remain valid. No new review pass runs.

## Scroll fixture repair continuation — 2026-10-18

The user requests repair of the remaining failures and a runtime commit.
TVV-T5 now includes a renewed scoped run after focused fixture verification.
The two failing streaming tests reproduce before this edit in
`/tmp/tvv-scroll-before.log` (2 failed). Their bare mock CLI cannot return
the archive database and session required by startup preflight.

Under TVV-T5, use the shared rollout app and store helpers for these two
tests, wait for archive readiness, and retain the follow assertions.
Verify each changed test alone, then run the recorded 13-file scope once.
Expected result: both tests pass, no scoped failures, and benchmark skips
remain explicit. Review and commit the TVV runtime diff and fixture repair;
exclude independent archive-mode removal and stream-effect harness changes.
Full trace review and the original context-loss trigger remain unverified.
No deployment or durable data migration occurs; Git can revert this change.

The fixture repair is complete. Both changed tests pass alone; the renewed
13-file scope reports 646 passed, 16 skipped, and no failures in 177.78 seconds.
The opt-in performance benchmarks and full default suite do not run.
[Current evidence](tvv-verification/runtime-followup/SUMMARY.md) records the
commands, environment, logs, and commit boundary. TVV-T4 and TVV-T5 remain
in-progress because full trace review is unverified. The upstream context-loss
trigger remains unknown. Staged syntax, whitespace, publication, and skill-link
checks pass. No production source changes occur after the scoped run.

## Post-commit review continuation — 2026-10-18

The user requests `review-loop` after commit `b87d5f20f8f`. This request
permits at most five further passes, numbered 9–13; prior counts stay intact.
The review changes only this spec. Runtime code, tests, and retained evidence
remain unchanged. Current verification state owns the commit boundary and
remaining runtime checks; spec approval does not close those checks.

| Pass | Findings | Disposition | Lines after fixes |
| --- | --- | --- | --- |
| 9 | 0 HIGH, 1 MEDIUM, 0 LOW | Corrected current progress and commit provenance; labelled superseded handover and verification snapshots. No findings rejected. | 915 |

The user requests stopping after the fix and confirms `no next pass`.
Pass 9 fixes receive no further independent review. Status stays APPROVED;
implementation and acceptance stay partial. The review changes no behavior.
Static checks verify local Markdown targets, eight criterion rows, five
unique execution tasks, and scoped whitespace. Runtime baseline, focused,
and final tests are skipped for this documentation-only change.
Skill and memory updates are skipped: this correction adds no reusable fact
outside the spec and Git history. Spec-only scope preserves memory mirrors.

## Implementation verification continuation — 2026-10-18

The user requests implementation after approval `dbe03c28451`. Runtime
changes already exist in `b87d5f20f8f`; this continuation verifies that
revision without the independent working-tree edits. TVV-T4 owns trace
dispositions and pinned-lag analysis. TVV-T5 owns the same 13-file scoped
check in a temporary archive snapshot of the implementation commit.
Expected results remain the criterion table above. No new review pass runs.
The user permits reads beyond 25 files for TVV evidence and verification code.
The [follow-up report](tvv-verification/approval-followup/SUMMARY.md) records
645 passed, 16 benchmark skips, passing PTY replay, and failing visual
acceptance. Both delay traces reproduce blank code frames on the isolated
commit. No runtime or test files change. No suite rerun is required for this
evidence-only continuation.

### TVV-3 remaining-work index — unapproved

The [remaining-issues index](2026-10-18-tvv-remaining-issues-index.md) links
five DRAFT children and their implementation order. It replaces this section's
repair proposal table; the children now own those proposed changes.

| Previous finding or gap | Continuation owner |
| --- | --- |
| Pinned geometry, blank delay frames, and finalization gap | [TVF pinned follow](2026-10-18-tvv-pinned-follow-spec.md) |
| Missing keyboard focus and unverified PageUp/End delivery | [TVI headless input](2026-10-18-tvv-headless-input-spec.md) |
| Mislabeled pinned resize and unresolved anchored blank frames | [TVR resize diagnosis](2026-10-18-tvv-resize-diagnosis-spec.md) |
| Exact isolated-baseline invocation, immutable origin, and timeouts | [TVP provenance](2026-10-18-tvv-baseline-provenance-spec.md) |
| Original natural context-loss trigger | [TVC context diagnosis](2026-10-18-tvv-context-trigger-spec.md) |

This spec retains shared TVV-1/TVV-2 contracts, TVV-3 recording and overall
acceptance, and all historical review evidence. Child execution tables own
bounded continuation work; parent TVV-T1/T4 consume those results, and TVV-T5
owns integration. No requirement or finding is discarded. The split resolves
no cause, grants no review passes, and authorizes no implementation.

## Repair review continuation — 2026-10-18

The user requests `review-fix loop` after `bfb90b434d2`. This continuation
permits five further passes, numbered 10–14; previous counts remain intact.
Fresh reviewers return findings only. This work changes only the spec.
The user then requests `last pass, stop after fixes`; pass 11 is the final
pass. No further review runs.

The resize cause and exact repair remain unresolved and block approval.
Baseline provenance and headless input delivery remain evidence gaps; the
original upstream context-loss trigger remains unconfirmed. A review without
new wording findings cannot remove these blockers or prove runtime acceptance.
The repair stays DRAFT until its resize behavior has a concrete reviewed fix.
The existing TVV-T1, TVV-T4, and TVV-T5 rows own the remaining work.

| Pass | Findings | Disposition | Lines after fixes |
| --- | --- | --- | --- |
| 10 | 0 HIGH, 1 MEDIUM, 0 LOW | Fixed the pinned-delay assertion to preserve only source rows within the expected viewport. Kept finalization coverage and validated follow checks. No findings rejected. Resize approval blocker remains. | 977 |
| 11 | 0 HIGH, 0 MEDIUM, 0 LOW | Fresh review verifies the fix and shared contracts. Corrected sentence boundaries and wrapping during final checks. No findings rejected. DRAFT, partial implementation, and failed acceptance remain. Stop at the user's request. | 986 |

The finding concerns one assertion in the coupled viewport scope. Scope and
coupling do not require a split; splitting cannot resolve the resize cause.
Runtime baseline, focused, and final tests are skipped for spec-only edits.
Skill and memory updates are skipped: the spec and Git history own these
findings; this review adds no runtime API or fact absent from those owners.
No concept, runtime code, test, dependency, or exception handler changes.

Static verification checks local Markdown targets, eight criterion rows, five
unique execution tasks, and scoped whitespace. All checks pass. These checks
verify document structure only; prior runtime failures and gaps remain open.

## Remaining-issue drafting — 2026-10-18

The user requests another set of specs for the remaining issues. The five
DRAFT children linked above separate independent evidence, fixture, and
runtime diagnosis/repair scopes. The split preserves every open finding and
the shared contracts here. Previous review counts remain intact; no new
review, runtime edit, test run, concept change, or push runs.

The child criteria remain unverified. This spec stays DRAFT with partial
implementation and failed acceptance. The resize cause and exact runtime
repair still block approval; the split does not resolve either one.

## TVV-T1 reconstructed before-fix baseline — 2026-10-18

The user requests `finish tvv1` after TVP-T3 completes. TVV-T1 remains the
execution owner; this section records its bounded continuation. Run a new
reconstruction with runtime commit `14aa221487335fa163130c6e1d092907329c3535`
and the unchanged frame harness from `b87d5f20f8faef813f1ac797de659929bc005fce`.
The runtime precedes both TVV fixes. The harness is later instrumentation;
this reconstruction does not recover or relabel the original dirty baseline.

The continuation starts with TVV-T1 in-progress. Before execution, retain the
exact command, environment, source identities, and harness patch in a separate evidence directory. Run the
16 four-flow cases and the 12 revision, growth, and unchanged-anchor cases.
Expected results include reproducible pre-fix failures, retained painted
frames, and explicit timeout dispositions. Check source hashes after execution.
Compare the failure assertions with the retained repaired-run results; do not
claim passing runtime acceptance from a failing diagnostic baseline.

The evidence target is `tvv-verification/remaining/provenance/pre-fix-14aa221/`.
The manifest is retained before the bounded selection starts.
The streaming concept I-1 archive path and output-history-B Owners and behavior
remain the shared owners. No runtime, concept, or historical artifact changes.
Full-suite and terminal checks are excluded from this baseline scope; TVV-T5
owns overall integration acceptance. No deployment or durable application-data
change requires rollout or recovery.

The reconstruction completes baseline collection with 28 recorded outcomes:
15 passed and 13 failed, zero skips, and one 12-second scenario-watchdog abort.
No runner timeout occurs. All 16 investigation cases have traces and explicit
completion or failure dispositions. All eight revision assertions and both
unchanged-anchor assertions fail before the fixes. Both growth cases fail
the required located-read assertion before reaching painted-row checks.
The five owner/harness hashes match after execution. The
[report](tvv-verification/remaining/provenance/pre-fix-14aa221/SUMMARY.md)
owns the bounded result and limits. TVV-T1 completes; runtime acceptance,
historical dirty-baseline provenance, and overall integration remain separate.
No runtime or test edit, full-suite run, new terminal replay, or push occurs.

## Resize tracing and current visual acceptance — 2026-10-18

The user explicitly requests implementation of resize tracing and visual
acceptance. [The current report](tvv-verification/remaining/visual-acceptance/SUMMARY.md)
records the final 669 passes, 16 benchmark skips, 16 flow/settings dispositions,
and four terminal settings. Its machine-readable report exits 0 for retained
current evidence and exits 1 when a terminal source marker is removed.

TVV-T3 and TVV-T4 are complete for their bounded current behavior. TVV-T5
retains TVR-AC3's historical causal gate. The 12-second scenario watchdog is
unchanged. Production runtime and the frame recorder stay unchanged after
the integration run. The final terminal harness has its own renewed manifests
and checks. Unrelated working-tree changes remain outside this task's commit.
