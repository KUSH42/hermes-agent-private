# Shared frame scheduling

Frame B extends `AnimationClock`; `HermesApp` owns one recurring frame timer.
The approved external spec owns requirements. `docs/frame-scheduling-b.md`
owns portable implementation evidence and the timer inventory.

## API and ownership

Use `AnimationClock.frame()` for application scheduling. `tick()` retains the
legacy 15 Hz entry point for standalone callers. Legacy divisors run every
second application frame. `FramePolicy` owns every frame budget.

Use `subscribe(..., owner=widget, kind=..., interval=..., visible=...)` for
continuous work. Decoration uses cached layout eligibility. Required status
keeps the timer alive while registered, including invisible owners and future
deadlines. Status callbacks sample current time and must not render bodies or
read disk. ThinkingWidget keeps required state and static elapsed text in
projection work; optional engine and label effects use separate decoration.
Reduced motion and decorative suspension must not freeze the static label.
The state callback writes the static label only while the label subscription
is not eligible; two writers on one row alternate and flicker. Projection callbacks apply one bounded record and return whether
more records are ready. `wake_projection` coalesces wakes without applying work.

Use `mark_dirty(widget, layout=False)` to combine scheduler invalidations.
Invisible mounted widgets retain one entry. Layout flags combine with OR.
`FrameRefreshMixin` combines refreshes raised inside scheduler callbacks.
`immediate_refresh` preserves FeedbackService refreshes inside those callbacks.
Use `_frame_fixed_geometry` only for surfaces whose content cannot change size.

Textual layout, scroll, active-screen, and modal notifications update owner
eligibility. Do not walk the DOM on each animation callback. The hidden
nameplate uses visible title-rule owners from Textual's compositor map.
`frame_interval` retains a timer fallback only for standalone hosts without the
shared clock. Check the clock type because a test Mock creates missing fields.

Unmount releases subscriptions and dirty entries. Session replacement releases
waiting projection futures and invalidates old work. Same-session resume keeps
pending work. Check session ID and generation before applying worker results.

## Failure and measurement rules

An individual decorative callback above the full budget freezes until a worker
route becomes available. Aggregate exhaustion defers other callbacks fairly.
A callback cannot be preempted. Required projection and status continue.
Five callback failures preserve the existing eviction and disposal contract.

Garbage collection is not overrun (Frame B amendment GC). `_invoke` opens the
module-level `_GcWatch`; `_on_gc` in `gc.callbacks` records each collection on
any thread as a span in the outermost callback's time source, and
`_gc_overlap` subtracts the part inside the call. A gen-2 collection on the
worker controller or asyncio threads holds the GIL and stalls the main thread,
so own-thread-only counting misses most pauses. The frame budget check keeps
wall time. A nested `frame()` on another time source (`self.now is not
_GcWatch.clock`) excludes nothing. Accepted limit: a callback that releases the
GIL while another thread collects can hide that much of its own overrun.

`perf.FRAME_METRIC_KEYS` owns fixed aggregate names. `PerfRegistry._MAX_SAMPLES`
owns sample capacity. Export with `export_frame_metrics`; the worker computes
numeric summaries from a bounded UI-thread snapshot. Never add owner names,
arguments, URLs, or tool names to frame metrics. Layout, compositor/display,
reconciliation, and refresh preparation have separate measurements.

## Test details

GC watch tests: run under `gc.disable()` (restore only if it was enabled); an
explicit `gc.collect()` still fires `gc.callbacks`. A test hook that advances a
`FakeTime` at `start` must be appended after `_on_gc` (and after any
`_register_gc_watch()` call, which moves `_on_gc` to the end). Reset
`_GcWatch.clock/depth/running/spans` in `finally`. A collection that began
before the call is simulated by calling `_on_gc('start', info)` by hand.

Use fake monotonic time for launch and fairness assertions. Test real layout
and modal notifications with `_HermesScreen`, scroll clipping, and `run_test`.
Wait for required lifecycle completion instead of assuming a fixed sleep;
non-preemptible mount work can span frames. An ingress age sample also reads
the clock, so a finite iterator must retain its final deadline value.

