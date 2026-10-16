# Startup TTE performance evidence

The investigation passes all four STP criteria. All 18 terminal starts stop at
`max_wall_s`; STT-3-AC3 remains failed. No production optimization is selected.
The removable share of composition cost and the cause of callback stalls remain
unresolved. Terminal paint rate remains unverified.

## Environment and reproduction

Measurements use revision `c58517762675cff09b9f99e59263b2cb2afee6d1` on `dev`,
with this repository-local probe and no production changes. The machine runs
Linux 6.8.0-146-generic on an Intel Core i7-14700K with 28 logical CPUs,
Python 3.11.13, Textual 8.2.8, and tmux 3.4. Each terminal has 140 columns and
45 rows, `TERM=xterm-256color`, and `COLORTERM=truecolor`.

[Environment metadata](environment.json) records the exact scratch config.
[Each raw run](results.json) identifies its probe SHA-256. Per-run metadata
records the distribution version and loaded module path. `isolated-tte/` maps
to `/tmp/hermes-stt-tte-0140/`; repository-relative `venv/` identifies 0.14.2.
Both packages lack `terminaltexteffects.__version__`; distribution metadata
provides the version. No dependencies or lockfiles change.

Run from the repository root, with local TTE 0.14.2 installed:

```bash
uv pip install --target /tmp/hermes-stt-tte-0140 terminaltexteffects==0.14.0
venv/bin/python specs/startup-tte-performance-verification/run.py \
  --locked-tte /tmp/hermes-stt-tte-0140
venv/bin/python specs/startup-tte-performance-verification/analyze.py \
  --require-complete
```

The runner creates a fresh scratch profile for each start. First and second
starts share one empty-at-first cache root; controls use distinct empty roots.
The runner executes all 0.14.0 sequences before 0.14.2. Odd sequences use
control, first, second order; even sequences use first, control, second order.
It does not seed random generation. No pytest or benchmark runs concurrently.

Each process calls `hermes_cli.main.main` with
`hermes chat --provider custom --model synthetic-model`. That public dispatcher
reaches `HermesCLI.run`, `HermesApp`, and
`show_banner_with_startup_effect(tui=True)`. It enables the Hermes hero and
logo, disables reduced motion, uses loopback port 9, and sends no user message.
It never uses the Ink flag. Provider credentials use synthetic values.
The runner stops only its own tmux socket. Scratch profiles and cache files
remain outside the repository.

## Instrumentation and evidence coverage

[probe.py](probe.py) adds an abstract syntax tree (AST) import hook inside the
probe process for `cli`, `tte_runner`, and TTE's terminal module. It retains
original calls, thread owners, pacing, output, and stop checks. It does not move
`_pre_start`. Timed wrappers store samples in memory and write after startup
returns. The collector joins producers before cache writers. Controls run the
same dispatcher, log observer, and terminal captures without the AST hook.

Each `runs/<run>.json.gz` contains metadata, raw monotonic offsets and durations,
and stage aggregates. Aggregates retain count, total, median, nearest-rank p95,
maximum, and exclusive total. Nested spans subtract children on the same thread.
Per-frame iterator advances, sleeps, composition steps, callbacks, successful
submissions, and successive intervals remain available. Relative offsets
reconstruct overlaps; they are not durable wall-clock timestamps. Run metadata
and terminal captures use UTC RFC 3339 timestamps ending in `Z`.

[analysis.json](analysis.json) retains every run's stage aggregates, thread
breakdown, frame counts, cache outcomes, adoption state, and pair comparison.
The final `--require-complete` check passes: 18 runs, six pairs, no missing
required stage, two separate cache results per measured run, 25 post-fade
frames per measured run, and frame counts and elapsed times matching logs.
[analyze.py](analyze.py) owns that check.

Preparation records entry, prelaunch start and worker, mount and width waits,
prelaunch join, artifact preparation, cache lookup, `_pre_start`, producer
start, prefetch, and timer installation. Generation records setup, effect
construction, iterator initialization, first and subsequent advances, TTE
sleep, raw frames, and exhaustion separately. Thread names distinguish
prelaunch work from adopted or fresh production. Every measured run uses the
banner template; fallback ANSI parsing executes zero times.

Composition records background stripping, splice, Rich-to-Content conversion,
line formatting, strip construction, append, and post-fade construction.
Playback records callbacks, successful submissions, empty-buffer decisions,
callback duration, and intervals. The existing log's elapsed metric remains
first-to-last normal submission time. A successful `set_frame` proves
submission only.

