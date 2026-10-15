# Textual — Expensive animation worker isolation spec C1b (publication and lifecycle)

**Status:** APPROVED
**Deferred:** 2026-10-12, by user decision. The remaining work (adapter enabling and open acceptance measurements) is deferred. Reason: the Drawbraille engines are optional decoration, and the user can turn them off if they cause problems. All 28 worker adapters stay disabled. The implemented code stays in place. Do not resume unless the user reopens it.
**Date:** 2026-10-11
**Branch base:** `feat/textual-migration`
**Source revision:** `c24cdc84920`
**Amendment:** "Publication amendment P — prepared strips and geometry
charging" at the end of this file is APPROVED by the user on 2026-10-11 and
implemented at `98c76ed3650`; its acceptance failed (see "Amendment
implementation record"). AW-2 and AW-3 keep their approved text. Their implementation stays the production path until a
later approved change removes rows mode (see the amendment's
"Implementation order, scope, and rollback").

**Addresses:** applying prepared Drawbraille frames, memory limits, owner lifecycle, and failure counting
**Test files:** `tests/tui/test_animation_worker_publication.py`,
`tests/tui/test_animation_worker_lifecycle.py`,
`tests/tui/test_anim_engines_new.py`
(AW-2 and amendment P-1 to P-3 tests go in the publication file; AW-3 tests go
in the lifecycle file; the amendment P-4 test goes in the engines file)
**Estimated tests:** 25 implemented (13 and the 12 of the amendment)
**Implementation:** partial
**Acceptance:** failed
**Series:** split from [C1a](2026-10-10-textual-animation-workers-spec-C.md) on
2026-10-11. The series is C1a (pool, commands, eligibility, tick contract), C1b
(this file), and [C2](2026-10-11-textual-animation-workers-spec-C2.md)
(timeouts, crash recovery, shutdown deadline). C1b depends on C1a. C2 depends on
C1a and C1b.
**Dependencies:** C1a's compute contract is implemented at `6fe1a5a7810b9f3d8ad2c06a24246f4701c5f835`.
C1a's header status is APPROVED, with partial implementation, partial
acceptance, and all real adapters disabled. [Frame B](2026-10-10-textual-frame-pipeline-spec-B.md)
and [Stream A](2026-10-10-textual-stream-isolation-spec-A.md) are IMPLEMENTED.

## Summary

C1a computes frames in worker processes. C1b turns the results into screen
output within B's budget, bounds the memory that results use, and defines what
happens to owners when the overlay stops, resumes, fails, or loses its process.

## Scope and evidence limits

C1b inherits C1a's "Integration with B and the motion gate" section (the `_tick`
contract and step order), its "Related specs and failure ownership" section, the
`WorkerPolicy` dataclass and its field list, the schemas, the mailbox rule, and
the adapter table. C1b does not restate them. Line numbers are valid at
`c24cdc84920`; symbols own the requirement.

## AW-2 — Publish prepared frames without repeated parsing

### Problem

`DrawbrailleRenderer.render_frame` (`drawbraille_overlay.py:1171`) splits frame
text rows and builds styled `Text` with gradient, hue, alpha, and fade during UI
ticks. Moving engine math alone leaves that conversion and allocation on the
event loop. The Drawbraille path contains no ANSI parsing.

### Fix

Move the row and color calculations of `render_frame` (gradient, hue, alpha,
fade) to the compute worker. Extract those calculations, including the
`_resolved_multi_colors` branch, into one pure function in
`drawbraille_renderer.py`. `DrawbrailleRenderer.render_frame` and the worker
both call it, so there is one copy. The fade state machine stays UI-side. Return
immutable row runs containing text and resolved style data. Skin colors travel
as plain values in the configuration command; the worker never reads skin or
widget state.

The controller validates results before publication or Rich construction. Rows
must be a tuple with at most the sampled height entries. Each row must be a
tuple of `(text, foreground)` runs. Both values must be strings. Foreground must
match `#[0-9a-fA-F]{6}`. Text permits only ASCII space and Unicode braille
characters U+2800 through U+28FF; every permitted character occupies one column.
An empty row tuple is valid. An empty run text, newline, tab, other control
character, or other Unicode character is invalid. A frame with no rows is valid
and displays empty content. Each row's sum of text lengths must not exceed the
sampled width. Total runs must not exceed `result_runs_max`. Equality at every
limit is valid. Reject nonpositive sample geometry and any result that has both
rows and a failure payload. A failure uses C1a's failure schema and has no rows.
Validate the current session, owner generation, geometry, and configuration
revision before counting an outcome; stale results are discarded. The sample
sequence is C1a's sample `tick`. It must be a positive integer matching the
sample actually dispatched for that owner generation. The controller validates
this correspondence before releasing the in-flight command. Each owner tracks
the last consumed sequence, initially zero. Consume only a newer sequence and
advance that marker before admission or failure counting. Duplicate or older
outcomes neither count nor reset. A newer queued sample does not invalidate a
dispatched sample's result; sample 1 can be accepted while sample 2 remains
pending. Result size is the UTF-8 byte length of all row text plus 16 bytes per
style run. This formula serves the validation limit and the aggregate bound. The
limits are the `WorkerPolicy` fields `result_bytes_max`, `result_runs_max`, and
`aggregate_bytes_max`; C1a owns their values. Oversized or malformed output
freezes the previous frame and reports worker failure.

Retain at most one published result per owner plus one running result per owner.
The overlay's decoration `_tick` (C1a "Integration with B") reads the published
slot at B's cadence and compares frame identity. It calls `mark_dirty` only when
the row tuple changed. Until the first result is published the overlay keeps the
content its `Static` holds today; `_start_anim` in worker mode clears the
prepared cache only. The overlay is a `Static`; it has no render override.
`_tick` converts the published row runs into one Rich `Text`, calls
`self.update(...)`, and refresh routing goes through `FrameRefreshMixin` into
`mark_dirty` (`animation.py:695-708`). The conversion cost is inside the
decoration budget. The `result_bytes_max` limit is an upper bound. The
implementation records the conversion benchmark defined below. If its p95
exceeds half of `FRAME_POLICY.decoration_seconds`, keep real adapters disabled
and report acceptance failed. Propose a lower result limit to the user; changing
C1a's normative field needs a separate approved spec change. The no-clock
fallback uses the same path and plain refresh. Neither path calls engines, runs
`render_frame`, or reads cache files.

Keep conversion to `Text` and widget mutation on the event loop. Cache that
conversion by owner generation, geometry, `config_revision`, and row-tuple value
identity. Unequal rows under unchanged configuration require a new conversion.
Equal rows cause no `update`, even after a configuration revision changes;
refresh the cache identity without changing the displayed value. The aggregate
bound is a logical payload bound, not a Python heap measurement. It counts
published rows, running-result reservations, cached rows, and prepared `Text`,
including the `Text` retained by `Static`. Charge rows with the result-size
formula. Charge each prepared `Text` with its source rows' result size. Count a
shared object once; rows and their converted `Text` are separate charged
objects. Clearing a cache reference does not free a charge while `Static`
retains the object. Release that charge only when widget content is replaced or
the widget is unmounted. Keep the initial static content outside this worker
ledger.

Reserve `result_bytes_max` before dispatching a sample to a worker. Replace the
reservation with the validated result's actual charge when the result arrives;
release it on failure, stale delivery, process death, or confirmed release. At
C1a mailbox step 5, reserve the additional `Text` charge for unequal rows before
accepting the success or resetting the failure counter. Hold that reservation
through step 10 conversion and replace it with the actual `Text` charge. Equal
rows need no conversion reservation. If C1a step 7 returns early, step 8 hides
the overlay, or a lifecycle change prevents step 10 application, discard the
accepted rows and release the conversion reservation. Keep the previously
displayed `Text` charged. Acceptance at step 5 already reset the failure
counter; later application cancellation does not undo that reset. No accepted
frame or conversion reservation survives an early return. A failed reservation
drops the result without counting or resetting. Transfers between slots and
cache do not add a second charge to the same rows. All admission and ledger
changes use the controller mailbox lock; never run Rich conversion under that
lock. Admission cannot exceed `aggregate_bytes_max` at any intermediate step.

When admission needs space, evict published or cached row objects that have no
other retained reference, first for invisible owners and then for visible
owners. Within each group, evict by oldest successful publication sequence, with
owner ID as the tie-breaker. Never evict a running reservation or displayed
`Text`. Eviction keeps the current `Static` content and starts no synchronous
computation. If eviction cannot admit a sample reservation, skip that sample. If
eviction cannot admit a received result or its `Text`, drop that result. These
drops do not count or reset engine failures. The owner remains eligible for
later samples. At the initial policy values, `owner_limit * result_bytes_max`
equals `aggregate_bytes_max`; multiple charged objects per owner can exceed that
bound.

No frame cache stores user content on disk. The startup-cache owner is
unchanged. Do not add a disk cache for live tool content. Do not share mutable
Rich objects between worker and UI ownership.

### Behavior table

| Condition | Expected |
| --- | --- |
| Published result evicted for memory | Keep `Static` content; no `update`; the owner keeps sampling; next result republishes |
| Result above a `WorkerPolicy` limit | Freeze the previous frame; count one validation rejection |

### Tests (8)

- `test_each_eligible_engine_matches_synchronous_output` — for every key in the
  adapter table, worker output equals synchronous output for one `params`
  sequence, and the `stateful` flag matches a run with skipped ticks.
- `test_render_reads_prepared_frame_without_compute` — engine, `render_frame`,
  and file-access spies stay unused during the `_tick` apply step.
- `test_identical_frame_does_not_refresh` — an equal row tuple (value equality)
  causes no `update` call and no dirty publication.
- `test_resize_and_skin_revision_reject_stale_results` — old geometry or style
  cannot reach the screen; sample 1 remains valid with sample 2 pending, while
  duplicate, older, and undispatched sequences cannot count or repaint.
- `test_prepared_cache_stays_within_memory_bound` — reservations, rows, and
  displayed `Text` preserve the bound; clearing cache aliases cannot free
  displayed charges; admission drops preserve static fallback; rows that fit
  without space for conversion are dropped at step 5 and do not reset the
  failure counter; abandoned conversion reservations are released; step-7 early
  return and step-8 completed hide release accepted rows and reservations while
  keeping displayed `Text` charged.
- `test_fade_duration_ignores_dropped_samples` — fade-out finishes after its
  configured tick count and hides the overlay although samples are superseded or
  an engine tick fails; fade-out retains ownership until completed hide releases
  it.
- `test_malformed_or_oversized_frame_cannot_reach_textual` — validation rejects
  bad output before Rich construction; cover exact geometry, byte, and run
  boundaries, invalid styles, invalid run types, empty rows, and forbidden
  characters.
- `test_apply_step_makes_one_text_build_and_one_update` — a result at the
  `result_runs_max` run maximum applies with exactly one `Text` build and one
  `update` call, including the row-tuple equality compare. With elapsed time
  injected at half of `FRAME_POLICY.decoration_seconds`, B keeps the owner
  active; with elapsed time above the budget, B suspends it. The controller also
  rejects a result above the run maximum as oversized. Use spies on the
  conversion entry point and `update`; per-run style construction inside that
  single conversion is permitted. A second unequal frame under unchanged
  configuration builds and updates again; an equal frame does neither. The test
  makes no wall-clock assertion.

## AW-3 — Owner lifecycle and failure counting

### Problem

Moving computation outside Textual creates stale-result and owner-lifecycle
risks. Overlay failure counting at `drawbraille_overlay.py:1145–1161` must
remain visible rather than disappearing into asynchronous futures.

### Fix

Unmount, completed hide, reduced motion, and `watch_fps` change invalidate the
owner generation before releasing queued work. A fade-out hide request retains
ownership and sampling until `_do_hide` calls `_stop_anim`. Immediate hide calls
`_stop_anim` immediately. The hook is `_stop_anim` itself, so every caller is
covered. `_start_anim` creates no worker owner while `_failsafe_disable` is set.
A release after shutdown has begun, or after the controller has terminated its
workers, is a no-op and never raises. After `_stop_anim`, hidden owners retain
no ongoing samples. Overlay re-show (`_start_anim`) creates a new worker engine
with current parameters and a new owner generation. Same-session history resume
(OH-C3) stops no overlay and changes no session generation. C1b adds no hook for
it, so it changes nothing: the owner generation and valid samples stay. Late
results are ignored. B's liveness signals stay independent of worker health: a
`_failsafe_disable` overlay behaves as today. Its `_tick` returns at the first
line, the last frame stays, and the clock subscription and motion registration
stay until the next `_stop_anim`. On the third counted failure, release the
worker owner immediately and discard its published slot and cached rows. Retain
and charge the displayed `Text` until replacement or unmount. Pending results
from that released owner cannot repaint or retain slots.

