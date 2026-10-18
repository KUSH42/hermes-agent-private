# Transcript visibility and viewport stability spec

**Status:** APPROVED
**Implementation:** not started
**Acceptance:** failed (current-source baseline; no fix exists)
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
**Estimated tests:** 29 cases: TVV-1 15, TVV-2 10, TVV-3 4.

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

### Tests (10 cases)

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

### Tests (4 scenarios)

Proposed `test_transcript_frame_continuity.py` scenario names:

- `test_turn_boundaries_keep_reasoning_and_answer_visible`
- `test_overflow_pause_and_rejoin_preserve_user_viewport_intent`
- `test_paging_collapse_and_resize_have_explained_frame_changes`
- `test_storage_and_capacity_delays_preserve_visible_source`

Each scenario asserts the TVV-3-AC1 frame and source conditions. The settings
matrix runs inside each bounded scenario. The PTY procedure is separate.

## Implementation order

These tasks track future implementation. Investigation done during drafting
appears in the evidence section; it does not complete an implementation task.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence or next action |
| --- | --- | --- | --- | --- | --- | --- |
| TVV-T1 | TVV-1-AC1; TVV-2-AC2; TVV-3-AC1 | Explicit implementation authorization | Add the frame recorder, failing regressions, and four-flow baseline | pending | Record actual paints before either fix; retain every TVV-3 baseline flow | E1–E4; save a reproducible harness and traces |
| TVV-T2 | TVV-2-AC1–AC3 | TVV-T1 | Correct exact source-boundary matching | pending | Focused anchor, snapshot, and frame cases meet AC1–AC3 | No fix; implement only after approval |
| TVV-T3 | TVV-1-AC1–AC3 | TVV-T1 | Prepare and commit archive replacement before old-view retirement | pending | Fault, region, pin, ledger, and frame checks meet AC1–AC3 | No fix; verify staged activation and cleanup |
| TVV-T4 | TVV-3-AC1 | TVV-T2; TVV-T3 | Repeat the four-flow baseline after both fixes and record dispositions | pending | Save each trace and record every failing path | Return to DRAFT for any additional fix |
| TVV-T5 | TVV-3-AC2; all criteria | TVV-T4 | Run scoped integration and PTY acceptance | pending | Meet every criterion; preserve source and live-tool placement | PTY not run; record readiness and cleanup |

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
| TVV-1-AC1 | failed | Source revision + fingerprint above; E1/E2 | Session probes and retained summaries show blank intermediate frames | Add retained harness; repeat both sizes and effects |
| TVV-1-AC2 | unverified | Not run | Fault-preservation proposal only | TVV-T1/T3 |
| TVV-1-AC3 | unverified | Not run | Nested reasoning code flickers in E2; full region/pin contract not tested | TVV-T3 |
| TVV-2-AC1 | failed | Source revision; E4 | Shared boundary resolves to earlier segment | TVV-T2, including transformed/UTF-8 cases |
| TVV-2-AC2 | failed | Source revision + fingerprint; E2/E3 | Both channel fixtures drift; unchanged roundtrip moves one row | TVV-T2; retained frame and ten-cycle evidence |
| TVV-2-AC3 | unverified | Not run | Copy caller inspected; behavior not re-tested | Run anchor and snapshot checks |
| TVV-3-AC1 | unverified | E1–E4 cover part of the matrix | Two defects reproduced; broader classification remains open | TVV-T4 |
| TVV-3-AC2 | unverified | No PTY run | Headless evidence only | TVV-T5 |

Earlier session checks passed 130 order/identity tests and 102 archive
visibility/integration tests, with no skips. Those tests preceded this draft
and do not prove frame continuity. This spec-only task changes no runtime or
test file; no new production-suite baseline or verification run is claimed.

## Rollout and recovery

No deployment or durable-data migration is proposed. Implement the two fixes
as separately reviewable changes on the current branch. Before release, stop
if frame visibility, interaction ownership, source bytes, resource bounds,
or live-tool placement regress. Recover by reverting the specific runtime
change through the project's authorized Git workflow; retain archive data
and diagnostic traces. Never clear history to hide the symptom. Re-run
scoped checks and one readiness-verified PTY flow after recovery.

## Open decisions

None for the two defined fixes and bounded investigation. TVV-3 causes remain
unconfirmed; they do not block approval of this scope. They block overall
runtime acceptance until TVV-3 evidence passes. If investigation requires
another runtime change, return the affected scope to DRAFT, add its exact fix
and acceptance criteria, and review it before implementation.

## Change control

Follow `docs/spec-template.md`, Change control. Keep requirements in their
owning TVV section and progress in the execution table above. A relevant
source change makes its probe evidence stale until reproduced. Planning,
review, and approval do not authorize implementation.

## Review record

The user requests a review loop on 2026-10-18. Review approval covers the
defined changes and investigation procedure; runtime acceptance requires
the separate evidence above. No runtime or test implementation is authorized.

| Pass | Findings | Disposition | Lines after fixes |
| --- | --- | --- | --- |
| 1 | 3 HIGH, 1 MEDIUM, 0 LOW | Fixed approval cycle, non-`ok` page preservation, retirement recovery ownership, and candidate-charge assertions. No findings rejected. | 475 |
| 2 | 0 HIGH, 1 MEDIUM, 0 LOW | Fixed baseline ordering: TVV-T1 records all four flows before either fix; TVV-T4 compares after-fix traces. No findings rejected. | 482 |
| 3 | 0 HIGH, 0 MEDIUM, 0 LOW | Fresh review finds no remaining issues. Set Status to APPROVED; Implementation and Acceptance retain their existing values. | 490 |

Review verification on 2026-10-18 uses the current worktree based on
`3c315cb7b12`, with only this spec changed by the review. Existing runtime
edits remain outside this task. `git diff --check --` with this spec path
passes. A local Python document check confirms all five Markdown link
targets exist, all eight criteria have evidence rows, all five task rows are
unique, and the estimated test total matches the section totals. Runtime
baseline, focused tests, and final tests are skipped for this spec-only
change. PTY acceptance remains unverified. Skill and memory updates are
skipped: this review adds no reusable facts outside the spec and its history.
