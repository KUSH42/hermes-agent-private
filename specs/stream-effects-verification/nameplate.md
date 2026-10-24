# SEN verification evidence

SEN-1-AC1 and SEN-1-AC2 pass. The tested source is base `bc67931a571`
plus this task's nameplate cache and tests on `dev`. The environment is
Linux, Python 3.11.13, the repository venv, and mounted Textual hosts.
[Motion concept](../../docs/motion-concept.md) CHROME, M-1 through M-3,
M-5, and M-7 retain their existing contracts. Palette interpolation,
rounding, shared-clock eligibility, and compositor traversal stay unchanged.

## Criterion evidence

Both criteria have functional and measurement evidence.

| Criterion | Result | Evidence |
| --- | --- | --- |
| SEN-1-AC1 | passed | Four named SEN checks in `tests/tui/test_nameplate.py` pass individually and in the bounded final run. One, three, and ten mounted rules share one construction in startup, active pulse, morph, glitch, idle pulse, and shimmer. Fixed pre-change snapshots preserve text and spans. Skin and text setters invalidate without a tick; consumer mutation cannot change another result. Hidden consumers cause zero periodic construction across ten frame advances. Unmount clears the frame and palette, and remount reconstructs current content. |
| SEN-1-AC2 | passed | All 18 state/consumer cells pass the 30-pair benchmark. At ten consumers, expensive constructions fall from ten to one per revision, a 90% reduction. Each P95 meets its per-cell bound. Raw samples include title composition, lazy construction, and Text copies. |

`AssistantNameplate` owns one `_prepared_frame` and one `_palette_styles`
tuple. State, sampling, palette, and synchronous setter paths invalidate
prepared appearance. `TitledRule._render_normal` appends the title to its
own Text; `Nameplate.render` returns a copy so callers cannot mutate the
owner's frame. The hidden owner retains the existing `_frame_visible`
eligibility check. This change adds no registry or traversal strategy.

## Paired mounted benchmark

The stored sample base names the immutable pre-change source. Run from the
repository root with the same interpreter for both variants.

```bash
PYTHONPATH=. venv/bin/python specs/stream-effects-verification/nameplate_probe.py --base bc67931a571 --output /tmp/sen-new-samples.json
```

[Raw paired samples](nameplate-samples.json) record one warm-up and 30 pairs
per state and consumer count. Every pair advances to a controlled revision
before timing each variant. The first lazy construction and every consumer
copy/composition are inside timing. Before/after order alternates. P95 is
the 29th ascending sample. Each variant uses a lightweight construction
counter; rendering code has no mock instrumentation during timing.
Every paired composed output matches in text and spans.

| State | Consumers | Before P95 (ms) | After P95 (ms) | Target |
| --- | ---: | ---: | ---: | --- |
| startup | 1 | 0.813 | 0.748 | passed |
| active | 1 | 0.575 | 0.593 | passed |
| morph | 1 | 0.553 | 0.560 | passed |
| glitch | 1 | 0.549 | 0.571 | passed |
| pulse | 1 | 0.551 | 0.562 | passed |
| shimmer | 1 | 0.560 | 0.610 | passed |
| startup | 3 | 2.067 | 1.693 | passed |
| active | 3 | 1.650 | 1.627 | passed |
| morph | 3 | 1.637 | 1.614 | passed |
| glitch | 3 | 1.617 | 1.614 | passed |
| pulse | 3 | 1.685 | 1.620 | passed |
| shimmer | 3 | 1.652 | 1.621 | passed |
| startup | 10 | 15.394 | 5.668 | passed |
| active | 10 | 6.284 | 6.085 | passed |
| morph | 10 | 5.690 | 5.617 | passed |
| glitch | 10 | 5.666 | 5.619 | passed |
| pulse | 10 | 5.714 | 5.632 | passed |
| shimmer | 10 | 5.738 | 5.621 | passed |

The initial diagnostic uses Mock call recording in the candidate builder.
That adds asymmetric timing overhead, so it cannot establish acceptance.
The recorded run replaces both counters with matching lightweight
functions; it changes no production rendering logic. No live CPU or input
latency claim follows. SEA-3 owns combined terminal performance and remains
unverified.

## Regression checks, hygiene, and recovery

The shared [regression summary](set-sen-regression-summary.txt) and
[SET regression procedure](tte.md#regression-checks-and-limits) own exact
commands and the baseline comparison. The bounded final run reports
376 passed, 12 failed, and zero skips. Nine failures match baseline;
three new exception-annotation failures pass focused corrections afterward.
All four SEN cases and all 11 SET cases pass in the broad run. Only
exception comments change in production after that run. No third bounded
run occurs. The default full suite stays excluded because it includes the
prohibited whole TUI suite. Each invariant has passing broad or focused
evidence; no full-suite success is claimed.

The TUI skill and frame scheduling reference record reusable cache and
lifecycle behavior. `agents-links check` passes. Project, feedback, user,
and reference memory writes are skipped: versioned owners contain all new
facts and no new preference or external pointer needs a memory entry.
Existing memory indexes need no synchronization. No dependency or durable
data changes occur. Recovery reverts the cache and its invalidation paths
together. Existing nameplate best-effort catches for teardown, motion lookup,
and refresh fan-out retain their comments or traceback logs.
