# Transcript geometry — saved size hints and stable scrolling

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-20
**Branch base:** `dev`
**Source revision:** `eff10328413`
**Concept owners:** `docs/output-history-b.md`, Owners and behavior;
`docs/output-history-c.md`, Contract owners;
`docs/streaming-concept.md`, I-4;
`docs/motion-concept.md`, M-3 and M-9 (DRAFT).
**Addresses:** TG-1 reusable geometry; TG-2 range estimates and scroll jumps.
**Test files:** proposed `tests/tui/test_transcript_geometry.py`; existing
`tests/tui/test_transcript_anchor.py` and `test_transcript_frame_continuity.py`.
**Estimated tests:** 28 functional cases and a four-setting PTY check.

## Summary

Save measured row counts so resumed history can reuse known sizes without
loading its complete body. Use indexed range totals for unloaded output.
Apply new measurements while keeping the reader on the same source row.

## Scope and owners

The [series index](2026-10-20-session-presentation-index.md) owns execution.
The [rendering child](2026-10-20-session-rendering-spec.md) defines the tree
whose geometry this child measures. Complete that contract before collecting
new reusable measurements.

| Owner | Responsibility |
| --- | --- |
| `agent/transcript_index.py`, through `SessionDB` | Disposable geometry tables, selected-order range totals, bounded maintenance |
| `transcript/store.py` | Typed, bounded geometry reads and writes; no separate SQL owner |
| `transcript/policy.py` | New cache budgets and geometry-profile version |
| `transcript/replay.py` | Measure composed body/header rows through existing row-offset and layout owners |
| `transcript/window.py` | Spacer ranges, provisional estimates, correction transaction, and current request guard |
| `transcript/anchor.py` | Source-byte anchors and canonical wrapping; hints never replace source identity |

The query-scaling spec retains selected-order indexing and latency gates.
The viewport-visibility spec retains replacement and paint continuity.
Streaming I-4 supplies the existing virtual-size correctness rule; its
current enforcement covers legacy prose logs, not every archive spacer.
Motion M-9 is a DRAFT requirement, not evidence of current compliance.

This change introduces shared geometry identity, measurement provenance,
and cache lifecycle across storage and UI. Recommend a transcript-geometry
concept with those boundaries and invariants, or an approved equivalent
amendment to output history B. Required shared decisions are profile
identity, source authority, chrome accounting, and correction ownership.
This draft makes those proposals explicit and creates no concept file.

## TG-1 — Persist disposable geometry hints

### Problem

`agent/transcript_index.py:47–54` already stores `ui_revision_geometry` with
logical row and segment counts. Those counts do not include current-width
wrapping, headers, margins, controls, or collapsed presentation.
`replay.py:153–161` computes wrapped row offsets per mounted segment.
`window.py:1524–1531` keeps measured heights only in `height_pages`.
Reopening the application loses those measured heights.

### Fix

Keep source, projections, revisions, receipts, and copy endpoints unchanged.
Add disposable geometry hints beside the archive index. Hints describe
geometry only; never persist Textual objects, Rich renderables, terminal
frames, message text, credentials, or absolute screen coordinates.

Use `transcript/geometry.py::GeometryProfile` as the shared profile owner. Its
canonical representation uses `policy.canonical_json` and contains:

- Effective content width in terminal cells, after actual gutter, border,
  padding, and scrollbar allocation.
- Explicit geometry format/renderer version. Bump it when wrapping,
  structural CSS, control layout, spacing, or cell-width behavior changes.
- Effective presentation variant: projection kind, resolved density,
  collapse state, accessibility labels, and geometry-affecting style inputs.

Resolve the variant through existing owners. Do not duplicate the density
resolver or PHASE × KIND × DENSITY definitions. Color-only theme changes
reuse geometry; geometry-affecting skin changes change the profile. Keying
only by theme name, terminal width, or Textual version is insufficient.
Use SHA-256 over that canonical representation for the fixed profile key.
The hash identifies geometry inputs, not archive content or permissions.