The deterministic fixture has 100 calls, 20 animated owners, 1,000 settled
owners, and 698 ordered chunks over 19.18 simulated seconds. The unslept fixture
checks admission limits. Headless tests do not establish live-terminal CPU or
latency acceptance.

## Animation compute workers C1a

- 2026-10-11: `animation_workers.py` owns `WORKER_POLICY`, `ENGINE_ADAPTERS`,
  immutable `Command` schemas, and `AnimationWorkerController`. Real adapters
  remain disabled until C1b. `HermesApp.animation_workers()` constructs without
  spawning; the controller thread starts at the first eligible owner create.
- Pending sample replacement drops payloads and retains queue-position
  tombstones. Updates coalesce at the earlier position only across uninterrupted
  updates. Release capacity remains reserved until acknowledgement.
- `DrawbrailleRenderer.evaluate_fade()` steps UI fade state; `render_resolved()`
  converts rows without fade mutation. Static worker ticks still run heat, fade,
  hide, and time advancement. Session changes replace the owner.
- Real spawn tests keep fake factories in an importable test module with no
  top-level widget imports. Inspect worker `sys.modules` to detect forbidden
  widget/app imports. Standalone overlay fixtures modify `_classes` directly
  because a bare app namespace cannot service Textual `update_styles`.
- Use a Rich `Console` for `Text.get_style_at_offset`. Force failure redaction
  before taking the mailbox lock. C1b owns visual publication and failure
  counting; C2 owns timeout, recovery, and shutdown deadline.
- Evidence: `docs/animation-workers-c1a.md`. Corrective individual tests do not
  imply a green combined suite or live CPU acceptance.

## Animation publication C1b

C1b acceptance is failed. The required maximum-frame mounted benchmark has
p95 36.96838 ms against 2 ms. Real adapters remain disabled. C1b stays APPROVED
with partial implementation; C2 remains separate. See
`docs/animation-workers-c1b.md` for commands and evidence.

- `resolve_frame_rows` owns pure row/color calculations for both render paths.
  `rows_to_text` builds one UI-owned Text. Workers never create widget content.
- Controller dispatch reserves the maximum result size. Receive validates rows
  and exact dispatched commands before releasing the in-flight reservation.
  UI reads consume sequences once and check session, geometry, and revision.
- Admission reserves conversion before resetting failures. Step-7 early return
  and completed fade hide discard accepted rows and conversion reservations.
  A later application cancellation does not undo the accepted-success reset.
- The logical ledger counts each row object once and charges Text separately.
  Clearing row caches or releasing owners does not free Static's Text charge.
  `DrawbrailleOverlay.update` and unmount release the retained-content charge.
- Three consumed failures disable one overlay. Unread replacements do not count.
  Process death disables bound owners on their next mailbox read. App shutdown
  requests termination after archive preparation; only the controller joins.
- Deterministic tests inject elapsed time to check B suspension. A mounted
  maximum-frame benchmark measures Textual update cost, which a Mock hides.
  Keep the two checks separate. Never enable adapters from a smaller fixture.
- Baseline: 591 passed, 3 failed. Verification: 604 passed, the same 3 failed.
  All 13 named tests pass; no skips. Live CPU and latency remain unmeasured.

### Prepared-mode `render_lines` (C1b amendment Q, IMPLEMENTED)

- `Widget.render_lines` goes through `StylesCache.render_widget`, which wraps
  every dirty line in a new `Strip` and then runs each app line filter on it.
  `Strip.apply_filter` caches per strip object, so a new frame never hits the
  cache. The default filter `ANSIToTruecolor` rebuilds every `Segment` even
  when it changes nothing; with 19,200 segments per frame that dominated I6r.
