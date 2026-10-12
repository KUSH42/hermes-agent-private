# Animation workers C1b implementation evidence

C1b publication and lifecycle code is present. The rows-mode conversion
exceeds the 2 ms threshold and stays failed. The prepared-mode publication
benchmark of amendment P failed on line rendering (see "Amendment P" below)
and passes for all seven fixtures after amendment Q (see "Amendment Q"
below). The user approved amendment Q on 2026-10-12 and marked it IMPLEMENTED. Every real adapter remains
disabled and production keeps rows mode. The user approved amendment P on 2026-10-11, so
C1b is APPROVED with partial implementation; the spec prohibits IMPLEMENTED
until every real adapter is eligible.

The owning spec is
[`2026-10-11-textual-animation-workers-spec-C1b.md`](../../2026-10-11-textual-animation-workers-spec-C1b.md).
The base revision is `6fe1a5a7810b9f3d8ad2c06a24246f4701c5f835`.
[Portable evidence](evidence/animation-workers-c1b.json) records exact timing
samples, versions, policy values, and existing failures.

## Behavior and owners

`drawbraille_renderer.resolve_frame_rows` owns shared gradient, hue, alpha, and
multi-color calculations. Workers return immutable row runs. `rows_to_text`
builds one Rich Text on the UI thread. `AnimationWorkerController` owns result
validation, dispatched-sequence correspondence, admission, and logical charges.

The ledger counts unique retained row objects, running reservations, conversion
reservations, and Text retained by Static. Cache removal and owner release keep
displayed Text charged. Replacement and unmount free the displayed charge.
Accepted successes reset the failure counter before heat/fade cancellation.
Three consumed current failures disable the overlay. Process death disables
bound owners on their next mailbox read. Required stream delivery stays ordered.

`HermesApp.on_unmount` requests worker termination after archive preparation and
before service shutdown. Worker joins run on the controller thread. C2 still
owns sample timeouts, recovery, and shutdown deadlines. These changes follow
`docs/motion-concept.md` M-1, M-2, and M-3; no concept clause changes.

## Test evidence

The baseline reports **591 passed, 3 failed, 0 skipped**. The complete targeted
verification reports **604 passed, 3 failed, 0 skipped**. All 13 named C1b tests
pass individually and in the combined verification. Real spawn, crash, and
app-unmount tests pass. There is no new combined failure.

Both runs use `scripts/run_tests.sh` with these owner files. Verification adds
the two C1b files; baseline excludes those files because they did not exist.

```bash
scripts/run_tests.sh \
  tests/tui/test_animation_worker_isolation.py \
  tests/tui/test_animation_worker_publication.py \
  tests/tui/test_animation_worker_lifecycle.py \
  tests/tui/test_anim_overlay.py tests/tui/test_drawbraille_v2.py \
  tests/tui/test_drawbraille_overlay.py tests/tui/test_drawbraille_cleanup.py \
  tests/tui/test_drawbraille_renderer.py tests/tui/test_anim_orchestrator.py \
  tests/tui/test_anim_crossfade_and_sdf_timeout.py \
  tests/tui/test_animation.py tests/tui/test_invariants.py
```

The three unchanged failures concern crossfade mock state, an SDF log-level
expectation, and a pre-existing exception-comment specificity violation in
`animation_workers.py`. The implementation preserves those failures.
Single-test logs and complete run logs are under `~/.hermes/c1b-verification/`.

## Conversion acceptance

The mounted harness applies 30 warm-up frames and 200 measured frames. The
fixture reaches both approved limits: 12,000 runs and 256 KiB of logical payload.
The harness measures the whole worker `_tick` apply step, including equality,
Rich construction, and Static update. Computation and delivery waits are outside
the measurement. The harness records suspension overruns and keeps measurement
applications active. Deterministic tests separately verify ordinary B suspension.

```bash
PYTHONPATH=. venv/bin/python scripts/benchmark_animation_publication.py
```

Nearest-rank p95 is **36.96838 ms**; maximum is
**38.91224 ms**. The threshold is **2 ms**, half of
`FRAME_POLICY.decoration_seconds`. The portable record identifies Python,
Textual, Rich, Linux, and CPU versions. The approved limits remain unchanged.

