# Transcript geometry — saved size hints and stable scrolling (index)

**Status:** APPROVED
**Implementation:** partial
**Acceptance:** failed
**Date:** 2026-10-20
**Branch base:** `dev`
**Source revision:** `eff10328413`
**Concept owners:** Listed in each child.
**Addresses:** TG-1 geometry hint storage; TG-2 slot estimates, range
corrections, and scroll jumps.
**Test file:** `tests/tui/test_transcript_geometry.py`. These owner
checks run unchanged: `tests/tui/test_transcript_anchor.py`,
`tests/tui/test_transcript_frame_continuity.py`, and
`tests/tui/test_transcript_panel_integration.py`.
**Estimated tests:** 45 planned cases and two implementation regressions across both children; a
four-setting PTY check.

## Summary

Save measured entry heights so resumed history can estimate unloaded output
without loading its body. Use per-window slot estimates for spacer totals,
and apply estimate changes while keeping the reader on the same source row.
This index owns shared decisions, stopping points, evidence rules, rollout
rules, and the review record. The children own all other requirements.

## Children

| Child | Owns | Criteria | Cases |
| --- | --- | --- | --- |
| [Persisted entry hints](2026-10-20-transcript-geometry-hints-spec.md) | Profile, hint table, hint reads, measurement, known values, write queue, caps, and write errors | TG-AC1 | 22 |
| [Slot estimates and range corrections](2026-10-20-transcript-geometry-range-spec.md) | Slot table, preparation worker, spacer totals, `_spacer_target`, correction, and scrollbar drag | TG-AC2 to TG-AC4 | 25 |

The [series index](2026-10-20-session-presentation-index.md) owns execution.
The [regions child](2026-10-20-session-rendering-regions-spec.md) defines the
tree whose geometry these children measure. Complete that contract before
collecting new reusable measurements.

The query-scaling spec retains selected-order indexing and latency gates.
The viewport-visibility spec retains view replacement and source-anchor
continuity. The paint-checkpoints spec retains frame continuity. Streaming
I-4 supplies the existing virtual-size correctness rule; its current
enforcement covers legacy prose logs, not every archive spacer. Motion M-9
is a DRAFT requirement, not evidence of current compliance.

## Shared decisions

These four rules hold until a concept takes them over:

1. **Profile identity.** `GeometryProfile` alone defines which view-wide
   inputs make a hint reusable (hints child).
2. **Source authority.** Archive source and `transcript/anchor.py` own
   position. A hint is an estimate; a wrong hint changes estimates only.
3. **Row accounting.** Range totals count entry view heights only (range
   child).
4. **Correction ownership.** `TranscriptWindowController` applies every
   estimate change inside THQ-D14's pass-end transaction (range child).

These rules span storage and UI. Recommend a transcript-geometry concept, or
an approved equivalent amendment to output history B, that adopts them.
Also recommend that M-9 rule 1 name spacer-total corrections as a geometry
event. That concept is not a prerequisite for implementation. This index
creates no concept file.

## Implementation order