Worker exceptions include the failure payload defined in C1a's schemas and an
anonymous engine identifier. Keep the existing disable rule at
`drawbraille_overlay.py:1145-1161`: `_engine_failure_count` stays UI-side,
resets on an accepted success, and three consecutive failures set
`_failsafe_disable` (permanent for that overlay; no reset exists).

Consecutive failures mean outcomes consumed by the UI mailbox read, not every
outcome computed by the worker. Replacing an unread result marks that result
superseded, including unread successes and failures. Superseded outcomes neither
count nor reset the counter. A mailbox read consumes an outcome at most once.
Only a validated current success admitted at mailbox step 5 within the aggregate
bound resets the counter. A stale result or an aggregate admission rejection
neither counts nor resets. Cancellation after step-5 acceptance releases memory
without undoing the reset; acceptance does not require a screen update. A
success with equal rows resets without a `Text` build or `update`.

Counting by result kind:

| Result kind | Counts | Resets counter |
| --- | --- | --- |
| Engine or trail exception reported by worker | yes | no |
| Validation rejection (malformed or oversized result) | yes; previous frame stays | no |
| Aggregate-memory drop | no | no |
| Accepted success (including rows equal to the last rows) | no | yes |
| Stale, superseded, released | no | no |
| Process death | not counted; the next mailbox read sets `_failsafe_disable` and releases every owner on that process (C1b owns this rule; C2 cites it) | n/a |

The renderer-conversion exceptions of `render_frame` move to the worker and
count as engine exceptions; today they are outside the `try`, so this is a
stated change. Frame failure must never interrupt required content capture or
tool execution. A controller thread detects process death through the process
sentinel and writes it to the mailbox. The mailbox read in `_tick`,
`_start_anim`, or `_stop_anim` (C1a) applies it by setting `_failsafe_disable`
and releasing the owner. "At once" means at the next of those calls.

C1b owns the app's `on_unmount` call (`app.py:1235`). It terminates
application-owned compute workers without joining on the UI thread, after
`prepare_close()` returns and before `shutdown_services()`. Sample timeouts, the
crashed-pool flag and its recovery, and the shutdown deadline belong to [spec
C2](2026-10-11-textual-animation-workers-spec-C2.md). C2 replaces the unmount
call and adds timeouts. Until C2 lands, process death only disables its owners
and no worker restarts. A stuck sample also freezes the owners on its process,
and C1b accepts that gap. Live transcript storage failures keep A's
required-content failure path.

### Tests (5)

- `test_unmount_invalidates_late_worker_result` — released owners and owners
  whose session generation changed cannot repaint or retain slots; a release
  after the controller terminated its workers raises nothing; app unmount
  terminates application-owned workers without joining on the UI thread.
- `test_unchanged_generation_keeps_samples_and_reshow_renews_generation` — a
  tick with no stop and an unchanged session generation keeps the published
  sample; overlay re-show creates a new owner generation.
- `test_reduced_motion_stops_expensive_sampling` — samples cease and B's static
  liveness persists.
- `test_consecutive_engine_failures_keep_existing_disable_rule` — three counted
  failures (engine, validation) disable only the overlay and log tracebacks;
  stale, superseded, and aggregate-drop results do not count; re-showing the
  disabled overlay creates no owner; late results after disable cannot repaint
  or retain slots. With UI reads blocked, three overwritten failures count once;
  failure/success/failure counts only the final failure. Three failures consumed
  in separate reads disable; a consumed success between failures resets the
  counter; step-5 accepted success resets even when step 7 or step 8 cancels
  application, while admission rejection does not reset.
- `test_worker_crash_keeps_stream_capture_alive` — process death preserves the
  argument and archive order that [Stream
  A](2026-10-10-textual-stream-isolation-spec-A.md) defines, disables only
  owners on that process, and gives new owners only a live process.

## Implementation order and rollback

Implement C1a first, then AW-2, then AW-3. C2 follows C1b. Migrate Drawbraille
engines one adapter at a time by marking keys eligible in C1a's adapter table.
C1b is not IMPLEMENTED until every `_ENGINES` key passes the per-key test and is
eligible. Keep B functional with static decoration if C1b fails. Roll back
worker publication and engine registration together; do not restore expensive
synchronous work as an automatic failure fallback.

## Verification

Run the named files, `test_anim_overlay.py`, `test_drawbraille_v2.py`,
`test_drawbraille_overlay.py`, `test_drawbraille_cleanup.py`,
`test_drawbraille_renderer.py`, `test_anim_orchestrator.py`,
`test_anim_crossfade_and_sdf_timeout.py`, `test_animation.py`, and
`test_invariants.py`. Do not run `tests/tui/` whole. Use a real spawn-process
smoke test in addition to deterministic controller fakes. Report unavailable
process tests explicitly. The live 30-second CPU and latency targets stay
unmeasured until a user-run measurement; the verification report must say so.

### Conversion benchmark

Deterministic tests verify routing and structural counts. This benchmark
measures conversion cost separately; it does not verify the live CPU or latency
targets.

Use a mounted overlay with B's clock and the application controller. Construct
one valid immutable result at both `result_runs_max` and `result_bytes_max`. At
the initial policy values, use 60 rows of 200 alternating-color runs, two
characters per run, and sampled geometry 400 by 60. Use braille characters
except for 928 ASCII spaces; the result-size formula yields exactly 256 KiB.
These fixture values derive from C1a's policy; assert both limits against
`WORKER_POLICY` before measuring. If approved policy values change, regenerate
the fixture to reach both limits or report why simultaneous equality is
impossible.

Alternate foreground colors between two valid hex colors on successive frames,
so row equality cannot skip conversion. Run 30 warm-up applications and then 200
measured applications. Use `time.perf_counter_ns` around the whole UI apply
step, including equality comparison, `Text` construction, and `update`; exclude
sample computation and waits for delivery. Run the benchmark with suspension
recorded but disabled by a benchmark-only harness so all applications execute.
Report the nearest-rank p95 (sorted sample 190), maximum elapsed time, policy
values, Python/Textual/Rich versions, operating system, CPU model, and command.
The p95 must not exceed half of `FRAME_POLICY.decoration_seconds`. Report
unavailable benchmarking as unverified acceptance. Never lower a normative
policy value silently. Restore ordinary B suspension for deterministic routing
checks and production.

Before implementation, confirm approval of this spec; C1a and C2 need their own
approval. Update TUI development skills and memory mirrors after verified
behavior changes, then mark IMPLEMENTED.

## Fresh-agent handover

Use [the implementation handover](2026-10-10-textual-pipeline-handover.md) to
resume work. Update its current state and append a checkpoint after every step
or milestone, including verification, failure, approval, and rollback. Update
the handover before ending a turn or transferring work. Spec requirements remain
owned by this file; the handover records execution state and evidence only.

## Review loop record

The review changes this spec only. Production code, tests, C1a, C2, handover,
skills, and memory mirrors remain unchanged during the loop.

### Pass 1

A fresh reviewer found 5 HIGH, 2 MEDIUM, and 2 LOW issues. All nine are fixed:
cache identity, displayed-content accounting, fade-out ownership, mailbox
outcome counting, validation rules, fake-clock assertions, disabled-owner
cleanup, dependency status, and policy arithmetic. No finding is rejected. A
fresh pass must verify the fixes before approval. Implementation and acceptance
stay `not started` and `unverified`.

### Pass 2

A fresh reviewer found 2 HIGH and 1 MEDIUM issues. All three are fixed:
dispatched-result sequence acceptance, step-5 conversion reservations, and an
explicit conversion benchmark with a policy-change approval boundary. No finding
is rejected. A fresh pass must verify the revised contracts before approval.

### Pass 3

A fresh reviewer found 1 HIGH issue about acceptance followed by application
cancellation. The ambiguity is fixed: step-5 acceptance resets the counter;
step-7 early return and step-8 hide discard rows and conversion reservations.
The proposed delayed reset is rejected because C1a owns the step-5 reset order.
No issue remains unresolved from this pass. A fresh pass must verify the fix.

### Pass 4 — Approved at 2026-10-11T07:15:34Z

A fresh reviewer reports 0 HIGH, 0 MEDIUM, and 0 LOW issues. C1b is APPROVED.
Implementation remains not started. Acceptance remains unverified. All seven
local links resolve. The benchmark fixture reaches both policy limits.

Runtime suites, single-test runs, and the benchmark are skipped because this
task reviews a spec without implementation. Formatting uses the existing
Markdown style; npm formatting is skipped because this project does not use that
workflow for Textual specs. Handover, skill, and memory writes are skipped under
the spec-only rule. The spec records the review decisions, so no separate memory
fact is required. No production or TUI behavior changes require skill updates.

## Implementation record — 2026-10-11T07:29:27Z

Publication and lifecycle code and all 13 named tests are present. Baseline:
591 passed, 3 failed, 0 skipped. Verification: 604 passed, 3 failed, 0 skipped.
All three failures match baseline. Individual named tests, real spawn, process
crash, and non-UI app-unmount joins pass. No third combined run occurs.

The mounted conversion benchmark reports p95 36.96838 ms and
maximum 38.91224 ms against the 2 ms threshold. Acceptance
is failed. Real adapters remain disabled. Status stays APPROVED and
Implementation stays partial because the completion rule requires all adapters
to be eligible. No normative policy value changes.

Portable evidence: `hermes-agent/docs/animation-workers-c1b.md` and its linked
JSON record. Detailed logs: `~/.hermes/c1b-verification/`. A lower-limit diagnostic
records 200 runs, 4,400 logical bytes, and p95 0.45678 ms.
Recommend a separate C1a amendment for lower result limits; an 8 KiB/200-run
candidate needs exact-ceiling acceptance and real-geometry review. Live CPU and
latency remain unmeasured. C2 remains DRAFT and unchanged.

## Publication amendment P — prepared strips and geometry charging — 2026-10-11

**Amendment status:** APPROVED by the user on 2026-10-11, with the eight
decisions of "Decisions that need the user's approval at design review". The
review loop is recorded under "Amendment review record". Implemented at
`98c76ed3650`; acceptance failed.
**Source revision:** `946c6d9d96e`
**Requirements owner:** [C1a](2026-10-10-textual-animation-workers-spec-C.md),
section "Publication cost and larger-fill revision — 2026-10-11". That section
is APPROVED as requirements. This amendment is the C1b design that its gate
table names. Line numbers below are valid at `946c6d9d96e`; symbols own the
requirement.
**Test files:** `tests/tui/test_animation_worker_publication.py` (P-1, P-2,
P-3), `tests/tui/test_anim_engines_new.py` (P-4)
**Estimated tests:** 12

This amendment selects a representation, the process and thread owners, the
supported fill domain, the charging rules, the measurement intervals, the
fixtures, and the implementation scope. It does not approve production limits
and it enables no adapter. Motion policy stays owned by
`docs/motion-concept.md` M-1, M-2, and M-3. This amendment changes no motion
gate, no channel, no tier, and no frame owner. `AnimationClock` stays the one
frame owner (M-3).

### Terms

Each term has one meaning in this amendment.

| Term | Meaning |
| --- | --- |
| Prepared mode | A controller constructed with `publication="strips"` |
| Rows mode | A controller constructed with `publication="rows"`; today's AW-2 path |
| Run rows | The row form that AW-2 defines: a tuple of rows, each a tuple of `(text, foreground)` runs |
| Palette rows | The wire form that P-1 defines |
| Cell geometry | `(cw, ch)` from `cell_geometry(width, height)` for a sampled pixel geometry; `cw = (width + 1) // 2` and `ch = (height + 3) // 4` |
| Base style | The `rich.style.Style` that `self.visual_style.rich_style` returns for the overlay; it holds the widget background, foreground, and text attributes |
| Frame | One immutable `PreparedFrame` object (P-1). Two frames are the same frame only when they are the same object |
| Mail entry | The one unread outcome that the controller holds for an owner: the sample command plus a frame or a failure payload |
| Accepted frame | The frame of a mail entry that the step-5 mailbox read consumed, until the step-10 swap or `discard` |
| Displayed frame | The frame that `render_line` serves for an overlay |
| `F(cw, ch)` | `rows_bytes_max(cw, ch) + display_bytes_max(cw, ch)` (P-3) |

Step numbers are the `_tick` steps of C1a, "Integration with B and the motion
gate" and AW-1.

### Design evidence

The measurements below are diagnostics. They select the design. They are not
acceptance evidence. The code exists only in command input; no repository file
changes. Host and versions match the C1a record: Intel(R) Core(TM) i7-14700K,
Python 3.11.13, Textual 8.2.8, Rich 14.3.3. Each row has 30 warm-ups and 200
measurements. Rows marked (a) have the record time `2026-10-11T12:43:36Z`.
Rows marked (b) have the record time `2026-10-11T13:10:42Z`.

