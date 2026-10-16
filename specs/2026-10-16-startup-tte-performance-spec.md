# Startup banner — TTE performance investigation

**Status:** IMPLEMENTED
**Implementation:** complete
**Acceptance:** passed
**Date:** 2026-10-16
**Branch base:** `dev`
**Source revision:** `532706b29ba4c91244a8f2b8e800ca199e3315bd`
**Concept owners:** `docs/motion-concept.md`: BANNER layer, M-3, M-5,
D-10, and FM-M-3
**Addresses:** STT-3-AC3 live timing failure
**Test file:** `tests/tui/test_startup_tte_timing.py` (existing gates)
**Estimated tests:** 0 new automated tests; instrumented terminal measurements

## Summary

Measure where startup spends time before selecting a performance fix. Separate
preparation, effect generation, banner composition, and playback delays. Preserve
the timing contract in the [STT spec](2026-10-16-startup-tte-timing-spec.md).
This spec defines investigation and a decision report. It does not specify
an unmeasured optimization or authorize implementation.

## Scope and owners

The scope is the Textual startup hero and logo path in `cli.py`. The public
entry point is `HermesCLI.show_banner_with_startup_effect(tui=True)`.
`_play_startup_text_effect` resolves assets and delegates to
`_play_tte_in_output_panel`. `_start_prelaunch_banner_worker` prepares assets
and calls `_prelaunch_pre_produce_tte_frames` before playback.

`hermes_cli/tui/tte_runner.py::iter_frames` owns effect construction and
iteration. `hermes_cli/tui/_tte_cache.py` owns raw frame cache keys and storage.
`hermes_cli/tui/widgets/startup_banner.py::StartupBannerWidget.set_frame`
submits frames through `update(..., layout=True)`.

The existing BANNER layer and one-shot trigger fit this work. No new concept,
tier, channel, timer owner, or motion policy is required. M-3 owns the shared
startup rate; D-10 records its current playback timer. M-5 owns skin choices.
FM-M-3 identifies cache invalidation risks. This spec changes none of them.

STT-1, STT-2, STT-3, and STT decisions D-1 and D-3 remain the behavior owners.
Their rate, frame and wall limits, effect parameters, post-fade behavior, cache
rules, and terminal acceptance remain unchanged. Other skins, reduced-motion
policy gaps, producer retirement, the logo cache gap, and gateway code are
outside this scope. Archival remains open until STT live acceptance passes.

## STP-1 — Attribute the live timing failure

### Problem

The [existing evidence](startup-tte-verification/SUMMARY.md) records two
starts that stop at `max_wall_s`. The second start regenerates frames because
the first cut run does not enter the cache. These results prove no cache hit.
The locked automated gate uses TTE 0.14.0; the live evidence uses 0.14.2.
The effect of that version difference remains unknown.

At the source revision above, `cli.py:6195` starts the producer wall budget
before cache lookup, prelaunch join, and artifact preparation. The loop at
`cli.py:6397-6409` tests that budget after requesting the next effect frame.
Its body then strips ANSI backgrounds, splices the banner, converts Rich text,
and prepares cached strips. `cli.py:6827-6891` consumes prepared frames.
Its completion log reports configured fps, rather than measured callback rate.
These locations identify measurement points; they do not establish the cause.

### Measurement contract

Use a repository-local probe under `specs/startup-tte-performance-verification/`.
Keep measurements outside normal startup behavior. Temporary instrumentation
must preserve call order, thread ownership, output, pacing, and stop checks.
Use monotonic clocks for durations. Store UTC RFC 3339 timestamps with `Z` for
run metadata. Emit aggregated timings after the measured path; do not log every
frame synchronously. Record instrumentation changes with each result.

Capture these stages through the real startup entry point:

| Stage | Boundaries and required measurements |
| --- | --- |
| Preparation | Entry point, prelaunch worker start, readiness waits, prelaunch join, artifact preparation, cache lookup, producer start, prefetch ready, and playback timer installation. Record the existing `_pre_start` boundary without moving it. |
| Hero and logo generation | Record each producer separately. Separate effect/iterator initialization, first frame, each subsequent iterator advance, intentional TTE pacing waits, and exhaustion or early stop. Include frames prepared before playback adopts the prelaunch generator. |
| Composition | Measure ANSI background removal, banner splice or fallback ANSI parse, Rich-to-Content conversion, cached-strip preparation, buffer append, and post-fade construction separately. Record raw, composed, and post-fade frame counts. |
| Playback | Record timer callbacks, successful `set_frame` calls, empty-buffer callbacks, callback duration, and successive callback and successful-frame intervals. Keep the existing first-to-last successful-frame elapsed metric. |
| Cache | Record hero and logo lookup outcomes separately, cache write completion, and whether playback adopts prelaunch frames. A requested second start is not evidence of a cache hit. |