Each hint identifies source session, entry, selected revision, segment
position or structural-header slot, and geometry profile. Store measured
row count and whether the measurement covers the complete slot. Zero rows
is valid for hidden content. Record partial body pages by their exact segment
positions; never label a partial height as a complete entry height.
Record only committed, settled geometry from an eligible mounted layout.
An active revision can contribute only immutable committed segments.

Lookup uses the selected archive token and revision cutoff. An old inherited
revision must not use a newer hint. Distinct sources remain distinct even
when entry IDs match. Measurement writes affect cache metadata only; they
do not change archive operation order, source revisions, capture ownership,
or stored user overrides. View-local collapse variants stay cache variants.

Use these proposed defaults, defined only in `TranscriptPolicy` when
implemented: `geometry_hint_records=8192` globally per database,
`geometry_hint_profiles_per_entry=4`, `geometry_range_profiles_per_session=4`,
and `geometry_profile_bytes=512`.
Count every retained segment/header record against the global record cap.
Keep the most recently used profiles and records; replace older cache data
in bounded batches. Reuse existing page and metadata limits for each batch.
Policy validation rejects nonpositive caps and oversized profiles. These are
row/record limits, not a claim that SQLite file bytes shrink after eviction.

Read and write through the existing database synchronization owner on a
worker. Batch writes at existing reconcile/publication boundaries; add no
per-row commit, startup scan, extra frame timer, or full-history pre-layout.
Reserve decoded hints and pending worker results through the resident ledger.
On a mismatch, absent hint, corrupt row, unsupported cache version, or cache
write failure, use bounded estimates and keep browsing. Unexpected failures
log tracebacks once per failing operation. Never report archive source loss
or pause producer admission because an optional hint cannot be saved.

| Hint state | Use |
| --- | --- |
| Exact identity and complete measured slot | Reuse row count without reading source or projection body |
| Exact segment, partial entry | Reuse that segment only; estimate unloaded segments |
| Different revision, width, variant, or geometry version | Cache miss; preserve source and estimate |
| Corrupt or out-of-budget hint | Ignore the row and schedule bounded cleanup |
| Cold archive with no hints | Show the bounded page; measure only loaded content |
| Optional cache writes refused | Keep readable archive browsing; skip optional writes |

### Acceptance criteria

**TG-AC1:** Seed identical synthetic archives with 100 and 10,000 entries,
warm the latest viewport, close, and resume in a new process at the same
profile. Through the real resume path, read only the requested descriptor
and geometry pages. Exact hint hits invoke no body reads or wrapping for
unmounted entries. Compare query traces and measured heights with a fully
laid-out test oracle outside the timed path. Any stale hit, complete-history
read, or height mismatch fails. Record per-phase work counts and source hashes.

**TG-AC2:** With saved hints, change revision, width, collapse, density,
accessibility mode, and geometry version separately. Resume, evict, and
reopen through the service. Every changed geometry input misses; color-only
changes reuse valid hints. Corrupt data, inherited cutoffs, cache failure,
and eviction preserve archive bytes and existing policy bounds. Any stale
reuse, source mutation, unbounded retained records, or failed browsing fails.
Verify storage tests, mounted cases, and recorded ledger/database counts.

### Tests (14 cases)

- `test_resume_reuses_exact_hints_without_unmounted_body_reads` — two archive
  sizes; warmed history does not trigger full body measurement.
- `test_geometry_profile_rejects_stale_inputs` — six independent changes:
  revision, width, collapse, density, accessibility, and geometry version.
- `test_color_only_theme_change_reuses_geometry` — colors do not invalidate
  row counts when structural style inputs match.
- `test_partial_geometry_never_claims_complete_entry_height` — long bodies
  keep exact coverage and estimate only missing segments.
- `test_inherited_geometry_uses_selected_revision_cutoff` — parent updates
  cannot change the child's frozen presentation height.
- `test_corrupt_geometry_is_disposable_without_source_mutation` — ignore
  bad hints while source, receipts, and copy remain unchanged.
- `test_geometry_caps_evict_records_and_profiles_in_bounded_batches` — both
  caps remain enforced without a whole-table cleanup transaction.
- `test_optional_geometry_failure_keeps_archive_browsing_usable` — cache
  errors cannot become storage-admission failures.

## TG-2 — Use range geometry without moving the reader