| Measurement | 200 × 60 cells | 240 × 80 cells |
| --- | ---: | ---: |
| (a) `rows_to_text`, 12,000 or 19,200 runs, 2 colors, p50 | 2.501 ms | 3.605 ms |
| (a) `Content.from_rich_text` for that `Text`, p50 (inside `Static.update`) | 21.475 ms | 35.266 ms |
| (a) `pickle.loads` of a worker-built `Strip` list, 2 colors, p50 | 2.333 ms | 3.711 ms |
| (a) Strip build from palette rows without a base style, new palette each frame, p50 | 1.944 ms | 3.179 ms |
| (a) Same strip build, p95 | 12.394 ms | 24.663 ms |
| (a) Mounted identity compare, slot assignment, and `refresh()`, p95 | 0.004 ms | 0.004 ms |
| (a) Resident bytes of one built strip tuple (`tracemalloc`) | 2,048,984 | 3,093,192 |
| (b) Validation of dense multicolor palette rows, one shared `foregrounds` object, p95 | 0.428 ms | 0.679 ms |
| (b) Validation of the exact-policy shape, one `foregrounds` object per row, p95 | 1.448 ms | 2.051 ms |
| (b) Strip build that includes a base style, p50 | 3.018 ms | 4.586 ms |
| (b) Same strip build, p95 | 3.079 ms | 4.688 ms |
| (b) `Strip.apply_style` on every strip of a new frame, p50 | 4.251 ms | 6.677 ms |
| (b) `adjust_cell_length` on every strip that already holds the base style, p95 | 0.003 ms | 0.004 ms |

The (b) validation loop checks each character and each distinct foreground
entry once. The (b) harness keeps 230 built frames alive, and its maximum
values reach 316 ms to 945 ms. Inference: collector passes over those retained
frames cause the maximum values. Production retains at most three frames and
one frame under construction per owner. The maximum values select nothing.

Facts from these rows:

- `Static.update` converts the `Text` to a Textual `Content` at once. That
  conversion is the largest part of the recorded 36.857356 ms. A faster `Text`
  build cannot pass the 2 ms gate.
- A strip build costs about 2 ms to 5 ms at p50. The build cannot run inside
  the decoration callback.
- Unpickling worker-built strips costs as much as building them in the UI
  process. Worker-side Rich construction therefore removes no UI-process cost.
- Strips without the widget background need `Strip.apply_style` in
  `render_line`. That call costs 4 ms to 7 ms for each new frame on the event
  loop. The build must therefore include the base style. Strips that hold the
  base style are served in about 0.004 ms.
- Validation of the exact-policy shape takes about 2 ms. Validation must not
  run under the mailbox lock.
- One real frame from each of `plasma`, `dna`, `perlin_flow`, and
  `conway_life` at 400 × 240 pixels has equal-length rows and exactly one
  distinct per-row color sequence. `resolve_frame_rows`
  (`drawbraille_renderer.py:163`) defines multicolor foregrounds from the
  column index and the row length only. Rows of equal length therefore share
  one color sequence.

Unknowns: terminal paint cost, live CPU, input latency, and I6r (P-2). The
0.004 ms rows measure `refresh()` and `adjust_cell_length` only. A full
`render_lines` call also runs the styles cache and the app line filters over
every segment of a new frame. No diagnostic measures that cost. It is a design
risk: the direct gate of P-2 can fail on I6r after implementation. The strip
build holds the interpreter lock on the controller thread, so it can delay the
event loop. The diagnostics do not measure that delay. P-2 defines the
ordinary-run check and the live run that measure it.

### P-1 — Publish prepared strips instead of a `Text`

#### Problem

`AnimationWorkerController.apply` (`animation_workers.py:504-527`) builds a
`Text` with `rows_to_text` and the overlay calls `self.update(text)`
(`drawbraille_overlay.py:1106-1110`). Both run inside the decoration callback.
The required 200 × 60 distinct-adjacent multicolor fixture takes 36.857356 ms
p95 against the 2 ms threshold.

`receive` (`animation_workers.py:420-445`) runs `validate_result` while its
caller `_run` holds the mailbox lock (`:595-606`). Diagnostic (b) measures
about 2 ms for palette validation of a maximum result. Inference:
`validate_result` has a per-run loop of the same order, so a `_tick` mailbox
read can wait for a comparable time.

#### Fix

**Publication mode.** `AnimationWorkerController.__init__` gains the keyword
argument `publication="rows"`. The values are `"rows"` and `"strips"`; any
other value raises `ValueError`. The controller stores the value in
`self.publication`. `"rows"` keeps every code path of today. The mode reaches
the worker process as a third argument: `_worker_main(connection, adapters,
publication="rows")`. `_run` passes `self.publication` in the `Process`
arguments (`animation_workers.py:572`). `WorkerEngine.__init__` gains the same
third argument and stores it. A worker process serves one controller, so it
has one mode. `Command` and its wire form do not change. `Result` keeps its
three fields; in prepared mode its `rows` field holds palette rows.

**Wire form: palette rows.** `resolve_frame_rows` stays unchanged. It stays
the one owner of the color calculations. Add two pure functions to
`drawbraille_renderer.py`. Both change structure only; neither calculates a
color.

- `compact_palette_rows(rows)` takes run rows and returns palette rows.
- `expand_palette_rows(palette_rows)` takes palette rows and returns run rows.

Palette rows are a tuple of rows. A row is `()` for an empty run row, or
`(text, foregrounds)`. `text` is the concatenated run text; it is a nonempty
string. `foregrounds` is a tuple of `#rrggbb` strings. `compact_palette_rows`
gives `foregrounds` one entry when the run row has one run. Otherwise it gives
one entry per character, so `foregrounds[i]` colors `text[i]`. Rows whose
`foregrounds` values are equal share one tuple object in the result. Pickle
keeps that sharing inside one message.

`expand_palette_rows` returns one run per maximal sequence of adjacent equal
foregrounds. A one-entry `foregrounds` gives one run. `resolve_frame_rows`
already merges adjacent equal foregrounds (`drawbraille_renderer.py:186-189`),
so `expand_palette_rows(compact_palette_rows(rows)) == rows` holds for each of
its results.

In prepared mode, `WorkerEngine.sample` returns
`Result(command, compact_palette_rows(rows))`, where `rows` is the
`resolve_frame_rows` result that it computes today. In rows mode it returns
`Result(command, rows)` as today.

A hand-built palette row can hold one entry per character with all entries
equal. That row is valid. It expands to one run. It compares unequal to the
one-entry form, so it causes one more strip build and nothing else.

**Prepared form: strips.** Add `build_palette_strips(palette_rows,
base_style=None)` to `drawbraille_renderer.py`. It returns a tuple with one
`textual.strip.Strip` per row. Each strip holds one `rich.segment.Segment` per
run of `expand_palette_rows`. The segment style is `Style(color=foreground)`
when `base_style` is `None`, and `base_style + Style(color=foreground)`
otherwise. One call creates one `Style` object per distinct foreground. The
strip cell length is `len(text)`. An empty row gives `Strip([], 0)`. The
function imports `Strip` and `Segment` inside its body, because the worker
process imports this module and does not need them. The function reads no
widget, skin, or application state. Strips never cross a process boundary.

**Frame.** `animation_workers.py` owns `PreparedFrame`, a frozen dataclass
with `eq=False`. Its fields are `rows` (palette rows), `strips`, `geometry`
(the sampled pixel geometry), `base_style`, `rows_charge`, and
`display_charge` (P-3).

**Base style.** `Owner` gains the field `base_style`, default `None`.
`read` gains the keyword argument `base_style=None` and stores it on the owner
under the mailbox lock, as it stores `visible` today. In prepared mode the
overlay passes `self.visual_style.rich_style` on every mailbox read. `create`
gains the same keyword argument and stores it on the new owner; in prepared
mode `_start_worker_owner` passes `self.visual_style.rich_style`. An owner
that step 6 creates therefore holds a base style before step 9 submits its
first sample. A frame whose `base_style` is `None`, or differs from the
overlay's style for any other reason, gets the one rebuild that "Overlay"
defines.

**Process and thread owners.**

| Work | Process | Thread | Lock |
| --- | --- | --- | --- |
| Engine steps, external trail, `resolve_frame_rows`, `compact_palette_rows`, pickling | worker | main | none |
| `connection.recv` and unpickling | UI | `animation-controller` | none |
| Dispatched-correspondence check, reference capture, publication, ledger changes | UI | `animation-controller` | mailbox lock |
| Validation, charge calculation, equality comparison | UI | `animation-controller` | none; never under the mailbox lock |
| Foreground preparation (`Style` objects), `Segment` and `Strip` construction | UI | `animation-controller` | none; never under the mailbox lock |
| Mailbox read, failure counting, `swap`, `refresh()` | UI | event loop, inside `_tick` | mailbox lock inside the controller calls, never across them |
| `Static.update` | not called in prepared mode | — | — |
| `render_line`, compositor, terminal sequence build | UI | event loop, outside the decoration callback | none |
| Strip rebuild after a base-style change (see "Overlay") | UI | event loop, inside `render_line` | mailbox lock inside `restyle` only |

This table changes the AW-2 rule "Keep conversion to `Text` and widget
mutation on the event loop". Widget mutation stays on the event loop. Rich
construction moves to the controller thread. The controller thread never reads
or writes a widget. `Segment` and the strip tuple are immutable. A `Strip`
holds mutable caches. The controller thread only constructs strips; after
publication, only the event loop calls strip methods, so one thread at a time
uses each strip. A `Style` computes some attributes on first use and keeps
them. Each such attribute is derived from immutable fields, so a second thread
reads either no value or the final value. The base style object is read on
both threads.

**Entry points.** The table lists each new function and each existing method
whose signature or result changes. The paragraphs that name them define the
other changed functions: `dispatch`, `release`, `close`, `_dead`, `_run`,
`retained_bytes`, `_worker_main`, and `WorkerEngine`. "Free" means the caller
does not hold the mailbox lock. Every listed method that takes the lock
releases it before it returns.

| Function | Owner | Caller thread | Lock on entry | Result |
| --- | --- | --- | --- | --- |
| `compact_palette_rows(rows)` | `drawbraille_renderer.py` | any | — | palette rows |
| `expand_palette_rows(palette_rows)` | `drawbraille_renderer.py` | any | — | run rows |
| `build_palette_strips(palette_rows, base_style=None)` | `drawbraille_renderer.py` | controller thread; event loop for a rebuild | free | tuple of `Strip` |
| `cell_geometry(width, height)` | `animation_workers.py` | any | — | `(cw, ch)` |
| `rows_bytes_max(cw, ch)`, `display_bytes_max(cw, ch)`, `display_runs_max(cw, ch)` | `animation_workers.py` | any | — | `int` (P-3) |
| `palette_charges(palette_rows)` | `animation_workers.py` | any | — | `(rows_charge, display_charge, runs)` (P-3) |
| `displayable(cw, ch)` | `animation_workers.py` | any | — | `bool` (P-3) |
| `validate_result_envelope(result)` | `animation_workers.py` | any | — | `True` for a valid failure result, else `False`; raises `ValueError` |
| `validate_palette_result(result)` | `animation_workers.py` | controller thread | free | `(rows_charge, display_charge)`; `(0, 0)` for a failure result; raises `ValueError` |
| `AnimationWorkerController.receive_prepared(result)` | controller | controller thread; a benchmark helper thread; any thread in a test | free | `None` |
| `AnimationWorkerController.create(..., base_style=None)` | controller | event loop | free | the owner or `None`, as today |
| `AnimationWorkerController.read(..., base_style=None)` | controller | event loop | free | `(state, result)` as today; for a success in prepared mode, `result.rows` is the accepted frame's `rows` object |
| `AnimationWorkerController.swap(owner, result)` | controller | event loop | free | the new displayed frame, or `None` |
| `AnimationWorkerController.restyle(owner_id, old, new)` | controller | event loop | free | `bool` |
| `AnimationWorkerController.discard(owner)` | controller, existing | event loop | free | `None`; in prepared mode it drops the accepted frame |
| `AnimationWorkerController.replaced(owner_id)` | controller, existing | event loop | free | `None`; in prepared mode it drops the displayed frame of that owner |
| `DrawbrailleOverlay.render_line(y)` | overlay | event loop | free | `Strip` |

`receive`, `apply`, and `validate_result` stay for rows mode. Prepared mode
does not call them.

**Validation.** The envelope, failure-payload, and geometry checks of
`validate_result` (`animation_workers.py:650-657`) move to one helper,
`validate_result_envelope(result)`, in the same module. It returns `True`
for a valid failure result and `False` for a result without a failure
payload, and it raises `ValueError` as today. `validate_result` and
`validate_palette_result(result)` both call it first, so the checks have one
copy. `(cw, ch)` is the cell geometry of the
result. `validate_palette_result` raises `ValueError` when any of these is
true:

- `rows` is not a tuple, or it has more than `ch` rows;
- a row is not `()` and is not a 2-tuple;
- `text` is not a nonempty string of ASCII space and U+2800 through U+28FF;
- `len(text)` exceeds `cw`;
- `foregrounds` is not a tuple, or its length is neither 1 nor `len(text)`;
- an entry of `foregrounds` is not a string that matches `#[0-9a-fA-F]{6}`.