For each run, `runs/<run>-captures.json.gz` retains 175 timestamped ANSI
captures over 18 seconds, including more than eight seconds after mount.
`runs/<run>.log` retains exact startup log records. Those existing log records
use their original local timestamp format; capture and run metadata supply UTC.
Capturing every 0.1 seconds cannot establish per-frame terminal paint rate.
The recorded white-redraw matches are observations at that sampling interval.

## Terminal results and instrumentation comparison

The following table links each raw measurement. Cache columns show hero and
logo results separately. Controls have no timed cache hook; their hero miss
classification follows the empty cache and absence of a hero-hit log.

| Run | Submitted frames | Elapsed, s | Stop | Hero / logo cache | White captures |
| --- | --- | --- | --- | --- | --- |
| [0.14.0-1-control](runs/0.14.0-1-control.json.gz) | 302 | 6.48 | max_wall_s | miss / unmeasured | 0 |
| [0.14.0-1-first](runs/0.14.0-1-first.json.gz) | 308 | 6.45 | max_wall_s | miss / miss | 0 |
| [0.14.0-1-second](runs/0.14.0-1-second.json.gz) | 304 | 6.55 | max_wall_s | miss / hit | 0 |
| [0.14.0-2-first](runs/0.14.0-2-first.json.gz) | 335 | 7.00 | max_wall_s | miss / miss | 1 |
| [0.14.0-2-control](runs/0.14.0-2-control.json.gz) | 304 | 6.53 | max_wall_s | miss / unmeasured | 0 |
| [0.14.0-2-second](runs/0.14.0-2-second.json.gz) | 324 | 6.85 | max_wall_s | miss / hit | 0 |
| [0.14.0-3-control](runs/0.14.0-3-control.json.gz) | 302 | 6.45 | max_wall_s | miss / unmeasured | 0 |
| [0.14.0-3-first](runs/0.14.0-3-first.json.gz) | 326 | 6.93 | max_wall_s | miss / miss | 0 |
| [0.14.0-3-second](runs/0.14.0-3-second.json.gz) | 317 | 6.83 | max_wall_s | miss / hit | 0 |
| [0.14.2-1-control](runs/0.14.2-1-control.json.gz) | 308 | 6.63 | max_wall_s | miss / unmeasured | 0 |
| [0.14.2-1-first](runs/0.14.2-1-first.json.gz) | 308 | 6.62 | max_wall_s | miss / miss | 0 |
| [0.14.2-1-second](runs/0.14.2-1-second.json.gz) | 313 | 6.69 | max_wall_s | miss / hit | 0 |
| [0.14.2-2-first](runs/0.14.2-2-first.json.gz) | 315 | 6.85 | max_wall_s | miss / miss | 0 |
| [0.14.2-2-control](runs/0.14.2-2-control.json.gz) | 297 | 6.42 | max_wall_s | miss / unmeasured | 0 |
| [0.14.2-2-second](runs/0.14.2-2-second.json.gz) | 318 | 6.87 | max_wall_s | miss / hit | 0 |
| [0.14.2-3-control](runs/0.14.2-3-control.json.gz) | 301 | 6.53 | max_wall_s | miss / unmeasured | 0 |
| [0.14.2-3-first](runs/0.14.2-3-first.json.gz) | 315 | 6.63 | max_wall_s | miss / miss | 0 |
| [0.14.2-3-second](runs/0.14.2-3-second.json.gz) | 313 | 6.60 | max_wall_s | miss / hit | 0 |

Every measured first start misses both caches. Every measured second start
misses the hero cache and hits the logo cache. Each first start writes one
logo cache file; the joined cache writer reports completion and file existence.
No hero cache write occurs because the hero hits the wall limit. The second
start is never evidence of cached hero playback. No limits or writes are
forced to change that outcome.

Pair differences below use the original logged elapsed metric. Frame counts
also change because generation is unseeded and the budget cuts each run.
These differences are not a fixed measurement overhead or a matched-work
performance estimate.

| TTE | Sequence | Instrumented minus control, s | Control / instrumented stop |
| --- | --- | --- | --- |
| 0.14.0 | 1 | -0.03 | max_wall_s / max_wall_s |
| 0.14.0 | 2 | +0.47 | max_wall_s / max_wall_s |
| 0.14.0 | 3 | +0.48 | max_wall_s / max_wall_s |
| 0.14.2 | 1 | -0.01 | max_wall_s / max_wall_s |
| 0.14.2 | 2 | +0.43 | max_wall_s / max_wall_s |
| 0.14.2 | 3 | +0.10 | max_wall_s / max_wall_s |

