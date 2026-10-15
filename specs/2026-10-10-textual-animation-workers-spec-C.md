# Textual — Expensive animation worker isolation spec C1a (compute pool and tick contract)

**Status:** IMPLEMENTED (set 2026-10-12 by user decision; adapters stay disabled)
**Deferred:** 2026-10-12, by user decision. The remaining work (adapter enabling and open acceptance measurements) is deferred. Reason: the Drawbraille engines are optional decoration, and the user can turn them off if they cause problems. All 28 worker adapters stay disabled. The implemented code stays in place. Do not resume unless the user reopens it.
**Date:** 2026-10-11
**Branch base:** `feat/textual-migration`
**Source revision:** `c24cdc84920` (re-verified 2026-10-11; drafted at `437c263ea69`)

**Addresses:** expensive Drawbraille frame computation and conversion on the UI thread
**Test files:** `tests/tui/test_animation_worker_isolation.py`
**Estimated tests:** 15
**Implementation:** partial
**Acceptance:** partial
**Approval scope:** original compute contract and follow-up requirements only.
Replacement limits, publication design changes, and runtime acceptance remain
unapproved or unverified. The requirements loop ends at zero issues on
2026-10-11; the final revision section owns the current amendment gate order.
**Series:** C1a (this file), [C1b](2026-10-11-textual-animation-workers-spec-C1b.md),
and [C2](2026-10-11-textual-animation-workers-spec-C2.md). C1b owns frame
publication, memory limits, owner lifecycle, and failure counting. C2 owns
timeouts, crash recovery, and the shutdown deadline. C1b depends on C1a. C2
depends on C1a and C1b. The file name keeps the original C1 path. C1a was split
from C1b on 2026-10-11 after seven review passes.
**Dependencies:** [Frame B](2026-10-10-textual-frame-pipeline-spec-B.md) and
[Stream A](2026-10-10-textual-stream-isolation-spec-A.md) are IMPLEMENTED.
C1a adds no B API. It uses `AnimationClock.subscribe(..., kind='decoration')`,
`mark_dirty`, and `FRAME_POLICY`, all in `hermes_cli/tui/animation.py`.
`FrameRefreshMixin.on_unmount` already calls `release_owner` (`animation.py:713`).
Motion gating follows `docs/motion-concept.md`.

## Summary

Expensive animation engines compute outside the UI process. Bounded worker
queues retain the newest useful frame. C1a defines the pool, the commands, the
eligibility rules, and the `_tick` contract. [C1b](2026-10-11-textual-animation-workers-spec-C1b.md)
applies prepared visual results and defines lifecycle behavior. Before C1b lands,
no engine key is eligible, so C1a changes no behavior.

## Scope and evidence limits

`DrawbrailleOverlay._tick` (`drawbraille_overlay.py:1117`) calls
`engine.next_frame(params)` (1143), `AnimOrchestrator.apply_external_trail`
(1164), and `DrawbrailleRenderer.render_frame` (1171) synchronously. This is a
confirmed expensive-work boundary; its contribution to the CPU time in the
[handover](2026-10-10-textual-pipeline-handover.md) (2.99 seconds over three
seconds) remains unmeasured. Line numbers are valid at `c24cdc84920`; symbols own
the requirement.

The startup frame cache is out of scope. `load_tte_frames` and `save_tte_frames`
(`cli.py:6245`, `6297`, `6363`, `6491`) already run on worker or daemon threads, and
[`spec_tte_frame_cache.md`](spec_tte_frame_cache.md) owns their format, keys, and producer ordering. C1a does
not change `_tte_cache.py` or those call sites.

This draft isolates expensive Drawbraille computation and conversion.
The ANSI parsing of startup TTE banner frames is not part of it.
Cheap pulses remain in B. Classifier, archive, terminal, and subprocess workers
retain their current owners. Do not move Textual widgets into worker processes.
No new dependencies are required.

## Integration with B and the motion gate

The overlay keeps its `clock.subscribe(divisor, self._tick, owner=self)` decoration
subscription (`drawbraille_overlay.py:1005`). The worker-backed `_tick` is the
only sample submitter. Once per tick it steps the UI-side counters (see AW-1),
builds one immutable sample command from `params.t`,
submits it without waiting, and swaps the published result slot into the render
cache. Frame identity is value equality of the published row tuple. Only when
the identity changed, `_tick` calls `self.update(...)`. That call reaches
`mark_dirty` through `FrameRefreshMixin`. `_tick` makes no refresh call other
than `self.update` and `_do_hide`.
It never calls an engine or waits. It must finish within
`FRAME_POLICY.decoration_seconds`. Because `_tick` submits, a suspended, hidden,
or ineligible overlay submits nothing and the worker stays idle. An overlay in
fade-out still ticks and still submits samples. A tick where
`_update_heat_and_burst` returns True ends before sampling and does not step the
fade, as today.
B sets `meta.suspended` after one decoration overrun (`animation.py:660-670`).
B clears it only when `_stop_anim` followed by `_start_anim` creates a new
subscription. If the `_tick` apply step overruns, the overlay therefore freezes
until re-show. Apply work stays bounded by the result size limits.
Every `_stop_anim`/`_start_anim` pair releases the worker owner and starts a new
owner generation. The pairs are hide and show, `watch_fps`, and a reduced-motion change that stops
and then restarts the overlay. Reduced motion and visibility eligibility stay B's (`animation.py:483`). If no clock exists, the overlay's `set_interval` fallback
(`drawbraille_overlay.py:1007-1010`) runs the same `_tick`, with the same worker
rules and without B's budget.

The worker path reuses the existing motion gate at the top of `_start_anim`
(`drawbraille_overlay.py:988-1000`): `MotionService.should_animate`, then
`register`, and `unregister` on release (`docs/motion-concept.md` M-1, M-2;
budget `services/motion.py:42`). The worker path adds no second gate call.
It creates a worker owner only after the gate passes. If `app.motion` is absent, the gate passes and nothing registers, as today. A denied gate returns from
`_start_anim` with no subscription, no tick, and no worker owner. The `Static`
keeps its current content. Only `DrawbrailleOverlay` owners are in scope. The synchronous
`next_frame` callers in `widgets/thinking.py:318` and
`widgets/anim_config_panel.py:673` stay unchanged and keep B's budget.

## Related specs and failure ownership

[Stream A](2026-10-10-textual-stream-isolation-spec-A.md) and [frame B](2026-10-10-textual-frame-pipeline-spec-B.md) own delivery and display scheduling. [Output-history A](2026-10-09-output-history-A-store-replay-spec.md)
owns durable capture, Retry/Stop recovery, receipts, and shutdown barriers.
[Output-history B](2026-10-09-output-history-B-window-resources-spec.md) owns
resident transcript payload accounting. Worker results containing transcript
content must use that ledger; optional decorative buffers retain this spec's
separate bounded worker policy. No buffer belongs to both ledgers at once.

[Terminal parsing](2026-10-10-b-terminal-result-parsing-spec.md) and
[tool-result classification](2026-10-10-a-tool-result-classification-spec.md)
retain completion and outcome ownership. [Web extraction budgeting](2026-10-10-web-extraction-budget-spec.md)
retains auxiliary request and retry ownership. Compute workers do not implement
those policies. Archive Retry never restarts tools or animation computation.
A decorative worker failure never becomes a transcript storage failure.

[Output-history C](2026-10-09-output-history-C-navigation-sessions-spec.md),
OH-C3, owns session generation and transition tokens. Commands and results carry
session ID and session generation as well as owner generation. A successful
switch invalidates old result slots before new-session publication. Same-session
resume has no stop and no generation change, so owner generations and pending
samples stay as they are. Stale results release their slot bytes and never
repaint the child session. Archive transition and shutdown
barriers must not wait for optional compute workers; worker cleanup uses its own
bounded shutdown path. Historical reveal stays passive and starts no engines.

## AW-1 — Give expensive engines one bounded compute owner

### Problem

An expensive synchronous subscriber can overrun B's budget before B can yield.
A Python thread can still compete with the UI through the interpreter lock.
Adding a thread for every animation also leaves total compute unbounded.

### Fix

Create `hermes_cli/tui/animation_workers.py`. Own at most `process_count` (2) long-lived
spawn-context worker processes per application, each with its own command queue.
Do not use a task-per-call executor. Start lazily off the UI thread, on the
controller thread. Each of the two process slots gets exactly one spawn attempt,
in create order: the first create attempts process 1 and the second create
attempts process 2. A slot is due when it has had no attempt. A slot is started
from the moment its attempt begins, so an attempt in flight counts. A failed
attempt is not retried. No other event spawns a process; C2 owns replacement. The UI decides the binding at create from the controller's last mailbox snapshot;
the controller thread only spawns. A create that binds to a slot whose failure has
not yet reached the mailbox becomes `static` on the next mailbox read, and no
owner is re-routed. At
create, make the slot's attempt first if it is due (the UI calls
`controller.request_spawn(slot)`, which enqueues work for the controller thread;
the owners-per-process counts live in controller state under the mailbox lock), then bind the engine owner
to the started, non-dead process with fewer owners; ties go to process 1. The
first create therefore binds to process 1 while its spawn is in flight. The
assignment never changes, and a spawn failure does not re-route the owner. A
dead process receives no new owner. A slot whose spawn attempt failed counts as
dead. A `static` overlay has no owner and no owner ID. A failed or unqueueable sample or
update releases the owner at once and makes the overlay `static`. Step 4 on a
`static` overlay whose signature changed runs the pair, which may create an owner.
A `static` overlay does not count toward a process's owner total. A released owner
counts toward the 64-owner limit until the worker confirms its release.