It checks the entry format of each distinct `foregrounds` object once, by
object identity. It checks the type and the length of `foregrounds` for
every row. These clauses bound every
charge by its P-3 limit, so no separate charge check exists.

The row-count and row-length clauses are a declared change to AW-2. AW-2 and
`validate_result` bound rows by the sampled pixel height and columns by the
sampled pixel width (`animation_workers.py:658`, `:676`). Prepared mode
bounds them by `ch` and `cw`. C1a's resize record ("Resize failure blocks
adapter acceptance") reports 27 passing keys under the pixel rule.
Diagnostic (c) repeats that five-geometry sequence for all 28 keys under the
cell rule, at record time `2026-10-11T13:56:42Z`, from command input. The
same 27 keys pass at every tick. `perlin_flow` fails at tick 3 (60 rows, 172
columns for 120 × 40 cells) and at tick 5 (80 rows, 202 columns for 80 × 24
cells). P-4 fixes that key. The resize row of
`test_result_limits_preserve_required_overlay_coverage` therefore asserts
all 28 keys, with no exclusion.

**Receipt flow.** In prepared mode, `dispatch` reserves `F(cw, ch)` for the
cell geometry of the sample command in place of `result_bytes_max` (P-3). In
`_run`, the locked block for a `result` message (`animation_workers.py:595-608`)
keeps its correspondence check, its `busy` change, and its `begins` change. In
prepared mode that block does not call `receive`. After the block ends, `_run`
calls `receive_prepared(payload)` for each sample result. `receive_prepared`
has three steps.

1. Take the lock. If `running` does not hold this command for the owner,
   return. If the owner is missing or released, remove the command from
   `running` and return. Read `owner.base_style`. Read the reference frame:
   the first that exists of the owner's mail entry frame, accepted frame, and
   displayed frame. Release the lock. The command stays in `running`, so the
   reservation stays.
2. Hold no lock. Call `validate_palette_result` for every result. On
   `ValueError`, log the traceback; the outcome is
   `Result(command, failure=("ValidationError",))`. A result with a failure
   payload and rows fails this check, as AW-2 requires. A valid worker failure
   result is the outcome unchanged; skip the rest of this step. For a valid
   success, compare with the reference frame. If a reference frame exists,
   its `geometry` equals the result geometry, its `base_style` equals the
   owner's base style, and its `rows` equal the result rows by value, then the
   outcome frame is the reference frame. Build nothing. Otherwise build a new
   `PreparedFrame` with `build_palette_strips(rows, base_style)`. The
   comparison uses the one reference frame only. This is a declared
   difference from AW-2's equal-rows rule: when an unread mail entry holds
   other rows, a result whose rows equal the displayed frame is built and
   refreshed. If the build
   raises, log the traceback; the outcome is the same `ValidationError`
   failure result.
3. Take the lock. If the controller is closed, the owner is released, or
   `running` no longer holds this command, drop the outcome; remove the
   command from `running` if `running` still holds it; return. Otherwise
   remove the command from `running`, which releases the reservation. Drop the
   owner's unread mail entry; that outcome is superseded as AW-3 defines.
   Record the outcome tick as `receive` does today. Store the new mail entry
   with the next publication sequence. Release the lock.

The charge of a frame never exceeds `F(cw, ch)` for its geometry, and the
reservation holds that amount. Step 3 therefore cannot fail admission.

The mailbox read at step 5 applies the checks of `read` as today
(`animation_workers.py:474-493`). For a success, the mail entry frame becomes
the accepted frame. Prepared mode has no conversion reservation and no
admission check at step 5: the frame is already charged. Failure counting and
the counter reset stay as AW-3 defines.

`swap(owner, result)` takes the lock. It returns `None` when the owner is
released, when no accepted frame exists, or when the accepted frame's `rows`
object is not `result.rows`. Otherwise the accepted frame becomes the owner's
displayed frame, and the owner's previous displayed frame leaves the ledger
slot. `swap` returns the frame when it is not that previous displayed frame.
It returns `None` when both are the same frame.

`restyle(owner_id, old, new)` takes the lock. If the displayed frame of
`owner_id` is not `old`, it returns `False` and changes nothing. Otherwise it
stores `new` in the displayed slot, and also in the mail entry and the
accepted slot of `owner_id` when they hold `old`. It returns `True`. `old`
then has no slot, and `new` has the same charge, so `retained_bytes` does not
change and no admission check is needed.

**Overlay.** `DrawbrailleOverlay` selects prepared behavior when
`self._worker_controller.publication == "strips"`. It keeps the displayed
frame in one instance attribute.

- Step 5 passes `base_style=self.visual_style.rich_style` to `read`.
- Step 9 first tests `displayable(cw, ch)` for the current sample geometry.
  If the result is false, the tick skips all of step 9: it does not increment
  `_worker_tick` and it submits no sample (P-3).
- Step 10 calls `swap(owner, result)` when step 5 returned a success. If
  `swap` returns a frame, the overlay does three things in order. It calls
  `_release_displayed_worker_text()` when its stored display owner differs
  from this owner. It stores the frame and the display owner
  `(controller, owner_id)`. It calls `self.refresh()`. If `swap` returns
  `None`, the overlay calls nothing.
- `_tick` never calls `self.update`, `rows_to_text`, or
  `build_palette_strips` in prepared mode.
- The existing `discard(owner)` call in the `finally` block
  (`drawbraille_overlay.py:1113-1115`) drops an accepted frame that step 10
  did not swap. This covers the step-7 early return and the step-8 hide.
- `_release_displayed_worker_text()` also clears the overlay's displayed
  frame. In prepared mode its call sites are `on_unmount`
  (`drawbraille_overlay.py:612`), the `update` override (`:989-993`), step 10
  above, and the two `render_line` paths below. The call at `:1108` belongs
  to rows mode. Any `self.update(...)` call therefore
  returns the overlay to its `Static` content. (Amendment Q (implemented 2026-10-12) keeps the
  served frame until the next full repaint and reaches this release from
  both line paths through the restyle; see
  `2026-10-11-c1b-amendment-Q-direct-render-lines.md`.)

(Amendment Q (implemented 2026-10-12), `2026-10-11-c1b-amendment-Q-direct-render-lines.md`,
changes this paragraph: both line paths draw a served frame.) `render_line(y)` returns `super().render_line(y)` when the overlay holds no
displayed frame. Otherwise it reads `style = self.visual_style.rich_style`. If
`style` differs from the frame's `base_style`, it builds a new `PreparedFrame`
from the same `rows` with `build_palette_strips(rows, style)` and the same
charges. It calls `restyle` on the stored display owner `(controller,
owner_id)`; it does not read `_worker_owner`, which can be `None`. When
`restyle` returns `True`, the overlay keeps the new frame. When it returns
`False`, the overlay calls `_release_displayed_worker_text()` and returns
`super().render_line(y)`. If the rebuild raises, the overlay logs the
traceback and takes the same path. This rebuild runs on the event loop,
outside the decoration callback. It runs at most once for each displayed frame
that holds a stale base style. A mail entry, an accepted frame, or a build in
progress can still hold the old style after a change; each such frame that is
swapped causes one more rebuild. The next mailbox read gives the controller
the new base style, so later builds need no rebuild.

Then `render_line` returns strip `y` unchanged. Textual's styles cache crops
or extends each returned line to the content width
(`textual/_styles_cache.py:455-456`). It extends with a style that holds the
background only, as it does for a short line of the `Static` path. For a `y`
at or beyond the strip count, `render_line` returns
`Strip.blank(self.size.width, style)`. A frame wider than the content width is
therefore cropped. The `Static` path wraps such a row instead. This difference
is visible only between a resize and the next accepted frame, or while the
overlay holds a frozen frame.

Refresh routing through `FrameRefreshMixin` is unchanged
(`animation.py:695-708`). Until the first frame is swapped, the overlay shows
its `Static` content. The no-clock fallback runs the same `_tick`.

**Lifecycle.** AW-3 stays the owner of release, failure counting, and process
death. The table states what each event does to the prepared-mode slots. "As
today" means the rows-mode behavior of the same code path.

| Event | Running reservation | Mail entry | Accepted frame | Displayed frame |
| --- | --- | --- | --- | --- |
| Owner release (`_stop_anim`, third counted failure, session change, failed submit) | Removed at the next receipt step, or at the release acknowledgement as today | Dropped | Dropped | Stays shown and charged |
| Process death | Removed by `_dead` as today | Dropped by `_dead` at once, result and frame | Dropped when the next mailbox read releases the owner | Stays shown and charged |
| `close()` | Removed | Dropped | Dropped | Stays charged until `replaced` |
| Step-7 early return | No change | No change | Dropped by `discard` | Stays shown and charged |
| Step-8 hide (`_do_hide` calls `_stop_anim`) | As owner release | As owner release | Dropped by the release and by `discard` | Stays charged; the overlay is hidden |
| `_failsafe_disable` set | As owner release | As owner release | As owner release | Stays shown and charged |
| `_start_anim` | No change | No change | No change | No change; the frame of an earlier owner stays until the new owner's first swap |
| `self.update(...)` by any caller | No change | No change | No change | Cleared; charge released; `Static` content shows (amendment Q (implemented 2026-10-12): at the next full repaint) |
| Overlay unmount | As owner release | As owner release | As owner release | Cleared; charge released |

AW-2 says that `_start_anim` in worker mode clears the prepared cache only.
Prepared mode has no cache apart from the displayed frame, so `_start_anim`
clears nothing. A build in progress when the owner is released or the
controller closes ends at receipt step 3, which publishes nothing.

**C1a sentences that prepared mode replaces.** C1a, "Integration with B and
the motion gate", holds seven statements that describe rows mode only: the
once-per-tick submit sentence (C1a lines 63-65), the frame-identity sentence,
the `self.update` sentence, and the refresh-call sentence (C1a lines 66-69),
the apply-bound sentence (C1a line 79), and steps 9 and 10 of the step order
(C1a lines 209-210). In prepared mode this amendment replaces them. A tick
whose geometry is not displayable skips step 9. Row value equality is
evaluated at receipt step 2. Step 10 compares frame identity inside `swap`.
The one refresh call of `_tick` is `self.refresh()`. Apply work is bounded by
its fixed steps, not by a result size. C1a's result-schema sentence in AW-1
(C1a lines 332-334) also describes rows mode only: in prepared mode the
`rows` field holds palette rows. C1a's text stays valid for rows
mode. The later change that removes rows mode must edit those C1a sentences
(see "Implementation order, scope, and rollback").

#### Behavior table

| Condition | Expected |
| --- | --- |
| Rows equal to the reference frame, equal geometry and base style, any configuration revision; the reference frame is the displayed frame | Mail entry holds the reference frame; no build; `swap` returns `None`; no `refresh`; counter resets |
| Same, but the reference frame is an unread mail entry frame or the accepted frame | Mail entry holds the reference frame; no build; `swap` returns that frame once; one `refresh`; counter resets |
| Unequal rows, or a changed base style | One strip build on the controller thread; one `refresh` on the event loop |
| Owner released or controller closed during a build | Outcome dropped at step 3; reservation released; nothing published |
| `build_palette_strips` raises at receipt | Traceback logged; `ValidationError` failure result; counts one failure at step 5 |
| Malformed palette result | Traceback logged; `ValidationError` failure result; no build; previous frame stays |
| Result for an earlier geometry | `read` rejects it as today; no swap; the displayed frame stays |
| Widget content narrower than the displayed frame | Each line is cropped to the content width |
| `y` at or beyond the strip count | Blank strip in the base style |
| Base style changed while a frame is displayed | One rebuild of that frame in `render_line`; the frame shows the new background; a later `render_line` call for the same frame rebuilds nothing |
| A swapped frame holds a stale base style | One rebuild of that frame in `render_line` |
| `restyle` returns `False`, or the rebuild raises | The overlay clears its displayed frame; `Static` content shows; a raising rebuild logs its traceback |
| Controller built with `publication="rows"` | Today's `Text` path, unchanged |

#### Tests (7)