A diagnostic fixture with 200 runs and 4,400 logical bytes has p95
**0.45678 ms**, with maximum
**0.52308 ms**. The diagnostic does not pass the normative
maximum-frame acceptance test. Recommend a separate C1a policy amendment to
lower both result limits. A candidate is 8 KiB and 200 runs; exact-ceiling
acceptance and suitability for real overlay geometry remain unverified.

## Remaining checks and hygiene

The whole TUI suite is prohibited. The repository-wide suite is outside the
required targeted Textual workflow. No third combined run occurs. Live
30-second CPU and latency, C2 behavior, and series load checks remain unverified.
No dependency is added. npm checks do not verify Textual behavior.

TUI skill notes and reference memory record the publication rules and failed
conversion gate. User-authored Codex skill changes, feedback memory, and user
memory are skipped because the task adds no reusable preference or qualifying
Codex skill knowledge beyond the required TUI skill update.

## Amendment P: prepared strips and geometry charging

Amendment P is implemented behind `publication="strips"`. Production keeps
`publication="rows"`, the approved `WorkerPolicy` values, and 28 disabled
adapters. The sections above describe rows mode and its failed benchmark; the
benchmark script no longer holds that rows-mode procedure.

In prepared mode the worker returns palette rows
(`drawbraille_renderer.compact_palette_rows`). The controller thread validates
them and builds `Strip` tuples that include the overlay base style
(`build_palette_strips`), outside the mailbox lock. `_tick` swaps the frame and
calls `refresh()`; `DrawbrailleOverlay.render_line` serves the strips. Limits
and the ledger depend on the sampled cell geometry (`rows_bytes_max`,
`display_bytes_max`, `displayable`). `PerlinFlowEngine` recreates its trail
when the pixel geometry changes (P-4).

### Test evidence

The baseline for the 13 verification files reports **671 passed, 3 failed**.
The run after the change reports **739 passed, 3 failed**. The three failures
are the unchanged failures that "Test evidence" above names. The amendment adds
12 tests. Two of them, the coverage tests, run once per coverage group (dense
fixtures and each of the 28 adapter keys), because the suite limits one test to
30 seconds. All 28 keys pass the resize sequence under the cell-bound rule.
Logs: `~/.hermes/c1b-verification/amendment-p/`.

### Publication benchmark (P-2)

Record time `2026-10-11T18:44:27Z`; Intel(R) Core(TM) i7-14700K, Python
3.11.13, Textual 8.2.8, Rich 14.3.3; 30 warm-ups and 200 measurements. The
threshold is 2 ms. Values are nearest-rank p95 in milliseconds.

| Fixture | Direct I6 | Direct I6r | Direct I6 + I6r | Direct gate | Ordinary I6 | Ordinary verdict |
| --- | ---: | ---: | ---: | --- | ---: | --- |
| dense-single 200 × 60 | 0.225 | 1.404 | 1.634 | pass | 0.627 | passed |
| dense-single 240 × 80 | 0.492 | 3.317 | 3.809 | fail | 0.652 | passed |
| dense-gradient 200 × 60 | 0.502 | 2.512 | 3.089 | fail | 0.642 | passed |
| dense-gradient 240 × 80 | 0.562 | 4.342 | 4.899 | fail | 0.630 | passed |
| dense-multicolor 200 × 60 | 0.327 | 4.858 | 5.021 | fail | 0.474 | passed |
| dense-multicolor 240 × 80 | 0.474 | 9.974 | 10.208 | fail | 0.462 | passed |
| exact-policy 240 × 80 | 0.537 | 10.295 | 10.876 | fail | no ordinary run | — |

Result: **failed**. The apply step (I6) is below the threshold for every
fixture, and every ordinary run completes 230 applications with no suspension.
The direct gate fails for six of seven fixtures on I6r, the `render_lines`
cost of a new frame. The amendment recorded this cost as an unmeasured design
risk. The ordinary dense-multicolor runs hold at least `(cw - 1) * ch` runs
(11,940 and 19,120).