An owner has three states. It is `pending` from create until the controller
confirms the spawn. Commands for a pending owner queue behind its create. It is
`live` after the confirmation. It is `static` when it has no worker engine. A
spawn failure arrives through the mailbox, moves the owner to `static`, and is
not counted as an engine failure. If every started process is dead, the overlay
creates no owner and is `static`.

A `static` overlay with no owner after a passed gate keeps its clock subscription
and its motion registration. A denied gate creates neither. Its `_tick` runs `_update_heat_and_burst`, the fade machine, and the hide
decision, so a completion burst still hides or fades the overlay. A static tick increments `params.t` under the time-advancement rule below and does not increment `tick`. It submits no
sample and does not fall back to synchronous computation. Serialize all operations for that engine. Mutable engine state and trail buffers belong exclusively to that worker.

Define explicit plain-data commands: create, update configuration, sample,
release, and stop. Commands carry anonymous owner ID, session ID, session generation, owner
generation, configuration revision, viewport geometry, and `params.t` and `params.dt`. Validate deterministic
schemas in code. Worker code must never import or mutate application widgets. The worker process must load no module named `hermes_cli.tui.widgets` or `hermes_cli.tui.app`, or any submodule of them. Any other module may load.

Static state definition. The "existing static representation" means the overlay keeps the
content its `Static` holds, submits no sample, and does not clear it.

Eligibility. An owner is one `DrawbrailleOverlay` with exactly one engine
instance. The overlay is worker-eligible only when `_cfg` is not None, it has no layered engine
(`_maybe_layer` returns a `CompositeEngine`; a `layer_b` that is empty, equals the
animation key, or is not in `_ENGINES` does not layer), no carousel (`cfg.carousel` false), and no reachable SDF key
(`SDFMorphEngine.on_mount` needs the overlay widget and runs a baker), and every
reachable engine key is marked eligible in the adapter table below. The initial
table has one row per key in `_ENGINES` (`anim_orchestrator.py`), each with an
`eligible` flag and a `stateful` flag. Before any adapter lands, no key is
eligible. The implementation marks a key eligible when its adapter passes a
per-key test: the worker output equals the synchronous output for the same
`params` sequence; that test belongs to [C1b](2026-10-11-textual-animation-workers-spec-C1b.md),
which owns the completion criterion that every `_ENGINES` key is eligible. C1a
ships the table with every flag false. Tests that need an eligible key inject a
table with fake keys. The
SDF key `sdf_morph` is not in `_ENGINES` and is never eligible. An unlisted key
is ineligible. The `stateful` flag records whether the engine instance keeps
state between `next_frame` calls; the per-key test checks it by running the
sequence with and without skipped ticks. Reachable keys are every key
`AnimOrchestrator` can pass to `_make_engine` for this cfg: the configured
animation key. `cfg.ambient_engine` is not reachable, because no engine samples
it without a carousel. The overlay decides eligibility from all of them at once, at show time and
at every `_stop_anim`/`_start_anim` pair. `show()` and `hide()` reassign `_cfg`
while shown. `/anim` changes can alter `carousel` or `layer_b` live.
The detection point is a cfg-signature compare of carousel, layer_b, and
reachable keys. The overlay stores the last signature in `_worker_sig`; `_start_anim` sets it
and `_stop_anim` clears it. The `_tick` step order is: (1) `_failsafe_disable`
return, (2) return if hidden and not fading out, (3) `params is None` return, (4) cfg-signature
compare, then snapshot diff (step 4b: if the snapshot differs from the last one
sent, the UI sends an update-configuration command and increments
`config_revision`; the tick continues and the update precedes this tick's sample), (5) mailbox read (step 5 applies failure results; C1b AW-3 owns the count, the
reset on success, and the threshold; if step 5 sets `_failsafe_disable`, the
tick returns), (6) session-generation compare,
(7) `_update_heat_and_burst`, (8) fade evaluation, including the `_waiting`
cancel of a fade-out (`drawbraille_overlay.py:1167`), (9) tick increment and sample
submit, (10) slot swap and `update`. Step 4 returns after it performs a pair.
Steps 4b, 5, and 6 perform owner-specific work only when an owner exists.
A `static` tick accesses no owner, sends no commands, and skips step 9
(tick increment and sample submission) and step 10 (slot application). It still
runs heat, fade, time advancement, and hide evaluation. A signature change
keeps the stop/start retry defined above. Step 6 creates the new owner and
continues with step 7. If step 8 sets the hide
flag, the tick calls `_do_hide` and returns without submitting. `params.t += params.dt` runs once on every tick that
passes step 7, including a tick that hides at step 8 and a tick whose submit
fails, as the `finally` block does today. In `show()`, the fade-out cancel path
returns before `_start_anim` and runs no compare; the tick compare covers it. The
`_tick` compare runs in either mode. In `show()`, it
runs after the `_cfg` assignment and before `_start_anim`. A pair runs when eligibility flips between synchronous and worker mode, or
when an eligible `static` overlay with no owner changes signature. The latter
pair retries owner creation; a live eligible owner sends an update instead.
For a live eligible owner, a signature change that keeps the overlay
worker-eligible, such as a key change
among eligible keys, runs no pair; the UI sends an update-configuration command
and the worker rebuilds the engine. If eligibility flipped,
`show()` calls `_stop_anim` first, whether or not an owner exists, because
`_start_anim` returns early on an existing handle. Its own `_start_anim` is then
the start half. In the fade-out path of `hide()`, which
assigns `_cfg` and returns without a stop, the compare does not run; the tick
compare covers it. In every other flip, the overlay runs one stop/start pair. In `_tick`, the tick
performs the pair and returns without sampling. B's dispatch iterates a snapshot
of its subscribers (the `ids` list in `AnimationClock.tick`, `animation.py:640`), so re-subscribing inside a tick is safe.
The owner never runs with an ineligible cfg beyond one tick, and a synchronous
overlay becomes worker-backed within one tick. An ineligible
overlay runs steps 1 to 4 and then today's synchronous body unchanged, under B's
budget. The fade-stepping change in the ownership split applies to worker mode only.
With `cfg.carousel` false, `on_phase_signal` and `transition_to_active` change no
engine, because `_carousel_engines` is empty (`anim_orchestrator.py:297`, `:466-474`).
A flip to worker mode empties `_carousel_engines`, so a stale list cannot install
a `CrossfadeEngine`. The only engine change is
`_transition_to_ambient`, which calls `set_ambient_engine`. Without a carousel,
the next `get_engine` call rebuilds the `cfg.animation` engine, because
`_get_engine_base` compares `cfg.animation` with the current key
(`anim_orchestrator.py:140-155`). Today the ambient engine is therefore never
sampled. Worker mode keeps that behavior: every sample uses the `cfg.animation`
engine key, and `_transition_to_ambient` in worker mode skips `set_ambient_engine`; the UI-side
orchestrator holds no engine key and never calls `_make_engine`.
It keeps its heat and fade effects. No `CrossfadeEngine` is installed in worker
mode. When the engine key in the snapshot changes, the worker calls `on_reset` on
the old engine, drops the external trail, and builds the new engine, as the
orchestrator does.

Ownership split. Each member below has one owner.

| Member | Owner |
| --- | --- |
| Engine key choice (`cfg.animation`) and `AnimOrchestrator` flag state | UI. Worker mode never calls `_make_engine` or `get_engine` on the UI side. |
| `_update_heat_and_burst` tick counters, heat interpolation, `params.t += params.dt` (APR-1), `_failsafe_disable`, `_engine_failure_count` | UI |
| Renderer fade machine (`start_fade_in`, `start_fade_out`, `cancel_fade_out`, step counters), ambient alpha selection, and the hide decision | UI |
| Engine instance, external `TrailCanvas`, `next_frame`, `apply_external_trail` | Worker |
| Row text, gradient, hue, and alpha application of `render_frame` as a pure function | Worker |