### Problem

`window.py:1577–1589` multiplies the number of unloaded entries by the
session-wide average logical rows. Mixed long reasoning, short prose,
controls, and wrapped code differ greatly from that average.
`RangeSpacer.set_range` at `window.py:39–44` changes scrollable height when
those estimates change. Existing source compensation needs new coverage
for saved geometry corrections, not only final settled positions.
The series index records a diagnostic 17-row unchanged-page scroll change;
its exact causal path remains unverified.

### Fix

Expose typed range-geometry queries beside selected-order navigation.
Maintain totals in bounded selected-order blocks under the current index
generation, with a top-level total and block summaries. A measured hint
updates its slot, affected block, and total; it must not scan all entries.
Range reads combine complete block totals and at most two bounded edge
blocks. Each block holds at most `TranscriptPolicy.page_entries` slots.
When a body hint is absent, use that slot's stored logical row count without
inventing wrapping; replace only measured segment contributions on partial
hits. Header and spacing estimates come from the rendering variant's
structural slots, with no body read. Empty hidden slots contribute zero.
Do not issue an unindexed
`SUM` across the complete archive during resume, scroll, or every hint write.

Track measured and estimated coverage separately. Report an internal range
result with rows, coverage counts, profile, selected-order generation, and
read token. A result becomes stale on any input mismatch. The scrollbar is
an estimate while unloaded slots remain unmeasured; do not claim exact
whole-history geometry for an unseen width. No visible precision indicator
is required for this repair.

Create base block summaries through the index owner's bounded preparation
and receipt-update transactions. For an existing index without summaries,
prepare one descriptor page per worker transaction and keep current browsing
available. Until a requested range is prepared, return explicit incomplete
coverage and use the existing aggregate estimate for that range only.
Prepare requested and adjacent ranges before unrelated ranges. Enforce the
`geometry_range_profiles_per_session` cap, and clean retired generations
through the existing bounded index cleanup owner. Never prepare every profile
or scan all history before the first viewport appears.

Count every body row and structural row once. Root reasoning headers belong
to their root slot even when a continued region displays that header away
from its body. Transfer the header allocation from the unloaded spacer to
the mounted region in the same correction transaction. Do not add its rows
again for each loaded child or each page. Count spacing at its owning
boundary; an independently cached entry must not retain a stale neighbor gap.

Apply spacer totals, mounted rows, and measured corrections in one existing
geometry transaction. Capture the displayed source anchor before the change;
restore it after fresh geometry and before an eligible paint. Retain user
scroll deltas received after capture. An unchanged page must be idempotent:
no new measured input means no change to scroll offset, total height, or
displayed source. Reuse the current request and follow-generation guards.

For a reading pane, geometry correction must keep the same source-byte
position at the same viewport row. For a pinned pane, follow the live edge
under the existing follow contract. Geometry work must not change follow
state, steal focus, or turn an old seek into the current request.
If exact mapping is unavailable, use the existing same-entry header fallback
and record that fallback in evidence rather than inventing a byte position.

While a scrollbar thumb drag is active, freeze its mapping from pointer
fraction to the current range estimate. Queue measurement corrections until
release, then resolve the latest drag destination under the new geometry in
one guarded transaction. Release without moving the thumb keeps the current
source anchor. Wheel and keyboard movement continue through the existing
source/navigation path; geometry correction alone must not queue another
user navigation request. Resizing cancels the old width profile and starts
a new guarded correction without replaying a stale drag destination.

### Acceptance criteria

**TG-AC3:** Resume synthetic mixed history containing short rows, long wrapped
reasoning, fallback, code, and a multi-page body. Scroll through real wheel,
keyboard, and scrollbar events while delayed hints and body pages arrive.
At 80×24 and 160×48, compare every eligible painted frame's source identity
and viewport row against the anchor plus accepted user movement. Require
zero unexplained source-row movement; repeated unchanged reconciliation
preserves both scroll offset and total height exactly. One violation fails.
Record frame cells, source offsets, corrections, and event order in mounted
and PTY evidence.