Harness. `test_prepared_strips_render_same_cells_as_static_text` and
`test_prepared_frame_follows_overlay_lifecycle` mount the overlay with
`run_test`, because they assert rendered lines. They change the base style by
assigning `overlay.styles.background`.
`test_publication_budget_uses_ordinary_decoration_subscription` also mounts
the overlay with `run_test`, because `AnimationClock` runs a decoration
subscription only for a mounted owner (`animation.py:479-482`). A mounted test
uses a minimal `textual.app.App` whose `compose` yields one
`DrawbrailleOverlay` and whose `animation_workers()` returns a
`FrozenController(adapters=..., publication="strips")`
(`tests/tui/test_animation_worker_isolation.py:61`). The app holds an
`AnimationClock` in `_anim_clock`, so `_start_anim` starts no interval timer.
The two P-1 tests never call `clock.frame()`; only the test calls `_tick`. The
test sets the overlay `_cfg` and patches `animation_workers.ENGINE_ADAPTERS`
with an eligible adapter, as the `overlay()` helper does. It adds `-visible`
and awaits one `pilot.pause()` before `_start_anim`. After `_start_anim`, one
`_tick` queues the first sample. The test then delivers a result: it takes the
queued sample command and calls `dispatch` under the mailbox lock, then calls
`receive_prepared` with the lock free, then calls `_tick`. The compared output
is `overlay.render_lines(Region(0, 0, w, h))` for the overlay content size.
Every other P-1 and P-3 test that ticks an overlay uses the unmounted
`overlay()` helper (`tests/tui/test_animation_worker_isolation.py:67`) and
asserts controller state, spy calls, and the overlay's displayed frame, not
rendered lines.

`coverage_cases()` is one generator in
`tests/tui/test_animation_worker_publication.py`. It yields each required
coverage case of P-3: the dense fixtures and the real-engine matrix. Each case
holds the sampled geometry, the synchronous run rows, and the prepared-mode
worker result. For every case the worker result comes from
`WorkerEngine.sample` in prepared mode. A dense case uses `DenseFixtureEngine`
(P-3) as its adapter factory and one sample with hue shift 0, trail decay 0,
alpha 1.0, `fade_in_active` false, `vertical` false, tick 1, `t = 0`, `dt =
1/15`, and `render_t = t + dt`, which `Command.validate` requires; its
synchronous run rows come from `resolve_frame_rows` on the same frame text and
color arguments. There are 12 dense cases: two geometries, three color modes,
and both palettes of P-3. Each dense case also asserts the charges and the run
count of its fixture-table row. The exact-policy fixture is hand-built and is
not a coverage case.

- `test_prepared_publication_preserves_required_foregrounds` — for each case
  of `coverage_cases()`, the worker result equals
  `compact_palette_rows(rows)`, and `expand_palette_rows` of the worker result
  equals `rows`, where `rows` comes from the unchanged `resolve_frame_rows`.
  Rows with equal `foregrounds` values hold one object. A hand-built row with
  one equal entry per character expands to one run and compares unequal to the
  one-entry form. Each strip of `build_palette_strips` has the same text and
  foreground in every cell as `rows_to_text(rows)`. This protects exact
  output: a compact form that drops or merges a color fails the comparison
  with the unchanged function.
- `test_prepared_strips_render_same_cells_as_static_text` — a mounted overlay
  in prepared mode renders the same character, foreground, and background in
  every cell as a mounted overlay that receives `update(rows_to_text(...))`.
  Cover the state before the first frame and a frame smaller than the widget.
  In the cells outside the frame, compare the character and the background
  only; the foreground comparison covers the frame cells. For a widget
  narrower than the frame, each rendered line equals the first content-width
  cells of the frame row. This protects the visible result, because
  `render_line` bypasses the `Static` visual.
- `test_strip_build_runs_off_event_loop_outside_mailbox_lock` — the result
  reaches the controller through `_run`: the test passes a fake `context` and
  starts no real process. `Pipe()` returns a parent and a child object. The
  parent supplies `poll`, `recv`, `send`, and `close`; after `send` receives a
  sample command, `recv` returns a `begin` message and then one `result`
  message that holds that command. `send` receives the wire form; the fake
  converts it with `Command.from_wire`. After `send` receives a `create`,
  `update`, or `release` command, `recv` returns `("ack", command)`. The child
  supplies `close`. `Process(...)` returns an object with `start`, `is_alive`,
  `terminate`, `join`, and a `sentinel` that is a real waitable handle, for
  example one end of an `os.pipe()` that never becomes readable.
  `receive_prepared` resolves `validate_palette_result` and
  `build_palette_strips` at call time, as `apply` resolves `rows_to_text`
  (`animation_workers.py:506`), so the spies see the calls. The fake `Process`
  receives `args == (child, adapters, "strips")`. A direct `_worker_main` call
  with a fake connection and the argument `"strips"` sends a result whose rows
  are palette rows. The fake `recv` holds the result until the test sets an
  event. The test calls `_tick` once to submit the sample, sets the event, and
  then waits for a second event without any controller call, so the test
  thread holds no lock. Spies on `validate_palette_result` and
  `build_palette_strips` record the calling thread and try
  `lock.acquire(blocking=False)`, which succeeds; the build spy sets the
  second event. Both calls run on the thread named `animation-controller`. A
  later `_tick` swaps the frame. No spy on `update`, `rows_to_text`, or
  `build_palette_strips` records a call on the thread that runs `_tick`. This
  protects the decoration budget and the mailbox read time.
- `test_prepared_mode_is_isolated_from_production_defaults` —
  `AnimationWorkerController()` has `publication == "rows"`; the controller
  that `HermesApp.animation_workers()` returns has the same value;
  `WorkerEngine` built without the third argument returns run rows; an unknown
  `publication` value raises `ValueError`. This protects the gate order of
  C1a's "Approval order and remaining evidence": design approval does not
  change production.
- `test_palette_validation_rejects_each_malformed_shape` — one case per reject
  clause of `validate_palette_result`, each delivered through
  `receive_prepared`. Each case gives a `ValidationError` failure result, no
  `build_palette_strips` call, and one counted failure at the next mailbox
  read. The displayed frame stays. A valid worker failure result gives no build
  and one counted failure with its own payload. A failure result that also
  holds rows gives a `ValidationError` failure result. An unread failure
  that a newer outcome replaces is not counted. This protects the rule that
  malformed output never reaches Rich construction and the failure counting
  of AW-3 in prepared mode.
- `test_prepared_receipt_aliases_equal_rows_and_drops_abandoned_builds` — rows
  equal to the displayed frame publish that frame with no build, no `refresh`,
  and a counter reset; rows equal to an unread mail entry frame publish that
  frame with no build, and its swap gives one `refresh`; unequal rows give one
  build and one `refresh`. A build that the test blocks, followed by owner
  release, publishes nothing and returns `retained_bytes` to the displayed
  charge; the same holds for `close()`. A raising build gives a logged
  traceback and one counted failure. A result sampled for an earlier geometry
  is not read and causes no swap. A second `receive_prepared` call with the
  same result returns at step 1 and publishes nothing. A result for an owner
  that was released before receipt leaves `running` at step 1 and publishes
  nothing. Rows equal to an accepted frame, with no mail entry, publish that
  frame with no build. With an unread mail entry that holds other rows, a
  result whose rows equal the displayed frame gets one build and one
  `refresh`. This protects the ledger and the stale-result rule in prepared
  mode.
- `test_prepared_frame_follows_overlay_lifecycle` — a step-7 early return and
  a step-8 hide drop the accepted frame and keep the displayed frame charged;
  the third counted failure keeps the last frame shown and charged;
  `self.update(...)` clears the frame, releases its charge, and shows the
  `Static` content; re-show keeps the earlier frame until the first swap of
  the new owner; `render_line` beyond the strip count gives a blank strip; a
  changed base style causes one rebuild outside `_tick`, the rendered
  background changes, and a second `render_line` call rebuilds nothing. After
  `replaced(owner_id)` is called on the controller directly, a changed base
  style makes `restyle` return `False` and the `Static` content shows. The
  first swapped frame of an owner holds the overlay's style, and `render_line`
  calls no `build_palette_strips` for it. The same holds for the first frame
  that is built after a style change and one mailbox read. A frame that was
  built with the old base style and is swapped after the change gets one
  rebuild. A frame that stays after `_failsafe_disable` gets the same rebuild
  on a later base-style change. A raising rebuild logs a traceback and shows
  the `Static` content. Process death drops the mail entry and the reservation
  at once and keeps the displayed frame charged. `close()` drops the mail
  entry and keeps the displayed frame charged until `replaced`. Unmount with
  no command in `running` returns `retained_bytes` to 0. This protects the
  lifecycle table.

### P-2 — Measure publication with named intervals

#### Problem

`scripts/benchmark_animation_publication.py:70-72` times one direct `_tick`
call. It feeds results on the UI thread (`:64-69`) and disables suspension by
construction. It names no interval, and it cannot show whether an ordinary
`AnimationClock` subscriber completes the run.

#### Fix

Each interval is a local `time.perf_counter_ns` duration from the entry of
the named call to its return. Never subtract timestamps from two processes.

| ID | Interval | Call | Process, thread | Included work |
| --- | --- | --- | --- | --- |
| I1 | Worker preparation | `WorkerEngine.sample(command)` | measurement child process, main | Engine steps, external trail, `resolve_frame_rows`, `compact_palette_rows` |
| I2 | Serialization | `ForkingPickler.dumps(("result", result))` | measurement child process, main | Pickling of the result; also record the byte length |
| I3 | Receipt | `connection.recv()`, called after `connection.poll()` returned true | UI, `animation-controller` | Pipe read and unpickling |
| I4 | Validation | `validate_palette_result(result)` | UI, the thread that calls `receive_prepared` | Shape checks and charge calculation |
| I5 | Strip build | `build_palette_strips(rows, base_style)` at receipt | UI, the thread that calls `receive_prepared` | `Style`, `Segment`, `Strip` construction |
| I5t | Receipt total | `receive_prepared(result)` | UI, the thread that calls it | I4, I5, the equality comparison, and both locked steps |
| I6 | UI apply | `DrawbrailleOverlay._tick()` | UI, event loop | Mailbox read, failure counting, sample submit, `swap`, `refresh()`. In the ordinary run `refresh()` only marks the overlay dirty (`animation.py:698-707`); the clock calls the real `Widget.refresh` later, outside I6, and that call is unmeasured. In the direct run I6 includes the real `Widget.refresh` |
| I6r | Line render | `overlay.render_lines(Region(0, 0, w, h))`, where `(w, h)` is the overlay content size | UI, event loop | `render_line` for each row and the styles-cache work; amendment Q (implemented 2026-10-12) (`2026-10-11-c1b-amendment-Q-direct-render-lines.md`) serves identity cases without the styles cache |
| I7 | Paint | `Screen._on_timer_update()`, for a call that starts with the overlay in `Screen._dirty_widgets` | UI, event loop | Compositor update, `render_line`, terminal sequence build, hand-over to the driver's writer thread |

UI decoding is zero by design: I6 contains no unpickling and no Rich
construction. Pipe transit between I2 and I3 is not measured, because no
clock relationship between the processes is defined. I7 excludes the writer
thread's terminal write (`textual/drivers/linux_driver.py:187-194`) and the
terminal's own paint. This amendment defines I7 and adds no instrument for
it; no file of its scope records I7. The live acceptance run is the manual
measurement that Frame B, §FS-3 owns, as C1a's "Approval order and remaining
evidence" states. That run records I7 with a measurement-only wrapper around
`Screen._on_timer_update`; it adds no production hook.

Overlap rules. I1 and I2 run in another process and overlap every UI
interval in wall time. I4 and I5 lie inside I5t. I3 and I5t run on the
controller thread under the same interpreter lock as I6, I6r, and I7, so they
can lengthen those intervals. I6 and I6r for one application run one after
the other on one thread; their sum is a valid duration. Do not sum any other
pair. The controller thread serves one receipt at a time. While it validates
or builds, it polls no connection. A second result waits for that work and
then for at most one 5 ms poll period (`animation_workers.py:634`).

Sample sources. The measurement child process is started by the benchmark with
the `spawn` context. For each fixture it runs I1 and I2 for 30 warm-ups and
200 measurements and returns the durations over a pipe. The child uses one
prepared-mode `WorkerEngine` with the snapshot of the ordinary procedure,
including hue shift 0.3, and consecutive ticks from 1 with `dt = 1/15`, `t =
(tick - 1) / 15`, and `render_t = t + dt`. For the exact-policy fixture the
child runs I2 only, because no engine produces that result (P-3). I3 comes
from the ordinary procedure only. I4, I5, and I5t come from both procedures,
through benchmark-only wrappers around the production calls. I6 comes from
both procedures. I6r comes from both procedures; only the direct procedure
calls `render_lines` once per application with the full content region. I7 is
recorded only in the live acceptance run; the apply benchmark does not measure
painting. For I3, the benchmark passes the controller a `context` whose `Pipe`
returns a parent connection wrapper. The wrapper times each `recv` call and
keeps the duration only when the returned message kind is `"result"`. In the
ordinary procedure, the measured I3, I4, I5, and I5t samples are those whose
call starts after the 30th application returns. Their count can differ from
200. For `n` samples, nearest-rank p95 is sorted sample `ceil(0.95 * n)`.

Rewrite `scripts/benchmark_animation_publication.py` to run two procedures
with a controller built with `publication="strips"`. The adapter table and
every policy override exist only in the benchmark process and its children.
This rewrite supersedes the procedure of AW-2's "Conversion benchmark"
section. The rows-mode result of that benchmark is recorded in the
"Implementation record" above and stays failed. The script keeps no rows-mode
procedure, because rows mode is the cleanup target and cannot pass.