- `DrawbrailleOverlay.render_lines` serves the displayed prepared frame
  directly when `_worker_direct_fill(style)` returns the styles-cache fill
  style: no gutter, outline, hatch, tint, opacity, or text opacity, and every
  filter is exactly `ANSIToTruecolor` over truecolor, non-dim base and fill
  styles (`_truecolor_fixed`). Otherwise it calls `super().render_lines` and
  the per-line `render_line` path of amendment P runs. Check the fill style
  too: an ANSI ancestor background (`app.screen.styles.background =
  'ansi_blue'`) under the overlay's default background gives a triplet base
  style but a non-triplet fill.
- Direct lines must equal the styles-cache lines: fill blanks at or below
  the content height (`_styles_cache.py:457-458`), even for frame rows left
  after a shrink; `adjust_cell_length(width, fill)` for frame rows; blanks
  past the strip count in the base style; and the `crop.column_span` crop. The test compares against
  `Static.render_lines(widget, crop)` after `widget._styles_cache.clear()`.
- Served frame: `render_line` and `render_lines` draw `_worker_served`, the
  frame of the last full repaint. `_set_dirty()` with no region promotes it
  from `_worker_frame` (possibly `None`). A swap, release, or style change
  inside a clock callback only marks the overlay dirty (`FrameRefreshMixin`),
  so the served frame stays until the clock flush; a style change rebuilds a
  stale served frame for display only, without the controller; if that
  rebuild or the controller restyle fails it serves `None` (`Static`
  content).
  Both failure branches clear the styles cache, because inside a callback
  it can still hold the dropped frame's rows and the compositor's hit test
  calls `render_line` directly (`_compositor.py:930`); `render_lines`
  resolves the served frame before any line. A partial compositor update still writes
  only dirty rows, so the terminal can mix rows on those two failure paths
  until the overlay's update; the spec declares it. Any promotion can also
  show two frames until the screen composites the overlay's own
  `messages.Update` (Textual refresh latency). In
  prepared mode `update` releases before `Static.update`, so its repaint
  promotes `None`; rows mode keeps release-after. Test by
  setting `app._anim_clock.in_callback = True` around the event. The served
  frame can be one uncharged frame until the repaint. `on_unmount` clears
  the styles cache: Textual keeps `Widget._size` across removal, so a
  same-size remount calls no `_set_dirty()`.
- Test pattern: wrap `StylesCache.render_widget` with `monkeypatch` to prove
  which path ran; toggle each style condition and `app._filters` (append
  `Monochrome()`), `await pilot.pause()`, then assert the fallback.
- Textual internals used: `_styles_cache.get_inner_outer`, the
  `ANSIToTruecolor` identity for triplet colors. Rerun the test on upgrade.
- Result on the user's host (`2026-10-11T19:28:30Z`): the P-2 benchmark
  accepts all seven fixtures; direct I6 + I6r p95 is 0.146 ms to 0.569 ms.
  Amendment Q was approved and implemented on 2026-10-12; adapters stay disabled; I7 paint
  is unmeasured. Evidence: `docs/animation-workers-c1b.md`, "Amendment Q".

## Changelog

- 2026-10-24: CHROME `PolicyReport.update` owns row transitions and V1–V6;
  synthetic records and live wrappers use the same method. Samples retain
  per-subscription eligibility and a gate revision, which prevents a V5
  comparison across an allowed interval. `fields`/`render` read retained
  report state without invoking policy or widget methods. `end_case`
  resolves pending registration obligations. `close` restores instance
  methods before host disposal. Resource snapshots precede clock/hook
  cleanup; replacement checks weak owner identities and hook `_owner_id`.
  `demo_counts` records driver/debounce work and required/pane bytes.
  Explicit scene retirement releases required reservations; automatic Idle
  preserves the SDE run. The tmux test uses a dedicated socket, separate
  key calls, ANSI captures, matched headless geometry, and `stty -g`.
  Include a step number in capture labels: Idle occurs twice per size.

- 2026-10-24: CMD-T3 places production CHROME widgets in `#chrome-widgets`
  and reserves `#policy-summary`/`#chrome-failure` in the main column.
  `on_resize` changes the sidebar width at the host spec's boundary.
  Budget submit and blur use `MotionService.set_budget`; the input displays
  the resulting `_budget`. No preview-local bounds or motion gate exists.
  The hidden modal blocks non-priority scene bindings while production
  `_HermesScreen` suspend/resume updates clock eligibility.

