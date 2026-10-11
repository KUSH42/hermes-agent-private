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
Reduced motion and decorative suspension must not freeze the static label. Projection callbacks apply one bounded record and return whether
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

`perf.FRAME_METRIC_KEYS` owns fixed aggregate names. `PerfRegistry._MAX_SAMPLES`
owns sample capacity. Export with `export_frame_metrics`; the worker computes
numeric summaries from a bounded UI-thread snapshot. Never add owner names,
arguments, URLs, or tool names to frame metrics. Layout, compositor/display,
reconciliation, and refresh preparation have separate measurements.

## Test details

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
