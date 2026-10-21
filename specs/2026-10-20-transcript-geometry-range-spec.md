# Transcript geometry — slot estimates and stable range corrections

**Status:** APPROVED
**Implementation:** partial
**Acceptance:** failed
**Date:** 2026-10-20
**Branch base:** `dev`
**Source revision:** `eff10328413`
**Concept owners:** `docs/output-history-b.md`, Owners and behavior;
`docs/streaming-concept.md`, I-4;
`docs/motion-concept.md`, M-3 and M-9 (DRAFT).
**Addresses:** TG-2 slot estimates, range corrections, and scroll jumps.
**Test file:** `tests/tui/test_transcript_geometry.py`, class
`TestRangeCorrection`.
**Estimated tests:** 23 planned functional cases, two implementation
regressions, and the index's PTY check.

## Summary

Keep per-window estimates for every entry slot, built from descriptor pages
and stored hints. Use them for spacer totals and scrollbar mapping. Apply
estimate changes while keeping the reader on the same source row.

## Scope and owners

The [geometry index](2026-10-20-transcript-geometry-spec.md) owns the shared
decisions, stopping points, evidence environment, and review record. The
[hints child](2026-10-20-transcript-geometry-hints-spec.md) owns the items
that the index's Children table lists.

| Owner | Responsibility |
| --- | --- |
| New `transcript/geometry.py` | New slot-table type |
| `transcript/window.py::TranscriptWindowController` | Slot table, preparation worker, spacer totals, correction, drag state, and request guards |
| `transcript/anchor.py` | Source-byte anchors and canonical wrapping; hints never replace source identity |

`ReasoningRegions` (`transcript/regions.py`) is an SPR-T2 symbol from the
[regions child](2026-10-20-session-rendering-regions-spec.md); it does not
exist at the source revision.

## Terms

- **Entry slot:** one position in the selected order, identified by its
  view sequence. Its lookup key adds the source entry and selected revision.
- **Block:** a fixed run of `TranscriptPolicy.page_entries` entry slots.
  Block index `b` holds view sequences `b × page_entries + 1` through
  `(b + 1) × page_entries`.
- **Slot table:** the window's in-memory applied estimate for every entry
  slot, grouped in blocks. Spacer totals and `_spacer_target` read only
  applied values.
- **Geometry input:** a pending change to the slot table. Only the pass-end
  block applies pending inputs.
- **Read-token generation:** the generation element of the tuple that
  `transcript_read_token` returns.

## TG-2 — Estimate unloaded ranges without moving the reader

### Problem

`window.py:1577–1589` multiplies the unloaded entry count by the
session-wide average logical rows (`window.py:1580`). Mixed long reasoning,
short prose, controls, and wrapped code differ greatly from that average.
`RangeSpacer.set_range` at `window.py:39–44` changes scrollable height when
those estimates change. `_spacer_target` maps a spacer position linearly to
an entry sequence. Existing source compensation needs coverage for estimate
corrections, not only final settled positions. The series index's
diagnostic evidence records an unchanged-page scroll change; its causal
path remains unverified.

### Fix

The slot table replaces `height_pages`. Its pending-input and block charges
stay in `height_reservations`, so the frame-continuity close test keeps
checking their release. Range totals count only entry view heights.
`RangeSpacer.set_range` keeps its one-row floor for a nonempty range.

#### Slot estimates

A slot's lookup key is the hints child's hint key: its source entry,
selected revision, current profile key, and collapse value. The collapse
value uses the expression at `window.py:1389`: the window's local choice,
else the stored override. For a reasoning child, that is its own value.

Preparation resolves each distinct reasoning root of a block once through
`TranscriptStore.lookup_entry`, with the inputs and root rejection rule that
the regions child's SR-1 owns. `ReasoningRegions.effective` gives the root's
collapse value. When no valid root resolves, the child uses its own value.

Each prepared, stale, or held block stores, per slot, the root key, the slot's
logical rows, and the hint pair for its lookup key. Estimates are always
computed from these stored values. A stale block keeps computing from them
until a new preparation replaces them; measurements and root collapse
changes update them at application. The first matching row wins:

