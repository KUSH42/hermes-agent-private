# Textual — Shared frame and animation scheduling spec B

**Status:** IMPLEMENTED
**Date:** 2026-10-10
**Branch base:** `feat/textual-migration`
**Source revision:** `59e0a4b14df6abcb4f67eb0b2c6f0b257f99a7f4`

**Addresses:** aggregate UI work with many simultaneous animations
**Test files:** `tests/tui/test_frame_scheduler.py`,
`tests/tui/test_frame_pipeline_load.py`
**Estimated tests:** 23
**Dependencies:** stream A for delivery integration. Worker C uses this
scheduler; B can land first with static fallback for expensive decoration.

## Summary

One application scheduler batches content, runs eligible animation work, and
requests each dirty widget refresh once. The scheduler bounds aggregate work.
Hidden and settled history does not consume animation frames. Input and required
content take priority over decorative motion.

## Scope and owners

Extend `AnimationClock` in `hermes_cli/tui/animation.py`; do not add a competing
animation bus. Preserve subscription handles, disposal, failure eviction, and
legacy divisor cadence. `app.py` owns the one recurring frame timer.

This spec changes delivery and motion scheduling. PHASE, KIND, DENSITY, focus,
reduced-motion meaning, and visual grammar keep their existing owners. Do not
change `docs/concept.md` silently. Proposed performance limits below belong to
this change spec until implementation assigns their single code owner.

## Related specs and delivery boundary

[Output-history A](2026-10-09-output-history-A-store-replay-spec.md), OH-A2 and
OH-A3, owns capture order, archive receipts, committed-source cursors, and the
coalesced display notification. [Output-history B](2026-10-09-output-history-B-window-resources-spec.md)
owns viewport reconciliation and resident accounting. This scheduler invokes
existing display consumers; it does not create a second capture or replay path.

Use one pending notification per capture to mark content work due. Required
archived content stays in its committed sources until the existing consumer
advances its cursor. The frame scheduler bounds projection application work;
it must not delay source admission or receipt processing. Preserve viewport
anchors and OH-B's reconciliation-slice bound when mounts and unloads run.

[Output-history C](2026-10-09-output-history-C-navigation-sessions-spec.md),
OH-C1 through OH-C3, owns reveal/layout completion, copy cutoffs, and session
preflight. Preserve exact locators, selected revisions, and focus when batching.
Session barriers may use a bounded drain path while normal frame delivery is
gated; decorative work must not be a prerequisite for barrier completion.
On a successful session switch, invalidate old dirty entries and pending wakes
before new-session publication. On same-session resume, keep pending frame work.
Check session ID and generation before applying every delayed display result.
Never freeze session recovery or required lifecycle work with decoration.

Terminal parsing and tool-result classification retain completion payload and
outcome ownership through stream A. Web extraction budgeting remains independent.
Animation-worker C supplies optional prepared frames; worker failure cannot
change those contracts or require another content queue.

## FS-1 — Use one bounded frame owner

### Problem

`animation.py:412–465` invokes every due subscriber in one synchronous loop.
Logging slow work does not bound total work. `app.py:1051–1060` starts separate
animation, spinner, FPS, duration, and metric intervals.
`tool_blocks/_streaming.py:291–294` starts three intervals per mounted block.
Many blocks multiply timer callbacks even when their visible content is static.

### Fix

Extend `AnimationClock` with a frame-policy object and an injectable monotonic
clock. Proposed defaults: 30 Hz application scheduling, 4 ms stream projection,
4 ms decorative work, 1 ms status work, 64 required projection events,
64 status callback launches, 1 ms dirty refresh preparation, and 64 dirty
refresh launches per frame. Reuse A's
projection limits; move their definition to the frame policy when B lands.
These bounds cover Hermes preparation, not Textual compositor or terminal I/O.
Record compositor cost separately; do not claim a hard real-time frame deadline.

Each frame applies A's bounded delivery and existing committed-source projection
consumers through one shared 4 ms / 64-event accounting window. One event is one
applied projection record, including a bounded committed-source display slice.
Check both limits before launching each record; a launched record cannot be
preempted. Record projection overruns without suspending required delivery.
Rotate ready consumers fairly while preserving each consumer's record order.
Replace ingress drain and committed-source continuation callbacks with coalesced
frame-owner wakes. A required projection/control wake marks work due and starts the frame timer;
it must not apply projection itself. Keep the timer running while any ready
required projection/control consumer remains, even without visible owners or
required-status subscriptions. Stop retaining the timer for a consumer after its
backlog drains or it waits for an independent receipt/read wake.
Keep receipt processing and archive admission independent of the frame timer.
OH-B viewport mount/unmount reconciliation retains its separately bounded
`TranscriptPolicy.reconcile_slice_ms` window. Measure that cost separately;
the 4 ms projection budget does not bound reconciliation or composition.