Other p95 values of the ordinary dense-multicolor 240 × 80 run: receipt (I3)
0.150 ms, validation (I4) 0.252 ms, strip build (I5) 9.935 ms on the controller
thread. Worker preparation (I1) is 15.492 ms and the pickled result (I2) has
61,801 bytes. The traced peak of 30 direct applications is 113,277,192 bytes
for that fixture. Interval maxima reach 250 ms to 510 ms for the multicolor
fixtures; the cause is not verified. Paint (I7), live CPU, and input latency
are unmeasured. The complete record with raw samples is
`~/.hermes/c1b-verification/amendment-p/benchmark-run1.json`.

## Amendment Q: prepared lines without the styles cache (IMPLEMENTED)

Amendment Q (`.handoff/c1b/2026-10-11-c1b-amendment-Q-direct-render-lines.md`)
adds `DrawbrailleOverlay.render_lines` in commit `fe33f02c3c6`; its review
fixes follow in a later commit, and the benchmark below measures
`fe33f02c3c6`. In prepared
mode it serves the displayed frame's strips directly when the styles cache and
the line filters would not change them. Otherwise it falls back to amendment
P's `render_line` path. The I6r failures above came from Textual's default
`ANSIToTruecolor` line filter, which rebuilt every segment of every new frame,
and from per-line styles-cache work. Both line paths draw a served frame that
only a full repaint promotes, so a swap, release, or style change inside a
clock callback cannot tear beyond Textual's refresh-to-update window (until
the screen composites the overlay's own update, as under amendment P). When
a controller restyle fails or a display-only rebuild raises, the overlay
clears the styles cache and shows `Static` content in every rendered line;
after a failed display-only rebuild the flush shows the pending frame, or
`Static` content when only a release was pending;
after a failed controller restyle `Static` content stays until the next
swap. Before the flush a partial
compositor update in that window can leave rows of the dropped frame on
the terminal, a declared limit of those two failure paths. Until that
repaint the overlay can hold one frame that the ledger no longer charges. The user approved the amendment on 2026-10-12 and marked it IMPLEMENTED.

### Test evidence

The 13 verification files report **743 passed, 3 failed** in the cloud
session; the three failures are the unchanged ones named above. The amendment
adds four tests,
`test_prepared_render_lines_bypasses_styles_cache_only_when_identity`,
`test_rows_update_keeps_charge_when_static_update_raises`,
`test_prepared_update_releases_first_when_static_update_raises`, and
`test_prepared_unmount_drops_served_frame_and_styles_cache`.
Thirty-five deliberate mutations of the new code each make a named test fail,
as the amendment records. The ruff count for F841, F821, and F811 stays 39. No
tests ran on the user's host.

### Publication benchmark (P-2), after amendment Q

Record time `2026-10-11T19:28:30Z`; Intel(R) Core(TM) i7-14700K, Python
3.11.13, Textual 8.2.8, Rich 14.3.3; 30 warm-ups and 200 measurements; the
unchanged benchmark script at `fe33f02c3c6`. The threshold is 2 ms. Values
are nearest-rank p95 in milliseconds.

| Fixture | Direct I6 | Direct I6r | Direct I6 + I6r | Direct gate | Ordinary I6 | Ordinary verdict |
| --- | ---: | ---: | ---: | --- | ---: | --- |
| dense-single 200 × 60 | 0.152 | 0.061 | 0.213 | pass | 0.665 | passed |
| dense-single 240 × 80 | 0.139 | 0.055 | 0.198 | pass | 0.591 | passed |
| dense-gradient 200 × 60 | 0.329 | 0.115 | 0.447 | pass | 0.653 | passed |
| dense-gradient 240 × 80 | 0.436 | 0.164 | 0.569 | pass | 0.646 | passed |
| dense-multicolor 200 × 60 | 0.116 | 0.044 | 0.162 | pass | 0.628 | passed |
| dense-multicolor 240 × 80 | 0.105 | 0.041 | 0.146 | pass | 0.637 | passed |
| exact-policy 240 × 80 | 0.117 | 0.044 | 0.160 | pass | no ordinary run | — |