Implementation extracts a UI-side `DrawbrailleRenderer.evaluate_fade(...)` from
`render_frame` (`drawbraille_renderer.py:100-137`), which today mutates the fade
state inside the row-building call. Once per tick the UI calls it to evaluate the fade machine into plain values: final alpha,
the `fade_in_active` flag, and a hide flag. When the hide flag is set, the UI
hides the overlay exactly as the `None` return of `render_frame` does today. Fade
steps count UI ticks. A tick whose sample is dropped or whose engine fails still
steps the fade; today only a successful engine frame steps it. This is a stated
change for worker mode only. The UI sets `config_revision` at create and increments it on every
update-configuration send. A result is stale if its `config_revision` or
geometry differs from the current values when the UI applies it. On a geometry
change, the worker discards the external trail and creates a new `TrailCanvas`, as
`apply_external_trail` does today, and keeps engine state. The create and update
snapshots carry the engine key, plain cfg and skin values, and the trail decay.
Each sample command carries the configuration revision, geometry, `params.t`,
`params.dt`, the other current `AnimParams` field values, alpha,
and `fade_in_active`. Time model, matching today's order: the engine samples the pre-increment
`params.t` (sent as `t`), and the row conversion uses the post-increment value
(sent as `render_t = t + dt`). Stateless engines call `next_frame` once at `t`.
Each sample also carries `tick`, an integer counter for the owner generation.
The UI increments it on each `_tick` that reaches the submit step, whether or
not the sample is later superseded. A tick that ends early in
`_update_heat_and_burst` does not increment it. Stateful engines call `next_frame` `n = min(catchup_steps, tick - last_tick)`
times. Call `k` (0 to `n-1`) samples at `t - (n-1-k) * dt`, so the last call
samples `t`, as in the stateless case. The worker keeps the last frame and
discards the remaining debt. `render_t` stays `t + dt`. Example: `t = 10.0`,
`dt = 0.1`, `tick - last_tick = 3`: calls sample 9.8, 9.9, and 10.0; `render_t`
is 10.1. If one `next_frame` call of the catch-up fails, the whole sample
fails and counts as one engine failure. The integer counter avoids floating-point error in `t`. The
worker stores `last_tick` as the `tick` of the previous sample and sets it after
each successful sample. A failed sample leaves `last_tick` unchanged, and so do
configuration updates. The first
sample of an owner has no `last_tick`, so it uses `n = 1`. A sample with
`dt <= 0` or a `tick` that does not increase is a schema violation. The controller rejects it at submit, logs it with a
traceback, and the overlay treats it as a sample that cannot be queued. It is not
an engine failure. Session ID and session generation come from `TranscriptService`
(`services/transcript.py:278` `session_generation`; the session ID is
`TranscriptService.store.session_id`), reached as `app._svc_transcript`. If the service is
absent (as in unit tests), generation is the constant 0, and the session ID is
the empty string. The session ID is also the empty string when
`store.session_id` is None. The controller allocates the anonymous owner ID as a
per-controller monotonic integer at create. Each `_tick` compares the current session generation with the
owner's. On a change the overlay invalidates the owner's slots, releases the
owner, and creates a new owner with a new engine. The new owner generation
restarts `tick` at 1 and has no `last_tick`. C1a adds no OH-C3 hook.

Each engine adapter declares its time model and worker eligibility in one table in
`animation_workers.py`; tests import that table.

Schemas, owned by `animation_workers.py` and imported by tests. Every owner-scoped message has
the envelope `kind`, `owner_id`, `session_id`, `session_generation`,
`owner_generation`, `config_revision`. Stop is process-scoped, contains only
`kind='stop'`, and targets the process through its command queue. The sample
sequence number is `tick`, scoped to `(owner_id, owner_generation)`. Begin and
result messages echo that value unchanged. The worker also sends a begin message when
it starts a sample. It adds the sample sequence number. The controller records
the begin time; C2 reads it for the sample timeout. Create adds the engine key and the plain-value snapshot: the
`DrawbrailleOverlayCfg` fields that engines and `render_frame` read, the resolved
skin colors, `gradient`, `hue_shift_speed`, and the trail decay.
`animation_workers.py` lists the snapshot fields. Update-configuration adds the
same fields as a complete immutable snapshot; all fields are required. The UI sends an update whenever the snapshot differs
from the last one sent.
Sample adds geometry (width, height), `tick`, `render_t`, all `AnimParams` field values
(`anim_engines/_base.py`), alpha, and `fade_in_active`. Release adds nothing to the owner envelope; stop has only its process-scoped
schema above. A result adds a sample sequence number, the sampled width and height,
and either rows or a failure payload. The worker echoes sample geometry in
both success and failure results; the UI rejects old geometry even when the
configuration revision is unchanged. Rows are a tuple of rows; a row is a tuple of runs; a run is the text
and its resolved foreground color as a hex string (the only style `render_frame`
sets today). The failure payload is the exception type name and formatted frame
lines (file name, line number, function) already passed through
`agent.redact.redact_sensitive_text` by the controller. `_redacted_traceback`
(`services/transcript.py:170`) reads the live exception and does not apply to
worker failures. Own worker limits in one frozen `WorkerPolicy` dataclass in `animation_workers.py`,
with the instance `WORKER_POLICY`, like `FRAME_POLICY`. Tests import its values.
Fields and initial values: `process_count` 2, `owner_limit` 64,
`result_bytes_max` 256 KiB (it covers a 200 by 60 cell overlay in the worst case
of one run per cell, about 223 KiB), `result_runs_max` 12,000,
`aggregate_bytes_max` 16 MiB, `catchup_steps` 4, `command_slots` 128, and
`reserved_slots` 65. These are normative initial values; changing one changes
this spec. `WorkerPolicy` owns them. Other numbers in this spec are examples. The test
`test_command_slots_keep_release_always_queueable` checks `reserved_slots ==
owner_limit + 1` on the policy fields. C2 adds `sample_timeout` and `shutdown_deadline`. C1b uses the result
limits. The transport bounds are `command_slots` and `reserved_slots`.
The command queue has 128 normal slots per process. Create, update, and sample
use normal slots. Release and stop use 65 reserved slots per process: one for each
owner of the 64-owner pool ceiling and one for stop. An owner counts toward the 64-owner limit and holds its reserved slot from create
until the worker confirms its release. A create at 64 counted owners is `static`.
Pending releases therefore never exceed 64, and a release always has a slot.
Each owner has one result slot, plus one running result. A pending
update-configuration replaces that owner's earlier pending update only when no
sample or lifecycle command lies between them. Otherwise retain both updates
in their original positions. Replacement keeps the earlier update's position.
If a create cannot be queued, the overlay shows its static state and creates no
owner. Queue order never changes. A sample keeps its queue position. When the UI queues a
newer sample for an owner while an older sample is still queued, it marks the
older one superseded and immediately discards its payload. Only a
queue-position tombstone remains, carrying the superseded marker; tombstones
are bounded by `command_slots` and retain their normal slot until dequeue.
The worker skips the tombstone at dequeue, and the older slot frees then. If a sample or
update cannot be queued, the owner releases and becomes `static` until the next
`_stop_anim`/`_start_anim` pair, which creates a new owner. Neither case counts
as an engine failure. C1b AW-3 owns the rule for a
release after termination.

Bound retained sample payloads to one running sample and one pending
replacement sample per engine, with at most 64 engine owners in total across both processes; each process sizes
its reserved slots to 65. `MotionService` counts channels, not owners (`_budget = 3`, `services/motion.py:42`),
and production has one overlay, so the 64 limit is a worker-side ceiling that tests
reach by calling the controller directly. When the owner limit is reached, show the
existing static representation for additional owners. Keep no waiting future on
the event loop. A replacement sample supersedes the pending sample only, by this dequeue-time skip;
it cannot reorder configuration, release, or lifecycle commands. Example: sample
S1 (revision 3), update U (revision 4), sample S2 (revision 4) run as U then S2.

One `AnimationWorkerController` per application, owned by the app as
`app._animation_workers` and created lazily, holds the processes. The overlay
reaches it through `self.app.animation_workers()`. That app method constructs the
controller object on its first call and starts no process. A process starts only
by the spawn rule above. If the app lacks that method, as in a bare unit test,
the overlay is ineligible; tests that need workers call the method or inject a
fake controller. Use a single controller thread for process I/O. The controller thread writes
only to one lock-guarded mailbox: result slots, byte accounting, and
process-death events. Only `_tick`, `_start_anim`, and `_stop_anim` read the
mailbox, and only they change UI-side state (`_failsafe_disable`,
`_engine_failure_count`, the render cache). A process-death event matters to an overlay only when its owner is bound to that
process; `_tick` step 5 applies it, and C1b owns the result. `_start_anim`
only marks the dead process as unavailable for binding. If every started process
is dead, `_start_anim` creates no owner and the overlay is `static`, with its
subscription and motion registration kept (see the owner states above). A read swaps a slot under the same lock, so it never
reads a torn row tuple. The UI
submits immutable commands without waiting. Bound command transport and result
slots; never send one UI message per computed intermediate frame.

Time models are defined in the Ownership split. Do not replay every missed frame.
Preserve configuration-command order.

### Behavior table

| Condition | Expected |
| --- | --- |
| Engine faster than display | Keep newest useful result only |
| Engine slower than display | Keep last published frame; replace pending sample |
| More than 64 expensive owners | Use static fallback for additional owners |
| Configuration changes | Apply ordered revision before its sample |
| Missed stateful steps | Advance at most four; discard remaining simulation debt |

### Tests (15)