Execution lives in the [series index](2026-10-20-session-presentation-index.md#implementation-order).
SPR-T3 owns the hints child. SPR-T4 owns the range child. SPR-T6 owns
integration.

SPR-T3 is complete on 2026-10-20. The hints child passes TG-AC1 in synthetic
checks. Its [report](session-presentation-verification/geometry/SUMMARY.md)
records two unchanged baseline failures in the broader owner selection.
SPR-T4 is in progress; its [pre-code baseline](session-presentation-verification/geometry/scroll-baseline/SUMMARY.md)
records the scroll procedure and three gap runs. The
[range report](session-presentation-verification/geometry/range/SUMMARY.md)
records the current renewal: 344 passed, two unchanged baseline failures,
zero errors, and zero skips. All 47 geometry cases and the earlier
delayed-paint node pass. TG-AC3 repeats its baseline after committed notice
compensation. The corrected scroll probe and all six paired timing cases
pass their assertions, but TG-AC4's aggregate gap comparison fails. The
candidate maximum exceeds the renewed baseline; the range report owns exact
values and raw evidence. The cause stays unverified. WR-009 stops further
runtime checks. PTY renewal does not run; TG-AC3 stays partial, and TG-AC4
fails. SPR-T4 and its runtime remain incomplete and uncommitted. SPR-T6
remains pending.

## Evidence rules

Use Linux with recorded Python, Textual, SQLite, terminal type, geometry
profile, source hashes, and dirty-tree state. Run serial owner tests through
the canonical wrapper with existing resource limits. The PTY matrix uses
both terminal sizes and the two effect settings that
`tests/tui/test_transcript_frame_continuity.py::mounted` defines. Preserve
actual terminal cells and input order. Store synthetic data and sanitized
evidence under `specs/session-presentation-verification/geometry/`.
Full-history layout is permitted only in the test oracle, outside timed
production work. Each child's evidence table records its criteria.

## Rollout and recovery

The hint table is rebuildable cache data, and the slot table is memory only.
Schema creation must be additive and bounded; no archive source migration
runs at launch. Older databases work without hints. This adds no general
read-only session mode. Deleting hint rows resets estimates without changing
source. The hints child's error table is the only rule that stops hint
writes.

The SPR-T3 stopping point measures and stores hints; spacers keep the
existing average estimate and `height_pages`. The SPR-T4 stopping point adds
the slot table and corrections. Reverting SPR-T4 returns to the SPR-T3
state; reverting SPR-T3 leaves an unused cache table. Do not drop source
tables or run automatic `VACUUM`. TG-AC1 verifies additive creation, row
caps, cache misses, and source equality. TG-AC2's no-hints case verifies
the reset rule; its 100- and 10,000-entry cases verify normal resume. No
check is planned for the SPR-T3 spacer state or the two revert statements;
they stay unverified, and SPR-T3 evidence records that skip.

## Open decisions

None. TG-AC3 states the stop rule if the recorded scroll change has a cause
outside the estimate path. No new numerical performance threshold is
introduced; existing owner gates stay authoritative.

## Review record

The user requests this loop on 2026-10-20. Every pass uses a fresh reviewer
without conversation history. A rejected finding has a one-sentence reason.
Counts span this index and both children.

| Pass | Scope | Findings | Resolution | Resulting lines |
| --- | --- | --- | --- | --- |
| 1 | Full spec and shared owners | 9 HIGH, 13 MEDIUM, 4 LOW | All accepted. Decide the four shared rules here; add terms, profile inputs, row ownership, block layout, measurement point, correction entry point, and drag owner; move range storage into TG-1; map tests to criteria and one file. | 454 |
| 2 | Full spec and shared owners | 12 HIGH, 14 MEDIUM, 7 LOW | All accepted. Most findings came from persisted blocks and per-entry profile inputs. Replace them with one entry hint table and a per-window slot table; count entry view heights only; define geometry inputs, measurement after `restore_anchor`, frozen drag estimates, and per-case test counts. | 452 |
| 3 | Full spec and shared owners | 7 HIGH, 8 MEDIUM, 5 LOW | All accepted. Separate pending and applied slot values; define the preparation read, stop, and restart rules, the write queue, stale blocks, revision-0 and hidden-child skips, column constraints, the `SessionDB` write stop, and TG-AC3's baseline; add the skin input; move the region test to TG-1. | 488 |
| 4 | Full spec and shared owners | 3 HIGH, 12 MEDIUM, 3 LOW | All accepted. Define the write-queue comparison, geometry charge keys with `metadata=0`, TG-2 ownership of the unchanged-pass rule, the displayed-revision measurement rule, collapsed-root estimates, deferred table replacement, `evict_caches`, the exclusive cursor, corrupt-key deletes, write error classes, and the TG-AC4 case map. | 527 |
| 5 | Full spec and shared owners | 5 HIGH, 6 MEDIUM, 3 LOW | All accepted. Move the slot table into TG-2 so TG-1 is storage only, and renumber criteria; define measurement in unprepared blocks, charge reservation and transfer, refused blocks, collapse-change staleness, `average_rows` sampling, root lookup inputs, the `written` counter, one stop rule, and a warm fixture with nonzero exact hits. | 554 |
| 6 | Full spec and shared owners | 5 HIGH, 9 MEDIUM, 5 LOW | All accepted. Unique charge keys with table serials; in-flight worker charges held until return; a bounded known-value map; append estimates; a stop rule for a cause outside the estimate path; profile recheck before measurement; first-match estimate order; worker outcome table; a no-regression gap check; a fresh-process resume. Split into a hints child and a range child. | Index 134; hints 239; range 322 |
| 7 | Pass 6 fix diff and shared contracts | 4 HIGH, 7 MEDIUM, 1 LOW | All accepted. Root collapse re-evaluates stored per-slot values; one owner for failed hint reads; per-call read charge sizes without `_release_optional`; one input per affected block; charge release at trigger and swap; known values only from reads and completed writes; late results ignored; the estimate path and outside owners defined; a three-run gap baseline; rollout rules mapped to TG-AC1 and TG-AC2. | Index 135; hints 255; range 345 |
| 8 | Pass 7 fix diff and shared contracts | 3 HIGH, 6 MEDIUM, 2 LOW | All accepted. Stale blocks compute from stored per-slot values; a refused block charge at application; the hints child owns the hint query and its recording step; charges for measurement and collapse inputs; new table identity current at the trigger; queue replacement order; a comparison revision for the gap check; rollout rule mapping; both pre-code steps in SPR-T4; one baseline-revision term. | Index 140; hints 268; range 353 |
| 9 | Pass 8 fix diff and shared contracts | 2 HIGH, 6 MEDIUM, 3 LOW | All accepted. A held block state for a refused application; the window checks identity before the recording step; pass-end order of swap, inputs, and totals; reserve-first queue replacement; hint query and queue ordering cases (22 hint cases); the no-hints case deletes hints; one baseline revision on the SPR-T4 start tree; measurement charges only for prepared, stale, or held blocks. | Index 140; hints 281; range 359 |
| 10 | Pass 9 fix diff and shared contracts | 1 HIGH, 6 MEDIUM, 6 LOW | All accepted and applied after the pass; no reviewer has checked these fixes. A stale-marking input changes a held block to stale; held-block and late-read cases (23 range cases); the identity check sits before the recording step; one owner for the read rule; the no-hints check runs after preparation; the SPR-T3 spacer state is recorded as an unchecked item; ownership lists cite the Children table; wrapping. | Index 144; hints 281; range 367 |
| 11 | Pass 10 fixes and shared contracts | 1 HIGH, 1 MEDIUM, 0 LOW | Both accepted. Skip blocks only while held; a stale-marking input permits preparation. Limit the no-hints assertion to unmeasured slots and check measured pairs separately. Extend the existing named cases; case counts stay unchanged. | Index 147; hints 281; range 372 |
| 12 | Pass 11 fix diff and shared contracts | 1 HIGH, 0 MEDIUM, 0 LOW | Accepted. A measurement changes an estimate only through an applied input or a persisted pair read by preparation. The no-hints case holds an unprepared slot's write and unmounts it before preparation, then checks its fallback estimate. | Index 149; hints 281; range 375 |
| 13 | Pass 12 fix diff and shared contracts | 0 HIGH, 0 MEDIUM, 0 LOW | No findings. The corrected no-hints assertions match measurement, persisted reads, slot states, charges, and pass-end application. All three geometry documents become APPROVED; implementation stays not started and acceptance unverified. | Index 149; hints 281; range 375 |

Pass 6 has at least as many findings as pass 4. Each later pass therefore
reviews the last fix diff plus shared contracts. The loop stops at the first
pass with no HIGH or MEDIUM finding; LOW findings are then fixed without
another pass. Pass 6 findings spread across measurement, the write queue,
slot-table charges, and acceptance. Its fixes put the case total above the
project's split threshold of about 35, and the two children match the SPR-T3
and SPR-T4 stopping points. The split does not reset the ten-pass
allowance. The first loop stopped at pass 10. The user authorizes at most
five more passes on 2026-10-20. Pass 11 checks the pass 10 fixes and shared
contracts. Pass 12 finds one HIGH issue; pass 13 checks its fix and shared
contracts with zero findings. The loop stops at pass 13, within the five-pass
continuation. The documents are APPROVED. The findings concern shared state
and acceptance rules; another split would not separate their shared contract.

The user approves a TG-AC4 amendment on 2026-10-21 without a review pass.
The largest-of-three gap comparison becomes an interleaved 8+8 median
comparison with a 3 ms tolerance and a 43.09423398808576 ms ceiling. The
[interleaved diagnostic](session-presentation-verification/geometry/range/SUMMARY.md#interleaved-gap-diagnostic-2026-10-21)
shows the old rule fails about half of all same-distribution comparisons.
The amendment changes no geometry identity or accounting, so the range
child stays APPROVED. Its 3 ms tolerance is about one run standard
deviation from that diagnostic.

## Change control

Follow the spec workflow. After approval, changed geometry identity or
accounting returns the affected child to DRAFT, bumps
`GEOMETRY_FORMAT_VERSION` or the hint table version when required, and
invalidates affected evidence. Approval does not authorize code.
