# THQ-D3 cold latency diagnosis — 2026-10-19

THQ-D3 is in progress and paused for a user decision. The diagnosis
identifies the dominant cold-seek cost, but no production change is
committed. THQ-AC3 still fails. Every timing below is diagnostic and cannot
pass THQ-AC3. The probe runs marked "concurrent" shared the machine with
other runs.

All runs use `b541030bf8f` with an unchanged runtime tree. Python is
3.11.13 and Textual is 8.2.8. The focused node is
`tests/tui/test_transcript_resources.py::test_history_workloads_meet_local_latency_targets[cold-terminal_size1-mixed-session]`.
Every command uses `scripts/run_tests.sh -n 0`, `HERMES_HISTORY_BENCHMARK=1`,
and a 600-second alarm (`HERMES_TEST_TIMEOUT_SECONDS=600`, `--timeout=600`).
The longer alarm lets diagnostic runs finish; it does not change acceptance.
`PYTHONPATH` points to this directory or to `continuation-20261019` for
`thq_layout_callers`.

## Findings

Facts:

1. Cold cost grows with the number of views that one seek mounts. The row
   budget is `panel height × (1 + 2 × overscan_viewports)` (`window.py`
   `reconcile`, `needed_rows`). Turn fixtures have small entries, so the
   budget mounts 7 views at 80×24 and 19 views at 160×48. Median seek time is
   526 ms and 1,353 ms. The marginal cost is about 68 ms per mounted view.
   Large-entry fixtures fill the budget with few views and pass.
2. Each mounted view causes two full layouts and two full compositor
   renders. `_admit_view` mounts the view, then `_geometry_update` runs an
   explicit `screen._refresh_layout()`. Inside `batch_update`, Textual's
   `_refresh_layout` queues `_compositor_refresh` with `call_later`
   (`textual/screen.py` about line 1387). The explicit layout does not clear
   `screen._layout_required`, so the next `_on_timer_update` lays out and
   renders again. Per 160×48 seek, the layout probe records about 22 timer
   layouts (about 410 ms) and 20 geometry layouts (about 230 ms). The CPU
   profile records 8,798 full renders over 203 seeks, about 43 per seek.
3. The benchmark app is a plain Textual `App`. Each code row in
   `HistoricalSegment.render_line` calls `get_css_variables()`, which
   regenerates the design. This takes 37.6 of the 390 profiled seconds.
   Production `HermesApp.get_css_variables` (`hermes_cli/tui/app.py`)
   memoizes the result and clears it on skin change, so production does not
   pay this cost. Each code line is its own segment widget, so a per-widget
   cache saves nothing.
4. Rich resolves a Pygments lexer on every code row (`get_lexer_by_name`,
   11.5 profiled seconds). Production pays this cost.

Inference: the per-view frames are the scaling cost. Removing them is the
fix that holds as views grow; per-row savings only move the case near the
target.

## Probe results (p95 ms, cycle 1/cycle 2; target 1,300)

| Run | Probe (`thq_cold_probes.py`, `THQ_PROBES`) | Result | Log |
| --- | --- | --- | --- |
| Renewal baseline | none | 1,459.5/1,448.0, alarm | `../renewal-20261019/resources.log` |
| Layout callers | none (`thq_layout_callers`) | 1,353 median per seek | `mixed-probe.log`, `mixed-layout-callers.json.gz` |
| Layout callers, 80×24 | none | 526 median per seek | `mixed80-probe.log`, `mixed80-layout-callers.json.gz` |
| CPU profile | `thq_cold_cpu_probe.py` | profiled, fails | `mixed-cpu.log`, `mixed-cpu-top.txt` |
| P1, concurrent | `theme` (CSS memo and lexer cache) | 1,305.8/1,282.8, fail | `probe-theme.log` |
| P2a | `batch` across the whole pass | target off screen, fail | first run, overwritten by P2b |
| P2b, concurrent | `batch`, ended before the final restore | 1,329.2/1,343.4, fail | `probe-batch.log` |
| P1+P2b, concurrent | `theme,batch` | 1,197.2/1,197.2, pass | `probe-theme-batch.log` |
| CSS memo, alone | `css` | 1,264.6/1,294.0, pass | `probe-css.log` |
| CSS memo and lexer, alone | `css,lexer` | 1,297.4/1,323.6, fail | `probe-css-lexer.log` |

The last two rows differ only by the lexer cache, which cannot add work.
Inference: run-to-run noise is about ±30 ms, so a result near 1,300 ms is
not stable acceptance. P2a shows a hard constraint: the final
`restore_anchor` must run after the batch ends, or the anchor uses stale
geometry and the target lands at y=310 outside the 48-row viewport.

Owner baseline before any change: `test_transcript_window.py`,
`test_transcript_replay.py`, and `test_transcript_frame_continuity.py`
report 85 passed in 49.46 seconds with no skips (`baseline-owner.log`). A
per-widget theme cache was tried and reverted, for the reason in finding 3.

## Decision needed before the next change

Recommended: a slice-bounded paint batch in `reconcile`. Within each
`reconcile_slice_ms` slice (8 ms in `policy.py`), hold one Textual batch.
Run the per-view anchor holds once at the slice end, and end the batch
before the final `restore_anchor`. The screen then paints at most once per
slice, not twice per view. Progressive fill and the live-tail motion group
(`docs/motion-concept.md`, STREAM archive presentation group) keep painting
at slice cadence. This changes frame behavior, so it needs user approval and
TVV frame evidence.

Separate, also needs approval: make the benchmark app use the production
CSS-variable memo instead of a plain `App`. This is a fidelity fix for the
harness, not a runtime fix. Alone, it leaves the case at the target
boundary.

Low value, safe: a module-level lexer cache by language name.

Not recommended: clearing Textual's private `_layout_required` after the
explicit layout. Policy limits stay unchanged in every option.

## Next actions

1. Get the user's decision on the slice batch and the benchmark CSS memo.
2. If approved, implement it. Add a regression test that counts layouts or
   renders per pass. Run the owner files above and the frame tests.
3. Run cold 160×48 mixed-session and active-bash with no probe loaded and the
   300-second alarm. Active-bash has no probe run yet; finding 1 predicts the
   same cause because it shares the turn targets.
4. Then THQ-D4: the full 16-case matrix and the one approved combined
   functional selection on the final tree.