Mounted geometry, both procedures. For a fixture of `cw` × `ch` cells, the
benchmark runs `run_test(size=(cw, ch))`. The benchmark assigns
`overlay.size_name = "fill"` and `overlay.show_border = False` before the
`pilot.pause()` of the overlay setup; assigning `_cfg` does not set those
reactives. The overlay then has size `fill` and no border, so `_apply_layout`
sets its content size to `cw` × `ch` and its `AnimParams` to the fixture pixel
geometry. Before it measures, the benchmark asserts that `overlay.size` equals
`(cw, ch)` and that the `AnimParams` width and height equal the fixture pixel
geometry.

1. **Direct apply**, for every fixture of P-3. No worker process and no
   controller thread starts: the procedure keeps the `request_spawn` override
   of the current script (`:25-28`). The overlay setup is that of the ordinary
   procedure below, with hue shift 0 and without the clock timer and the
   eligibility steps, because this procedure calls `_tick` itself. One `_tick`
   before the first delivery queues the first sample, as the script does today
   (`:61`). The procedure asserts that `swap` returned a frame in each of the
   230 `_tick` calls; a call without a swap stops the run as a harness defect.
   A helper thread takes the queued sample command under the mailbox lock,
   calls `dispatch`, releases the lock, and calls
   `receive_prepared(Result(command, rows))` with the fixture rows. The event
   loop waits for the helper, calls `_tick` once and records I6, then calls
   `render_lines` once and records I6r. Run 30 warm-ups and 200 measurements.
   Alternate two frames so that `swap` returns a frame for every application.
   This procedure is a diagnostic. It cannot establish ordinary acceptance.
2. **Ordinary subscriber**, for every fixture of P-3 except exact-policy. Use
   the real controller thread, real `spawn` worker processes, and the
   overlay's ordinary `AnimationClock` decoration subscription with suspension
   enabled. In a copy of the adapter table, the benchmark replaces one
   existing key with `EngineAdapter(eligible=True, stateful=False,
   factory=<fixture engine>)`. It passes the copy to the controller. It also
   assigns the copy to `animation_workers.ENGINE_ADAPTERS` in the benchmark
   process for the run, as the script does today (`:45-48`), because the
   overlay reads that name for eligibility. The replaced key is `dna`, and the
   overlay configuration uses `animation="dna"`, `fade_in_frames=0`,
   `trail_decay=0`, and `fps=15`. As the script does today (`:57-58`), the
   benchmark sets `_visibility_state = 'active'` and adds the class
   `-visible`. It sets `_renderer._resolved_color`,
   `_renderer._resolved_color_b`, `_renderer._resolved_multi_colors`, and
   `gradient` to the fixture values, and `hue_shift_speed` to 0.3 for every
   fixture (P-3), before `_start_anim`. The overlay is `display: none` until
   Textual applies `-visible`, and the clock runs a decoration subscription
   only for a visible owner (`animation.py:483-485`, `:454-463`). The
   benchmark therefore awaits one `pilot.pause()` after it adds the class,
   calls `_start_anim`, calls `clock.visibility_changed()`, and asserts that
   `clock._metadata[handle._sub_id].eligible` is true before the first frame.
   `handle` is the overlay's `_anim_handle`. The benchmark app drives the
   clock as `HermesApp._sync_frame_timer` does (`app.py:672-679`): after
   `_start_anim` it calls `set_interval(1 / clock.policy.hz, clock.frame)`
   once and stops that timer at the end of the run. Keep one subscription and
   one owner generation. Wrap `_tick` before `_start_anim`, because the
   subscription holds the bound method. Record I6 for every callback. An
   application is a callback in which `swap` returns a frame. Stop at the
   first of: 230 applications, the first suspension, or 60 seconds on
   `time.monotonic`. The subscription is suspended when
   `clock._metadata[handle._sub_id].suspended` is true, as
   `test_apply_step_makes_one_text_build_and_one_update` reads it. Record the
   completed application count and the suspension count. A wrapper around
   `overlay.render_lines` records I6r for each call that Textual makes. A
   wrapper around `swap` counts applications and reads the run count of each
   returned frame as the third value of `palette_charges(frame.rows)`.

The exact-policy fixture has no ordinary run. `compact_palette_rows` makes
equal color sequences share one object, so no engine output reaches
`rows_bytes_max`. The exact-policy result is a hand-built validation ceiling.
The direct procedure gives its mounted timing, which is the "exact-policy and
dense mounted timing" entry of C1a's gate table. The ordinary-subscriber
entry of that table applies to the dense fixtures.

The threshold is half of `FRAME_POLICY.decoration_seconds`. Nearest-rank p95
is sorted sample 190 of 200. Acceptance for a fixture needs all of these:

- direct: the p95 of the per-application sum I6 + I6r is at most the
  threshold;
- ordinary, where the fixture has an ordinary run: `ordinary_run_verdict`
  returns `(True, "passed")`;
- ordinary dense-multicolor: the minimum run count over the frames of all 230
  applications is at least `(cw - 1) * ch`. The benchmark makes this check
  only when the verdict is not `"incomplete"`, so all 230 applications exist.
  `dense_run_count_ok(minimum, cw, ch)`, next to `ordinary_run_verdict`,
  returns the comparison. When it returns false, the benchmark reports the
  fixture run as failed with the reason `"fixture"` in place of the verdict
  reason; it is a harness defect, not a publication result.

The ordinary verdict uses I6 only. In the ordinary run, Textual calls
`render_lines` with the crop regions that it chooses, so those calls are not
one full frame per application. The direct gate owns the render cost of a
full frame through I6 + I6r. The ordinary run reports its I6r samples
without a gate. I7 in the live run measures the complete paint.

Add `ordinary_run_verdict(applications, suspensions, p95_ns, threshold_ns)`
next to the fixture builders in
`tests/tui/test_animation_worker_publication.py`. The benchmark imports it, as
it imports `maximum_rows` today. `p95_ns` is the nearest-rank p95 of I6 over
the 200 measured applications, or `None` when fewer exist. The first matching
row gives the result.

| Condition | Result |
| --- | --- |
| `suspensions > 0` or `applications < 230` | `(False, "incomplete")` |
| `p95_ns > threshold_ns` | `(False, "threshold")` |
| Otherwise | `(True, "passed")` |

Report p50, p95, and maximum for each interval that has samples: I1 and I2
per fixture (I2 only for exact-policy); I4, I5, I5t, I6, and I6r per fixture
for the direct procedure; I3, I4, I5, I5t, I6, and I6r per fixture for the
ordinary procedure.
Report the I2 byte length, policy values, geometry, versions, host, command,
and raw samples. Report the live items, including I7, as unmeasured. A
separate untimed pass of 30 direct applications per fixture runs with
`tracemalloc` started and reports the traced peak.

#### Tests (1)

- `test_publication_budget_uses_ordinary_decoration_subscription` — prepared
  mode publishes through the overlay's existing decoration subscription and no
  second subscription exists. The app's `_anim_clock` is an
  `AnimationClock(clock=fake)` with a fake time callable, so `_start_anim`
  subscribes the overlay's own `_tick`. The test makes the subscription
  eligible with the same sequence as the ordinary benchmark procedure:
  `-visible`, one `pilot.pause()`, `_start_anim`,
  `clock.visibility_changed()`, and an assertion on `eligible`. The clock then
  holds exactly one subscription. The test drives `clock.frame()`. A wrapper
  around the controller's `read` advances the fake time by more than
  `FRAME_POLICY.decoration_seconds` during one callback. B suspends that
  subscription. The test then delivers one valid result with other rows and
  drives more `clock.frame()` calls. A spy on `swap` records no further
  call, and the displayed frame does not change. `ordinary_run_verdict` for the
  recorded counts returns `(False, "incomplete")`. The test also calls the
  function with literal arguments for each row of its table: one suspension
  with 230 applications and a passing p95 gives `(False, "incomplete")`; 230
  applications, no suspension, and a p95 above the threshold give `(False,
  "threshold")`; a
  p95 equal to the threshold gives `(True, "passed")`; 229 applications, no
  suspension, and `p95_ns=None` give `(False, "incomplete")`.
  `dense_run_count_ok` returns true at `(cw - 1) * ch` and false one below
  it. The
  test has no elapsed-time threshold. This protects the rule that a direct
  diagnostic cannot replace ordinary acceptance.

### P-3 — Charge by geometry and declare the fill domain

#### Problem

`validate_result` applies `result_bytes_max` (256 KiB) and `result_runs_max`
(12,000) to every geometry (`animation_workers.py:678`). The dense bound for
240 × 80 cells is 364,800 bytes and 19,200 runs. No finite pair covers fill
layout, because `_apply_layout` (`drawbraille_overlay.py:1408-1412`) sizes
fill from the terminal.

#### Fix

**Supported fill domain.** The domain has no declared maximum terminal size.
Limits depend on the sampled geometry. Storage stays bounded by
`aggregate_bytes_max`, whose value does not change.

**Charge definitions.** `animation_workers.py` owns these pure functions.
`cw` and `ch` are the cell geometry.

| Name | Definition |
| --- | --- |
| Rows charge | UTF-8 bytes of all row text, plus 16 bytes per nonempty row, plus 16 bytes per entry of each distinct `foregrounds` object |
| Display charge | UTF-8 bytes of all row text plus 16 bytes per run of `expand_palette_rows`; this equals AW-2's result-size formula |
| `palette_charges(palette_rows)` | Returns `(rows_charge, display_charge, runs)`; `runs` is the run count of `expand_palette_rows` |
| `rows_bytes_max(cw, ch)` | `19 * cw * ch + 16 * ch` |
| `display_bytes_max(cw, ch)` | `19 * cw * ch` |
| `display_runs_max(cw, ch)` | `cw * ch` |
| `displayable(cw, ch)` | `2 * F(cw, ch) <= WORKER_POLICY.aggregate_bytes_max` |

A braille character has 3 UTF-8 bytes, so a fully occupied canvas with one
run per cell reaches `display_bytes_max` and `display_runs_max` exactly.
`palette_charges` computes the run count of each distinct `foregrounds`
object once and adds that count for every row that holds the object. The
rows charge adds the 16 bytes per entry once per distinct object. The
function does not expand the rows. In prepared mode these limits replace
`result_bytes_max` and `result_runs_max`. `validate_palette_result` enforces
them through its geometry and count clauses.

**Ledger.** The charge of a frame is its `rows_charge` plus its
`display_charge`. `retained_bytes` in prepared mode is the sum of two parts:
`F(cw, ch)` for each command in `running`, and the charge of each distinct
frame object that a mail entry, an accepted slot, or a displayed slot holds.
A frame that several slots hold counts once. Per owner the ledger holds at
most one running reservation, one mail entry, one accepted frame, and one
displayed frame. All four can exist together between step 5 and step 10, so
the peak per owner is `4 * F(cw, ch)`.

Admission applies to a dispatch reservation only. `dispatch` admits `F(cw,
ch)` when `retained_bytes` plus that amount is at most `aggregate_bytes_max`.
If it is not, the controller evicts mail entries in the order that AW-2
defines, with two limits. It considers only mail entries that hold a frame; a
failure mail entry has no charge and is never evicted. It never evicts a mail
entry of the dispatching owner. It evicts only a mail entry whose frame no
other slot holds. An evicted mail entry loses its outcome; that is the
aggregate-memory drop of AW-3's table. The controller never evicts a
reservation, an accepted frame, or a displayed frame. If the reservation still
does not fit, `dispatch` returns false and `_run` drops the sample, as it does
today (`animation_workers.py:619-621`). The overlay submits a newer sample on
its next tick. Nothing counts and nothing resets.

**Peak storage outside the ledger.** A busy worker process holds one result,
and its pipe holds one pickled message. The controller sends one command per
process at a time, so at most `process_count` such results exist. The ledger
does not charge them. The benchmark reports the pickled byte length (I2). The
running reservation covers the unpickled rows and the strips under
construction in the UI process. Logical charges are not resident memory.
Diagnostic (a) records about 8.5 to 9 resident bytes per display-charge byte
for built strips. The benchmark reports the traced peak (P-2). No resident
limit is proposed. Amendment Q (implemented 2026-10-12) adds at most one uncharged served frame per
overlay until the next full repaint.

**Boundary behavior.** A geometry is displayable when `displayable(cw, ch)`
is true, which is `76 * cw * ch + 32 * ch <= aggregate_bytes_max`. One
displayed frame and one more frame or reservation then fit together. At the
current aggregate value, 700 × 315 cells is displayable (16,768,080 bytes)
and 701 × 315 cells is not (16,792,020 bytes).

