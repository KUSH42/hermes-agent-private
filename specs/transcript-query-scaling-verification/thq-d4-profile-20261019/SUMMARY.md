# THQ-D4 cold active-bash profile — 2026-10-19

Most cold 160×48 time goes to full-screen layout passes at reconcile slice
ends. Each slice end runs two `screen._refresh_layout` calls, and the next
geometry read rebuilds Textual's full compositor map over every mounted
widget. With `reconcile_slice_ms = 8`, one history view takes longer than a
slice, so a slice ends after almost every view: about 27 slice ends for
each movement. This is a diagnostic run; its latency values are not
acceptance evidence.

## Command

Revision `9d080b133ad` (runtime code same as `7030f9c3014`; later commits
add only documents and a comment), Python 3.11.13, Textual 8.2.8,
i7-14700K. Environment matches `scripts/run_tests.sh` (`TZ=UTC`,
`LANG=C.UTF-8`, `PYTHONHASHSEED=0`, live guard plugin). The time limits are
raised to 1,800 s for this run only, because the profiler adds overhead.

```
HERMES_HISTORY_BENCHMARK=1 HERMES_TEST_TIMEOUT_SECONDS=1800 \
HERMES_HISTORY_BENCHMARK_RESULTS=<this directory>/result \
venv/bin/python -m cProfile -o <this directory>/profile.prof -m pytest -o addopts= -n 0 \
  --timeout=1800 --timeout-method=signal -m "not integration" --tb=short -q -rA -p no:cacheprovider \
  "tests/tui/test_transcript_resources.py::test_history_workloads_meet_local_latency_targets[cold-terminal_size1-active-bash]"
venv/bin/python rank_profile.py profile.prof
venv/bin/python profile_callers.py profile.prof "<function pattern>"
```

`profile.log` reports `1 failed in 487.77s`. Under the profiler, p95 is
1,572.6/1,583.8 ms, about 25% above the unprofiled 1,257.4/1,282.1 ms.

## Findings (cumulative seconds of 482.5 profiled seconds)

| Path | Calls | Time | Note |
| --- | --- | --- | --- |
| `window.reconcile` | 18,429 | 205.1 | Includes the paths below |
| `_end_paint_slice` → `_geometry_update` → `screen._refresh_layout` | 5,349 slice ends; 11,480 layouts | 78.5 | About 27 slice ends per movement |
| `Widget.region` → `Compositor.find_widget` → `full_map` rebuild | 11,110 rebuilds | 91.1 | A `refresh()` reads `size`; after a reflow, the full map is invalid, so the read rebuilds it for every mounted widget |
| `Compositor.render_full_update` | 7,317 | 175.2 | Full-screen renders, one for each slice-end paint |
| `rich.syntax.Syntax.lexer` → `pygments.get_lexer_by_name` | 29,083 | 14.8 | No lexer cache; `transcript/replay.py:177` passes a language name |

- Fact: `test_regression_thq_d3_cold_pass_layouts_do_not_scale_with_mounted_views`
  reconciles in a single slice, so it does not cover the per-view slice
  ends in the benchmark.
- Fact: the benchmark runs `tracemalloc` during every timed movement.
  `cProfile` does not show the cost of tracemalloc; production does not run
  it. Measured latency is therefore higher than production latency by an
  unknown amount.
- Inference: about 22 fewer slice-end layouts per movement saves about
  250 ms per movement (22 × 14.7 ms profiled ÷ 1.25 overhead).