**TG-AC4:** With hint writes delayed, drag the scrollbar, resize, switch
sessions, cancel a seek, and append output while reading and pinned. The
last valid destination wins, a stationary drag preserves source, stale
geometry cannot publish, and pinned follow remains at the live edge.
Cache-free startup remains usable and required query-scaling and paint-gap
gates retain their existing thresholds. Any focus loss, follow-state change
caused by hints, stale publication, or policy/gate regression fails. Verify
the named functional cases, existing owner checks, and the PTY matrix.

### Tests (14 cases)

- `test_indexed_range_geometry_matches_mixed_height_oracle` — warmed and
  cold profiles; range sums match measured/estimated slot accounting.
- `test_hint_updates_touch_one_range_block_and_total` — work stays bounded
  when session length grows.
- `test_reconcile_keeps_source_and_extent_on_unchanged_reasoning_page`
  — two widths; repeated reconciliation is idempotent.
- `test_delayed_geometry_preserves_every_painted_source_row` — wheel and
  keyboard variants; no transient jump after correction.
- `test_reasoning_header_geometry_is_counted_once_across_pages` — continued
  shells transfer, rather than duplicate, their header allocation.
- `test_scrollbar_drag_uses_frozen_mapping_until_release` — moving and
  stationary variants; geometry cannot chase the pointer.
- `test_resize_discards_old_profile_and_drag_destination` — width changes
  invalidate the old result without moving to an obsolete target.
- `test_new_session_rejects_late_geometry_publication` — held old workers
  cannot change the new session's viewport.
- `test_geometry_corrections_preserve_reading_and_pinned_follow` — reading
  and pinned variants preserve their existing navigation contract.

## Implementation order

Execution lives in the [series index](2026-10-20-session-presentation-index.md#implementation-order),
SPR-T3, SPR-T4, and SPR-T6. Storage and UI changes have separate stopping
points and recovery checks.

## Verification evidence

All acceptance remains unverified. The existing index and memory cache are
source facts; they do not prove persisted-hint reuse or stable correction.

| Criterion | Result | Revision and environment | Procedure and evidence | Missing check |
| --- | --- | --- | --- | --- |
| TG-AC1 | unverified | Not implemented | New-process warm resume; query and wrap counts | Persistent hint implementation |
| TG-AC2 | unverified | Not implemented | Invalidation, bounds, corruption, cutoff, and source equality | Storage and mounted checks |
| TG-AC3 | unverified | Not implemented | Every painted source row; raw diagnostic failure in index | Causal reproduction and correction proof |
| TG-AC4 | unverified | Not implemented | Drag, resize, cancellation, follow, and owner gates | PTY matrix and scoped performance checks |

Use Linux with recorded Python, Textual, SQLite, terminal type, geometry
profile, source hashes, and dirty-tree state. Run serial owner tests through
the canonical wrapper with existing resource limits. The PTY matrix uses
both terminal sizes and effects off/on; preserve actual terminal cells and
input order. Store synthetic data and sanitized evidence under
`specs/session-presentation-verification/geometry/`. Full-history layout is
permitted only in the independent test oracle, outside timed production work.

## Rollout and recovery

The new tables and summaries are rebuildable cache data. Schema creation
must be additive and bounded; no archive source migration runs at launch.
Older databases work without hints. Unknown cache versions miss safely.
An optional cache-write failure preserves an already readable archive and
skips hint writes. This adds no general read-only session mode. Deleting
hint data resets estimates without changing source.

On corruption or resource regression, stop accepting new hint writes and
use existing estimates. Revert the UI integration independently from cache
storage. Do not drop source tables or run automatic `VACUUM`. Verify row
caps, cache misses, range-query plans, source equality, and normal resume
before rollout acceptance.

## Open decisions

The geometry-profile fields, cache budgets, block summaries, and drag behavior
above are proposed defaults for review. Shared geometry ownership needs the
recommended concept or approved reference amendment before implementation.
The original scroll race still needs causal evidence; the saved hints are
not assumed to fix it. No unresolved numerical performance threshold is
introduced; existing owner gates remain authoritative.

## Change control

Follow the spec workflow. After approval, changed geometry identity or
accounting returns this child to DRAFT, bumps the proposed cache format when
required, and invalidates affected evidence. Approval does not authorize code.
