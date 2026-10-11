# Animation workers C1b implementation evidence

C1b publication and lifecycle code is present. Acceptance is **failed**. The
mounted maximum-frame conversion exceeds the approved 2 ms threshold. Every
real adapter remains disabled. C1b remains APPROVED with partial implementation;
the spec prohibits IMPLEMENTED until every real adapter is eligible.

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