Result: top-level `accepted: true`. Every ordinary run completes 230
applications with no suspension. The raw record is
`.handoff/c1b/benchmark-pc-amendment-Q.json`.

This passes the publication benchmark only. It does not enable adapters: C1a's
limit and adapter gate, the removal of rows mode, and the live run that
measures paint (I7), CPU, and input latency are still open. The direct path
applies with Textual's default line filters or with none (`ansi_color`). It
falls back to amendment P's line-rendering cost under any of: padding or
border, outline, hatch, tint, opacity, or text opacity on the overlay; any
enabled filter other than `ANSIToTruecolor` (for example under `NO_COLOR` or
`TEXTUAL_FILTERS=dim`); a dim base style; or a non-triplet base or fill color,
such as an ANSI-colored skin or an ANSI ancestor background.

### Live measurement, headless (I7 and CPU), after amendment Q

Measured on commit `77b274ce0e8`, 2026-10-12, Intel(R) Core(TM) i7-14700K,
Python 3.11.13, Textual 8.2.8, Rich 14.3.3. The driver is Textual's headless
`run_test`; no terminal is attached. Each run lasts 30 s after the first 30
frames, at about 16 Hz, with the real spawn worker and amendment Q's
`render_lines`. I7 wraps `Screen._on_timer_update` for calls that start with
the overlay in `_dirty_widgets`. CPU is the `cpu_times` delta of the UI
process and of its worker child. Raw record:
`.handoff/c1b/measure-live-amendment-Q.json`; script:
`.handoff/c1b/measure_live_amendment_Q.py`. Neither run suspended the animation.

| Fixture | Frames | I7 p50 | I7 p95 | I7 max | UI CPU | Worker CPU |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| dense-gradient 200 × 60 | 483 | 0.956 ms | 1.187 ms | 7.589 ms | 10.4% of one core | 1.7% |
| dense-multicolor 240 × 80 | 473 | 1.131 ms | 1.453 ms | 29.919 ms | 19.7% of one core | 37.2% |

Idle runs of the same app without animation use 0.0% CPU. I7 excludes the
writer thread, the terminal's own paint, and tty cost. UI CPU includes
everything the headless app does. The cause of the 29.919 ms maximum is not
verified. Input latency and a live-terminal paint run remain unmeasured.
Running the benchmark script standalone needs
`workers.ENGINE_ADAPTERS = fixture_adapters()` and
`multiprocessing.resource_tracker.ensure_running()` before `run_test`;
without the tracker, spawn fails with `ValueError: bad value(s) in fds_to_keep`.
The unmodified publication benchmark passed 3 of 4 reruns on this host; one
run suspended after a 42 ms stall.

Second run of the same script on the user's shell, same host, 2026-10-12 (no
suspension in either run). Values are I7 in ms and CPU as a share of one core.

| Fixture | Frames | I7 p50 | I7 p95 | I7 max | UI CPU | Worker CPU |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| dense-gradient 200 × 60 | 483 | 0.970 | 1.185 | 4.261 | 10.6% | 1.8% |
| dense-multicolor 240 × 80 | 473 | 1.226 | 1.895 | 36.234 | 19.4% | 37.4% |

The two runs agree on frames and CPU. Multicolor I7 p95 differs by 0.44 ms
(1.453 and 1.895 ms); the cause is not verified. Both values are below the 2 ms
threshold of the publication benchmark, which is not an I7 gate. The second
run's raw lines are in the session record only; the JSON file holds the first.

## C1a limit gate check (2026-10-12)