After projection, run due status callbacks within the shared 1 ms / 64-launch
status window. Check both limits before each launch and rotate deferred callbacks
fairly. Status callbacks must be constant-time and must not render bodies or
access disk. A deferred duration or metric update samples current elapsed time
on its next launch; it must not replay missed updates. Then run decoration and
flush dirty widgets. Required lifecycle and storage-error delivery belongs to
the projection/control paths and must not wait for a status or decorative slot.

Legacy animation divisors remain based on 15 Hz: run the legacy cadence on every
second scheduler frame. Use elapsed monotonic time for new animation phase.
Advance skipped decorative frames to current phase without replaying old ticks.
Existing stateful engines use C's worker time contract instead of blind tick
skipping. Do not invoke a subscriber twice to catch up.

Use fair rotation among due visible subscribers. Stop launching decorative
callbacks when the budget expires. A callback is non-preemptible; record overrun
and suspend that decorative callback after its first overrun until C provides a
worker route. An individual overrun means callback elapsed duration exceeds the
policy's full decorative budget (4 ms by default), measured without time spent in garbage collection on any thread during the call (amendment GC, `2e78ad5`). Aggregate exhaustion means
the sum of decorative callback durations reaches that budget. A callback that
crosses the remaining aggregate time but stays within the full budget is not
suspended; stop further launches for that frame. Retain its last frame and static liveness signal. A's ingress drain
must remain independent of this suspension. Do not suspend required lifecycle
or storage-error delivery.

Move recurring spinner, duration, metrics, streaming flush, and line-message
cadences into this owner. Preserve their elapsed-time update behavior. Keep
one-shot deadlines and nonvisual control timers separate. Stop the application
frame timer when no eligible visual work, ready required projection/control
consumer, or required-status subscription remains. Restart on subscription,
visible dirty work, or a required projection/control wake.

### Behavior table

| Condition | Action |
| --- | --- |
| No eligible visual work, ready required consumer, or required-status subscription | No recurring frame callback |
| Many due visible animations | Round-robin work within aggregate budget |
| Frame delayed | Sample current phase; discard catch-up work |
| One decorative callback overruns | Freeze its last frame and log; continue required work |
| Storage failure | Apply existing error surface before decorative work |

### Tests (8)

- `test_projection_consumers_share_one_budget` — ingress and committed-source consumers share the event and time limits; continuation wakes apply no records outside frames.
- `test_status_load_cannot_starve_frame_progress` — 1,000 due status callbacks obey both limits and rotate fairly; lifecycle and errors still progress.
- `test_many_animations_cannot_exceed_launch_budget` — fake clock prevents launches after the aggregate bound.
- `test_input_progress_survives_animation_load` — mounted pilot input completes while 100 animations compete.
- `test_legacy_divisors_preserve_cadence` — old subscribers observe the same 15 Hz cadence.
- `test_late_frame_does_not_replay_ticks` — one callback uses current elapsed time after a long pause.
- `test_overrun_freezes_only_decoration` — a callback above 4 ms freezes; a 2 ms callback launched with 1 ms remaining stays eligible; content and errors continue.
- `test_idle_scheduler_stops_recurring_work` — invisible required-status owners retain the timer between future deadlines and execute only when due; after unsubscribe, a hidden-owner projection wake applies no records, restarts the timer, drains more than one frame of ordered records within each frame’s bounds, then stops; visible dirty work restarts it.

## FS-2 — Cull inactive work and combine invalidations

### Problem

Per-widget timers in `_streaming.py:291–294` do not share an aggregate dirty set.
`drawbraille_overlay.py:1112–1180` computes and publishes frames in its callback.
A shared timer alone still performs work for every subscribed widget.

### Fix

Add subscription metadata for widget owner, decoration versus required status,
next due time, and visibility predicate. Keep compatibility for existing callers
while migrating production animated widgets. Use Textual layout notifications
to maintain the eligible owner set; do not query the full DOM each frame.

Decorations are eligible only when mounted, displayed, intersecting the active
screen viewport, and not settled. Apply modal occlusion when the modal covers
the full owner region. Partial overlap remains eligible. Required status state
updates continue while invisible; visual refresh waits for visibility.