Instrumentation changes no completion outcome: every control and measured
first start hits `max_wall_s`. No sampled-profile confirmation is required by
that condition in STP-1. The elapsed differences range from -0.03 to +0.48 s;
no fixed probe cost is subtracted. Both versions fail under equal configured
conditions. These samples do not establish that the versions have identical
performance or identify a version-specific cause.

## Attribution

The following totals belong only to `hermes-tte-producer`. Composition totals
include post-fade frames, which run after the hero's stop decision. They must
not be treated as work completed before the seven-second boundary. The
individual stages are disjoint; their parent spans and other threads overlap.

| Main-producer stage | Total range across 12 measured runs, s |
| --- | --- |
| `composition.strip_background` | 0.036–0.046 |
| `composition.splice` | 1.157–1.459 |
| `composition.rich_to_content` | 0.573–1.068 |
| `composition.cached_strips._lines` | 0.247–0.969 |
| `composition.cached_strips._strips` | 1.403–2.424 |

The next table compares preparation, composition, intentional sleep, and
playback delays. Composition sums the five disjoint stages above. Iterator
work subtracts measured TTE sleep, but still includes scheduler waits.
It is wall time, not a CPU measurement. Strip preparation includes both line
formatting and strip construction.

| Run | Budget before producer, s | Composition, s | TTE sleep, s | Iterator excluding sleep, s | Maximum frame interval, ms | Empty callbacks |
| --- | --- | --- | --- | --- | --- | --- |
| 0.14.0-1-first | 0.776 | 4.179 | 2.016 | 0.113 | 229.3 | 0 |
| 0.14.0-1-second | 0.723 | 4.160 | 2.065 | 0.129 | 234.6 | 0 |
| 0.14.0-2-first | 0.347 | 4.326 | 2.302 | 0.168 | 260.1 | 0 |
| 0.14.0-2-second | 0.547 | 4.610 | 1.887 | 0.128 | 265.5 | 0 |
| 0.14.0-3-first | 0.573 | 4.631 | 1.931 | 0.174 | 267.5 | 0 |
| 0.14.0-3-second | 0.523 | 5.090 | 1.529 | 0.186 | 254.7 | 0 |
| 0.14.2-1-first | 0.579 | 4.453 | 1.868 | 0.147 | 242.4 | 0 |
| 0.14.2-1-second | 0.468 | 5.147 | 1.300 | 0.170 | 243.2 | 1 |
| 0.14.2-2-first | 0.389 | 4.672 | 1.810 | 0.192 | 268.3 | 0 |
| 0.14.2-2-second | 0.669 | 4.430 | 2.045 | 0.186 | 270.4 | 0 |
| 0.14.2-3-first | 0.530 | 4.320 | 2.070 | 0.175 | 264.2 | 0 |
| 0.14.2-3-second | 0.764 | 4.194 | 2.002 | 0.205 | 244.5 | 0 |

The observations support these conclusions:

- `_pre_start` precedes the main producer by 0.347–0.776 s. The 0.3-second
  prelaunch join and remaining artifact preparation consume that wall budget.
  The raw spans identify both overlapping artifact calls; their totals must
  not be added across threads.
- Every measured prelaunch worker emits four hero frames and five logo
  frames. The existing logo prefetch keeps four of its five frames. Playback
  adopts neither prelaunch generator in these runs: its join times out before
  the worker finishes. Fresh producer initialization repeats the work. This
  is observed startup overlap, not a new producer-retirement proposal.
- Main-producer iterator work excluding TTE sleep is 0.113–0.205 s.
  Intentional sleep is 1.300–2.302 s. Calling iterator advance CPU cost would
  incorrectly include that deliberate wait.
- Full-banner composition takes several seconds per run. Strip construction
  has the largest measured composition total. The wall budget expires before
  natural hero exhaustion. Post-fade then adds 25 frames outside that stop
  decision. Only each run's ordered same-thread spans explain its timeline;
  logo and event-loop times cannot be added to the hero totals.
- Eleven measured runs have no empty-buffer callback; one has one. Buffer
  starvation does not explain the repeated long playback. Maximum successful
  submission intervals reach 0.270 s while callback bodies stay much shorter.
  The raw callback and frame intervals expose scheduling stalls between calls.
  Their cause remains unresolved; these measurements do not distinguish
  garbage collection, thread contention, other app work, or external load.

Preparation, repeated composition, deliberate pacing, and callback delays all
contribute to the failed path. The report does not assign all elapsed time to
one CPU hotspot. It does not claim that removing one measured span guarantees
STT acceptance.