| State | Slot estimate |
| --- | --- |
| Child of a collapsed root region, in a prepared, stale, or held block | 0 |
| Block unprepared or refused | The table's `average_rows` |
| Slot with no stored values, such as a new append slot in a stale block | The table's `average_rows` |
| Hint with equal `logical_rows` | `rows` |
| Hint with other nonzero `logical_rows` | `ceil(rows × slot logical rows / hint logical_rows)` |
| Hint with zero `logical_rows` | `rows` |
| No hint, corrupt row, or other profile | `max(1, slot logical rows) + 1` |

A measurement input carries `(rows, logical_rows)` for its lookup key. The
pass-end block stores it as that slot's hint pair. The table samples
`average_rows` with the expression at `window.py:1580` when it is created.
The pass-end block samples it again, outside a drag, when it applies inputs.

#### Slot table

The window owns one slot table. Its identity is the viewing session,
read-token generation, profile key, and a table serial. Session replacement,
a read-token generation change, a profile change, or `evict_caches`
replaces the table. The new identity is current from the trigger: later
inputs and worker results belong to the new table, and results with the old
identity are dropped. Except after `evict_caches`, the pass-end block swaps
in the new table, with every block unprepared; until then, `_spacer_target`
reads the old applied values. The pass-end order is the swap, then the new
table's pending inputs, then spacer totals. A height-only resize keeps the
table.

Each block is unprepared, prepared, stale, refused, or held. It holds per-slot
estimates, their sum, and the set of reasoning roots its slots belong to. An
input that marks blocks stale also changes a held block to stale; a refused
block stays refused.

| Charge | Holder and key | Reserved | Released |
| --- | --- | --- | --- |
| Read | The preparation worker, outside `height_reservations` | Before each store call | When the worker call returns, even after close, `evict_caches`, or table replacement |
| Pending input | `("input", table serial, input serial)` | When the worker builds a block result, a watermark change creates one input per affected block, a measurement arrives for a slot in a prepared, stale, or held block, or a root collapse changes | When applied, when dropped, or when a replacement is triggered |
| Block | `("block", table serial, b)` | At application, before the input charge is released: the block's whole payload replaces its earlier charge | When a later application of `b` replaces it, or at the swap of a replacement table |

A read charge uses the decoded-size factor of
`TranscriptWindowController._read` times the call's byte limit, without its
`_release_optional` loop. The descriptor page and the hints child's hint
query use `read_page_bytes` as their byte limit. A root lookup uses
`descriptor_metadata_bytes`. Input
and block charges reserve their encoded payload bytes. Every charge uses
`metadata=0`. Read charges follow the pending-worker clause of output
history B, Owners and behavior. A refused input charge drops that input; a
refused root collapse input marks the root's blocks stale instead. If the
block charge is refused at application, the block keeps its old values and
charge, the input is dropped and its charge released, and the block becomes
held. A held block estimates from its stored values. The picker skips it
while held; a stale-marking input makes it stale and eligible for preparation.

A replacement trigger drops the old table's pending inputs and releases
their charges. The old block charges stay until the swap, because
`_spacer_target` reads those values until then. `evict_caches` swaps at
once and releases every old charge; until the next pass end,
`_spacer_target` maps linearly as for unprepared blocks.

#### Preparation worker

One preparation worker per window prepares blocks after the first viewport
appears. Each step picks the unprepared or stale block nearest to the
applied spacer edges, alternating sides. Each descriptor read is one worker
transaction: `store.page_entries` forward from cursor `b × page_entries`,
with `page_entries` entries, `read_page_bytes`, and a read token taken in
the same worker call. A byte-truncated page continues from its cursor in the
next transaction. Then one indexed query reads the block's hints, and one
root lookup runs per distinct reasoning root. Each call has its own read
charge. Read no body, and never call `_release_optional`. Each hint result
follows the hints child's Hint reads rule.

| Outcome | Result |
| --- | --- |
| `ArchivePreparing`, a `preparing` or `unavailable` page status, or `StaleArchiveRead` | Stop; restart at the next pass end |
| `CapacityError` or a refused charge | Mark the block refused and stop; no `_capacity()` feedback, because the work is optional |
| `sqlite3.DatabaseError` | Log a warning with the traceback; mark the block refused and stop |
| Any other exception | `_log.exception`; stop; restart at the next pass end |
| No unprepared or stale block remains | Stop |