- `test_command_slots_keep_release_always_queueable` — with 128 normal slots full, a release and a stop still queue, and `WORKER_POLICY.reserved_slots` equals `owner_limit + 1`; a create, sample, or update that cannot be queued leaves the overlay `static` with no engine failure counted.
- `test_spawn_failure_moves_owner_to_static_uncounted` — a failed spawn moves the bound owner to `static`, does not re-route it, and adds no engine failure; the second create then binds to process 2, never to the failed slot. C2 amends this test for its crash rules when it lands.
- `test_slow_engine_cannot_block_ui_or_reader` — block worker computation; UI input and A ingress continue.
- `test_many_engines_keep_pool_and_slots_bounded` — 100 owners use at most two processes and the 64-owner limit; the other 36 are `static`, and a `static` overlay still runs heat and burst, so a completion burst hides or fades it; static ticks access no owner, send no commands, and apply no result slot.
- `test_pending_sample_replacement_cannot_reorder_config` — result uses the newest applicable revision; sample S1, update U, sample S2 run as U then S2 with S1 skipped; adjacent pending updates coalesce at the earlier position, but U1 (revision 2), S1 (revision 2), U2 (revision 3) remain ordered and S1 uses revision 2; coalescing adjacent snapshots that change different fields preserves both changes.
- `test_stateful_engine_has_one_mutation_owner` — one worker serializes every state change, and the worker process loads no widget or app module (`sys.modules` check).
- `test_stateful_catchup_cannot_create_frame_storm` — a long stall advances at most `catchup_steps` steps; `last_tick` and the first-sample `n = 1` rules hold; with computation blocked, repeated replacement retains only one running and one pending sample payload per owner, plus bounded tombstones.
- `test_spawn_never_runs_on_ui_thread` — process creation and result I/O occur on the controller thread.
- `test_ineligible_overlay_stays_synchronous` — a carousel, layered, SDF-reachable, or unlisted-key overlay creates no worker owner and keeps B's budget.
- `test_eligibility_redecided_when_config_changes_while_shown` — a live `carousel` or `layer_b` change moves the overlay between synchronous and worker mode in either direction through one stop/start pair; an eligible static overlay with no owner retries creation on a signature change, while a live eligible owner sends an update without a pair.
- `test_ambient_transition_keeps_sampling_cfg_animation_engine` — after `_transition_to_ambient` in worker mode, every sample still uses the `cfg.animation` key, no engine command is sent, and no crossfade is installed.
- `test_no_clock_fallback_uses_same_tick_path` — without a clock, `set_interval` runs the same worker-mode `_tick`.
- `test_motion_gate_denial_creates_no_worker_engine` — a denied `should_animate` returns from `_start_anim`, keeps the static content, and creates no owner.
- `test_tick_step_order_and_session_change_recreate_owner` — step 5 returns when it sets `_failsafe_disable`; a session-generation change invalidates slots, releases the owner, and creates a new owner that restarts `tick` at 1; an old-geometry result is rejected even at the current configuration revision, for both success and failure results.
- `test_worker_failure_payload_is_redacted` — a worker exception carrying a secret reaches the mailbox only after `redact_sensitive_text`.

## Implementation order and rollback

Implement C1a first, then [C1b](2026-10-11-textual-animation-workers-spec-C1b.md),
then C2. C1a ships with every adapter-table flag false, so it changes no runtime
behavior until C1b marks keys eligible. Keep B functional with static decoration
if C1a fails. Roll back the controller, the commands, and the `_tick` changes
together; do not restore expensive synchronous work as an automatic failure
fallback.

## Verification

Run `test_animation_worker_isolation.py`, `test_anim_overlay.py`,
`test_drawbraille_overlay.py`, `test_drawbraille_cleanup.py`,
`test_anim_orchestrator.py`, `test_anim_crossfade_and_sdf_timeout.py`,
`test_animation.py`, and `test_invariants.py`. Do not run `tests/tui/` whole. Use
a real spawn-process smoke test in addition to deterministic controller fakes.
Report unavailable process tests explicitly. The combined run of B's
deterministic load fixture (record in `docs/frame-scheduling-b.md`) is a series
step that C2 owns. It does not gate C1a.

Before implementation, confirm approval of this spec; C1b and C2 need their own
approval. Update TUI development skills and memory mirrors after verified
behavior changes, then mark IMPLEMENTED.

## Fresh-agent handover

Use [the implementation handover](2026-10-10-textual-pipeline-handover.md) to
resume work. Update its current state and append a checkpoint after every step
or milestone, including verification, failure, approval, and rollback. Update
the handover before ending a turn or transferring work. Spec requirements remain
owned by this file; the handover records execution state and evidence only.

## Implementation record

C1a is implemented on `feat/textual-migration`. All real adapter flags remain
false. C1b owns prepared visual publication and engine failure accounting; C2
owns deadline and recovery behavior. Both remain DRAFT and outside this task.

Portable evidence: `hermes-agent/docs/animation-workers-c1a.md` and its linked
JSON record. Logs: `~/.hermes/c1a-verification/`. Baseline: 519 passed, 2 failed,
0 skipped. Verification: 536 passed, 26 failed, 0 skipped. All 15 C1a tests pass
individually after corrections, including real spawn-process tests. Three
corrected invariant tests pass. Twelve extra app failures reproduce on unchanged
code. The two baseline failures remain. No third combined run occurs.

Acceptance stays partial because the selected combined pass is not green.
Live CPU and latency remain unmeasured; the combined load fixture belongs to C2.
The whole TUI suite and npm checks are skipped under the project workflow.
TUI skill notes and memory mirrors are updated. No new dependency is added.

C1a commit: `6fe1a5a7810b9f3d8ad2c06a24246f4701c5f835`. Pushed to `private/feat/textual-migration` at 2026-10-11T07:08:51Z.


## Result-limit amendment review — 2026-10-11

The previous implementation remains complete at its recorded revision. This
amendment is not implemented or approved. The header describes the amended
spec. Acceptance remains partial. The approved initial policy values above
remain in production until an amendment is approved and implemented.

### Proposed limits and approval blocker (HIGH)

The candidate replaces only `result_bytes_max` with 8 KiB and
`result_runs_max` with 200. All other policy fields retain their values.
`WorkerPolicy` remains the production owner. These candidate values are not
permission to enable an adapter.

Problem: this spec's policy paragraph, lines 337–338 before this amendment,
requires coverage of a 200 by 60 cell overlay. The candidate cannot cover that
geometry. `drawbraille_renderer.py:163–200` emits one run per nonempty row for
single-color and vertical-gradient output. Multi-color output can emit one run
per cell. `animation_workers.py:645–680` owns validation and logical charging.
The charge is UTF-8 text bytes plus 16 bytes per run. For fully occupied braille
rows, the existing 200 by 60 cell example has these charges:

| Color mode | Runs | Logical bytes | Candidate result |
| --- | ---: | ---: | --- |
| Single color or vertical gradient | 60 | 36,960 | Exceeds byte limit |
| Multi-color with distinct adjacent colors | 12,000 | 228,000 | Exceeds both limits |

`drawbraille_overlay.py:1382–1411` derives pixel geometry from terminal cells
and supports fill layout. The existing limit does not itself guarantee every
terminal size. The candidate narrows the documented coverage substantially.
Oversized output already fails validation under C1b. Repeated current failures
can disable an overlay; lowering limits is therefore a behavior change.

Exact fix required before approval: record actual frame charges for each real
adapter across every supported overlay layout and color mode. Include the
existing 200 by 60 cell case, fill and rail layouts, terminal resize, hue shift,
and fade alpha. Record terminal cell geometry separately from engine pixel
geometry. Record maximum runs and logical bytes, engine key, configuration,
and the sampled ticks. Use the production resolver and charge definition.

If any required frame exceeds the candidate, reject the global candidate.
Select revised limits, or obtain explicit approval for a narrower supported
geometry/color contract in a separate amendment. Do not silently truncate rows,
quantize colors, skip engines, or restore expensive synchronous computation.
Representative samples must not be described as a proof for all frames.

Named acceptance test: `test_result_limits_preserve_required_overlay_coverage`
must validate resolved frames for the approved adapter/layout/color matrix.
Every required frame must fit both approved limits and preserve synchronous
text and foreground output. A failing matrix case blocks approval and adapter
enablement. This test is specified here; no test is written in this review.

This HIGH issue remains open. No overlay restriction is approved by this
review. Motion policy continues to follow `docs/motion-concept.md` M-1, M-2,
and M-3; this amendment changes no motion gate or frame owner.

### Exact-limit conversion evidence (MEDIUM, specification fixed)

Problem: `docs/animation-workers-c1b.md:78–83` records a diagnostic with
4,400 logical bytes. The diagnostic does not reach the candidate byte limit.
Its timing cannot establish acceptance at the candidate maximum.

Exact fix: regenerate C1b's mounted benchmark fixture from the approved policy
and assert equality with both result limits before timing. For this candidate,
a valid fixture has 20 rows of 10 runs. Use nine braille characters in the first
64 runs and eight in the remaining runs. The 1,664 braille characters and run
charges reach both candidate limits. Use sampled engine geometry 180 by 80
pixels, corresponding to a 90 by 20 cell canvas. Alternate valid foreground
colors between adjacent runs and successive frames so equality cannot bypass
conversion. Fixture counts are derived examples, not new policy definitions.

Named test: `test_maximum_fixture_reaches_both_result_limits` must assert both
policy equalities and successful production validation. Retain C1b's mounted
apply-step benchmark procedure: 30 warm-ups, 200 measurements, nearest-rank p95,
and the existing threshold derived from `FRAME_POLICY`. Measure equality,
Rich construction, and Static update together. Record policy, geometry,
versions, timing samples, and suspension behavior. Timing is not a unit-test
assertion. Exact-limit timing remains unmeasured in this review.