- 2026-10-24: `StreamEffectsDemo.rebuild` publishes new panes before its
  `call_after_refresh(restart)` callback runs. `is_mounted` can become true
  while each pane's input and reservation remain `None`. `_run_ready` gates
  `step()` through that interval; restart waits for mounting and initializes
  every pane before enabling admission. The mounted regression intercepts
  only the restart callback, lets normal mounting finish, and injects a frame.

- 2026-10-24: `scripts/demo_stream_effects.py` admits due arrivals before the
  shared clock processes even deferred projection work. One required ledger
  validates source replacements and reserves canonical reconstruction outside
  optional pane capacity. Preserve the accepted raw-character watermark before
  optional `feed()`; refusal can lose already-emitted return units. Rebuild
  that prefix with `StreamPresentationInput`, not `Text.from_ansi`, to retain
  final newlines and unfinished-control behavior. Flash completes on the next
  frame; gradient tail uses `begin_finish`; continuous grids require explicit
  restart. Textual 8.2.8 exposes `Static.content`, not `Static.renderable`.
  For real xterm blink evidence under Xvfb, focus the window; unfocused
  captures can show no alternating cursor pixels.

- 2026-10-24: Shimmer anchors elapsed travel at source mutations, not each
  frame. Sample against the preceding source length before append, prefix
  removal, or phase-preserving clear. Fixed anchors prevent frame-schedule
  rounding from choosing opposite sides of a wrap. Its reset phase starts at
  the left margin, so the first paint can have no effect spans; test later
  movement and retained demand instead of requiring initial decoration.

- 2026-10-20: Textual 8.2.8 `Timer._run` with `skip=True` can choose a
  deadline two periods after a late callback. The screen timer then sleeps
  about 33 ms even when dirty messages arrive immediately after a no-op update.
  `_HermesScreen._update_timer` reuses Textual's timer with `_skip=False`.
  Its normal callback still pauses the timer; absent dirty work, no overdue
  callback burst runs. Test late wakes with a module-local `_time` replacement
  and controlled `textual.timer.sleep`, never patch the global monotonic clock.
  Assert the next dirty wake and the parked clean timer. `WindowApp` uses the
  production screen so benchmark and mounted history guards exercise the fix.
  Functional frame evidence needs `TVV_TRACE_DIR`; pytest's short tuple
  rendering can truncate the complete bad-frame dictionary in console logs.
  The checkpoint evidence runner sets that directory for functional checks.

- 2026-10-13: Keep transcript paging tied to user-origin scrolls. Release nested
  archive views before detaching live shells. Use `is_attached` to detect
  detached views and body hosts; `is_mounted` can remain true after removal.
  Recheck hosts after frame admission yields. Thinking braille and label
  effects now have separate subscriptions. `_ClockSubscription.suspended`
  exposes budget suspension; the state callback replaces an over-budget
  braille engine with `_DEFAULT_ENGINE` through `_replace_timer`. Verify
  mounting and reconciliation completion before checking live visibility.

## TTE producer retirement (SET)

`widgets/tte_widget.py` owns `_Playback`, its stop event, caller completion,
and producer-exit acknowledgement. Caller completion means the playback is
inactive; only `producer_exited` proves cleanup returned. `_latest_frame` and
`_drain_identity` bound publication. A drain carries its playback identity;
replacement cleanup cannot remove the new playback's `active` class.
`_run_animation` starts an explicit thread. Textual can cancel a queued
`@work(thread=True)` worker before its body starts, preventing that body's
`finally` from acknowledging exit. Stop-aware pacing uses the captured event.

