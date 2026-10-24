# THQ-D8 frame-gap profile, cold active-bash — 2026-10-20

The benchmark measures p95 and the frame gap while `tracemalloc` traces
every allocation. Tracing makes the paint path about four times slower.
Without tracing, the same code gives p95 143.1/143.7 ms and a largest frame
gap of 66.8/75.0 ms (traced: 666.7/682.6 ms and 183.7/196.1 ms). The gap
still fails the accepted 33 ms. Two units fill the untraced gaps: full
(generation 2) garbage collections, about 28 ms each, and the reconcile
pass end. Both next changes need a user decision. No production code
changes in this step.

## Method

Code: `0338936da0e` (THQ-D10 code; later commits change only documents).
Benchmark command as in the THQ-D6 summary, run alone, with probe plugins
from `probes/` loaded through `PYTHONPATH=probes` and `-p <plugin>`. Each
`*-machine.txt` file records time, load, and the top processes.

- `probes/gap_units.py`: records every compositor paint and every
  event-loop callback during the timed movements. For a task step, it
  records where the task resumed and where it suspended; that pair names the
  work unit. It names the callback with the most time inside each gap
  above 33 ms. With `GAP_SAMPLER=1`, a thread samples the main thread every
  0.5 ms (`GAP_DEEP=n` keeps the n callees below the innermost Hermes frame).
  The later version also times each garbage collection (`gc.callbacks`).
- `probes/no_tracemalloc.py`: diagnostic only. It disables
  `tracemalloc.start` and replaces the retained-memory snapshots with empty
  ones, so the memory checks verify nothing in that mode.
- `probes/spacer_heights.py`: records spacer heights and mounted widgets
  after each movement.

The probes that keep records fail the retained-memory growth check, as in
the THQ-D9 and THQ-D10 probe runs.

## Traced runs (benchmark as committed)

| Run | Code | p95 ms | Largest gap ms |
| --- | --- | --- | --- |
| `head-same-load` | `0338936da0e` | 666.7/682.6 | 183.7/196.1 |
| `spacer-run` | + `spacer-cache.patch` | 598.5/594.9 | 149.0/137.6 |
| `units` (probe) | `0338936da0e` | 779.9/781.2 | 186.5/200.1 |

Fact (`units.json`, `deep.json`): every traced gap above 33 ms is
main-thread work, not idle time with Textual's batch open. Three steps of
the reconcile task (`TranscriptWindowController._run`) block them:

| Unit (resume → suspend, `window.py` lines) | Gaps | Largest ms |
| --- | --- | --- |
| mount (351) → next slice `sleep(0)` (1427): slice work and the per-frame paint | 868 | 83 |
| slice `sleep(0)` (1427) → `restore_anchor` paint wait (924): pass end | 197 | 182 |
| mount (351) → `restore_anchor` paint wait (924): pass end | 78 | 175 |

In the traced pass end, about 48 ms per gap is `StylesCache.set_dirty`.
`Widget._set_dirty()` marks every row of a refreshed widget, and a
`RangeSpacer` is as tall as its unloaded range (up to 30,686 rows here,
`spacer-heights.json`). `spacer-cache.patch` gives the spacer a styles cache
that clears instead of marking rows; its regression test fails without it,
and the transcript files and `test_invariants.py` pass with it (605 passed,
16 skipped; baseline 604 passed, 16 skipped).

## Untraced runs (`no_tracemalloc.py`)

| Run | Code | p95 ms | Largest gap ms | Dropped frames |
| --- | --- | --- | --- | --- |
| `untraced-head` | `0338936da0e` | 143.1/143.7 | 66.8/75.0 | 27/36 |
| `untraced-spacer` | + `spacer-cache.patch` | 142.7/142.4 | 76.0/68.8 | 32/35 |
| `untraced-gc` (probe) | `0338936da0e` | 144.9/155.7 | 73.5/76.0 | — |

Fact: untraced, the spacer patch changes neither p95 nor the gap. At 30,700
rows, one `set_dirty` takes 0.21 ms plain and 3.50 ms traced; one spatial-map
insert takes 0.39 ms plain and 3.02 ms traced. The patch is not committed.
Its cost grows with the unloaded range, so it can matter for larger archives;
this is not measured.

`untraced-gc.json`, 200 movements, 273 gaps above 33 ms (12,481 ms in total):

| Collections during movements | Count | Total ms | Largest ms |
| --- | --- | --- | --- |
| generation 0 | 19,904 | 561 | 0.5 |
| generation 1 | 1,815 | 457 | 1.3 |
| generation 2 | 155 | 4,280 | 34.3 |

- Fact: each of the 12 largest gaps (71–76 ms) contains exactly one
  generation 2 collection; collection time inside them is 29–35 ms.
- Fact: garbage collection fills 3,651 ms (29%) of the gap time above 33 ms.
- Fact: the pass-end units block 183 of the 273 gaps; without collections
  they average about 18 ms per gap (`untraced-gc.json`, unit totals).
- Inference: without generation 2 collections, the largest gaps fall to
  about 40–45 ms, still above 33 ms. Not measured.

## Open decisions (user)

1. Benchmark method: time p95 and the frame gap in a run without
   `tracemalloc`, and keep the retained-memory checks in a traced run. The
   THQ-D4 matrix values and the 1,300 ms target were set under tracing.
2. Generation 2 collections: options are `gc.freeze()` after startup or
   after a history load, a higher generation 2 threshold, or a collection at
   idle time. Each changes process-wide memory behavior.
3. Pass end: the step from the last mount to the `restore_anchor` paint wait
   runs two full screen layouts per `_geometry_update` and two in
   `restore_anchor`, without a yield. Splitting it must not let
   a paint show the reader's row before the restore.

## Not verified

- One run per variant; run-to-run variance is at least 20 ms traced and is
  not measured untraced.
- The probe itself adds work to every callback; probe gaps run 2–19 ms above
  plain runs.
- The generation 2 collection cost in a real `hermes` session.
- Real terminal output cost is not included.
