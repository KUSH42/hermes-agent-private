# THQ-D5 lexer cache, focused cold active-bash run — 2026-10-19

Cold 160×48 active-bash passes alone in a fresh process with the lexer cache:
p95 is 1,237.7/1,257.2 ms against the 1,300 ms target. Compared with the
[isolated run](../thq-d4-isolate-20261019/SUMMARY.md) without the cache
(1,257.4/1,282.1 ms), p95 falls by 19.8/24.9 ms. Run-to-run variance at this
size is at least 20 ms, so this one run does not prove the size of the gain.

## Change

`history_lexer` in `hermes_cli/tui/transcript/replay.py` caches Rich's lexer
per language name (`functools.lru_cache`, 64 entries). It reads
`Syntax("", language).lexer`, so Rich keeps ownership of the pygments options
(`stripnl=False`, `ensurenl=True`, `tabsize`). An unknown name returns
`None`, and the view passes the name as before.

## Command

Revision `d6299ff8902` plus the uncommitted THQ-D5 change (committed after
this run), Python 3.11.13, Textual 8.2.8, i7-14700K, CPU governor
`powersave`. No other test run ran at the same time. Load average before the
run: 3.44 (one-minute value after the owner test runs), 1.68 (five minutes).

```
HERMES_HISTORY_BENCHMARK=1 HERMES_TEST_TIMEOUT_SECONDS=600 \
HERMES_HISTORY_BENCHMARK_RESULTS=<this directory>/alone \
scripts/run_tests.sh -n 0 --tb=short -q -rA --timeout=600 -p no:cacheprovider \
  --junitxml=<this directory>/alone.xml \
  "tests/tui/test_transcript_resources.py::test_history_workloads_meet_local_latency_targets[cold-terminal_size1-active-bash]"
```

`alone.log` reports `1 passed in 367.42s (0:06:07)`.

## Other checks

- `tests/tui/test_transcript_replay.py`, `test_transcript_window.py`, and
  `test_archive_code_controls.py`: 67 passed before, 68 passed after (the
  new test is `test_history_lexer_reuses_rich_lexer_without_changing_output`).
- `ruff check --select=F841,F821,F811` on `replay.py`: one F821
  (`CapacityError`, line 421) that also exists at `d6299ff8902`.

## Not verified

- The 16-case matrix and the combined functional selection did not run.
- Repeated runs did not run; the gain is within run-to-run variance.