Reduced motion stops decorative subscriptions and keeps existing static glyphs.
Resume computes the current phase without replay.

Eligibility and frame gating apply to continuous decorative subscriptions.
Existing transient feedback remains owned by `services/feedback.py`. Preserve
its settled-state exemptions, reduced-motion outlines, immediate refresh
requests, and one-shot restoration deadlines. Do not route those refresh
requests through the 30 Hz dirty queue. The once-per-frame rule applies to
scheduler-owned dirty refreshes.

Unmount removes subscriptions,
dirty entries, and worker requests. Keep existing failure-eviction semantics.

Visibility, active-screen, modal, reduced-motion, and settlement changes must
update eligibility and wake the frame owner through event-loop notifications,
even when its timer is stopped. Retain one pending dirty entry for each invisible
mounted owner, including its combined layout flag. Do not refresh that owner
while invisible. On reveal, flush its pending entry once and resume eligible
motion at current phase. Invisible dirty entries alone do not keep the timer
running. Any registered required-status subscription keeps the frame timer
running until unsubscribed, including intervals before its next due time and
while its owner is invisible. Invoke the callback only when due.

Add `mark_dirty(widget, layout=False)` to the shared owner. Deduplicate by widget
identity and combine layout flags with logical OR. Refresh each eligible dirty
widget at most once per scheduler frame. Check the shared dirty-flush time and
launch limits before each refresh request. A launched request is non-preemptible;
record overruns without discarding required invalidation. Rotate deferred visible
owners fairly and retain their entries with the combined layout flags. Keep the
frame timer running while visible dirty work remains. Measure refresh preparation
separately from deferred layout and composition. Animate paint-only values without layout refresh.
Content, width, density, and renderer changes request layout only when geometry
can change. Textual remains the sole compositor; do not write terminal escapes
outside Textual or replace its damage handling.

Move continuous nameplate, thinking, header pulse, and overlay registrations to
the shared owner. During implementation, enumerate recurring visual timers with
`rg 'set_interval' hermes_cli/tui` and account for every production match.
Classify each as migrated, one-shot/control, or outside this spec with a concrete
reason. Tests must prevent new private recurring visual timers in owned paths.

### Tests (9)

- `test_settled_focus_and_error_feedback_bypasses_frame_gate` — settled focus and ERR feedback refresh without waiting for a scheduler frame and retain existing restoration deadlines.
- `test_dirty_flush_obeys_time_and_launch_limits` — 1,000 visible dirty owners obey both limits, receive fair service, retain layout flags across deferral, and allow input progress.
- `test_visibility_changes_restart_idle_scheduler` — scroll reveal and full-modal dismissal restart a stopped timer and flush one retained dirty entry.
- `test_offscreen_animations_do_no_frame_work` — 1,000 historical blocks with 20 visible owners compute only visible frames.
- `test_dirty_widget_refreshes_once` — multiple causes merge to one refresh and the strongest layout flag.
- `test_paint_motion_cannot_trigger_layout` — pulse updates request paint without geometry work.
- `test_reduced_motion_keeps_static_liveness` — zero continuous decoration launches; liveness glyph and reduced-motion one-frame feedback outline remain.
- `test_unmount_releases_all_scheduler_ownership` — handles, dirty entries, and pending worker ownership disappear; successful session switches invalidate old work while same-session resume preserves it.
- `test_owned_widgets_have_no_private_visual_intervals` — owner-path timer inventory has no unexplained recurring visual timer.

## FS-3 — Verify whole-pipeline cost

### Problem

`AnimationClock.tick()` measures subscriber time, not later layout, composition,
or terminal output. A low callback cost alone cannot establish frame efficiency.

### Fix

Extend existing timing instrumentation rather than add per-frame file writes.
Measure ingress age and depth, projection duration, decorative duration,
refresh count, layout count, compositor duration, event-loop delay, worker age,
and skipped frames. Define one fixed metric-key catalogue in `perf.py` for these
application-level aggregates, including separate reconciliation and refresh
preparation costs. Retain no
per-owner keys or anonymous owner IDs. Reuse `PerfRegistry._MAX_SAMPLES` as
the per-key sample bound; do not duplicate its value. Export bounded numeric
summaries on demand from a worker; omit text, arguments, URLs, and tool names.
Use monotonic intervals.

Create a deterministic load fixture: 100 active tool calls, 20 visible animated
owners, 1,000 settled historical blocks, and 698 ordered argument chunks over
19.18 seconds. Also run a burst variant with no sleeps. Assert correctness and
bounded work using fake time. Keep machine-speed assertions in a marked benchmark.