The next pass end restarts a stopped worker. The picker skips blocks while
refused or held. A result whose table identity no longer matches is dropped,
and its charges are released.

#### Geometry inputs

These are the only geometry inputs:

- A prepared block arrives.
- A watermark change reads the extent. Slots past the table's end join the
  tail block or start new blocks, and the blocks of the last
  `page_entries` slots become stale. It creates one input per affected
  block.
- A root collapse change re-evaluates, at application, the slots of every
  prepared, stale, or held block whose root set holds that root; it needs
  no read.
- An entry's own collapse change changes its lookup key and marks its block
  stale.
- A measurement changes the value of a slot in a prepared, stale, or held
  block. For an unprepared or refused block, the measurement only feeds the
  hints child's write queue.

An earlier slot whose revision changes keeps its estimate until the
read-token generation changes; anchor correction absorbs the error.

#### Applying inputs

A geometry input for a slot inside a current spacer range sets the
window's `pending` flag and schedules a reconcile pass through the existing
scheduler. Other inputs schedule nothing and wait for the next pass. The
pass-end range/order/focus/restore block of THQ-D14 applies every pending
input, then sets spacer totals; it stays one geometry transaction. It reads
the in-memory slot table, so it needs no yield. This spec reads a changed
total as the "new row" geometry event of M-9 rule 1, until the index's
recommended amendment is decided; one pass has one layout group. Never call
`_geometry_update` between paint checkpoints for a correction.

Each spacer total is the sum of its slots' estimates. Use block sums for
whole blocks and slot estimates at the two edges. Capture the displayed
source anchor before the change; restore it after fresh geometry and before
an eligible paint. Retain user scroll deltas received after capture. A pass
that publishes no page change and applies no geometry input changes neither
scroll offset, total height, nor displayed source. Reuse the current request
and follow-generation guards.

For a reading pane, a correction keeps the same source-byte position at the
same viewport row. For a pinned pane, follow the live edge under the
existing follow contract. Corrections must not change follow state, steal
focus, or turn an old seek into the current request. If exact mapping is
unavailable, use the existing same-entry header fallback and record that
fallback in evidence.

`_spacer_target` maps a spacer position through the applied estimates that
set the spacer's total. It walks block sums, then slot estimates, to the
slot that holds the position. Within an unprepared or refused block it maps
linearly. A position outside the spacer, at either end, keeps the existing
direction result.

#### Scrollbar drag

Textual 8.2.8 `ScrollBar` maps pointer movement through the current virtual
size and posts `ScrollTo`. `scroll_changed` then calls `_spacer_target`.
`TranscriptWindowController` watches `panel.vertical_scrollbar.grabbed`; a
non-`None` value starts a drag.

During a drag, the pass-end block applies no pending input and keeps the
sampled `average_rows`. Seeks that the drag requests still run through
`seek_sequence` and publish pages. Their spacer totals use the applied
estimates. At release, run one guarded pass that applies the pending inputs.
Keep the source anchor displayed at release; the pointer fraction is not
reapplied. A release without thumb movement therefore keeps the source shown
before the drag.

Wheel and keyboard movement continue through the existing navigation path.
A correction alone must not queue a user navigation request; existing
`authored_scroll` handling covers its own scroll. A profile change, such as
a width resize, replaces the slot table and runs one guarded correction that
keeps the anchor shown at the change. If a drag continues, the new table's
prepared blocks stay pending until release.

### Acceptance criteria

**TG-AC2:** Generate synthetic archives with 100 and 10,000 entries from one
generator. At one profile, page through the history so entries outside the
latest viewport are measured. Let the write queue drain and close. Run the
resume phase in a fresh Python subprocess at the same profile, so no
in-memory state carries over. Through the real resume path, unmounted entry
slots read only descriptor pages, hint queries, and root lookups. The
exact-hit count for unmounted slots is nonzero, and exact hits cause no body
read or wrapping. Compare every slot estimate with the oracle's application
of the estimate table. Compare true laid-out heights only for hints with
equal `logical_rows`. The no-hints case deletes every hint row of the warmed
archive before the resume. It shows the bounded page, browses, and keeps
source bytes equal. After preparation completes, slots without a stored
hint pair and outside a collapsed root use the no-hint row. A measurement
changes that estimate only when its input applies or preparation reads its
persisted pair. Region titles and gaps stay out of totals. A block refused
at application becomes held, keeps its values and
charge, releases the input charge, and is skipped by the picker until a
stale-marking input. A root collapse change
re-evaluates its children without a read, and an entry's own collapse change
marks its block stale. A refused charge stops the worker before a
descriptor read. A body read for an unmounted slot, a leaked charge, or a
mismatch fails. Verify with mounted tests and a storage query trace; record
per-phase work counts and source hashes in the index's evidence location.

