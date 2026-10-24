# Transcript archive — Indexed query scaling

**Status:** DRAFT
**Implementation:** partial
**Acceptance:** passed
**Date:** 2026-10-18
**Branch base:** `dev`
**Source revision:** `850b2de741f61889aff3cc9de777c5c6d25e3704`
**Concept owners:** `docs/output-history-c.md`, Contract owners;
`docs/output-history-b.md`, Owners and behavior; `docs/concept.md`, UX 4/8;
`docs/streaming-concept.md`, I-1 archive path and stream preview;
`docs/motion-concept.md`, M-9 and D-11.
**Addresses:** HIGH archive queries scale with total history.
**Test files:** `tests/tui/test_transcript_query_scaling.py`,
`test_transcript_sessions.py`, `test_transcript_window.py`,
`test_transcript_replay.py`, `test_gc_policy.py`, and the history benchmark in
`test_transcript_resources.py`.
**Estimated tests:** 20 functional cases and two scaling matrices.

## Summary

Keep archive navigation responsive as stored history grows. Resolve bounded
pages, identities, mount boundaries, and extents without rebuilding the entire
session order for each request.

## Scope and owners

`SessionDB` owns query definitions, transactions, and derived index data.
`TranscriptStore` remains the typed UI adapter. The window consumes ordered
pages and extents; it must not create another ordering resolver. Dependencies
and rollout order come from the [remediation index](2026-10-18-transcript-history-remediation-index.md#implementation-order).

This spec changes query work, not capture semantics, placement, page capacity,
compression cutoffs, or copy snapshots. Source bytes and revision records stay
canonical. No new dependency or gateway behavior belongs to this change.
Recommend an approved amendment to output history C describing derived-index
readiness and recovery before rollout. No new concept vocabulary is required.

The [paint-checkpoint draft](2026-10-20-transcript-paint-checkpoints-spec.md)
owns the THQ-D16 follow-up design and its execution plan. Requested-target
publication and paint service remain review blockers. This spec retains
the accepted gap owner, query requirements, and historical acceptance;
the follow-up authorizes no implementation or additional review pass.

## THQ-1 — Index selected order and maintain extents

### Problem

`hermes_state.py:774-816` selects all eligible revisions and calculates
`ROW_NUMBER()` before applying a page boundary. Lookup at lines 818–831 and
extent at lines 833–842 reuse that view. `window.py:971-995` calls
`TranscriptStore.mount_order_key` once per descriptor, then reads the extent.
`store.py:61-75` performs an identity lookup for each nonempty mount anchor.

The audit measures a 32-entry warm page increasing from 1.45 ms at 100
entries to 37.53 ms at 10,000. This measures SQL work, not mounted latency.
Threaded reads do not remove database lock occupancy or repeated scans.

### Fix

Add one rebuildable selected-order index owned by `SessionDB`. For each
viewing session, store visible source-session/entry identity, view sequence,
selected revision, selected logical-row count, and resolved mount-order key.
Store a view generation, applied receipt watermark, readiness state, entry
count, first/last sequence, and total logical rows in the associated state row.
Enforce unique keys on `(viewing_session, view_sequence)` and
`(viewing_session, source_session, entry_id)`. Index lookup by entry identity;
an unqualified duplicate identity across source sessions returns unavailable,
rather than choosing an arbitrary row.

Use the existing root-to-tip lineage order and revision cutoff rules.
Compression ancestry is immutable at its recorded cutoff. A branch remains
an independent capture. Preserve unsealed zero-revision entries where the
current view exposes them. Generate contiguous view sequences during initial
build; append new local entries after the indexed maximum. A local revision
changes its selected revision and geometry without changing its sequence.
Resolve mount boundaries against the same generation using
`display_order_key`, including its turn-identity validation.

Maintain the index and extent counters in the transaction that publishes
archive receipts. Apply only the affected entry/revision deltas. Store revision
geometry when each revision commits, so a new revision does not cause a scan
of prior revisions or all history. Resolve a page's distinct mount anchors
with one batched indexed query; preserve reservation and decoded-byte checks.
No per-descriptor database round trip belongs in reconciliation.

For a ready current view, page by indexed sequence with a keyset cursor and
one lookahead record. Preserve existing direction, byte refusal, cursor, and
`Page` behavior. Resolve qualified identities by indexed equality. Read current
extents from the state row. These operations must not execute the historical
`ROW_NUMBER()` view. Frozen-copy and explicit past-cutoff queries retain their
existing semantics and are outside this navigation optimization.

`SessionDB` owns a durable derived change journal. Activate journaling for
only the requested session under its write lock. In that transaction, start a
build epoch and freeze its maximum entry sequence and receipt watermark using
indexed reads. Preparation visits ancestor links in separate bounded batches;
immutable ancestor cutoffs need no journal activation. Never enumerate account
sessions during activation. Each later rebuild starts a fresh epoch under the
same lock, even when journaling is already active.

Record every later entry creation and published selection change with its
archive receipt, including capture identity, commit sequence, and event ordinal.
Each selection event stores both the previous and new selected revision.
Receipt retries create no duplicate events. Staging an unpublished revision
does not change the selected revision.

For the frozen local baseline, include entries through the saved maximum entry
sequence. Resolve each entry to the previous selection in its first event after
the epoch watermark, or its unchanged current selection when no event exists.
Read the entry and that event atomically. Include zero-revision entries with
zero geometry. Inherited entries retain existing cutoff rules. Replay later
events in receipt and event order exactly once, including entry-only commits
and multiple captures. Persist replay progress with each batch.

Retain all events after the oldest unfinished epoch's frozen watermark until
that epoch finishes or is discarded. With no unfinished epoch, journal cleanup
can discard prior events. A later rebuild freezes a new baseline and preserves
all subsequent previous/new selection events. Cleanup must share the epoch
owner's transaction lock; it cannot delete events required by a new epoch.
Source bytes and receipt formats remain unchanged.

Build missing indexes in worker-owned bounded transactions, using existing
page-entry and read-byte limits from `TranscriptPolicy`. Each batch releases
the database lock. Build into an unpublished generation at a frozen receipt
watermark. Replay later local receipt deltas in bounded batches. Publish only
when a transaction confirms the index reaches the current watermark. Readers
never mix generations or receipt watermarks. `TranscriptStore` owns an opaque
read token containing viewing session, generation, and applied watermark.
Acquire it only when the generation matches the canonical watermark. Page,
mount-boundary batch, and extent reads must all validate the same token under
the database lock. If a receipt or publication invalidates the token, return
a retryable stale result. Discard candidate results, retain the mounted region,
and restart the complete operation with a new token. Never mount mixed results.
No retained database transaction spans UI awaits. A session switch cancels
publication to the old UI;
completed durable batches remain safe to resume or discard.

Preparation uses persisted keyset cursors for ancestry links, entries,
revision segments, and journal events. Read ancestry one indexed parent link at
a time; persist visited identities to detect cycles. Accumulate geometry for a
large revision across segment batches. Each transaction processes at most the
policy page-entry count of records and the policy read-byte allowance; it never
runs the historical recursive/window query or aggregates an entire revision.
Each record uses indexed equality or keyset access. These are work bounds, not
a claimed wall-clock guarantee. Record lock durations as diagnostic evidence.

While building, preserve the current viewport and report archive preparation.
Do not serve a partial index as complete history or silently run the old full
scan on every navigation. Invalid or cyclic ancestry reports unavailable.
A generation is ready only when its watermark matches canonical receipts.
An older complete generation retains recovery data, but cannot serve navigation
after canonical receipts advance. A missing or stale generation returns a typed
preparation result through `TranscriptStore`; page controls, reveal, and
return-to-live retain the viewport until preparation finishes. No empty `ok`
page represents preparation. A failed build logs a traceback and offers
Retry. Retry rebuilds derived rows, never source or model history. Bound
concurrent preparation to one generation per session; no eager whole-account
rebuild occurs at application startup.

| Operation or condition | Required behavior |
| --- | --- |
| Ready local or inherited view | Indexed sequence page, identity lookup, and constant-size extent read |
| Revision, append, or compression commit | Atomic index/receipt update; no partially published order |
| Ancestor receives a later revision | Descendant retains the recorded revision cutoff |
| Missing/stale derived index | Bounded preparation; current viewport retained; no false empty page |
| Build interruption or write failure | Retain mounted content; navigate a previous generation only while its watermark is current; retry is idempotent |
| Failed mount anchor validation | Existing unavailable behavior; never move the live tool to a guessed position |

### Acceptance criteria

These checks use temporary SQLite databases, synthetic content, Python 3.11.13,
and Textual 8.2.8, or record exact replacements in the evidence manifest.

- **THQ-AC1:** Seed 100, 1,000, and 10,000 entries. Through `TranscriptStore`,
  page both ways, look up first/middle/last entries, and read extents. Compare
  identities, revisions, sequences, and rows with the existing query oracle
  at fixed cutoffs. Include a two-ancestor compression chain and branch.
  Any mismatch, cutoff leak, missing boundary, or duplicate fails.
- **THQ-AC2:** With ready indexes at those sizes, run 100 warm samples per
  operation after five warmups. Record SQLite virtual-machine steps and
  `EXPLAIN QUERY PLAN`, with no concurrent benchmark work. At 10,000 entries,
  median steps must be at most twice the 100-entry median for the same fixed
  page, qualified lookup, and extent read. No full-view scan or temporary
  whole-history ordering is permitted. Record timing separately; timing
  alone cannot pass this criterion.
- **THQ-AC3:** Through mounted page controls, reveal, and return-to-live,
  navigate tool-heavy local and inherited fixtures at all three sizes.
  Trace database calls: mount-boundary reads are one batch per page and
  extent reads use the state row. Apply the existing policy-owned warm/cold
  latency targets and B resource-growth acceptance; do not copy new limits.
  The parent TVV frame procedure must also pass on the changed tree. The
  animation frame gap is not part of this criterion: THQ-D6 owns it as a gate
  of rows THQ-D8 and THQ-D14 (user decision 2026-10-20).
- **THQ-AC4:** Interrupt preparation between batches, inject a commit error,
  append during preparation, and switch sessions before publication. Retry
  through the UI. Exact canonical content, receipt atomicity, current-session
  ownership, and final extents must hold. No failed operation drops the
  visible region or rewrites canonical data. Record migration and recovery
  commands and per-batch lock-held durations. Cover entry-only creation, later
  publication, multiple captures, repeated receipt delivery, and failure after
  canonical receipts advance. Finish a build, clean its journal, start another
  build, then revise before its baseline read; the frozen selection must hold.
  Publish between page, mount, and extent reads;
  stale tokens must discard candidates without changing the visible region.
- **THQ-AC5:** At the AC1 sizes, trace preparation SQL steps and query plans
  for fixed-size batches after five warmups. Include a single revision with
  100, 1,000, and 10,000 segments and ancestry chains of those depths. For each
  batch type, the 10,000-size median work must be at most twice the 100-size
  median. Verify persisted progress, indexed access, policy record/byte bounds,
  and lock release between batches. Total build work can grow with history;
  one transaction must not scan all history, segments, or ancestry. Seed 100,
  1,000, and 10,000 unrelated sessions; activation work must meet the same
  twofold step bound without enumerating those sessions. Record lock
  durations without inferring a time guarantee.

### Tests

Use these names, with parameter cases for the 20 functional cases above.

- `test_indexed_pages_preserve_lineage_cutoffs_and_branch_isolation` — compare
  forward/backward pages and selected geometry with the fixed-cutoff oracle.
- `test_indexed_lookup_and_extent_work_stays_bounded_as_history_grows` — fail
  when SQL work grows with total entries for a fixed request.
- `test_mount_boundaries_resolve_in_one_batch_without_moving_live_tools` —
  verify order, turn validation, and batched lookup through mounted navigation.
- `test_index_retry_preserves_canonical_history_after_partial_build` — verify
  interruption, transaction failure, concurrent append, and stale publication.
- `test_navigation_restarts_when_receipts_invalidate_its_read_token` —
  publish between each query pair; preserve the viewport and restart all reads.
- `test_preparation_batches_bound_work_for_deep_lineage_and_large_revisions` —
  verify THQ-AC5, including persisted progress after restart.

## Implementation order

This table is the one execution list for this scope. Standing user
decisions: THQ is implemented before THS, with commit and push, and can
proceed while TVR-AC3 stays unverified (2026-10-18). THS-T1 starts only after
THQ acceptance passes. Policy limits change only where a row records a user
decision. No live database migration or deployment belongs to this work.
Diagnostic timing from probes and profiles cannot pass THQ-AC3.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence or next action |
| --- | --- | --- | --- | --- | --- | --- |
| THQ-T1 | THQ-AC1, THQ-AC4, THQ-AC5 | Current TVV visual acceptance; historical gap retained by user approval | Add migration, generation preparation, and atomic delta maintenance | complete | Oracle, fault, and batch-work cases preserve data and bounds | Code and focused cases exist; preparation work and lock samples pass on `7424c908725` ([renewal](transcript-query-scaling-verification/renewal-20261019/SUMMARY.md)). The final combined selection passes 736 cases with zero skips ([current evidence](transcript-query-scaling-verification/thq-d4-final-20261020/SUMMARY.md)) |
| THQ-T2 | THQ-AC1, THQ-AC2 | THQ-T1 | Replace current navigation SQL and batch mount keys | complete | Store cases and measured query steps meet AC1/AC2 | Indexed path and batched keys exist; raw samples and plans pass THQ-AC2 on `7424c908725` ([renewal](transcript-query-scaling-verification/renewal-20261019/SUMMARY.md)). The final combined selection passes 736 cases with zero skips ([current evidence](transcript-query-scaling-verification/thq-d4-final-20261020/SUMMARY.md)) |
| THQ-T3 | THQ-AC3, THQ-AC4 | THQ-T2 | Integrate readiness, retry, and extent consumption | complete | Real navigation, resource matrix, and TVV frames pass | Readiness, retry, and extent consumption exist. The final matrix, combined selection, THQ-D4 log retry, and all four corrected parent terminal settings pass. THQ-P1 corrects only the probe timing wait; runtime source and tests remain unchanged ([current evidence](transcript-query-scaling-verification/thq-d4-final-20261020/SUMMARY.md)) |
| THQ-D1 | THQ-AC3 | THQ-T2 | Diagnose active-bash navigation latency without changing policy limits | complete | Reproduce the focused case and identify measured dominant work | Overscan evicts warm targets. Eviction by each cached view's latest explicit navigation ID passes the unpatched focused case (p95 131.96/133.53 ms) and the regression, window, and frame checks ([evidence](transcript-query-scaling-verification/continuation-20261019/SUMMARY.md#bounded-cache-fix-and-verification)) |
| THQ-D2 | THQ-AC1–THQ-AC5 | THQ-D1 | Renew evidence on the resulting source tree | complete | Renew SQL, resource, and parent terminal evidence | On `7424c908725`: SQL, preparation, the query-scaling file (31 tests), and four parent PTY settings pass; the matrix passes 14 of 16, and cold 160×48 mixed-session and active-bash fail at p95 1,448–1,461 ms ([renewal](transcript-query-scaling-verification/renewal-20261019/SUMMARY.md)). Disposition: THQ-D3 owns the failure; THQ-D4 renews the evidence |
| THQ-D3 | THQ-AC3 | THQ-D2 | Diagnose cold 160×48 turn-fixture latency; fix only measured dominant work | complete | Focused cold 160×48 mixed-session and active-bash pass the 1,300 ms target unpatched; window and frame checks pass | Cause measured: two layouts and two full renders per mounted view ([diagnosis](transcript-query-scaling-verification/cold-diagnosis-20261019/SUMMARY.md)). The approved slice paint batch and benchmark CSS memo are implemented. Mixed-session passes (p95 1,244.4/1,244.1 ms). Active-bash samples pass (p95 1,257.2/1,267.5 ms), but the case hits the 300-second alarm ([paint batch](transcript-query-scaling-verification/paint-batch-20261019/SUMMARY.md)). With the user-approved 600-second case budget, both cases pass: mixed-session p95 1,240.5/1,228.7 ms, active-bash p95 1,254.0/1,261.2 ms ([budget](transcript-query-scaling-verification/budget-600-20261019/SUMMARY.md)) |
| THQ-D4 | THQ-AC1, THQ-AC3, THQ-AC4 | THQ-D3; THQ-D14 code | Renew the resource matrix and run one combined functional selection on the final tree (user approves one combined run on 2026-10-19) | complete | All 32 history benchmark cases (16 `timing`, 16 `memory`; THQ-D11) pass; the combined selection passes with zero skips: the files and options of `transcript-query-scaling-verification/continuation-20261019/combined-command.json` plus `tests/tui/test_gc_policy.py`, with its `--junitxml` path replaced by `specs/transcript-query-scaling-verification/thq-d4-final-<YYYYMMDD>/combined.xml`; the THQ-D13 real-session check passes | On `daa1ffb9b90`: 32 resource cases pass; the combined selection has 736 passes, 32 benchmark deselections, and zero skips. The first real-session log fails on two DEBUG tracebacks. The one harness-only retry passes: one startup freeze, 490 `PASS-END` lines, zero errors or tracebacks. The initial parent probe fails its anchored-resize trace; THQ-P1 corrects the wait, and all four corrected settings pass ([retry evidence](transcript-query-scaling-verification/thq-d4-final-20261020/retry-20261020/SUMMARY.md)) ([current evidence](transcript-query-scaling-verification/thq-d4-final-20261020/SUMMARY.md)). Historical matrix on `7030f9c3014`, before THQ-D5 to THQ-D13: 15 of 16 pass; cold 160×48 active-bash fails at p95 1,309.9/1,296.6 ms, and mixed-session passes at 1,293.2/1,293.7 ms ([matrix](transcript-query-scaling-verification/thq-d4-20261019/SUMMARY.md)). The focused run of the same cases is 40–60 ms faster. Alone in a fresh process, active-bash passes at 1,257.4/1,282.1 ms; process state from earlier cases explains most of the cycle-1 gap ([isolated run](transcript-query-scaling-verification/thq-d4-isolate-20261019/SUMMARY.md)). The combined selection did not run on that earlier tree. The user chooses option 2 (keep the 1,300 ms target, make the code faster) and rejects a bisect against the 2026-10-09 calibration. The profile shows about 27 slice-end layouts per cold movement ([profile](transcript-query-scaling-verification/thq-d4-profile-20261019/SUMMARY.md)). THQ-D14's code, tests, and p95 permit this row; its gap failure alone does not hold this row, because the gap is not part of THQ-AC3. The matrix uses the current policy targets; if the user adopts the THQ-D12 targets later, renew the `timing` cases |
| THQ-P1 | THQ-AC3 | THQ-D4 | Correct only the parent probe's anchored-resize wait, then run one corrected four-setting selection | complete | Preserve all frame and causal assertions and the five-second budget; 80×24 and 160×48, effects off/on, pass exact source, anchored growth/resize, pinned resize, and cleanup | User authorizes timing diagnosis and one corrected selection on 2026-10-20. The retained trace proves a resized paint precedes its reconcile begin by 3.234 ms. The probe now waits for the post-delivery reconcile to end within the existing five-second timeout before checking every frame and the causal trace. All four corrected settings pass source, frame, causal trace, pinned-follow, and cleanup assertions; child resource limits pass before startup. Initial failed evidence remains. No runtime source or test changes ([evidence](transcript-query-scaling-verification/thq-d4-final-20261020/retry-20261020/SUMMARY.md)) |
| THQ-D5 | THQ-AC3 | THQ-D4 profile | Reuse pygments lexer objects for history code bodies (`transcript/replay.py:177` at `7030f9c3014` passes a language name; 29,083 `get_lexer_by_name` calls, 14.8 s profiled) | complete | Cached lexers use Rich's options (`stripnl=False`, `ensurenl=True`, `tabsize`); replay and window owner files pass; rendered code output unchanged; focused cold 160×48 p95 falls | `history_lexer` reads Rich's own lexer property. Owner files 68 passed. Focused fresh-process cold 160×48 active-bash passes at 1,237.7/1,257.2 ms, 19.8/24.9 ms below the uncached isolated run; one run, within variance ([run](transcript-query-scaling-verification/thq-d5-20261019/SUMMARY.md)). |
| THQ-D6 | THQ-AC3 | THQ-D5 | Group reveal: mount new views hidden, end the app batch at every slice, and reveal views in groups with one geometry pass per group instead of one per view | complete | New regression test runs several slices and bounds layouts per pass; focused cold 160×48 p95 has margin under 1,300 ms; largest animation frame gap during a cold load is measured and reported | User approves the group-reveal idea on 2026-10-19. Constraint: never hold Textual's app-wide batch longer than one slice, because it stops all animation paints. User decides on 2026-10-19: group interval 100 ms (constant in `policy.py`) and accepted animation frame gap 33 ms (one `FRAME_POLICY.hz` frame; a measured gap passes at ≤ 33.0 ms); both are first values that may be tightened later. Result: p95 666.1/645.1 ms; regression test bounds the pass at 7 layouts (102 before). The largest frame gap is 274.8/278.1 ms and fails the accepted 33 ms; a per-frame paint patch cuts it to 164.7/161.5 ms at about +100 ms p95 and waits for a user decision ([run](transcript-query-scaling-verification/thq-d6-20261019/SUMMARY.md)). |
| THQ-D7 | THQ-AC3 | THQ-D6 | Paint at a grouped slice end once per `FRAME_POLICY` period, and reveal the hidden group at once when a slice changes a visible widget (`thq-d6-20261019/frame-paint-window.patch`) | complete | Regression tests fail on the THQ-D6 code; owner files and invariants pass; largest frame gap falls | User decides on 2026-10-19 to apply the patch, then split work units. The committed code equals the measured patch: gap 164.7/161.5 ms, p95 738.5/801.8 ms ([run](transcript-query-scaling-verification/thq-d6-20261019/SUMMARY.md), row `frame-paint`). Two `test_regression_thq_d7_*` tests fail on the THQ-D6 code. Transcript files and `test_invariants.py`: 601 passed, 16 benchmark skips. The gap still fails 33 ms. |
| THQ-D8 | THQ-AC3 | THQ-D7 | Split reconcile work units longer than one `FRAME_POLICY` period (one view mount is about 34 ms, estimated; the pass end runs 7 layouts without a yield) | complete | Focused cold 160×48 active-bash largest frame gap ≤ 33 ms and p95 < 1,300 ms; owner files and invariants pass | Profile on 2026-10-20 ([run](transcript-query-scaling-verification/thq-d8-20261020/SUMMARY.md)): the benchmark times paints under `tracemalloc`, which makes them about four times slower. Untraced, p95 is 143.1/143.7 ms and the largest gap 66.8/75.0 ms (traced 666.7/682.6 and 183.7/196.1). Untraced gaps come from generation 2 garbage collections (155 per 200 movements, about 28 ms each; one in each of the 12 largest gaps) and the reconcile pass end (about 18 ms per gap without collections). A spacer styles-cache patch lowers only traced values and is not committed. The user approves all three recommended decisions on 2026-10-20: untraced timing (THQ-D11, THQ-D12), `gc.freeze()` once after startup (THQ-D13), and one pass-end layout (THQ-D14). Disposition: THQ-D11 to THQ-D14 replace this row's change; THQ-D14 owns the gap check and THQ-D4 the p95 renewal |
| THQ-D9 | THQ-AC3 | THQ-D7 | Remove screen layouts that change no visible row: after each explicit window layout, drop the layout requests it served; at a slice end, drop requests made only by hidden group views | complete | Two `test_regression_thq_d9_*` tests fail on the THQ-D7 code; owner files and invariants pass; layouts per cold movement and p95 fall | User approves option (a) on 2026-10-19. Layouts per run fall from 7,086 to 5,266 and layout time from 111.1 s to 74.8 s; both tests fail on revert; transcript files and invariants 603 passed, 16 benchmark skips. p95 737.6/749.5 ms and gap 157.8/159.1 ms do not fall ([run](transcript-query-scaling-verification/thq-d9-20261019/SUMMARY.md)). Cause: p95 comes mainly from two full-screen layout and paint passes per movement (about 200 ms, in `restore_anchor(paint=True)`) and worker-thread store reads (about 137 ms), not from the removed layouts; option b is not a main cost ([cause run](transcript-query-scaling-verification/thq-d10-20261020/SUMMARY.md)). Disposition: the p95 check does not pass; the user chooses THQ-D10 as the next change on 2026-10-20 |
| THQ-D10 | THQ-AC3 | THQ-D9 cause run | End-of-pass restore: lay out once inside the batch, as the per-slice restore does, and wait for the paint that layout schedules instead of a second full layout (`restore_anchor(paint=True)`) | complete | `test_regression_thq_d10_*` fails on the THQ-D9 code; transcript files and invariants pass; focused cold 160×48 active-bash p95 falls below 737.6/749.5 ms | User chooses option 1 of the cause run on 2026-10-20. The first explicit-layout variant moved the reader's row by one: the explicit layout reused a cached `MessagePanel` arrangement after a paragraph-gap margin change. `_serve_pending_layouts` fixes it. Transcript files and invariants: 604 passed, 0 failed; p95 666.1/683.1 ms against 745.9/767.4 ms for THQ-D9 under the same load; max frame gap 18–40 ms higher ([run](transcript-query-scaling-verification/thq-d10-20261020/stale-arrangement/SUMMARY.md)) |
| THQ-D11 | THQ-AC3 | THQ-D8 profile | Benchmark method: a `measurement` parameter; `timing` runs without `tracemalloc` and asserts p95; `memory` runs with `tracemalloc` and asserts the retained-memory plateau | complete | Non-benchmark tests in `test_transcript_resources.py` pass; a focused `timing` run of cold 160×48 active-bash gives p95 near the probe value (143.1/143.7 ms) | User approves on 2026-10-20. File: 33 passed, 32 skipped. Focused `timing` p95 141.8/158.9 ms, gap 77.7/94.5 ms; `memory` passes the plateau ([run](transcript-query-scaling-verification/thq-d11-20261020/SUMMARY.md)). |
| THQ-D12 | THQ-AC3 | THQ-D11 | Untraced baseline: run the 16 `timing` cases 3 times on one revision; report p95 and largest frame gap per case with the run-to-run spread; propose targets from the baseline plus the spread | blocked | 48 case runs complete; spread recorded per case | 48 of 48 pass ([run](transcript-query-scaling-verification/thq-d12-20261020/SUMMARY.md)): worst cold p95 224.1 ms, worst warm 84.0 ms; cold 160×48 gaps 74.5–97.6 ms. Blocked on user confirmation of latency targets cold 300 ms and warm 120 ms. The user keeps the accepted THQ-D6 gap on 2026-10-20 and authorizes THQ-D16 diagnosis; the earlier ≤ 50 ms proposal is not adopted. The reason for 50 ms, a measured floor of one `FRAME_POLICY` period, does not hold after THQ-D13 (inference: idle gaps 13–22 ms, [run](transcript-query-scaling-verification/thq-d13-20261020/SUMMARY.md)); the user retains the accepted THQ-D6 gap |
| THQ-D13 | THQ-AC3 | THQ-D12 | Count objects that generation 2 collections scan after startup and after a history load; if startup objects are most of them, call `gc.freeze()` once after the app mounts. No freeze after a history load: unloaded widgets have reference cycles that a freeze keeps forever | complete | Largest frame gap falls against THQ-D12; `memory` cases pass the retained-memory plateau | User approves on 2026-10-20. [Run](transcript-query-scaling-verification/thq-d13-20261020/SUMMARY.md): startup objects are 83% of each full collection; collections fall from 26.7 to 5.1 ms; the largest gap falls in all 16 cases (cold 160×48 active-bash 78.6–97.6 to 47.5–71.5 ms); both `memory` cases pass. The user defers the real-session check to THQ-D4 on 2026-10-20. Procedure: choose a new, previously nonexistent `OUT` directory for each run, then run `e2e2.py` of the tmux harness (`~/.hermes/tui-e2e-harness/README.md`: scratch `HERMES_HOME`, fake server, two turns, then a scroll to the top through the earlier output). The TUI log ignores `HERMES_HOME`: it is `~/.hermes/logs/tui.log` (`_TUI_LOG_PATH` in `cli.py`), takes `hermes_cli.*` DEBUG records, and starts empty at each launch. No other `hermes` process runs from the launch until the log is copied to the `thq-d4-final-<YYYYMMDD>/` directory of THQ-D4. Pass: the copy has exactly one `Froze <n> startup objects` line and no `ERROR` record or `Traceback`, and the harness `OUT/trace.log` has at least one `PASS-END` line (a reconcile pass ran). A copy of `_TUI_LOG_MAX_BYTES` bytes or more leaves log integrity uncertain: the final record can cross the 1 MB cap before truncation occurs. The check then fails and the user decides the next step |
| THQ-D14 | THQ-AC3, M-9 rule 4 | THQ-D11, THQ-D13; THQ-D12 baseline run | Pass end (`window.py`, after the last slice) in two parts. (1) Run all yielding work first: drops (with their disposal and cold-turn cleanup); then, as now before the `set_header` yields, `segment_target = None` and `_ranged`; then one explicit `_clean_cold_turns()` call, then cold-turn header updates (`set_header`). (2) Then one block with no yield until its paint wait, in this order: read the follow generation (pinned panel, no requested anchor) into a new local `follow_generation`, because `valid` reads the local `generation` (service generation); the current `paged` assignment, moved unchanged, because a capacity release can drop a view during the part (1) yields; the `_release_painted_tail_for_view` loop; the bodies of the two `_geometry_update` blocks, unchanged (ranges, `disabled`, `at_live_edge`, `display`; `_order_children`, `move_child`); focus; `refresh(layout=True)` and `_check_refresh()` on `top`, `bottom`, `earlier`, `later`, and `panel`; one `restore_anchor` call. `restore_anchor` gets a keyword `follow` (default `None`, no follow). Only this call passes `follow_generation`, and only when `valid()` returns true; no yield lies between that check and the follow. With a generation, `restore_anchor` serves layout requests created by its full layout with `_serve_pending_layouts(panel)` and `panel._check_refresh()`, then calls `_follow_pinned` before `_restore_anchor_position`. The panel check is separate because `walk_children` excludes the root; otherwise the update timer repeats the full reflow after the spacer grows (implementation evidence, THQ-D14). Its scroll layout and the deferred `scroll_end_if_pinned` stay; its paint wait ends the block. Remove the two `_geometry_update` wrappers and the `hold()` after the pass-end drops. The `finally` call of `_clean_cold_turns` stays and also runs on success | blocked | Command for every benchmark run below: [THQ-D4 summary](transcript-query-scaling-verification/thq-d4-20261019/SUMMARY.md) "Command", with the test ID suffix `[cold-terminal_size1-active-bash-timing]` and its own results directory under `thq-d14-20261020/`. Before code: run it once with the probe (`PYTHONPATH=specs/transcript-query-scaling-verification/thq-d14-20261020/probes`, `-p layout_units`, `LAYOUT_UNITS_OUT=<file>`) and report the maximum and median of each pass-end layout to the user. Before that run, change the probe to wrap `reconcile` and record at most one pass-end sum for each call. A sum adds only the layouts whose probe key has the `reconcile` frame at a pass-end call site (at `22c37d8f74d`: lines 1443 and 1476, the two `_geometry_update` blocks, and 1492, `restore_anchor`). Keep a sum only if the active flag is true at `reconcile` entry and the probe records the line 1492 scroll layout while the flag is true; report the largest and the median kept sum (median rule as in the probe's per-layout median). A sum estimates the merged layout (inference). If the largest kept sum exceeds the accepted frame gap (M-9 rule 4), stop and report. The probe times only layouts; the gap runs below measure the rest of part (2). `test_regression_thq_d14_*` in `tests/tui/test_transcript_window.py` uses two fixtures: a captured reading anchor (`_requested_anchor` false, anchor view mounted) whose part (2) grows the top spacer's rows, which the test asserts, and a pinned live-edge panel whose part (2) increases `max_scroll_y`. For each fixture, from the first `top.set_range` call of the pass end to the `restore_anchor` paint callback, it asserts one full reflow (`Compositor.reflow`) and one `reflow_visible`; this count fails on `939b4b0b026` (THQ-D13). Guards that pass on both revisions: the reader's row at the paint callback equals the row captured before the pass; for the pinned panel, `scroll_y == max_scroll_y` at the paint callback, which fails when the new `_follow_pinned` call is removed. `scripts/run_tests.sh tests/tui/test_transcript_*.py tests/tui/test_invariants.py` passes and skips only the opt-in benchmark cases of `test_transcript_resources.py` (count in THQ-D11). Three focused `timing` runs: each passes (p95, THQ-D11), and the maximum of its `frame_gap_max_ms` values over both cycles ≤ the accepted frame gap (M-9 rule 4, owner THQ-D6). If the tests and p95 pass but a gap fails: keep the code, set this row to `blocked` with the measured gaps and "Next: user decision on the gap result", report to the user, and keep D-11 open. A p95 failure is a new test failure (repository-root `CLAUDE.md`, "Testing") | Code and both regression cases are complete. Final transcript selection: 606 passed, 32 opt-in benchmark skips; the unchanged Ruff invariant also passes its separate baseline check. The pre-change layout-sum gate passes: median 4.196 ms, maximum 14.000 ms over 400 calls. Three timing runs pass p95; largest gaps are 59.571, 50.813, and 65.249 ms, above the accepted THQ-D6 gap. THQ-D16 diagnoses the remaining gap after the user keeps THQ-D6: short batches accumulate before the final reveal and anchor layouts without a paint. Next: finish the [approved paint-checkpoint implementation](2026-10-20-transcript-paint-checkpoints-spec.md) and renew its safety and gap evidence. Its handover records partial implementation and the pinned temporary-anchor gap; no new latency acceptance is claimed. Code is retained, D-11 stays open, and no THQ-D4 run occurs in this THQ-D14 continuation ([evidence](transcript-query-scaling-verification/thq-d14-20261020/SUMMARY.md)). User approves the two-part plan on 2026-10-20. Reasons: `_geometry_update` follows a pinned panel at once, but `scroll_end_if_pinned` follows only after two refreshes, and `_follow_pinned` does nothing while `_restore_anchor_position` sets `authored_scroll`; each `_drop` and `_clean_cold_turns` restores the anchor in its own `_geometry_update`, so `hold()` is not needed (inference, not tested); one final layout alone is not safe, because each intermediate layout and restore protects a paint during the next yield, and a batch hold across those yields can exceed one `FRAME_POLICY` period, which M-9 rule 4 forbids. The user confirms on 2026-10-20 that the open THQ-D12 decision does not block this row; the gap gate uses the accepted value (THQ-D6) until the user decides THQ-D12. The layouts inside each `_drop` stay. The THQ-D14 evidence records the measured gap. Recommendations for D-11, under the concept approval rule: close it if the gap runs meet M-9 rule 4; correct its figures in either case: its 28 ms collection cost and 66.8–94.5 ms gaps predate THQ-D13, and it counts two full layouts in each `_geometry_update` and in `restore_anchor`, but the second is `reflow_visible` when no layout request is pending (Textual 8.2.8 `Screen._refresh_layout`). Inference, not verified: the new order keeps the user-visible order of effects, and the tail release in part (2) no longer paints uncompensated during the `set_header` yields. Unchanged gap: a paint during the rule `remove()` or `mount()` yield of `set_header` can show the header change before the block compensates it, as before |
| THQ-D15 | — | — | Draft the layout/paint separation rule proposed on 2026-10-19 as a new clause in `docs/motion-concept.md` | complete | Clause states the four proposed rules; `AGENTS.md` concept row version updated | User approves drafting on 2026-10-20. M-9 and drift D-11 in motion concept v0.6; `AGENTS.md` row shows DRAFT v0.6. Clause not reviewed |
| THQ-D16 | M-9 rule 4; THQ-D14 gap gate | THQ-D14, THQ-D4 | Diagnose the remaining frame gaps with unchanged runtime source and tests; keep the accepted THQ-D6 limit | complete | Compare the focused cold 160×48 active-bash timing case without instrumentation and with callback/collection tracing; use sampled stacks only if attribution needs them. Record resource limits, gap contributors, probe overhead, and unresolved causes. Diagnostic runs do not renew acceptance | User selects focused diagnosis on 2026-10-20. All three focused cases pass p95. Uninstrumented gaps are 59.080/58.388 ms; detailed tracing records 1,714 batches below 33 ms but a 67.709 ms paint gap. Short slices, final group reveal, and final anchor layout accumulate without a paint. THQ-D12 latency targets remain undecided. No production fix or review pass belongs to this task. [Execution evidence](transcript-query-scaling-verification/thq-d16-20261020/SUMMARY.md) |

## Verification evidence

Evidence lives in `specs/transcript-query-scaling-verification/`. Each linked
report owns its revision, environment, command, and skipped checks. The
[implementation checkpoint](transcript-query-scaling-verification/SUMMARY.md)
and [manifest](transcript-query-scaling-verification/manifest.json) own the
2026-10-18 logs, samples, source hashes, and skips. After `7424c908725`,
THQ-D3 to THQ-D14 change window, replay, policy, startup, and benchmark code,
but not `SessionDB` queries or preparation. So THQ-AC2 and THQ-AC5 stay valid
on `7424c908725`; a failure of their tests in the THQ-D4 combined selection
sets that criterion to `failed`. The final combined selection passes
THQ-AC1 and THQ-AC4. THQ-AC3 now passes with all four corrected parent TVV settings;
THQ-P1 records the probe timing correction and evidence. THQ-D14 remains
blocked on the separate M-9 frame-gap check; this does not fail THQ-AC3.

| Criterion | Result | Evidence and renewal |
| --- | --- | --- |
| THQ-AC1 | passed | The final combined selection passes all 31 query-scaling cases on `daa1ffb9b90`, with zero failures or skips ([current evidence](transcript-query-scaling-verification/thq-d4-final-20261020/SUMMARY.md)) |
| THQ-AC2 | passed | Medians 543/89/45 steps at all sizes; traced page, lookup, and extent plans use index searches only ([renewal](transcript-query-scaling-verification/renewal-20261019/SUMMARY.md)) |
| THQ-AC3 | passed | The final 32-case matrix and combined trace checks pass on `daa1ffb9b90`. The THQ-D4 log retry and all four corrected parent TVV settings pass. THQ-P1 preserves every frame and causal assertion and the five-second resize budget ([retry and parent evidence](transcript-query-scaling-verification/thq-d4-final-20261020/retry-20261020/SUMMARY.md)) |
| THQ-AC4 | passed | Fault, retry, stale-read, cancellation, and migration cases pass in the final combined selection on `daa1ffb9b90`, with zero failures or skips ([current evidence](transcript-query-scaling-verification/thq-d4-final-20261020/SUMMARY.md)) |
| THQ-AC5 | passed | Batch medians stay flat across sizes; batches hold at most 8 records; lock durations and traced plans retained ([renewal](transcript-query-scaling-verification/renewal-20261019/SUMMARY.md)) |

The THQ-D4 combined selection is the owner-test set and the final functional
selection; it decides THQ-AC1, THQ-AC4, and the trace part of THQ-AC3. It is
one run (user approval of 2026-10-19); inference: no baseline run, because
the approval names one run. Run pytest checks through
`scripts/run_tests.sh`. Exclude `history_workloads` from functional runs; run
the benchmark matrix separately with the existing opt-in flag. Run each
changed regression alone before the combined run. Parent TVV owns the
terminal procedure. Record exact node IDs, revision, dirty-file hashes, OS,
terminal type/sizes, and every skip or deselection. Never run the whole TUI
directory; repository policy replaces the repository-wide default suite with
the THQ-D4 selection.

## Rollout and recovery

Before migration, back up the database with SQLite's backup API. Add derived
tables through the existing schema-migration owner; keep canonical tables and
old query code until the new path passes acceptance. Rebuild only the requested
session on demand. Record build progress, applied watermark, index size,
query work, and receipt consistency without storing message text in logs.

Stop rollout on canonical mismatch, cutoff leak, visual regression, or missing
receipt/index atomicity. Recover with the prior application and the pre-change
backup if schema compatibility requires it. Discard only derived generations
when rebuilding on the new version. Preserve later canonical writes through
an explicit export/restore procedure before using an older backup. Do not
present backup replacement as lossless after new writes.

## Open decisions

No item below blocks approval or implementation: until each decision, the
policy-owned targets and the accepted gap (THQ-D6) apply.

- THQ-D12 latency targets: the user decides the proposal in that row. The accepted THQ-D6 gap stays; THQ-D16 diagnoses its failure.
- D-11 in `docs/motion-concept.md`: the THQ-D14 row owns the recommendation.
- Before rollout: verify schema compatibility and get approval for the
  output history C amendment (Scope and owners).

## Review loop

This section owns the review pass counts of this spec. Fresh reviewers return
findings only; review approval authorizes no implementation.

| Review | Date | Findings per pass (HIGH/MEDIUM/LOW) | Result |
| --- | --- | --- | --- |
| Whole spec | 2026-10-18 | 1: 3/1/0; 2: 2/0/0; 3: 0/0/0 | Approved at pass 3; an interrupted pass 3 attempt does not count |
| THQ-D14 row; from pass 4, scoped to the last fix diff | 2026-10-20 | 1: 3/6/1; 2: 3/7/3; 3: 2/7/3; 4: 0/4/4; 5: 0/3/4; 6: 0/3/2; 7: 0/2/2; 8: 0/2/1; 9: 0/1/1; 10: 0/0/2 | All fixed, none rejected; the loop ends at pass 10 |
| Whole spec, user request | 2026-10-20 | 11: 3/9/5 | All fixed, none rejected; the user approves the M-9 rule 4 edit. Pass 11 is the first of at most 5 passes the user's request allows |
| Scoped to the pass 11 fix diff | 2026-10-20 | 12: 0/7/4 | All fixed, none rejected. The user stops the loop after pass 12 |
| Scoped to the last fix diff, user request | 2026-10-20 | 13: 0/5/5 | All fixed, none rejected. Status returns to DRAFT: the THQ-D rows change behavior after the pass 3 approval (`AGENTS.md`, "Specs"). The user allows pass 14 only if pass 13 finds a HIGH or MEDIUM issue |
| Scoped to the pass 13 fix diff | 2026-10-20 | 14: 0/6/3 | All fixed, none rejected. The loop ends at pass 14, as the user asks; the pass 14 fixes are not reviewed. The user then asks for pass 15, scoped to the pass 14 fix diff, as the last pass; a started pass 15 run was stopped and does not count. After pass 15, THQ-D14 proceeds while the status is `DRAFT` (user confirmation, 2026-10-20) |
| Scoped to the pass 14 fix diff; final pass, user request | 2026-10-20 | 15: 0/1/1 | Both fixed, none rejected: require a new harness `OUT` directory to exclude stale trace records; treat a log at the cap as uncertain integrity. No further review runs. Fixes are unreviewed; status stays DRAFT. THQ-D14 proceeds under the recorded user authorization |