## Decision and one bounded next action

No production change is selected. Stage timings locate expensive composition,
but do not prove which part is removable while preserving rendering and event
loop responsiveness. In particular, deleting cached-strip preparation could
move the same work onto the event loop. That proposal has no passing evidence.

The next bounded action is a sampled profile of all startup threads during
three locked-version, uninstrumented, empty-cache starts. Correlate the samples
with timestamped garbage-collection start and stop events and the existing
completion log. Keep rates, limits, effect parameters, and pacing unchanged.
Measure whether `_FormattedLine.to_strip`, Rich style conversion, or another
owner accounts for strip construction and the 0.2-second callback gaps. Report
missing sample coverage instead of selecting a fix from a function name.

Source owners for that follow-up are `cli.py::_produce`, its prelaunch drain,
and `_process_raw_frame`; they call Textual `Content.from_rich_text`,
`Content._wrap_and_format`, and `_FormattedLine.to_strip`. The immediate
consumer is `_CachedStripsVisual`, then `_tick` and
`StartupBannerWidget.set_frame`. A later optimization must name its exact
replacement and preserve equivalent strip cells, styles, geometry, raw cache
contents, post-fade, and stop checks. Regression assertions belong in the
existing startup pipeline, prelaunch, parallel-TTE, and timing test modules.
The bounded STT regression list remains owned by STT-3-T3.

The missing sampled profile blocks a production optimization decision, not
completion of this investigation. No follow-up implementation is authorized
by this report. Before implementing an optimization, define its bounded diff,
regression assertions, and recovery steps. After an authorized fix, repeat
STT-3-AC3 without instrumentation and prove the hero cache hit. STT timing
requirements and archival remain unchanged.

## Diagnostic trials and verification

[pilot/results.json](pilot/results.json) records an initial control and two
invalid instrumented starts. A double-underscore helper triggers Python class
name mangling and `NameError`; those starts stop with `error`. The source
hash identifies that instrumentation. An additional control attempt has no
aggregate artifact because metadata accessed the absent `__version__`
attribute. It is excluded from the 18-run matrix.

[coverage-trial/results.json](coverage-trial/results.json) records a later
partial sequence. Its probe snapshots before the entry method returns and
misses the `_load_logo` alias. [Coverage analysis](coverage-trial/analysis.json)
records the missing entry stage. The runner is interrupted during the next
start; that incomplete start is not accepted evidence. The final probe waits
for entry completion, measures the logo alias, and records annotated adoption
slots. No final measured run has a missing stage. Cleanup finds one idle process
from the interrupted coverage trial after the final matrix and stops it.
The runner now records its pane PID and sends SIGTERM after stopping its own
tmux server, including when an interrupted trial survives server shutdown.
An isolated child-process check verifies that cleanup path. This runner-only
change does not alter the recorded probe hash or measured startup path.

The final matrix uses probe SHA-256
`fe5a241f256414bea5b6d253a1f337dae524f5887bc38b373bd056f7b499dee5`.
Final artifact validation, Python compilation, local report-link checks,
`git diff --check`, and `agents-links check` pass. No automated test changes
occur. Baseline, focused pytest, and full pytest runs are skipped: the probe
changes no production files, and the spec requires the STT regression list
only if instrumentation changes production code. The full TUI suite remains
prohibited. This skip does not establish current regression acceptance.

`git diff --exit-code` passes for the production owners, timing spec,
original STT evidence, motion concept, and dependency files. The unrelated
pre-existing `AGENTS.md` edit remains outside this work. The report cites
`docs/motion-concept.md` BANNER, M-3, M-5, D-10, and FM-M-3 without changing
those contracts.

## Acceptance and recovery

All investigation criteria pass on the revision and probe above:

| Criterion | Evidence and result |
| --- | --- |
| STP-1-AC1 | Raw samples and `analysis.json` cover required stages, versions, intentional sleep, prelaunch, and overlaps. |
| STP-1-AC2 | `results.json` and per-run captures retain all 18 starts, controls, cache outcomes, and six pair comparisons. |
| STP-2-AC1 | Attribution above separates observations and unknowns; the sampled-profile action has one bounded scope. |
| STP-2-AC2 | Contract diff checks pass; STT-3-AC3 stays failed and archival stays open. |

The investigation deploys no service and changes no durable user data.
Recovery consists of stopping only probe-owned tmux servers and discarding
its scratch profiles and caches. Preserve the evidence. There is no
production patch to roll back. The TUI skill records reusable probe details;
existing project memory receives the current result. No new feedback, user,
or reference memory is required. No push runs.