The overlay owns the check. At step 9, before it builds the sample command,
it tests the cell geometry of the current `AnimParams`. For a geometry that
is not displayable, it skips all of step 9 on that tick, including the tick
increment. It logs one warning
per owner generation that names the cell geometry; `_start_worker_owner`
clears the warned flag. The overlay keeps the content that it shows: the
displayed frame, or the `Static` content when no displayed frame exists. No
failure counts and no counter resets. The owner stays, so a later resize to a
displayable geometry resumes sampling. No clipping, color reduction, or
synchronous computation occurs. This behavior is not preserved coverage. A
user who needs animation above the boundary needs a later approved change to
`aggregate_bytes_max`.

#### Behavior table

`A` is `aggregate_bytes_max`. `F` is `F(cw, ch)` for the sampled geometry.
The first two rows assume that no other owner holds a charge and that
every frame of this owner has the sampled geometry.

| Condition | Expected |
| --- | --- |
| `4 * F <= A` | Every dispatch of this owner is admitted |
| `2 * F <= A < 4 * F` | Displayable. A dispatch is refused while this owner's frames leave less than `F` free; `_run` drops that sample; the next tick submits a newer one. No failure counts |
| `2 * F > A` | Not displayable. The overlay submits no sample, logs one warning per owner generation, and keeps the shown content. No failure counts |
| Other owners hold mail entries and the reservation does not fit | Eviction in AW-2's order, never the dispatching owner's mail entry, never a shared frame |
| Result with more rows than `ch`, a row longer than `cw`, or a wrong foreground count | `ValidationError` failure result (P-1) |

**Required fixtures.** Fixture values are inputs. They are not policy. The builder functions live in
`tests/tui/test_animation_worker_publication.py`.
`dense_frame_text(cw, ch, glyph)` returns the frame text.
`dense_palette_rows(cw, ch, mode, palette, glyph)` returns palette rows;
`mode` is `"single"`, `"gradient"`, or `"multicolor"`, and `palette` is 0 or
1. `exact_policy_rows(cw, ch, palette, glyph)` returns the exact-policy rows
for any cell geometry.
The dense fixtures are built with `resolve_frame_rows` and
`compact_palette_rows` from a frame text in which every cell is one braille
glyph.

| Fixture | Cells | Pixel geometry | Content | Rows charge | Display charge | Runs |
| --- | --- | --- | --- | ---: | ---: | ---: |
| dense-single | 200 × 60 and 240 × 80 | 400 × 240 and 480 × 320 | One color, `#00d7ff` | 36,976 and 58,896 | 36,960 and 58,880 | 60 and 80 |
| dense-gradient | same | same | Vertical gradient from `#00d7ff` to `#8800ff` | 37,920 and 60,160 | 36,960 and 58,880 | 60 and 80 |
| dense-multicolor | same | same | Three stops `#ff0000`, `#00ff00`, `#0000ff`; hue shift 0 | 40,160 and 62,720 | 228,000 and 364,800 | 12,000 and 19,200 |
| exact-policy | 240 × 80 | 480 × 320 | dense-multicolor content, hand-built so that every row holds its own `foregrounds` object | 366,080 | 364,800 | 19,200 |

The dense-multicolor hue shift is 0, so the color position rises with the
column and adjacent cells always differ. Each builder asserts the charges and
the run count of its table row. For a geometry outside the table,
`exact_policy_rows` asserts equality with the three limit functions.
The real-engine matrix below covers hue shift. The exact-policy values equal
`rows_bytes_max(240, 80)`, `display_bytes_max(240, 80)`, and
`display_runs_max(240, 80)`.

Successive fixture frames alternate two braille glyphs and two foreground
palettes, as C1a's "Publication cost contract" requires. No two successive
frames are equal, and no row keeps its color sequence from the frame before
it. The
second palette of dense-single is `#8800ff`. The second palette of
dense-gradient runs from `#8800ff` to `#00d7ff`. The second palette of
dense-multicolor and exact-policy has the three stops in reverse order. The
charges and run counts of the table hold for both palettes. The direct
procedure and the tests use these hand-built pairs.

**Fixture engine.** `DenseFixtureEngine` is a module-level class in
`tests/tui/test_animation_worker_publication.py`, so a `spawn` child can
import it. Its constructor takes no argument. `next_frame(params)` returns
`ch` rows of `cw` copies of one glyph, joined by a newline, where `(cw, ch)`
is `cell_geometry(params.width, params.height)`. The glyph is U+28FF on odd
calls and U+2836 on even calls of that instance. The alternation follows the
call count, not the tick. Its adapter is not stateful, so each sample makes
one `next_frame` call.

The ordinary procedure cannot change the color configuration per frame without
a configuration revision. It sets hue shift 0.3, so `render_t` changes the
palette of most frames; the glyph alternation keeps every frame unequal to the
frame before it. With a hue shift, the color position folds once in a row, and
the two cells at the fold can share a color. A dense-multicolor frame of the
ordinary run therefore holds `cw` or `cw - 1` runs per row. The benchmark
records the run count of every ordinary frame, reports the minimum, and
applies the minimum of P-2's acceptance list.

**Real-engine matrix.** C1a, "Measurement method and limits", owns the ten
color configurations, the two trail decay values, the eight ticks, the seed,
the heat, and the time parameters. This amendment uses them as inputs with
two cell geometries from that record: 80 × 24 (fill) and 12 × 58 (rail). The
matrix has two parts. Part A runs every `ENGINE_ADAPTERS` key at both
geometries, with `vertical` false and true, both trail values, and all eight
ticks, in the three-stop multicolor configuration with hue shift 0.3. Part B
runs every key at 80 × 24, `vertical` false, trail decay 0.8, and all eight
ticks, in each of the ten color configurations. The parts are sufficient
because the frame text does not depend on the color configuration, and
`resolve_frame_rows` reads only the frame text and the color arguments. Each
sequence uses one `WorkerEngine` in prepared mode with an injected eligible
adapter copy that exists only in the test. The synchronous side follows the
existing `test_each_eligible_engine_matches_synchronous_output`
(`tests/tui/test_animation_worker_publication.py:36-72`), with two
additions. Each side calls `random.seed` with C1a's seed immediately before
it creates its engine. After its engine steps, the synchronous side calls
`apply_external_trail(frame, params, cfg)` on its own `AnimOrchestrator`
instance with the sequence's trail decay, as `WorkerEngine.sample` does
(`animation_workers.py:251-252`), and then calls `resolve_frame_rows`.