### Implementation order and review result

Resolve the HIGH coverage issue first. Approve the resulting limit amendment
only after the required coverage evidence supports its contract. Then implement
policy and fixture changes together, run their named tests and the targeted
owner checks, and repeat C1b's mounted conversion acceptance. Keep real adapters
disabled until their coverage and conversion gates pass. Live CPU and latency
remain separate unmeasured acceptance items. C2 remains outside this amendment.

This single review finds one unresolved HIGH issue. The MEDIUM fixture issue
has a precise specification fix, but its acceptance evidence is still absent.
The review does not approve the candidate or start an implementation.

Tests, benchmarks, handover writes, skill updates, and memory writes are
skipped because this task edits the spec only. Existing code and recorded
benchmark evidence establish the review findings. The spec records the new
review facts, so a separate memory entry would duplicate the spec.


## Measured overlay coverage and conversion — 2026-10-11

The 8 KiB/200-run candidate fails required overlay coverage. Keep this spec
DRAFT and keep all real adapters disabled. Exact-candidate timing now has
evidence; live CPU and input latency remain unmeasured. No policy change or
narrower geometry contract is approved.

### Measurement method and limits

Measurements use revision `946c6d9d96e`, Python 3.11.13, Textual
8.2.8, and Rich 14.3.3. The boundary record time is
`2026-10-11T07:53:14Z`. Commands run through `PYTHONPATH=. venv/bin/python -`.
The measurement code exists only in command input. No production or test file
changes. Injected eligible adapter copies exist only inside diagnostic
processes; the production adapter table retains 28 false flags.

The layout probe calls production `DrawbrailleOverlay._apply_layout` with
terminal sizes 80 × 24, 120 × 40, 200 × 60, and 240 × 80 cells. The probe covers
small, medium, large, and fill sizes; both orientations; both border states;
both nameplate states; rail widths 12 and 14; and all twelve named positions,
including custom and both rails. Output-panel rail padding is disabled because
padding changes no engine geometry. The 3,072 combinations resolve to 90 unique
pixel-geometry/orientation pairs. Fixed horizontal sizes are 30 × 8, 50 × 14,
and 70 × 20 cells. Fixed vertical sizes are 10 × 16, 12 × 22, and 16 × 30 cells.
These are observed values from the production layout owner, not new limits.

Every real adapter factory samples each geometry with trail decay 0 and 0.8.
The random seed is 20261011. Heat is 1; other engine parameters keep
`AnimParams` defaults. Ticks are 1, 2, 3, 4, 8, 16, 32, and 64, with
`dt = 1/15`, `t = (tick - 1)/15`, and `render_t = t + dt`.
`WorkerEngine.sample` owns skipped-tick catch-up and external trails.
Each geometry/trail sequence starts a fresh engine.

Ten color configurations use production `resolve_frame_rows`: single color;
vertical gradient; single color with hue shift; gradient with hue shift and
ambient alpha 0.35; one-stop multicolor; two-stop multicolor; three-stop
multicolor; three-stop fade-out at alpha 0.35; three-stop fade-in at alpha 0.5;
and three-stop fade-in at alpha 0. Hue shift is 0.3 except the first two
configurations, which use 0. Base colors are `#00d7ff` and `#8800ff`.
Three-stop colors are `#ff0000`, `#00ff00`, and `#0000ff`.
Multicolor takes precedence over the gradient flag, as the resolver defines.

The main matrix resolves 403,200 frames. Logical charges come from production
`validate_result`, with diagnostic-only byte and run ceilings raised to
`2**30` so oversized samples remain measurable. Schema, glyph, foreground,
and geometry checks stay active. Original policy values remain unchanged.
The main matrix reports no validation errors. Its final summary formatter
fails after sampling with a duplicate `mode` keyword. Printed per-engine
maxima survive; detailed main-matrix records do not. A separate successful
boundary rerun records four geometries per engine: 200 × 60, 240 × 80,
70 × 20, and 12 × 58 cells. The rerun resolves 35,840 frames with the same
parameters. The tables below combine preserved main maxima with boundary
records. Representative samples do not prove every configuration or frame.

### Measured payloads

The documented 200 × 60-cell canvas uses 400 × 240 engine pixels.
The largest sampled frame at that geometry has 226,412 bytes and 12,000 runs.
The 240 × 80-cell canvas uses 480 × 320 pixels; its sampled maximum has
362,198 bytes and 19,200 runs. Both maxima come from horizontal `plasma`,
trail decay 0.8, tick 64. The first uses two-stop multicolor; the second uses
three-stop multicolor. The sampled fixed large canvas reaches 26,458 bytes
and 1,400 runs. The sampled 12 × 58-cell rail reaches 13,160 bytes and 696 runs.
Those two cases also come from horizontal `plasma`, trail 0.8, tick 64,
with two-stop multicolor. Even fixed large and rail output reject the candidate.

The next table records independent maxima for bytes and runs. A maximum byte
count and a maximum run count need not occur in the same frame.

| Engine | 200 × 60 bytes | 200 × 60 runs | Main-matrix bytes | Main-matrix runs |
| --- | ---: | ---: | ---: | ---: |
| `dna` | 213,088 | 12,000 | 338,310 | 19,200 |
| `rotating` | 182,164 | 10,266 | 287,642 | 16,324 |
| `double_helix` | 151,796 | 8,460 | 247,468 | 13,760 |
| `double_helix_lit` | 151,804 | 8,460 | 247,474 | 13,760 |
| `triple_helix` | 157,494 | 8,820 | 256,382 | 14,400 |
| `classic` | 213,140 | 12,000 | 337,968 | 19,200 |
| `morph` | 206,920 | 11,800 | 330,160 | 18,960 |
| `vortex` | 123,289 | 7,155 | 204,782 | 11,940 |
| `wave` | 223,672 | 12,000 | 354,730 | 19,200 |
| `thick` | 210,840 | 12,000 | 335,120 | 19,200 |
| `kaleidoscope` | 117,204 | 6,732 | 191,600 | 11,078 |
| `neural_pulse` | 176,028 | 10,260 | 281,046 | 16,416 |
| `flock_swarm` | 202,304 | 11,880 | 323,920 | 19,040 |
| `conway_life` | 59,366 | 3,488 | 92,176 | 5,418 |
| `strange_attractor` | 77,605 | 4,563 | 123,796 | 7,280 |
| `hyperspace` | 207,992 | 12,000 | 330,914 | 19,200 |
| `perlin_flow` | 218,568 | 12,000 | 349,476 | 19,200 |
| `fluid_field` | 204,588 | 12,000 | 326,988 | 19,200 |
| `lissajous_weave` | 206,126 | 11,078 | 326,699 | 17,633 |
| `aurora_ribbon` | 197,694 | 11,000 | 308,288 | 17,280 |
| `mandala_bloom` | 128,484 | 7,360 | 215,672 | 12,400 |
| `rope_braid` | 176,722 | 9,800 | 278,818 | 15,600 |
| `wave_function` | 212,038 | 12,000 | 339,118 | 19,200 |
| `wireframe_cube` | 135,074 | 7,680 | 224,260 | 12,800 |
| `sierpinski` | 206,768 | 12,000 | 328,232 | 19,120 |
| `plasma` | 226,412 | 12,000 | 362,198 | 19,200 |
| `torus_3d` | 101,508 | 5,822 | 165,004 | 9,450 |
| `matrix_rain` | 204,544 | 12,000 | 327,050 | 19,200 |

The boundary rerun reproduces every main-matrix byte and run maximum. The
following cases identify the configuration and tick for each maximum.

<details>
<summary>Per-engine maximum cases</summary>