**TG-AC3:** The baseline revision is the tree on which SPR-T4 starts: SPR-T2
and SPR-T3 complete, and no TG-2 change. If other runtime changes land
during SPR-T4, the baseline revision becomes that tree plus those changes,
and both pre-code steps run again on it. On the baseline revision,
reproduce the recorded unchanged-page scroll change and record its causal
path. If it does not reproduce, record the procedure and result. The
estimate path is the slot table, `RangeSpacer.set_range` totals,
`_spacer_target`, and their pass-end application. If the cause lies outside
it, stop SPR-T4 and record the cause in the series index. Return it to the
user and its owner: the viewport-visibility spec for `restore_anchor` and
anchor restoration, the paint-checkpoints spec for paint order, otherwise
the series index. Otherwise TG-2 owns the unchanged-pass rule below.

Then resume synthetic mixed history with short rows, long wrapped reasoning,
fallback, code, and a multi-page body. Scroll through real wheel, keyboard,
and scrollbar events while hints and body pages arrive late. At 80×24 and
160×48, compare every eligible painted frame's source identity and viewport
row with the anchor plus accepted movement. An eligible painted frame is a
paint after anchor capture whose anchor view is attached and passed
`presentation.eligible`; TPC-AC3 owns the eligible-row assertion. Accepted
movement is the user scroll deltas recorded after anchor capture. A frame
that uses the header fallback passes only when evidence records that
fallback. A pass with no page change and no geometry input keeps scroll
offset and total height exactly. One violation fails. Mounted cases run at
80×24; the PTY matrix covers both sizes for every event kind. Record frame
cells, source offsets, corrections, and event order in mounted and PTY
evidence.

**TG-AC4:** With hint writes delayed, drag the scrollbar, resize, switch
sessions, cancel a seek, and append output while reading and pinned. The
last valid destination wins, a stationary drag keeps its source, stale
geometry cannot publish, focus stays put, and pinned follow stays at the
live edge. Query-scaling gates keep their thresholds. The THQ-D14 gap row
is `blocked` in the query-scaling spec, so its gap check here is no
regression. Run the THQ-D14 gap command 16 times in fresh processes: eight
on the baseline revision and eight on the baseline revision plus TG-2
changes only, in `BCCB` order four times. A run maximum is that run's
largest `frame_gap_max_ms`. The candidate median run maximum must not
exceed the baseline median by more than 3 ms. No run maximum may exceed
43.09423398808576 ms, the first pre-code baseline maximum. Every run must
pass its existing p95 checks. A sample used to choose this rule cannot
renew it. Focus
loss, a follow-state change from geometry, stale publication, or a gate
regression fails. Every TG-AC4 mounted case holds the hint write worker.
Drag maps to the drag case, a resize during a drag to the resize case, and
session switch and seek cancellation to the late-publication case. Append
while reading and while pinned maps to the follow case. The PTY matrix
covers a pinned resize. Verify these cases, existing owner checks, and the
PTY matrix.

### Tests (25 cases)

- `test_resume_reuses_exact_hints_without_unmounted_body_reads` (TG-AC2) —
  three cases: 100 entries, 10,000 entries, and no hints. In the no-hints
  case, hold a measured unprepared slot's hint write, unmount that slot,
  and prepare its block. Outside a collapsed root, the slot uses the
  no-hint row until a measurement input applies or preparation reads its
  persisted pair.
- `test_slot_table_totals_match_oracle` (TG-AC2) — five cases: prepared
  with a partial hint and a collapsed root, unprepared, mixed, collapse
  changes of a root and of an entry, and a held block. The held case asserts
  that the picker skips the block until a stale-marking input makes it
  eligible for preparation.
- `test_slot_table_preparation_reads_descriptor_pages_only` (TG-AC2) — one
  case at 10,000 entries; nearest blocks first, no body read, and a refused
  charge stops before a read.