`tte_runner.run_effect(..., stop_token=...)` guards frame iteration and
writes. `app_utils._run_effect_sync` owns wrapper output and signals its
`producer_exited` event after restoration and wrapper writes.
`IOService.play_effects_async` captures cancellation inside `App.suspend`:
Textual resumes only when that context exits normally. Shield each executor
await, retain the lock through repeated cancellation, then propagate the
cancellation. `drain_effects` closes admission and awaits cleanup.
`HermesApp._process_messages_loop` invokes that barrier before Textual's
worker cancellation and driver teardown. Unmount and synchronous service
teardown occur too late to own it. A permanently blocked third-party `next`
can delay graceful shutdown; thread hiding cannot terminate that iterator.

`test_tte_playback_lifecycle.py` uses mounted widgets, iterator barriers,
caller/producer events, and a minimal HermesApp subclass. Textual dispatches
base event handlers too: use `event.prevent_default()` in that subclass's
mount, unmount, resize, and key handlers. The PTY procedure and captures live
in `specs/stream-effects-verification/tte.md`. Exception gates require the
inline `il-ex-1-exempt` tag plus a concrete justification; IL-8 also checks
its recognized vocabulary and explanation length.

## Prepared nameplate appearance (SEN)

`widgets/nameplate.py` owns `_prepared_frame`, `_palette_styles`, and
`_build_prepared_frame`. `render()` builds lazily and returns a Text copy.
The first consumer performs expensive appearance construction; other title
rules reuse that revision. Tick methods, frame initialization, synchronous
text/state setters, and skin derivation invalidate the frame. Skin changes,
mount, and unmount also clear palette styles. Keep existing interpolation
and rounding under motion concept M-7; caching alone grants no color change.
`TitledRule` composes the returned copy through `append_text`.

The existing `_frame_visible` and compositor traversal remain eligibility
owners. Mounted tests hide every rule and advance the shared clock to prove
that a hidden owner performs no periodic preparation. Remount tests clear
both cached objects. Fixed visual snapshots come from pre-change rendering.
The paired probe in `specs/stream-effects-verification/nameplate.md` times
mounted title composition from first lazy construction through consumer
copies, using matching lightweight counters. Mock call recording inside only
one variant biases timing and cannot establish performance acceptance.
`theme_manager._defaults_as_strs` unwraps VarSpec defaults in minimal hosts;
filter runtime CSS variables before passing those defaults to Textual.


## Sampled stream effects (SER)

`StreamEffectRenderer.advance_tui(now)` reports visible change.
`needs_frame_tui()` reports pending work; an unchanged Generator frame can
still need a later stagger deadline. `tick_tui()` uses the same monotonic
source. Inject `clock=` through the factory or constructor in tests.
`settle_tui()` releases finite decoration without emitting content;
continuous effects retain frame demand until their owner clears them.
`STREAM_EFFECT_POLICY` owns nominal step frequency, deadline cap, and the
active-cluster bound. Classic ANSI methods remain separate.

`StreamPresentation` is the shared host API for finalized units, sampled
effects, and cursor decoration. The library spec's SPL-1/SPL-2 own that
boundary; hosts retain policy and capture. SER-4 in the rendering spec owns
`begin_finish_tui(now)` and GradientTail completion. Forward finish through
the coordinator after reveal drains; archive completion still promotes
immediately. See `specs/2026-10-24-stream-presentation-library-spec.md` and
`specs/2026-10-16-stream-effects-rendering-spec.md` for the exact contracts.

`ansi.py:StreamPresentationInput` uses Rich's decoder and grapheme splitter.
Hold OSC prefixes through BEL/ST: the canonical escape pattern also matches
bare ESC-plus-`]` as a short Fe control. Treat raw newlines separately before
Rich segmentation; Rich otherwise attaches zero-cell newlines to a preceding
cluster. Each emitted `PresentationCluster` carries decoded Text, original
raw text, and half-open UTF-8 offsets. `finish()` consumes incomplete escapes
without displaying them. Release the adapter after capacity refusal.

LiveLine registers decoded units before committing raw complete lines.
Thinking labels use settlement after their initial reveal instead of forced
tick loops. The parent owns one label decoration handle only while frame
demand exists. Its required state projection remains separate. Detached stubs
must not enter label subscription synchronization. See
`specs/stream-effects-verification/rendering.md` for checks and limitations.