```json
[{"engine":"dna","byte_cells":[240,80],"byte_case":{"bytes":338310,"runs":19200,"vertical":true,"trail":0.8,"tick":16,"mode":"multi-three"},"run_cells":[240,80],"run_case":{"bytes":329614,"runs":19200,"vertical":false,"trail":0,"tick":1,"mode":"multi-three"}},{"engine":"rotating","byte_cells":[240,80],"byte_case":{"bytes":287642,"runs":16324,"vertical":false,"trail":0.8,"tick":64,"mode":"multi-two"},"run_cells":[240,80],"run_case":{"bytes":279902,"runs":16324,"vertical":false,"trail":0,"tick":1,"mode":"multi-two"}},{"engine":"double_helix","byte_cells":[240,80],"byte_case":{"bytes":247468,"runs":13760,"vertical":false,"trail":0.8,"tick":64,"mode":"multi-two"},"run_cells":[240,80],"run_case":{"bytes":241800,"runs":13760,"vertical":false,"trail":0,"tick":16,"mode":"multi-three"}},{"engine":"double_helix_lit","byte_cells":[240,80],"byte_case":{"bytes":247474,"runs":13760,"vertical":false,"trail":0.8,"tick":64,"mode":"multi-two"},"run_cells":[240,80],"run_case":{"bytes":241806,"runs":13760,"vertical":false,"trail":0,"tick":16,"mode":"multi-three"}},{"engine":"triple_helix","byte_cells":[240,80],"byte_case":{"bytes":256382,"runs":14400,"vertical":false,"trail":0.8,"tick":64,"mode":"multi-two"},"run_cells":[240,80],"run_case":{"bytes":248892,"runs":14400,"vertical":false,"trail":0,"tick":64,"mode":"multi-two"}},{"engine":"classic","byte_cells":[240,80],"byte_case":{"bytes":337968,"runs":19200,"vertical":false,"trail":0.8,"tick":32,"mode":"multi-three-fade-in"},"run_cells":[240,80],"run_case":{"bytes":328950,"runs":19200,"vertical":false,"trail":0,"tick":1,"mode":"multi-three"}},{"engine":"morph","byte_cells":[240,80],"byte_case":{"bytes":330160,"runs":18960,"vertical":false,"trail":0.8,"tick":16,"mode":"multi-three"},"run_cells":[240,80],"run_case":{"bytes":324032,"runs":18960,"vertical":false,"trail":0,"tick":16,"mode":"multi-three"}},{"engine":"vortex","byte_cells":[240,80],"byte_case":{"bytes":204782,"runs":11940,"vertical":false,"trail":0.8,"tick":64,"mode":"multi-two"},"run_cells":[240,80],"run_case":{"bytes":204724,"runs":11940,"vertical":false,"trail":0.8,"tick":32,"mode":"multi-two"}},{"engine":"wave","byte_cells":[240,80],"byte_case":{"bytes":354730,"runs":19200,"vertical":false,"trail":0.8,"tick":32,"mode":"multi-three-fade-in"},"run_cells":[240,80],"run_case":{"bytes":334700,"runs":19200,"vertical":false,"trail":0,"tick":1,"mode":"multi-three"}},{"engine":"thick","byte_cells":[240,80],"byte_case":{"bytes":335120,"runs":19200,"vertical":false,"trail":0.8,"tick":16,"mode":"multi-three"},"run_cells":[240,80],"run_case":{"bytes":328168,"runs":19200,"vertical":false,"trail":0,"tick":1,"mode":"multi-three"}},{"engine":"kaleidoscope","byte_cells":[240,80],"byte_case":{"bytes":191600,"runs":11078,"vertical":false,"trail":0.8,"tick":32,"mode":"multi-two"},"run_cells":[240,80],"run_case":{"bytes":189192,"runs":11078,"vertical":false,"trail":0,"tick":8,"mode":"multi-two"}},{"engine":"neural_pulse","byte_cells":[240,80],"byte_case":{"bytes":281046,"runs":16416,"vertical":false,"trail":0.8,"tick":8,"mode":"multi-two"},"run_cells":[240,80],"run_case":{"bytes":281040,"runs":16416,"vertical":false,"trail":0,"tick":1,"mode":"multi-two"}},{"engine":"flock_swarm","byte_cells":[240,80],"byte_case":{"bytes":323920,"runs":19040,"vertical":false,"trail":0.8,"tick":4,"mode":"multi-three"},"run_cells":[240,80],"run_case":{"bytes":323800,"runs":19040,"vertical":false,"trail":0,"tick":1,"mode":"multi-three"}},{"engine":"conway_life","byte_cells":[240,80],"byte_case":{"bytes":92176,"runs":5418,"vertical":false,"trail":0.8,"tick":64,"mode":"multi-two"},"run_cells":[240,80],"run_case":{"bytes":92154,"runs":5418,"vertical":false,"trail":0,"tick":64,"mode":"multi-two"}},{"engine":"strange_attractor","byte_cells":[240,80],"byte_case":{"bytes":123796,"runs":7280,"vertical":false,"trail":0.8,"tick":32,"mode":"multi-two"},"run_cells":[240,80],"run_case":{"bytes":123770,"runs":7280,"vertical":false,"trail":0,"tick":4,"mode":"multi-two"}},{"engine":"hyperspace","byte_cells":[240,80],"byte_case":{"bytes":330914,"runs":19200,"vertical":false,"trail":0.8,"tick":16,"mode":"multi-three"},"run_cells":[240,80],"run_case":{"bytes":330914,"runs":19200,"vertical":false,"trail":0.8,"tick":16,"mode":"multi-three"}},{"engine":"perlin_flow","byte_cells":[240,80],"byte_case":{"bytes":349476,"runs":19200,"vertical":false,"trail":0,"tick":64,"mode":"multi-three"},"run_cells":[240,80],"run_case":{"bytes":329844,"runs":19200,"vertical":false,"trail":0,"tick":16,"mode":"multi-three"}},{"engine":"fluid_field","byte_cells":[240,80],"byte_case":{"bytes":326988,"runs":19200,"vertical":false,"trail":0.8,"tick":16,"mode":"multi-three"},"run_cells":[240,80],"run_case":{"bytes":326866,"runs":19200,"vertical":false,"trail":0.8,"tick":4,"mode":"multi-three"}},{"engine":"lissajous_weave","byte_cells":[240,80],"byte_case":{"bytes":326699,"runs":17633,"vertical":false,"trail":0.8,"tick":64,"mode":"multi-three-fade-in"},"run_cells":[240,80],"run_case":{"bytes":312239,"runs":17633,"vertical":false,"trail":0,"tick":1,"mode":"multi-three"}},{"engine":"aurora_ribbon","byte_cells":[240,80],"byte_case":{"bytes":308288,"runs":17280,"vertical":false,"trail":0.8,"tick":64,"mode":"multi-three"},"run_cells":[240,80],"run_case":{"bytes":299590,"runs":17280,"vertical":false,"trail":0,"tick":1,"mode":"multi-three"}},{"engine":"mandala_bloom","byte_cells":[240,80],"byte_case":{"bytes":215672,"runs":12400,"vertical":false,"trail":0.8,"tick":64,"mode":"multi-two"},"run_cells":[240,80],"run_case":{"bytes":212264,"runs":12400,"vertical":false,"trail":0,"tick":64,"mode":"multi-two"}},{"engine":"rope_braid","byte_cells":[240,80],"byte_case":{"bytes":278818,"runs":15600,"vertical":false,"trail":0.8,"tick":32,"mode":"multi-three-fade-in"},"run_cells":[240,80],"run_case":{"bytes":269642,"runs":15600,"vertical":false,"trail":0,"tick":1,"mode":"multi-three"}},{"engine":"wave_function","byte_cells":[240,80],"byte_case":{"bytes":339118,"runs":19200,"vertical":false,"trail":0.8,"tick":64,"mode":"multi-three"},"run_cells":[240,80],"run_case":{"bytes":332688,"runs":19200,"vertical":false,"trail":0,"tick":1,"mode":"multi-three"}},{"engine":"wireframe_cube","byte_cells":[240,80],"byte_case":{"bytes":224260,"runs":12800,"vertical":false,"trail":0.8,"tick":16,"mode":"multi-two"},"run_cells":[240,80],"run_case":{"bytes":224260,"runs":12800,"vertical":false,"trail":0.8,"tick":16,"mode":"multi-two"}},{"engine":"sierpinski","byte_cells":[240,80],"byte_case":{"bytes":328232,"runs":19120,"vertical":false,"trail":0,"tick":16,"mode":"multi-three"},"run_cells":[240,80],"run_case":{"bytes":326286,"runs":19120,"vertical":false,"trail":0,"tick":1,"mode":"multi-three"}},{"engine":"plasma","byte_cells":[240,80],"byte_case":{"bytes":362198,"runs":19200,"vertical":false,"trail":0.8,"tick":64,"mode":"multi-three"},"run_cells":[240,80],"run_case":{"bytes":335306,"runs":19200,"vertical":false,"trail":0,"tick":16,"mode":"multi-three"}},{"engine":"torus_3d","byte_cells":[240,80],"byte_case":{"bytes":165004,"runs":9450,"vertical":false,"trail":0.8,"tick":16,"mode":"multi-two"},"run_cells":[240,80],"run_case":{"bytes":164998,"runs":9450,"vertical":false,"trail":0.8,"tick":8,"mode":"multi-two"}},{"engine":"matrix_rain","byte_cells":[240,80],"byte_case":{"bytes":327050,"runs":19200,"vertical":false,"trail":0,"tick":32,"mode":"multi-three-fade-in"},"run_cells":[240,80],"run_case":{"bytes":327050,"runs":19200,"vertical":false,"trail":0,"tick":32,"mode":"multi-three-fade-in"}}]
```

</details>

For the documented 200 × 60 geometry, the analytical dense-braille bound stays
228,000 bytes and 12,000 runs. The current 256 KiB/12,000-run policy covers that
bound. Reject the 8 KiB/200-run global candidate. Retain the current policy
until a separate approved amendment changes publication behavior or coverage.
Retaining the current policy does not establish coverage for larger fill
layouts. A 240 × 80 dense-braille bound is 364,800 bytes and 19,200 runs;
that bound exceeds both current limits. No finite pair covers unbounded fill
geometry. Do not select limits from sampled maxima alone.

### Resize failure blocks adapter acceptance

Retained engines sample a fill resize sequence of 80 × 24 → 200 × 60 →
120 × 40 → 240 × 80 → 80 × 24 cells. The sequence keeps each engine instance,
uses consecutive ticks 1–5, trail decay 0.8, heat 1, and three-stop multicolor.
All 28 engines run this sequence. Twenty-seven pass production geometry
validation. At tick 5, `perlin_flow` returns 80 rows and a maximum row width
of 202 characters for a new 160 × 96-pixel sample. Production validation raises
`ValueError: animation row exceeds sample width`. The new canvas represents
80 × 24 cells, so retained output also exceeds the intended cell geometry.