The user delegated the approval of the result limits on 2026-10-12 ("approve
the limit values yourself"). C1a approves them only after its limit and
adapter acceptance gate holds. The cloud session checked the gate as the C1b snapshot
restates it (`.handoff/c1b/2026-10-11-textual-animation-workers-spec-C1b.md`,
the P-3 gate table and the rows-mode paragraph). The C1a spec itself lives in
the user's `~/.hermes` and was not readable from the cloud session.

| Gate | Evidence | Result |
| --- | --- | --- |
| Coverage equivalence | `test_prepared_publication_preserves_required_foregrounds`, one case per group: 12 dense frames, and for each of the 28 `ENGINE_ADAPTERS` keys 144 frames (8 orientation and trail sequences plus 10 color configurations, 8 ticks each) whose worker result equals the in-process engine, trail, and `resolve_frame_rows` output exactly | 29 groups pass |
| Charge contract | `test_result_limits_preserve_required_overlay_coverage`, the same frames within all three geometry limits; `test_maximum_fixture_reaches_both_result_limits` | pass |
| Exact-policy and dense mounted timing | User's host, `.handoff/c1b/benchmark-pc-amendment-Q.json`, direct procedure, all seven fixtures; reruns above | recorded run `accepted: true`; of the reruns since, the 02:07:42Z run passed and the four in `rerun-1.json` to `rerun-4.json` failed |
| Ordinary subscriber | Same record, six fixtures (exact-policy has no ordinary run by design) | passed, no suspension |
| Retained-engine resize | `test_result_limits_preserve_required_overlay_coverage`, every key through five geometries on one engine instance; `test_perlin_flow_resize_discards_old_canvas_extent` | pass |
| Supported-domain boundary | `test_geometry_charge_boundary_skips_samples_without_failure` | pass |

Superseded by the approval record at the end of this section. Before the GC amendment: every gate passed except mounted timing, which did not
reproduce on the user's host. The direct procedure passes every fixture in
every rerun (I6 + I6r p95 0.141 ms to 0.798 ms). The ordinary-subscriber
procedure suspended once in each of the four reruns of 2026-10-12
(`rerun-1.json` to `rerun-4.json`, 02:11:52Z to 02:17:54Z), always on a
dense-single fixture (200 × 60 or 240 × 80, reason `incomplete`), after one
callback overran the 4 ms budget by 45.901 ms to 56.187 ms. An earlier rerun
suspended after 42 ms; the 02:07:42Z run passed.

Cause, reproduced in the cloud session (timings not comparable): one
suspension after a 70.6 ms callback, of which 70.3 ms was a single
generation-2 garbage collection that ran inside the callback (`gc.callbacks`
timing around `AnimationClock._invoke`). Freezing the heap (`gc.freeze()`)
before each procedure did not prevent it. Between fixtures the harness keeps
about 150,000 to 340,000 extra tracked objects, mostly `Strip`, `Segment`,
and their `FIFOCache` objects, so the pause is not a harness hoard. The fix
needs a frame-policy decision: exclude garbage-collection time from the
decoration overrun, or tune collection in the app. The values under review, unchanged from the implementation: `rows_bytes_max(cw, ch) =
19 * cw * ch + 16 * ch`, `display_bytes_max(cw, ch) = 19 * cw * ch`,
`display_runs_max(cw, ch) = cw * ch`, `displayable(cw, ch) = 2 * F(cw, ch) <=
aggregate_bytes_max`, and `WorkerPolicy.aggregate_bytes_max = 16 MiB`.

Approving them would close the limit part of the gate only. Every adapter
stays disabled: rows mode is still the production path, C2 (timeouts, crash
recovery, shutdown deadline) is DRAFT, and input latency and the CPU
comparison against an in-process baseline are unmeasured.

The user chose to exclude collection time (2026-10-12). Frame B amendment GC
(`.handoff/frame-b/2026-10-12-frame-b-amendment-GC-overrun-excludes-collection.md`,
implemented in `2e78ad5`) subtracts garbage-collection time on any thread that
overlaps a decoration callback before the suspension check. The limit values
stay unapproved until the user's benchmark reruns after `2e78ad5` are all
accepted with no suspension.

### Approval (2026-10-12)

Three benchmark reruns at `c73ab82a80b` on the user's host (11:20:05Z,
11:22:07Z, 11:24:11Z) were all `accepted: true` with 0 suspensions on all six
dense fixtures. The user then approved the C1a limit values listed above
(`rows_bytes_max`, `display_bytes_max`, `display_runs_max`, `displayable`,
`aggregate_bytes_max = 16 MiB`), unchanged from the implementation. The
approval closes the limit part of the adapter gate only. Every adapter stays
disabled, production keeps rows mode, C2 is DRAFT, and input latency and CPU
against an in-process baseline are unmeasured.
