# THQ-D9 layout removal and range-spacer cost, cold active-bash — 2026-10-19

THQ-D9 removes 26% of screen layouts per cold 160×48 active-bash run (7,086 to
5,266) and 33% of layout time (111.1 s to 74.8 s, probe clock). The latency
p95 and the largest frame gap do not change within one-run variance:
p95 737.6/749.5 ms (THQ-D7: 738.5/801.8 ms), gap 157.8/159.1 ms (THQ-D7:
164.7/161.5 ms). The 33 ms frame gap still fails.

## Change

- `_settle_layout_requests`: after an explicit window layout, a screen
  callback drops the layout requests posted before it. Screen messages run in
  order, so later requests stay. Textual's update timer repeated the layout
  before.
- `_drop_hidden_layout_requests`: at a slice end, drop requests whose widgets
  are all inside hidden group views. The reveal lays them out.
- Tests `test_regression_thq_d9_*` (2) each fail when their fix is reverted
  (2 == 1; [1] == []).

## Runs

| Run | Code | Result |
| --- | --- | --- |
| `callers-before.json` | `dc42d7c545e` | 7,086 layouts, 111.1 s; Textual timer 3,443 (forced paint 1,929, own timer 1,514) |
| `requesters-before.json` | `dc42d7c545e` | timer layouts requested only by hidden views: 1,771 (40.7 s); repeats of a window layout less than 5 ms old: 368 (12.3 s) |
| `fix/` | THQ-D9 | p95 737.6/749.5 ms, gap 157.8/159.1 ms, p99 gap 132.1/133.9 ms; passes |
| `callers-after.json` | THQ-D9 | 5,266 layouts, 74.8 s; forced-paint layouts 315, own timer 1,304 (43.8 s) |
| `gaps-after.json` | THQ-D9 | top leaf frames in blocked periods: `SpatialMap.insert` 2,460 samples, `StylesCache.set_dirty` 1,742 |
| `baseline.txt`, `final.txt` | before/after | transcript files and `test_invariants.py`: 601 passed/16 skipped, then 603 passed/16 skipped |

Benchmark command as in the THQ-D6 summary. Probe runs load the plugins in
`probes/` with `-p`. Both sampled probe runs (old and new code) fail the
retained-memory growth check; the clean benchmark passes, so the probe causes
it (inference).

## Range spacers (option b)

`probes/spacer_cost.py`: one full reflow of a 15-entry panel takes p50
7.17 ms with 1-row spacers and 9.15 ms with 30,600-row spacers (200
iterations). With a 100×1,000 spatial grid (`probes/spacer_grid.py`), the
30,600-row case takes 7.77 ms. `StylesCache.set_dirty` adds every row number
of a refreshed spacer region to a set.

## Not verified

- One run per row; p95 variance between runs is at least 20 ms.
- Why fewer layouts do not lower p95 is not measured.
- Real terminal output cost is not included.