C1a asks for `test_result_limits_preserve_required_overlay_coverage` to
cover its whole matrix. This amendment splits the matrix by assertion kind.
The split is a declared deviation from that C1a sentence ("Larger-fill
coverage contract") and from the sentence of C1a's "Result-limit amendment
review" (C1a lines 529-532) that asks the same test to assert synchronous
text and foreground output.

| C1a matrix row | Exact output | Charge contract | Publication timing or boundary |
| --- | --- | --- | --- |
| Existing dense overlay | `test_prepared_publication_preserves_required_foregrounds` | `test_result_limits_preserve_required_overlay_coverage` | P-2 benchmark, both procedures |
| Larger dense fill | same | same | same |
| Real engine matrix | same | same | — |
| Retained-engine resize | — | `test_result_limits_preserve_required_overlay_coverage`; `test_perlin_flow_resize_discards_old_canvas_extent`; stale geometry in `test_prepared_receipt_aliases_equal_rows_and_drops_abandoned_builds` | — |
| Supported-domain boundary | — | — | `test_geometry_charge_boundary_skips_samples_without_failure`; traced peak in the P-2 benchmark |
| Beyond a declared maximum | Not applicable: no maximum is declared | — | — |

#### Tests (3)

- `test_result_limits_preserve_required_overlay_coverage` — covers the matrix
  of C1a's "Larger-fill coverage contract". For each case of
  `coverage_cases()`, the worker result passes `validate_palette_result`, and
  its charges and run count are at most the three limits of its cell geometry.
  For the retained-engine resize row, every `ENGINE_ADAPTERS` key runs the
  five-geometry sequence of C1a's "Resize failure blocks adapter acceptance"
  on one prepared-mode `WorkerEngine`; the engine instance of the orchestrator
  stays the same object, and each result passes `validate_palette_result` for
  its new geometry. A failing case blocks adapter enablement.
- `test_maximum_fixture_reaches_both_result_limits` — C1a owns this name. The
  exact-policy fixture equals `rows_bytes_max`, `display_bytes_max`, and
  `display_runs_max`, passes `validate_palette_result`, and its two charges
  sum to `F(240, 80)`. One more row, one more cell in a row, and one more
  foreground entry each fail validation. This protects the rule that the
  dispatch reservation bounds every valid result.
- `test_geometry_charge_boundary_skips_samples_without_failure` — the test
  replaces `animation_workers.WORKER_POLICY` with a copy that has a small
  `aggregate_bytes_max`, as `test_prepared_cache_stays_within_memory_bound`
  does. A geometry at the boundary displays a frame. A geometry one cell row
  above it submits no sample and leaves `_worker_tick` unchanged. The overlay
  keeps its `Static` content, the failure counter stays 0, and exactly one
  warning is logged for the owner generation. After `_stop_anim` and
  `_start_anim` at the same geometry, the new owner generation logs one more
  warning. A resize from the displayable geometry to the larger one keeps the
  displayed frame. The ledger cases below use frames whose charge equals `F`
  for the test geometry: three unequal frames of the exact-policy shape, built
  by the exact-policy builder for that geometry. With an aggregate value of `2
  * F`, `dispatch` returns false while the owner holds a displayed frame and
  an unread mail entry; the test calls `dispatch` itself, because its
  controller starts no thread, and after the next tick swaps the mail entry a
  later dispatch is admitted and its frame is displayed. The test holds an
  accepted frame by calling `read` without `swap`. With two owners, a dispatch
  for the first owner evicts the unread mail entry of the second owner, never
  its own mail entry, never a mail entry whose frame a displayed slot holds,
  and never a failure mail entry; that failure is counted at the owner's next
  mailbox read. With one invisible and one visible owner that both hold an
  unread mail entry, a dispatch for a third owner evicts the invisible owner's
  entry first. With two visible owners, it evicts the entry with the older
  publication sequence first. With an aggregate value of `4 * F`, one owner
  holds a displayed frame, an accepted frame, a mail entry, and a reservation
  together, and `retained_bytes` equals `4 * F`. A `restyle` of a displayed
  frame that the mail entry also holds leaves `retained_bytes` unchanged.
  `retained_bytes` never exceeds the aggregate value at any step. This
  protects bounded storage for an unbounded domain.

### P-4 — Recreate the `perlin_flow` trail on a geometry change

#### Problem

`PerlinFlowEngine.next_frame` (`anim_engines/_flow.py:91-94`) replaces
`self._trail` only when the trail is absent or the decay changes. After a
resize from 240 × 80 to 80 × 24 cells the engine returns 80 rows of up to 202
characters for a 160 × 96-pixel sample. Validation rejects the frame.

#### Fix

Store the pixel geometry with the trail. In the condition at `:92`, also
recreate the trail when `(params.width, params.height)` differs from the
stored geometry. Keep the engine instance and its other state. Do not clip
rows and do not restart the engine.

P-4 stays in this amendment because C1a's gate table makes the resize gate
part of the same adapter acceptance. It is one condition and one test. It
does not depend on P-1, P-2, or P-3, and it can merge first. The split rule
of `AGENTS.md` names a risky phase that needs its own rollback. P-4 is not
such a phase: it is the part that a rollback keeps, and the risky phase,
P-1 to P-3, rolls back as one unit.

#### Tests (1)

- `test_perlin_flow_resize_discards_old_canvas_extent` — one rows-mode
  `WorkerEngine` with an injected eligible `perlin_flow` adapter copy samples
  the five-geometry sequence of C1a's "Resize failure blocks adapter
  acceptance", with the ticks, trail decay, heat, and color configuration
  that the record states. The orchestrator's engine instance after
  tick 5 is the object that existed before tick 1. Every result has at most
  `ch` rows and at most `cw` characters per row for its new cell geometry.
  This protects resize correctness, which byte and run limits cannot provide.

### Implementation order, scope, and rollback

Order:

1. P-4 and its test.
2. The pure P-3 functions: `cell_geometry`, the three limit functions,
   `palette_charges`, and `displayable`.
3. The P-1 renderer functions, `validate_palette_result`, and the
   `publication` argument of `_worker_main` and `WorkerEngine`. Then
   `test_prepared_publication_preserves_required_foregrounds`,
   `test_result_limits_preserve_required_overlay_coverage`, and
   `test_maximum_fixture_reaches_both_result_limits`.
4. The `publication` argument of the controller, `PreparedFrame`, the
   prepared-mode controller methods with the P-3 ledger and admission rule,
   and the overlay changes. Then the other six P-1 tests and
   `test_geometry_charge_boundary_skips_samples_without_failure`.
5. P-2: the verdict function, its test, and the benchmark rewrite.

Step 3 depends on steps 1 and 2: its coverage test asserts `perlin_flow`
with no exclusion. Step 4 depends on steps 2 and 3. Step 5 depends on step
4.

Scope after design approval and an explicit user instruction to implement:
`hermes_cli/tui/drawbraille_renderer.py`, `hermes_cli/tui/animation_workers.py`,
`hermes_cli/tui/drawbraille_overlay.py`, `hermes_cli/tui/anim_engines/_flow.py`,
`scripts/benchmark_animation_publication.py`,
`tests/tui/test_animation_worker_publication.py`,
`tests/tui/test_anim_engines_new.py`, and the evidence document
`docs/animation-workers-c1b.md`. Production keeps `publication="rows"`,
the approved `WorkerPolicy` values, and every real adapter flag false, as
C1a's "Approval order and remaining evidence" requires. The existing 13 C1b
tests stay unchanged and green.

Two publication paths then exist. Rows mode is the cleanup target. A later
approved change removes it, switches the default, and updates C1a: the
`WorkerPolicy` fields, the policy paragraph, and the result-schema sentence,
and the seven "Integration with B" statements that P-1 names. That change
needs the limit and adapter acceptance gate of C1a: coverage equivalence,
exact-policy and dense timing, the ordinary-subscriber check, and the resize
gate. Live CPU and input latency stay unmeasured until a user-run measurement.

Rollback: remove these together: the `publication` arguments, `render_line`,
`PreparedFrame`, `compact_palette_rows`, `expand_palette_rows`,
`build_palette_strips`, `validate_palette_result`, `receive_prepared`, `swap`,
`restyle`, the `base_style` arguments and field, the step-9 `displayable`
check and its warned flag, the overlay's displayed-frame attribute, the P-3
functions, the amendment's tests other than the P-4 test, and the test-module
helpers `coverage_cases`, `DenseFixtureEngine`, the fixture builders,
`ordinary_run_verdict`, and `dense_run_count_ok`. `validate_result_envelope`
can stay. Return `scripts/benchmark_animation_publication.py` to its
`946c6d9d96e` content, so AW-2's "Conversion benchmark" has its script again.
Keep P-4; it is an independent engine correction. Do not restore synchronous
computation as a failure fallback.

### Verification

Run `tests/tui/test_animation_worker_publication.py`,
`tests/tui/test_animation_worker_lifecycle.py`,
`tests/tui/test_animation_worker_isolation.py`,
`tests/tui/test_anim_engines_new.py`, `test_anim_overlay.py`,
`test_drawbraille_v2.py`, `test_drawbraille_overlay.py`,
`test_drawbraille_cleanup.py`, `test_drawbraille_renderer.py`,
`test_anim_orchestrator.py`, `test_anim_crossfade_and_sdf_timeout.py`,
`test_animation.py`, and `test_invariants.py`. Do
not run `tests/tui/` whole. Run
`ruff check --select=F841,F821,F811 hermes_cli/tui/`. Run both benchmark
procedures and record the result in `docs/animation-workers-c1b.md`. In the
same edit, correct the status line of that document
(`docs/animation-workers-c1b.md:5`), which still says that C1b is APPROVED.

### Decisions that need the user's approval at design review

1. The fill domain has no maximum. A geometry that is not displayable keeps
   the shown content and logs one warning.
2. Rich construction moves from the event loop to the controller thread. The
   build includes the overlay's base style.
3. The overlay renders prepared frames through `render_line` and no longer
   through `Static.update` in prepared mode. A frame wider than the widget
   content is cropped; the `Static` path wraps it.
4. A base-style change rebuilds the displayed frame once on the event loop,
   outside the decoration callback.
5. The design keeps rows mode until the acceptance gate passes, so two paths
   exist for that period.
6. The exact-policy fixture has no ordinary-subscriber run.
7. I6r has no diagnostic. The direct gate can fail on it after
   implementation.
8. The ordinary dense-multicolor run accepts `cw - 1` runs in a row, because
   a hue shift is the only way to change the palette per frame there.

### Drafting record

Only this spec changes. Production code, tests, benchmarks in the repository,
C1a, C2, the handover, and skills are unchanged. The diagnostics above ran
from command input.

### Amendment review record

The review changes this spec only.

#### Pass 1

A fresh reviewer found 8 HIGH, 19 MEDIUM, and 4 LOW issues. Thirty are fixed
in this file. The fixes change the design in four places.

- The worker keeps `resolve_frame_rows` unchanged and compacts its result.
  The first draft rewrote `resolve_frame_rows` as a composition, which left
  the foreground test without an independent reference.
- Validation, charge calculation, and equality comparison move outside the
  mailbox lock. Diagnostic (b) replaces the first draft's validation row,
  which named no fixture.
- The strip build includes the base style. Diagnostic (b) shows that applying
  the style in `render_line` costs 4 ms to 7 ms per frame on the event loop.
- The displayability check is an explicit overlay rule, and a dispatch never
  evicts the dispatching owner's mail entry.

The other fixes add the publication-mode path to the worker, the entry-point
table, the lifecycle table, the ledger rules and the `4 * F` peak, the verdict
decision table, interval definitions by call, the resize row of the coverage
matrix, three tests, the P-3 behavior table, and the implementation order.

One finding is not fixed in this file: `docs/animation-workers-c1b.md:5`
still says that C1b is APPROVED. The document is in the repository, outside
the spec-only scope. "Verification" now requires the correction.

#### Pass 2

A fresh reviewer found 1 HIGH, 10 MEDIUM, and 3 LOW issues. All 14 are fixed.
No finding is rejected. The HIGH fix sends every result, including a worker
failure result, through `validate_palette_result`. The MEDIUM fixes state
that a tick that is not displayable skips the tick increment, alternate two
foreground palettes between fixture frames, bound the base-style rebuild
count, name the `restyle` target, make `render_line` extend short strips in
the base style, require delivery through `_run` in the thread test, define
the I3 wrapper and the p95 rule for other sample counts, keep the
`request_spawn` override in the direct procedure, and add assertions for the
verdict table, the lifecycle rows, the eviction rule, and the `4 * F` peak.

#### Pass 3

A fresh reviewer found 1 HIGH, 10 MEDIUM, and 3 LOW issues. All 14 are fixed.
No finding is rejected. The HIGH fix makes `restyle` replace the old frame in
every slot of the owner, so the ledger cannot grow without admission. The
MEDIUM fixes give a new owner its base style at `create`, exclude failure
mail entries from eviction, state the mounted benchmark geometry, state why
the ordinary verdict uses I6 only, set a minimum run count for the ordinary
dense-multicolor run, extend the list of replaced C1a statements to seven,
state that P-2 supersedes the AW-2 benchmark procedure, give dense coverage
cases a real worker result, define the error path of a rebuild, and add
assertions for four untested rules.

#### Pass 4

A fresh reviewer found 1 HIGH, 9 MEDIUM, and 2 LOW issues. All 12 are fixed.
No finding is rejected. The reviewer found no defect in the receipt flow, the
ledger, the arithmetic, or the code citations. The HIGH fix names the clock
driver and the overlay settings of the ordinary benchmark run. The MEDIUM
fixes remove a hue-shift contradiction, define `DenseFixtureEngine`, define
the fake `context` and the mounted or unmounted harness of each test, state
which validation work runs once per object and which runs per row, and
declare the change from pixel bounds to cell bounds as a change to AW-2.

#### Pass 5

A fresh reviewer found 2 HIGH, 5 MEDIUM, and 2 LOW issues. All nine are
fixed. No finding is rejected. The reviewer again found no defect in the
receipt flow, the ledger, the arithmetic, or the code citations. The first
HIGH fix mounts the overlay in the P-2 test. The second HIGH fix replaces an
unverified statement with diagnostic (c): 27 keys pass the resize sequence
under the cell rule, and `perlin_flow` fails it. The MEDIUM fixes split the
equal-rows behavior row by reference source, name the frames and the call
sequence of the ledger test, complete the fake `context`, complete the
ordinary-run overlay settings, and count the dense coverage cases.

#### Pass 6

A fresh reviewer found 1 HIGH, 9 MEDIUM, and 5 LOW issues. All 15 are fixed.
No finding is rejected. The reviewer found no defect in the receipt flow,
the ledger, the arithmetic, or the Textual and Rich claims. The HIGH fix
makes the decoration subscription eligible in the ordinary benchmark and in
the P-2 test. The MEDIUM fixes add assertions that the mode reaches the
worker process and that `create` and `read` carry the base style, define the
mounted test harness, give the envelope checks one helper, map each C1a
matrix row to its owner, complete the dense sample inputs and the rollback
list, and name the owner of the `"fixture"` reason.

#### Pass 7

A fresh reviewer found 1 HIGH, 6 MEDIUM, and 2 LOW issues. All nine are
fixed. No finding is rejected. The reviewer found no defect in the receipt
flow, the ledger, the arithmetic, the code citations, or the Textual and
Rich claims. The HIGH fix gives the dense coverage sample a `render_t` that
`Command.validate` accepts. The MEDIUM fixes split the step-7 and step-8
lifecycle rows, add C1a's result-schema sentence to the replaced statements,
complete the mounted harness, fix the aggregate value of the refused-dispatch
case, add literal assertions for the verdict and the run-count check, and
define the commands of the measurement child.

#### Pass 8

A fresh reviewer found 1 HIGH, 2 MEDIUM, and 3 LOW issues. All six are fixed.
No finding is rejected. The HIGH fix removes the base-style padding from
`render_line`, so the padding cells match the `Static` path, and limits the
foreground comparison of the render test to the frame cells. The MEDIUM
fixes record I6r as an unmeasured design risk and add eviction-order cases
to the boundary test.

#### Pass 9

A fresh reviewer found 0 HIGH, 5 MEDIUM, and 8 LOW issues. All 13 are fixed.
No finding is rejected. The MEDIUM fixes make the thread test deterministic,
deliver a result after the suspension in the P-2 test, define the overlay
setup of the direct procedure, add assertions for four untested rules, and
state that I6 holds a different `refresh()` cost in each procedure.

#### Pass 10 — loop limit reached

A fresh reviewer found 0 HIGH, 4 MEDIUM, and 7 LOW issues. All 11 are fixed.
No finding is rejected. The MEDIUM fixes define the synchronous side of the
real-engine matrix, add failure-result assertions to the validation test,
name the `size_name` assignment of the benchmark, and state that Frame B's
manual run owns the I7 instrument.

The loop stops here at its limit of 10 passes. No pass reported zero
findings, so the amendment and this spec stay DRAFT. No fresh reviewer has
checked the pass-10 fixes. Finding counts per pass, as HIGH/MEDIUM/LOW: 8/19/4,
1/10/3, 1/10/3, 1/9/2, 2/5/2, 1/9/5, 1/6/2, 1/2/3, 0/5/8, 0/4/7. Passes 2 to
10 found no defect in the receipt flow, the ledger, or the arithmetic after
the pass-3 `restyle` fix.

### Amendment implementation record — 2026-10-11T18:55:00Z

The user approved the amendment and the eight listed decisions, and gave the
instruction to implement. Commit `98c76ed3650` holds P-1 to P-4 in the files
of "Implementation order, scope, and rollback". Production keeps
`publication="rows"`, the approved `WorkerPolicy` values, and 28 disabled
adapters.

Verification: the 13 files of "Verification" report 671 passed and 3 failed
before the change, and 739 passed and 3 failed after it. The three failures
are the known unchanged failures. The ruff count for F841, F821, and F811
stays 39. `vulture` is not installed; the dead-code sweep did not run.

Acceptance: **failed**. The record time is `2026-10-11T18:44:27Z`. Every
ordinary-subscriber run returns `(True, "passed")`; its I6 p95 is 0.462 ms to
0.652 ms. The direct gate (p95 of I6 + I6r at most 2 ms) passes only for
dense-single 200 x 60 (1.634 ms). The other six fixtures record 3.089 ms to
10.876 ms; I6r causes each failure, and I6 stays at most 0.562 ms. Decision 7
named this risk. `docs/animation-workers-c1b.md` holds the table; the raw
record is `~/.hermes/c1b-verification/amendment-p/benchmark-run1.json`.

Deviations from the amendment text:

- `test_prepared_publication_preserves_required_foregrounds` and
  `test_result_limits_preserve_required_overlay_coverage` run once per
  coverage group (`dense` and each adapter key). `coverage_cases(group=None)`
  stays one generator. Reason: `tests/conftest.py` limits one test to 30
  seconds, and the whole matrix takes about 32 seconds to generate.
- The matrix sets `AnimParams.trail_decay` to the sequence's trail value, in
  addition to the snapshot value. C1a does not state this field.
- The one-stop and two-stop multicolor configurations use the first one and
  two of the three stops. C1a does not state their colors.
- The raw benchmark record is stored outside the repository, because the
  amendment's scope lists no evidence JSON file.
- A private helper, `_frame_bytes_max(cw, ch)`, owns `F(cw, ch)`.

Open decision for the user: how to reduce I6r. The amendment gives no
approved option. Candidates need a new spec change; none is implemented.
