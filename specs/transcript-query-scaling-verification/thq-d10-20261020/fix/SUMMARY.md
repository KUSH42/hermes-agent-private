# THQ-D10 pass-end restore, cold active-bash — 2026-10-20

Neither variant of option 1 is committed. The explicit-layout variant lowers
p95 by about 65 ms, but it moves the reader's row by one in a user-scroll
test. The safe variant passes that test when run alone, but saves about
10 ms, which is inside run-to-run variance. It also failed that test once in
the parallel run. Production code stays at THQ-D9 (`179c730fda5`).

## Variants

Both change `TranscriptWindowController.restore_anchor` in
`hermes_cli/tui/transcript/window.py`.

- `explicit-layout.patch`: the pass-end restore uses the batched explicit
  layout that the per-slice restore uses (`mounted_cache=True` path, parameter
  removed), then waits for the paint that layout schedules. No first
  `call_after_refresh` wait, no `refresh(layout=True)`.
- `no-second-layout.patch`: keep the first wait; remove only
  `self.panel.refresh(layout=True)` before the paint wait. Includes the test
  `test_regression_thq_d10_pass_end_restore_lays_out_once_and_paints`.

## Runs

Benchmark command as in the THQ-D6 summary, run alone. Test files:
transcript files and `test_invariants.py` with `scripts/run_tests.sh`.

| Run | Code | Result |
| --- | --- | --- |
| `baseline.txt` | THQ-D9 | 601 passed, 16 skipped, 2 failed: `test_existing_code_rows_survive_each_revision_paint[False-size1-reasoning]` (passes alone 3 of 3), `test_regression_reader_position_survives_new_stream_output` (fails alone 3 of 3) |
| not retained | explicit-layout | 602 passed, 16 skipped, 2 failed: reader-position and `test_regression_user_scroll_during_history_pass_is_kept`; the user-scroll test fails alone 3 of 3 (`assert (True and 9 == (4 + 6))`) |
| `explicit-run/` | explicit-layout | p95 669.1/687.9 ms, gap 166.5/171.5 ms; passes |
| `no-second-layout-final.txt` | no-second-layout | 603 passed, 16 skipped, 1 failed: user-scroll, same one-row error; passes alone 2 of 2 |
| `no-second-layout-run/` | no-second-layout | p95 727.8/739.7 ms, gap 162.2/166.1 ms; passes |
| THQ-D9 `fix/` | THQ-D9 | p95 737.6/749.5 ms, gap 157.8/159.1 ms |

The new test fails on the THQ-D9 code (`assert 2 == 1`: two full layouts in
one restore) and passes with `no-second-layout.patch`.

## Findings

- Fact: when the pass-end restore runs, widget queues hold `Resize` and
  `Show` events and `OutputPanel` `InvokeLater` callbacks. The first
  `call_after_refresh` wait lets them run before the anchor is measured. The
  explicit `Screen._refresh_layout` does not run them.
- Fact: with the explicit-layout variant, one `await asyncio.sleep(0)` before
  the layout makes the user-scroll test pass alone (1, 3, and 10 yields
  tried). A yield count is not a guarantee, so this is not proposed as a fix.
- Fact: the one-row shift comes from a stale cached `MessagePanel`
  arrangement after a paragraph-gap margin change
  ([stale-arrangement run](../stale-arrangement/SUMMARY.md)).
- Fact: the reader-position test fails alone 3 of 3 on THQ-D9 and 1 of 2
  with `no-second-layout.patch`. The user-scroll test passed in the one
  THQ-D9 run (`baseline.txt`).
- Inference: most of the explicit-layout gain comes from removing the first
  timer layout and paint (the safe variant removes only the second layout and
  saves about 10 ms). One run each, so this is not proven.

## Not verified

- One benchmark run per variant; p95 variance between runs is at least 20 ms.
- Whether the old reader-position failure has the same cause.