For repeated stages, retain count, total, median, p95, and maximum duration.
Use the nearest-rank definition for p95. Retain per-frame samples in the raw
artifact so the report can locate stalls. Separate exclusive stage time from
end-to-end elapsed time. Producer, logo, prelaunch, and event-loop spans can
overlap; do not add overlapping durations to explain wall time.

An iterator advance includes TTE's deliberate sleep. Measure that sleep
separately before attributing the advance duration to processing cost. Keep
the configured `_frame_rate` active in the real terminal run. An isolated
no-sleep generation probe is supporting evidence, not live acceptance.

`set_frame` completion proves submission, not terminal paint. Use timestamped
terminal captures for visual acceptance. The existing 0.1-second capture
interval cannot establish per-frame paint rate; state this evidence limit.

### Run procedure and behavior table

Use the terminal setup in the existing verification summary: Textual dispatch
through `hermes chat --provider custom --model synthetic-model`, the Hermes
skin with hero and logo enabled, scratch profile and cache roots, loopback
provider configuration, and no user message. Record OS, CPU, Python, Textual,
TTE, tmux, terminal type, dimensions, revision, config, and instrumentation.
Do not record credentials, personal paths, or full environment dumps.

Run the locked TTE 0.14.0 first in an isolated environment. Verify the loaded
module version and path. Repeat with the local 0.14.2 for comparison without
changing dependencies or lockfiles. Keep all other run conditions equal.
Use no concurrent pytest or benchmark workload. Do not seed normal startup;
record the actual frame counts for each run.

For each version, perform three sequences with distinct scratch cache roots:

| Start | Cache state | Required classification |
| --- | --- | --- |
| First | Empty startup frame and artifact caches | Record measured miss behavior and natural stop reason. |
| Second | Preserve the first start's cache | Claim cached playback only when the hero lookup proves a hit. If the first run cuts, record another miss. |

Wait for cache writer completion before the second start. If the first run
writes no cache, state that fact and continue collecting failure evidence.
Do not force a cache write, increase limits, or seed a fabricated cache to
make this pair pass. Keep captures long enough to include the existing STT
acceptance window after banner mount. Stop only probe-owned processes.

For every measured first start, run an uninstrumented first-start control
with a separate empty cache and the same environment. Alternate control and
instrumented order. Report timing and stop-reason differences for each pair;
do not subtract an assumed fixed probe cost. If instrumentation changes the
completion outcome, use sampled profiling to confirm the suspected stage
before calling that stage the cause.

### Acceptance criteria

- **STP-1-AC1.** With the environments above, launch through the real entry
  point and collect every stage in the measurement table. The report must
  account for prelaunch work and overlapping spans. A missing stage, unknown
  loaded TTE version, or unmeasured pacing wait fails this criterion.
  Verify from raw timings and environment metadata in the evidence directory.
- **STP-1-AC2.** Execute all three sequences per version and their controls.
  Record actual cache outcomes and instrumentation differences for every run.
  A cut start can pass this investigation criterion; a false cache-hit claim
  or missing run fails it. Verify from logs, raw timings, and terminal captures.

## STP-2 — Select the next bounded change

### Problem

The current tick-count tests do not attribute the live failure. Choosing a
rate change, parameter change, or optimization now requires an assumption
about which stage controls completion.

### Decision report

Write `specs/startup-tte-performance-verification/SUMMARY.md` with links to
raw measurements and exact reproduction commands. Compare preparation cost,
generation work, intentional pacing, composition cost, buffer starvation,
and event-loop delays. Explain which measured spans delay the failed run.
Separate observed facts from hypotheses and unknowns. Report the version
comparison and whether instrumentation changes the result.

If evidence identifies removable processing cost, propose the smallest exact
change in a follow-up implementation section or spec. Name source owners,
callers, changed behavior, regression assertions, and recovery steps before
requesting implementation. If evidence requires different limits, rate, effect
parameters, or pacing semantics, revise the owning STT requirements first.
If evidence cannot distinguish causes, name the missing measurement and
leave the cause unresolved. Do not prescribe a speculative production fix.

After an authorized fix, repeat STT-3-AC3 uninstrumented, including a proven
cache hit. Keep the original failed evidence as historical evidence. New
passing evidence must name the tested revision and both stop reasons.
Investigation completion alone changes neither STT acceptance nor archival.

### Acceptance criteria

- **STP-2-AC1.** Given STP-1 measurements, publish the decision report with
  attribution or explicit unresolved causes, supporting artifacts, and one
  bounded next action. Unsupported causal claims fail this criterion.
  Verify by checking each report claim against its linked measurements.