Proposed manual acceptance at 120 columns by 40 rows: 30-second run, input event
latency p95 at most 100 ms, event-loop delay p95 at most 50 ms, visible projection
age p95 at most 100 ms when storage keeps up, and UI-thread CPU below 70% of one
core. Record CPU, terminal backend, motion settings, and source revision. Run
full and reduced motion separately. These are proposed targets requiring review,
not achieved measurements. Report overruns rather than relaxing limits silently.

### Tests (6)

- `test_load_preserves_arguments_and_phase_order` — the complete fixture ends with exact arguments and ordered phases.
- `test_history_size_does_not_multiply_active_frames` — callback count depends on visible active owners.
- `test_metrics_include_composition_cost` — deferred Textual work is distinct from subscriber timing.
- `test_metrics_cannot_retain_source_payloads` — 1,000 distinct owners leave metric-key count unchanged; sample counts obey `PerfRegistry._MAX_SAMPLES`; exports contain only numeric aggregates and fixed keys.
- `test_burst_queue_remains_bounded` — A's capacity rules hold under the unslept fixture.
- `test_reduced_motion_uses_same_content_pipeline` — both motion modes preserve identical content and lifecycle order.

## Implementation order and rollback

Implement FS-1 first, FS-2 second, FS-3 third. Migrate one owner family at a time
with targeted tests. Keep A usable without B. Roll back a broken migrated owner
together with its registration; never run old and shared timers simultaneously.
Do not enable two schedulers as a runtime fallback.

## Verification

Run the named files plus `test_feedback_contract.py`,
`services/test_feedback_service.py`, `test_animation.py`, `test_anim_timer_lifecycle.py`,
`test_anim_overlay.py`, `test_drawille_v2.py`, the tool-call lifecycle tests,
and `test_invariants.py`. Retain `test_transcript_navigation.py` and
`test_transcript_sessions.py` regressions for layout, focus, and barrier progress.
Run tests for nameplate/thinking owners selected during
migration. Follow baseline and verification rules with targeted files. Never run
all `tests/tui/`. Benchmark evidence remains separate from functional tests.

Before implementation, confirm APPROVED status and an explicit implementation
instruction. After implementation, record the
timer inventory, update TUI skills and memory mirrors, and mark IMPLEMENTED.

## Fresh-agent handover

Use [the implementation handover](2026-10-10-textual-pipeline-handover.md) to
resume work. Update its current state and append a checkpoint after every step
or milestone, including verification, failure, approval, and rollback. Update
the handover before ending a turn or transferring work. Spec requirements remain
owned by this file; the handover records execution state and evidence only.


## Implementation evidence — 2026-10-10

Implementation and timer inventory: `hermes-agent/docs/frame-scheduling-b.md`.
Baseline: 741 passed, 31 failed. Broader verification: 914 passed, 52 failed.
All 23 named tests pass; six additional regressions pass. Corrective individual
checks verify new deterministic failures. A mounted bridge timeout passes its
first individual rerun. Ten additional failures reproduce on unchanged code.
No third complete pass runs. Manual CPU and latency targets remain unmeasured.
Frame policy owns the proposed limits; compositor/display work remains separate.

## Amendment GC — 2026-10-12

The user chose to exclude garbage-collection time from the individual overrun check (not to tune collection thresholds). `AnimationClock` subtracts collection time, on any thread, that overlaps a decoration callback before it compares the duration with the budget. No budget value, cadence, or other subscriber kind changes. Code: `2e78ad5`. Evidence: `c73ab82a80b`; amendment record `hermes-agent/.handoff/frame-b/2026-10-12-frame-b-amendment-GC-overrun-excludes-collection.md`; `hermes-agent/docs/frame-scheduling-b.md`.
Verification (reported by the cloud session): 15 targeted files, 775 passed, the same 3 failures as before (crossfade, SDF bake log, IL-8); ruff count 39; three mutation checks each fail a test. Local benchmark, 2026-10-12: three runs of `scripts/benchmark_animation_publication.py` at `c73ab82a80b` (11:20:05Z, 11:22:07Z, 11:24:11Z), all `accepted: true`, 0 suspensions on all six dense fixtures, no "Frame decoration suspended" line. The user approved the C1a limit values on 2026-10-12. A reviewer saw one 4.2 ms overrun in the cloud with no collection overlapping it; if a suspension still appears, investigate it as a non-collection cause.