Cause: `anim_engines/_flow.py:91–94` replaces `PerlinFlowEngine._trail` only
when the trail is absent or decay changes. The engine retains the old canvas
through a geometry change. Increasing byte or run limits cannot fix stale
geometry. C1b adapter acceptance must remain blocked for this engine.
A separate fix must recreate the engine-owned trail when pixel geometry
changes while preserving the engine instance. No clipping or engine restart
is authorized by this measurement task. Planned test
`test_perlin_flow_resize_discards_old_canvas_extent` must retain engine
identity across this sequence and assert each resolved frame fits the new
cell width and height. No test is written here.

### Mounted conversion diagnostics

Timing runs after coverage computation finishes. The existing mounted harness
in `scripts/benchmark_animation_publication.py` receives runtime fixture,
widget-size, and `AnimParams` overrides. Each mounted widget uses the cell
geometry in the table; engine geometry is cell width × 2 and cell height × 4.
Fixtures alternate valid foreground colors between frames. Multicolor fixtures
also alternate foreground colors between adjacent runs. Production validation
checks each fixture before timing. The candidate asserts equality with both
candidate ceilings. A failed schema preflight uses `render_t = 0`; the corrected
preflight uses `render_t = params.dt` before any timing begins.

Each case has 30 warm-ups and 200 measured applications. Nearest-rank p95 is
sorted measurement 190. Timings cover the whole worker `_tick` apply step,
including equality, Rich construction, and Static update. The threshold is
half of `FRAME_POLICY.decoration_seconds`, currently 2 ms. Worker computation,
delivery waits, and subsequent terminal painting are outside timing.
The harness records 4 ms decoration overruns but calls `_tick` directly to
keep measuring. Normal B suspension is not re-tested. An ordinary B subscriber
suspends after its first such overrun, under the existing contract.

The exact candidate fixture uses the previously specified 20 rows × 10 runs,
with nine braille characters in the first 64 runs and eight in the others.
The required single-color fixture uses 60 runs of 200 braille characters.
The required multicolor fixture uses 60 rows × 200 one-character runs.
The required fixtures reach their geometric bounds; they do not reach the
current 256 KiB byte ceiling. Earlier C1b exact-policy evidence remains valid.

| Fixture | Cells | Logical bytes | Runs | p95 ms | Maximum ms | 4 ms overruns / 230 | 2 ms timing gate |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| candidate-exact | 90 × 20 | 8,192 | 200 | 0.505230 | 0.717702 | 0 | Pass |
| required-single | 200 × 60 | 36,960 | 60 | 0.656061 | 1.016241 | 0 | Pass |
| required-multicolor | 200 × 60 | 228,000 | 12,000 | 36.857356 | 57.638307 | 230 | Fail |

Timing host: Intel(R) Core(TM) i7-14700K;
`Linux-6.8.0-146-generic-x86_64-with-glibc2.39`. Versions match the coverage record.
The raw timing samples and measurement times follow. Values are nanoseconds.

<details>
<summary>Mounted timing evidence</summary>

```json
[{"case":"candidate-exact","recorded_at":"2026-10-11T07:53:53Z","elapsed_ns":[498190,505230,506295,498325,497740,495780,487213,500347,506919,496995,501063,491265,493328,503742,500027,499340,498120,498743,493232,495236,493161,493141,498362,496092,486000,500672,502367,491727,498986,497581,493761,500153,500134,496038,502294,503805,490452,497487,496013,492666,496846,498184,487610,509881,496217,498982,492072,557387,505752,494043,497449,504180,493966,491230,497536,495205,492078,492139,491408,496318,495546,496133,488769,490368,495807,488728,492060,491789,501909,486619,490119,501318,490806,496791,493843,491054,488668,488861,491827,478309,489991,490821,498198,494999,494968,502418,497937,478777,500103,497474,493393,486527,497847,491647,498012,496080,512559,501015,496782,493573,499625,486928,499001,717702,519941,490850,493937,490694,492203,497206,501426,497564,493571,495288,489682,495578,495975,494757,488935,494966,498784,490143,492186,487044,482641,493837,484139,497680,497049,490026,499789,502989,498376,494182,492475,490616,487771,497440,498087,498598,501432,483183,492061,496965,487387,491698,489760,491979,488565,503462,486841,497158,495597,488954,493736,496340,492183,502618,492270,490853,503710,558763,497637,497342,502249,490222,487787,492544,493165,494554,495804,494932,491932,491885,509617,498109,491440,489094,491406,500116,493634,501617,490666,495316,495407,501574,494871,499664,497167,493149,494734,486354,497125,494354,496184,496582,495654,495678,493569,494682]},{"case":"required-single","recorded_at":"2026-10-11T07:53:53Z","elapsed_ns":[634113,633655,625157,640884,642312,637338,633889,631788,645550,625102,626291,637229,632758,644589,638713,639047,629262,627287,628096,624951,634966,636054,638618,636389,630156,634112,627847,642714,629752,634335,657469,639817,634887,630780,635317,633015,633186,633047,632204,630085,623600,632335,635914,639053,633035,632255,645497,648511,627329,632616,633100,632839,629533,639401,632893,639918,635184,633193,640811,628531,631327,638423,634860,633340,631550,634906,626663,628707,626717,640135,626589,636536,628578,662616,627688,629173,664660,625087,629674,634338,637546,627121,636459,632482,635786,631929,638487,636240,632778,682404,636490,644255,629804,634106,639503,633370,622358,631179,632217,640480,630527,630447,633863,638436,634012,630632,651559,650263,641654,642654,632225,629722,631888,632220,630639,638072,635765,643940,629602,641235,632277,639723,631803,634449,642815,669788,624259,628647,667018,635285,632056,643913,629684,651838,632823,636993,632632,623667,632900,635623,631980,640766,635093,637107,632162,648387,642793,642658,631985,641060,633076,656061,641602,626195,628168,649962,632027,631407,638363,658746,639837,631619,651105,670186,633874,630770,638099,641133,631933,639003,645620,636677,632437,642318,652288,638943,635714,640796,646988,641887,631145,625861,632000,636969,638234,636062,637053,648560,648285,647146,633018,640191,626256,640628,645461,627665,638562,1016241,662400,641400]},{"case":"required-multicolor","recorded_at":"2026-10-11T07:54:01Z","elapsed_ns":[35662358,24877185,24515218,35212739,24753770,36030558,24927382,24626068,35383515,24751473,24834985,35411319,24651715,35687681,24814835,24675802,35648243,24438429,36789412,24766615,24769266,35920924,24642954,24542488,35539247,24637425,35935253,24616987,24757752,36413132,24621114,36403150,24573072,25025252,35380594,24389253,24785190,35365214,24818260,36123280,24619465,24605956,36333914,24846943,36357554,24747611,24645779,35996850,24494278,24787010,35455525,24549406,36580617,24673010,24717896,34508831,25239601,36452089,24615740,24519622,39357766,28598716,28102404,39279535,27693016,40049095,27720159,57638307,40072922,24373618,36996220,24944415,24963596,35889482,24555430,24837032,36291382,24635268,36836929,24883909,24708275,35325710,24645313,24631388,35788535,24669525,35720052,24668092,24799796,35094772,24488832,36812688,24780772,25089273,35927933,24524764,24961141,35626894,25011528,36016934,24631905,24715723,36163420,24507704,36693106,24554091,24680653,36260131,24560777,24796628,35444140,24898925,35574742,24489983,24590313,36106207,24912642,36791611,24305151,24698930,35810961,24736902,24594238,35726788,24992983,36931604,24569877,24814910,35007026,24474607,36983992,24665678,24584842,35693836,25045803,24576853,35183213,24702348,36496995,24792722,24797603,35483260,24984343,25220381,35689186,24863051,36319752,24541667,25083719,36266776,24886075,36947240,24581566,25040858,35791956,24506821,24640594,36111097,24681744,35956171,24686005,24934051,35739958,24640938,36857356,24812686,24864276,36073022,24808505,24847608,35184494,24897249,35807138,24483577,24578497,35910806,24918806,36195021,24551468,24877865,36068635,24820378,24617307,35644931,24817965,36366036,24582709,24826535,35548323,25010343,37073127,24545798,24506878,35569521,24779668,24638369,35470053,24561615,35828023,24661854]}]
```

</details>

### Decision and remaining work

Coverage rejects the 8 KiB/200-run candidate despite its passing timing result.
The required dense multicolor geometry fails 2 ms conversion acceptance.
Payload coverage remains HIGH and unresolved: no replacement limit contract
passes both coverage and conversion. The resize diagnostic also blocks C1b's
per-key acceptance. No adapter is enabled and no limit is changed.

The next amendment must make required publication fit the decoration budget,
or obtain explicit approval for a narrower geometry/color contract. Include
larger fill behavior explicitly. Then run coverage equivalence, the exact-policy
benchmark, and the live CPU/input-latency checks. Live performance, arbitrary
engine settings, all possible colors, and all future frames remain unverified.
Motion gating remains owned by `docs/motion-concept.md` M-1, M-2, and M-3.
Its engine-count note says 33; the current production adapter registry has 28.
This task follows the executable registry and leaves that document unchanged.

