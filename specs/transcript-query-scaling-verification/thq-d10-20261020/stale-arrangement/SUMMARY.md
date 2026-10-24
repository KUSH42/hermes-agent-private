# THQ-D10 stale arrangement, cold active-bash — 2026-10-20

The one-row shift of the explicit-layout variant comes from a stale cached
arrangement, not from text wrap. `check-refresh.patch` (explicit-layout
variant plus `_serve_pending_layouts`) passes every targeted test, including
the two that failed on THQ-D9. In a pair of runs under the same load, p95 is
about 80 ms below THQ-D9, and the max frame gap is 18–40 ms higher.

## Cause

Fact, from a logged run of `test_regression_user_scroll_during_history_pass_is_kept`
with `../fix/explicit-layout.patch`:

1. A pass removes the top entry of the `MessagePanel`. The paragraph-gap code
   (`remove_class('history-paragraph-gap')`) removes the class from the new
   first entry. Its computed top margin is 0, and its `_layout_required` flag
   is `True`.
2. Textual 8.2.8 `Widget.arrange` caches by `(size, _nodes._updates, optimal)`.
   Only `Widget._check_refresh`, on the entry's next idle, clears the
   ancestors' caches. The explicit `Screen._refresh_layout()` runs first and
   reuses the `MessagePanel` arrangement with the old margin (entry at y 2).
3. The restore measures the anchor on that layout. After the paint, the idle
   runs, the entry moves to y 1, and every row below moves up one row.

The THQ-D9 first `call_after_refresh` wait let the idle run before the
measurement.

## Fix

`restore_anchor` always takes the explicit-layout path. Before the layout,
`_serve_pending_layouts(panel)` calls `_check_refresh()` on each panel
descendant with `_layout_required`, as `_geometry_update` does for its
widgets. `_settle_layout_requests` then drops the `Layout` messages that
this posts (THQ-D9). The patch drops `mounted_cache=True` from
`test_regression_thq_d9_explicit_layout_serves_queued_layout_requests` and
adds `test_regression_thq_d10_restore_layout_uses_pending_margin_change`. The
new test fails without the call (entry stays at y 38).

## Runs

| Run | Code | Result |
| --- | --- | --- |
| `final-check-refresh.txt` | patch | transcript files and `test_invariants.py`: 604 passed, 16 skipped, 0 failed (THQ-D9 `../fix/baseline.txt`: 2 failed) |
| alone | patch | user-scroll and reader-position tests pass 3 of 3 each |
| 4 tests, one process | patch | 4 of 5 runs pass; one run failed a `HistoricalSegment` row assertion in one of the two integration tests (which one is not recorded) |
| `check-refresh-run/` | patch | p95 666.1/683.1 ms, max gap 193.6/201.1 ms |
| `thq-d9-same-load-2/` | THQ-D9 | p95 745.9/767.4 ms, max gap 175.1/161.7 ms; run directly after |

An earlier variant copied Textual's ancestor walk and left `_layout_required`
set (patch not retained). It passed the same targeted set (`final.txt`) and
gave p95 713.3/712.6 ms against THQ-D9 738.3/756.5 ms under the same load
(`run2/`, `thq-d9-same-load/`; `run/` ran under higher load). A browser
process used about 360% CPU during those two runs.

## Not verified

- One benchmark pair per variant; run-to-run variance is at least 20 ms.
- Why the max frame gap rises. Inference: the restore now lays out and
  measures in one event-loop step without a paint between.
- Which test failed in the one failed combined run.
- Whether the reader-position failure on THQ-D9 has the same cause: it
  passes 3 of 3 with the patch.