- `test_region_titles_and_gaps_stay_outside_range_totals` (TG-AC2) — one
  case; split runs and a page that starts inside a run.
- `test_reconcile_keeps_source_and_extent_on_unchanged_reasoning_page`
  (TG-AC3) — one case at 80×24; repeated passes change nothing.
- `test_delayed_geometry_preserves_every_painted_source_row` (TG-AC3) —
  three cases at 80×24: wheel, keyboard, and scrollbar.
- `test_spacer_target_maps_through_slot_estimates` (TG-AC3) — one case;
  mixed heights map to the slot at the position.
- `test_scrollbar_drag_defers_pending_inputs_until_release` (TG-AC4) — two
  cases: moving and stationary drags.
- `test_resize_during_drag_rebuilds_for_new_width` (TG-AC4) — one case; no
  input of the old width applies.
- `test_late_geometry_cannot_publish` (TG-AC4) — three cases: new session,
  cancelled seek, and a hint read that returns after a profile change; held
  workers cannot move the current request, and the late read records
  nothing.
- `test_geometry_corrections_preserve_reading_and_pinned_follow` (TG-AC4) —
  two cases: reading with an append and pinned with an append; focus holds.
- `test_unpublished_slot_keeps_average_without_an_invalid_hint_key`
  (TG-AC2) — an unpublished entry has no stored slot inputs, retains the
  missing-value estimate, and cannot abort foreground reconciliation.
- `test_unpin_during_pass_keeps_source_when_estimates_change` (TG-AC4) —
  a pinned pass receives a user unpin during its held read; a pending
  estimate changes without moving the displayed source.

## Verification evidence

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| TG-AC2 | historical synthetic pass; current owner renewal unrun | Earlier `999c9875c60` plus inherited TG-2; current publication repair at `11379ac4493` plus inherited TG-2 | Earlier one-CPU owner selection; Python 3.11.13, Textual 8.2.8 | Fresh-process resume, preparation guards, estimate oracle, and unpublished-entry lifecycle | Earlier renewal passes all 47 geometry cases; later extent-repair owner evidence also passes them. See the [post-publication renewal](session-presentation-verification/geometry/range/SUMMARY.md#renewal-after-publication-repair-2026-10-21) for current exclusions. | Owner renewal stops after the failed TG-AC4 comparison. Earlier results do not prove current acceptance. |
| TG-AC3 | partial; pre-code evidence renewed | Snapshot `11379ac4493` retains committed notice and publication repairs, excludes TG-2 | Baseline scroll at 80×24 and 160×48; bounded serial runner | Repeat pre-code scroll reproduction and three fresh-process baseline gap cases | Four scroll cases pass: ten unchanged-page passes, twelve equal source anchors, no reproduced jump. Three baseline timing cases pass p95. See the [post-publication renewal](session-presentation-verification/geometry/range/SUMMARY.md#renewal-after-publication-repair-2026-10-21). | Current source-row owner and PTY renewal do not run after the failed TG-AC4 comparison. Earlier terminal evidence is stale for publication changes. |
| TG-AC4 | failed | `11379ac4493` plus inherited TG-2 against refreshed pre-TG-2 snapshot; hashes match | Two CPUs, 6 GiB RAM, zero swap, Nice=15, idle I/O; serial; benchmark timeout 600 seconds | Three fresh-process baseline timing cases followed by three candidate cases | All six cases pass p95 with zero failures, errors, or skips. The maximum-gap comparison fails. The [post-publication renewal](session-presentation-verification/geometry/range/SUMMARY.md#renewal-after-publication-repair-2026-10-21) and its sanitized record own exact measurements. | Cause unverified. The [interleaved diagnostic](session-presentation-verification/geometry/range/SUMMARY.md#interleaved-gap-diagnostic-2026-10-21) finds +10.9% CPU and about +2 ms run maxima. The user approves the amended interleaved rule on 2026-10-21. That diagnostic chose the rule, so a fresh 16-run sample must renew it. Owner and PTY renewal do not run; the separate 33 ms gate stays open. |

## Test file layout

```python
# tests/tui/test_transcript_geometry.py

class TestRangeCorrection: ... # TG-2, 13 tests, 25 cases
```