Tests, production changes, commits, skill updates, and memory writes are
skipped under the spec-only scope. Benchmark diagnostics run; the earlier
review's benchmark skip does not describe this measurement task. Evidence
belongs in this spec, so memory writes would duplicate the recorded facts.


## Publication cost and larger-fill revision — 2026-10-11

This revision defines requirements for a separate C1b amendment. Its review
covers requirement completeness, not replacement limits or implementation.
C1b remains the owner of publication and memory limits. Earlier amendment
review results, DRAFT instructions, and approval order are historical records;
this section owns the current requirements-review status and gate order.
The original normative policy remains unchanged. Unresolved representation,
fill-domain decisions, and runtime evidence block the separate amendment,
not approval of these follow-up requirements.

### Publication cost contract

Problem: the required dense 200 × 60 fixture takes 36.857356 ms p95 in the
mounted apply step recorded above. Reducing the payload to the rejected
candidate excludes required output. Increasing limits alone cannot reduce
publication cost.

Exact fix: revise C1b's publication design before selecting replacement limits.
The design must name the process and thread that perform validation, equality
comparison, foreground preparation, Rich construction, and Static update.
Evaluate worker-side preparation first. Any prepared representation must retain
exact text and foreground output and define its serialization, validation, and
memory charge. Keep Textual widget mutation on the UI thread. Do not assume
that moving preparation also removes delivery, comparison, or update costs.

Measure the complete mounted UI apply step for the revised design, including
result receipt and decoding when those occur on the UI thread. Include
validation, equality, remaining preparation, and Static update. Report worker
preparation and delivery separately. The C1b design must define each interval
for worker preparation, serialization, transport/controller receipt and
validation, UI decoding, and mounted application. Name each interval's start
event, end event, process, thread, and included work. State which intervals
overlap; do not sum overlapping durations. Use local monotonic durations.
Do not subtract timestamps from different processes without a defined clock
relationship. Record subsequent terminal painting in the live acceptance run;
the apply benchmark does not measure painting.

Every required fixture must pass C1b's existing p95 threshold derived from
`FRAME_POLICY`. Keep the 30 warm-ups, 200 measurements, nearest-rank p95,
and alternating-frame procedure defined above. Also run the ordinary
`AnimationClock` subscriber path with suspension enabled for 30 warm-ups and
200 measured applications. Keep one subscription and owner generation; do not
restart either to complete the run. Alternate frames as in the mounted
benchmark. Record completed application counts and suspension counts.
If suspension prevents completion, ordinary-subscriber acceptance fails,
even when the direct diagnostic p95 passes. A passing ordinary run completes
all applications without suspension and passes the same p95 threshold.
A direct `_tick` diagnostic cannot establish ordinary subscriber acceptance.

Named test: `test_prepared_publication_preserves_required_foregrounds` must
compare the revised result with synchronous text and foreground output for
each required coverage case. Named test:
`test_publication_budget_uses_ordinary_decoration_subscription` must verify
that publication uses the existing decoration subscription and overrun policy.
Use a fake monotonic clock to force one callback over the full decoration
budget. Assert that B suspends the subscription, later ticks do not apply
frames, and the ordinary-run acceptance check reports incomplete applications
and failure. Keep elapsed-time thresholds out of unit tests. Timing remains
benchmark evidence. No test or publication code is written by this revision.

### Larger-fill coverage contract

Problem: the 240 × 80 measured fill case exceeds both current result limits.
The recorded analytical bound is a geometry bound, not a global terminal-size
bound. Neither sampled maxima nor the passing 200 × 60 byte bound establishes
larger-fill acceptance.

The next amendment must include 240 × 80 cells as a required larger-fill case,
in addition to the existing 200 × 60 case. This requirement is a minimum
coverage gate, not approval of a maximum supported terminal size. The
amendment must state the supported fill domain before limits can be approved.
If the domain remains unbounded, the amendment must define geometry-dependent
charging and bounded storage. If the domain has a maximum, obtain explicit
approval for that restriction and define behavior above the maximum. Silent
clipping, color reduction, adapter exclusion, or synchronous fallback cannot
satisfy coverage.

Use the following matrix for coverage and mounted publication acceptance.
Geometry values cite the measurements above; they are fixture inputs, not
additional production policy definitions.

| Case | Required coverage | Expected assertion |
| --- | --- | --- |
| Existing dense overlay | 200 × 60 cells; single color, vertical gradient, and distinct-adjacent multicolor | Preserve exact text and foreground output; fit the proposed charge contract; pass publication timing |
| Larger dense fill | 240 × 80 cells; the same three color modes | Preserve exact output through the analytical dense bound; fit the proposed charge contract; pass publication timing |
| Real engine matrix | All production adapter keys; fill and rail; both orientations; hue shift, fade alpha, and trail configurations from the measured matrix | Match synchronous output at each recorded tick; validate geometry and charges |
| Retained-engine resize | The five-geometry sequence in the resize diagnostic above | Retain engine identity; fit each new canvas; publish no old-geometry frame |
| Supported-domain boundary | The amendment's declared maximum, or its geometry-dependent storage boundary | Verify the documented boundary behavior and peak retained storage |
| Beyond a declared maximum | Required only if a finite supported domain is proposed | Verify the explicitly approved behavior; do not count rejection as preserved coverage |

Extend `test_result_limits_preserve_required_overlay_coverage` to cover this
matrix. Keep `test_perlin_flow_resize_discards_old_canvas_extent` as a separate
per-key gate. The known resize failure remains unresolved. Passing byte and
run validation cannot replace resize correctness.

### Approval order and remaining evidence

Three gates distinguish requirements approval, design approval, and runtime
acceptance. Requirements approval permits drafting the separate amendment.
It does not permit production code or limit changes.

| Gate | Required result | Permission after the gate |
| --- | --- | --- |
| Requirements review | Fresh review reports zero HIGH, MEDIUM, and LOW defects in these requirements | Mark C1a APPROVED; draft the separate C1b amendment; retain original production policy |
| C1b design review | Define representation, process/thread ownership, supported fill domain, boundary behavior, charging rules, measurement intervals, fixture definitions, and implementation scope | Approve the design for isolated implementation after explicit user instruction; keep replacement limits unapproved for production |
| Limit and adapter acceptance | Required coverage equivalence, exact-policy and dense mounted timing, ordinary-subscriber checks, and retained-engine resize gates pass | Approve the proposed production limits; enable only adapter keys whose owned gates pass |

A behavior change in C1b returns that spec to DRAFT before review. These
requirements do not override C1b's current event-loop Rich construction rule.
Worker preparation that changes that rule requires the separate amendment.
Until the runtime gate passes, keep the production policy unchanged and all
real adapter flags false. Prototype policy and adapter overrides must remain
isolated from production, as in the recorded diagnostic runs.

The C1b design must derive proposed limits from its supported domain and
production charge owner. It must define peak storage across worker output,
transport, retained results, and prepared UI objects. Logical payload bytes
are not resident memory. Define the exact-policy fixture from the proposed
charge contract before design approval. Retain required dense fixtures even
when they do not reach policy ceilings. No representation, fill-domain maximum,
or replacement limits are selected by this requirements revision.

B's FS-3 manual targets remain owned by
[Frame B](2026-10-10-textual-frame-pipeline-spec-B.md), §FS-3 — Verify
whole-pipeline cost. Those targets remain proposed, not new C1a limit-approval gates.
Record manual CPU and input-latency results, including failures or unavailable
measurements, in the series acceptance report. Live results remain unmeasured.
B's combined deterministic load fixture remains C2's series step after C2
lands, as defined by
[C2](2026-10-11-textual-animation-workers-spec-C2.md), under verification.
Neither that fixture nor manual target passage gates C1a requirements approval
or C1b design approval. Do not claim live or combined acceptance from a mounted
publication benchmark. No replacement limit passes the runtime gate yet.

Verification for this revision consists of checking the spec against its
recorded measurements and ownership boundaries. Production tests and new
benchmarks are skipped because this task changes the spec only. Skill and
memory writes are skipped: the revision adds no reusable implementation
knowledge or fact absent from this spec. The spec is outside the repository;
no repository commit is created.

### Requirements review loop — pass 1

The fresh reviewer reports 1 HIGH and 2 MEDIUM defects. All three are fixed:
separate approval gates, ordinary-subscriber success conditions, and named
measurement boundaries. No finding is rejected. A fresh pass must verify the
fixes. Implementation-design choices and runtime evidence remain deferred to
the separate amendment; they are not closed by this requirements review.

### Requirements review loop — pass 2 and final result

A fresh reviewer reports 0 HIGH, 0 MEDIUM, and 0 LOW defects. The loop stops
after two passes. No finding is rejected. C1a is APPROVED for the original
compute contract and the follow-up requirements. Implementation and acceptance
remain partial. Replacement limits and C1b publication changes remain
unapproved; live CPU and input latency remain unmeasured. The separate amendment
must resolve the design decisions and pass the runtime gates above.

Only this spec changes. Tests, benchmarks, production edits, handover writes,
skill updates, memory writes, and commits are skipped under the spec-only scope.
The spec records the review decisions; separate memory would duplicate them.