- **STP-2-AC2.** Compare the working diff and report with STT's behavior owners.
  The investigation must preserve their requirements and failed live status.
  Any relaxed threshold, unverified cached success, or archival closure fails
  this criterion. Verify with `git diff` and the linked STT evidence.

## Implementation order

The tasks below own investigation execution. The user authorizes this work
on 2026-10-16. Runtime evidence determines acceptance.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence or next action |
| --- | --- | --- | --- | --- | --- | --- |
| STP-T1 | STP-1-AC1 | None | Add the local measurement probe and record instrumentation. | complete | Exercise real startup; all required stages have timings. | `startup-tte-performance-verification/probe.py`; first corrected locked-version pair has no missing stages in `analysis.json`. |
| STP-T2 | STP-1-AC2 | STP-T1 | Run paired version, cache, and control measurements. | complete | Follow the run procedure; retain every run and actual cache outcome. | [Evidence](startup-tte-performance-verification/SUMMARY.md): 18 starts, six control pairs, two versions; all stop at max_wall_s. |
| STP-T3 | STP-2-AC1, STP-2-AC2 | STP-T2 | Publish attribution and the bounded next action. | complete | Check report claims and unchanged STT requirements. | [Decision report](startup-tte-performance-verification/SUMMARY.md): no production optimization selected; one bounded profiling action; STT acceptance stays failed. |

## Verification evidence

All four investigation criteria pass. See the [decision report](startup-tte-performance-verification/SUMMARY.md)
for measured attribution, raw samples, terminal captures, and unresolved causes.
This result does not pass STT-3-AC3 or close archival.

| Criterion | Result | Revision and changes | Environment | Procedure | Evidence and result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| STP-1-AC1 | passed | c58517762675 + isolated probe; production unchanged | Python 3.11.13, Textual 8.2.8, TTE 0.14.0 / 0.14.2 | `analyze.py --require-complete` | [Report](startup-tte-performance-verification/SUMMARY.md): no missing stages; pacing and overlaps measured. | No production instrumentation; pytest baseline and regression are skipped. |
| STP-1-AC2 | passed | Same revision and probe | Linux x86_64, tmux 3.4, 140 x 45 truecolor | Three first/second/control sequences per version | [Results](startup-tte-performance-verification/results.json): all 18 runs and six pairs retained; hero always misses. | No run in the final matrix is skipped. Diagnostic trials are separate. |
| STP-2-AC1 | passed | Same revision and probe | Same environments | Check claims against per-run timings | [Decision report](startup-tte-performance-verification/SUMMARY.md): composition, sleep, preparation, and scheduling observations; removable cost remains unresolved. | Sampled profile is the bounded next action, not an accepted production fix. |
| STP-2-AC2 | passed | Same revision; investigation and tracking files only | Current worktree | `git diff --exit-code` on STT owners and original evidence | [Contract check](startup-tte-performance-verification/SUMMARY.md): production, requirements, failed STT status, and archival remain unchanged. | No relaxed threshold or claimed hero cache success. |

The user authorizes investigation implementation on 2026-10-16. The probe
changes no production file. Baseline, focused pytest, and regression runs are
skipped under this spec's conditional regression rule. Python compilation,
artifact validation, local report links, shared skill links, and whitespace
checks pass. These checks do not establish current STT regression acceptance.

## Rollout and recovery

This investigation deploys no service and changes no durable user data.
Use scratch profiles and cache roots. Recover by removing only probe-owned
instrumentation and stopping probe-owned processes. Preserve evidence. A later
production optimization requires its own bounded recovery procedure.

## Open decisions

No behavior or ownership decision is required for the measurement scope.
The cause and production fix remain unknown investigation outputs. Changing
the accepted timing contract requires a revised STT spec and user approval.

## Change control

Review and authorized investigation implementation are complete. No production
optimization is authorized or selected. If follow-up work expands scope, revise
the affected criteria and mark their evidence unverified before proceeding.

## Review record

The user requests this review-fix loop on 2026-10-16. Each pass uses a fresh
reviewer. Approval does not authorize implementation or establish runtime
acceptance. STT-3-AC3 stays failed; archival stays open.

| Pass | Findings | Resolution | Spec lines after review |
| --- | --- | --- | --- |
| 1 | 0 HIGH, 0 MEDIUM, 0 LOW | No findings or rejections. Set Status to APPROVED; implementation stays not started and acceptance stays unverified. | 249 |

Documentation verification checks whitespace, local Markdown link targets,
criterion and task IDs, approval state, and the unchanged STT owner files.
Runtime tests and terminal runs are skipped because this pass changes only
documentation. Skill, memory, catalog, and handover updates are skipped under
the spec-only review scope. No new reusable runtime fact is established.
