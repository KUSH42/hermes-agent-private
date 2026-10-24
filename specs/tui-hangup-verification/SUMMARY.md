# HUP verification evidence

All 33 current HUP-file cases pass, and 60 earlier clean hangup trials pass.
The first forced trial fails its required log check; resume recovery is
unverified. Pass 7 approves the bounded-join fix, now implemented and unit-verified.
The user defers live retries on 2026-10-17.
The full CLI regression commands contain pre-existing failures.

The owner is [the HUP spec](../2026-10-17-tui-hangup-exit-spec.md).
Tests use CPython 3.11.13, pytest 9.0.2, four xdist workers, and the canonical
`scripts/run_tests.sh` environment. The tested base is `c48b8da41a50`, with
the HUP worktree changes in `cli.py` and its two test files. Raw logs and
scratch homes remain ignored in this directory.

## Automated results

The following checks run before live timing.

| Check | Result | Local evidence |
| --- | --- | --- |
| Unchanged CLI baseline | 76 failed, 926 passed, 66.27 s | `baseline.log`; tracked IDs in `baseline-failures.txt` |
| New and changed tests before implementation | 7 failed, 16 setup errors, 9 unaffected tests passed | `red.log` |
| Each of the 18 added or changed methods alone | All passed; 23 parameter cases | `focused.log` |
| Stronger watchdog log assertion alone | 3 passed | `focused-logging.log` |
| Final CLI regression command | 84 failed, 935 passed, 1 warning, 24.71 s | `final.log` |
| New final stream failure alone | 1 passed | `focused-stream-diagnosis.log` |
| CLI reload then the stream case, one worker | 2 passed | `focused-stream-order.log` |
| All new HUP tests then the stream case, one worker | 18 passed | `focused-hup-stream-order.log` |
| Existing module reset then stream case, current CLI | 1 failed, 1 passed | `focused-module-reset-current.log` |
| Same two cases, isolated unchanged HEAD CLI | Same failure: 1 failed, 1 passed | `focused-module-reset-baseline.log` |
| Handler-copy search | No `_make_signal_handler` match under `tests/` | `rg -n '_make_signal_handler' tests/` |
| Syntax checks | Passed for CLI, both test files, and both live probes | `python3 -m py_compile` |

Baseline and final command:

```bash
scripts/run_tests.sh tests/cli/ tests/hermes_cli/test_suppress_eio_on_interrupt.py
```

The final run adds 17 passing parameter cases. Its changed failure IDs consist
of 18 `TestRawTextualSource` failures and 10 removed `TestOrderedStreamFlush`
failures in `tests/cli/test_stream_partial_flush_integrity.py`.
The remaining 66 failure IDs match the baseline.

`tests/cli/test_save_conversation_location.py:92–94` removes `cli` from
`sys.modules` without restoring the module. The stream tests retain a module
reference during collection, while their helper imports `HermesCLI` during
execution. A preceding module reset can separate the patched module from the
class's globals. The following two cases reproduce the same empty transcript
source with both the changed CLI and an isolated unchanged HEAD source copy:

```bash
HERMES_TEST_WORKERS=0 scripts/run_tests.sh \
  tests/cli/test_save_conversation_location.py::test_save_conversation_empty_history_does_nothing \
  'tests/cli/test_stream_partial_flush_integrity.py::TestRawTextualSource::test_inline_delimiters_reach_textual_parser_unchanged[True]'
```

The unchanged copy loads through a temporary import finder for `cli` and
requires no worktree mutation. An abstract syntax tree comparison confirms
that `run` is the only changed `HermesCLI` method. The changed worker order
explains the different stream failure groups; the focused reproduction proves
the isolation defect exists before HUP. The final warning concerns an unawaited
`Process.communicate` coroutine attributed to an existing quick-command test.
No third broad run occurs, and unrelated failures remain unchanged.

## Live procedure

Live acceptance requires Linux, tmux, the STE-T8 fake server, and the existing
STE-T8 tirith seed. Finish all automated tests and other TUI probes first.
No other Hermes TUI or STE-T8 matrix can run because the TUI log is shared.
Unset `HERMES_SIGTERM_GRACE`; the procedure uses the default 1.5 s agent grace.

Run this command from the repository root after the serialized live phase
begins. It creates 65 isolated scratch profiles and uses synthetic prompts.

```bash
venv/bin/python specs/tui-hangup-verification/run_hangups.py
```

The script runs 20 launch, 20 idle, 20 streaming, and 5 forced hangups in order.
It records UTC timestamps, PIDs, durations, copied TUI logs, source diff, and
results under ignored `runs/`. It copies each TUI log before the next launch.
The first forced trial also reopens its completed synthetic turn through
`hermes --resume` and checks the rendered reply and session database.

Success requires all 65 trials within their owned time limits, no watchdog
use at idle or during streaming, watchdog use in every forced trial, and the
completed turn preserved after resume. Launch watchdog use is recorded.
The script stops on a failed trial and kills only its own remaining process.
The procedure does not change durable data formats or the user's profile.

The full repository suite is not run; this approved plan uses the CLI subset.
HUP-1-AC2 passes; HUP-2-AC2 fails, and forced-exit recovery remains
unverified. No test or runtime change follows the live failure.

## Live results and handover stop

[The trial ledger](live-results.csv) records the 60 completed clean hangups
and the first failed forced trial. Each accepted trial uses Linux,
`TERM=tmux-256color`, an 80×24 pane, a scratch profile with `mcp_servers: {}`,
the STE-T8 fake server, and the default agent grace.

| Phase | Result | Exit time range | Watchdog log |
| --- | --- | --- | --- |
| launch | 20/20 passed | 0.344–0.565 s | 0/20 forcing lines |
| idle | 20/20 passed | 0.545–0.886 s | 0/20 forcing lines |
| streaming | 20/20 passed | 1.933–2.233 s | 0/20 forcing lines |
| forced | 0/1 passed | 5.026–5.026 s | 0/1 forcing lines |

The 40 launch/idle trials come from `runs/results.json`. The 20 verified
streaming trials come from `runs/streaming-echo-verified/results.json`.
An initial streaming attempt receives no fake-server POST and never reaches
a hangup. It is an invalid readiness attempt. A settle-only retry records
one passed trial without the required explicit echo check and one interrupted
trial. Both are excluded from acceptance. All three excluded trial records
remain in ignored artifacts. The corrected procedure waits two seconds after the first
prompt paint, waits for the synthetic prompt echo before Enter, and waits
for a fake-server content marker before closing tmux.

`runs/forced-echo-verified/forced-01/result.json` records a 5.026 s exit
but no forcing message in the TUI log or scratch-profile logs. The completed
synthetic turn exists before this hangup. Resume does not run because the
required log check fails first. The other four forced trials do not run.

Source diagnosis: `HermesCLI.run` completes `_run_cleanup` in its `finally`.
The watchdog then starts its logging worker and observes the already-set
completion event. It can call `os._exit` before the healthy worker logs.
The process limit works, but the required shutdown record is not guaranteed.

The DRAFT spec proposes joining the logging worker and then waiting for
actual cleanup with the remaining time from one shared monotonic deadline.
It adds `test_hup2_completed_cleanup_waits_for_log_before_exit`, increasing
the planned count to 13 new methods. This proposal is not implemented or
reviewed. The production source and tests still contain the initial
12-method implementation. HUP-T2 is reopened, HUP-2-AC1 is partial,
HUP-2-AC2 is failed, and overall acceptance is failed.

The user requests handover after this diagnosis. No pass 7, further tests,
or live retries run. No HUP harness, Hermes child, fake server, or tmux
session remains. Raw logs and scratch profiles stay ignored for continuation.

Tested `cli.py` SHA-256: `ee092c9d0d1e55c8b51372742001379832caa193e8fd26e5ee29ff8e36981cbe`.

## Pass 7 continuation

Fresh review pass 7 reports zero findings. The completed-cleanup
regression fails before the fix (`pass7-red.log`: 1 failed) and passes
afterward (`pass7-green.log`: 1 passed). The five affected watchdog
methods pass individually (`pass7-focused.log`: seven parameter cases).
Both HUP files pass together (`pass7-hup.log`: 33 passed, zero skips).
The watchdog joins the logging worker, then waits for cleanup with the
remaining time from the same monotonic deadline.

The user authorizes a third broad CLI run. The unchanged command records
933 passed, 87 failed, and one warning (`pass7-cli.log`). All 66 failures
outside `test_stream_partial_flush_integrity.py` match the baseline.
That module contributes 21 failures, compared with 10 in the baseline
and 18 in the previous final. The recorded module-reset defect remains
consistent with this failure pattern. The isolated module check passes
all 34 cases (`pass7-stream-isolated.log`), with zero skips.
No HUP test fails in the broad run. No fourth broad run occurs.

Eight unrelated Hermes processes are active at the continuation check.
The user defers live trials; no process is stopped and no live probe runs.
The 60 accepted clean trials remain valid evidence for the earlier
source revision; the bounded-join change has no live acceptance evidence.
Forced-exit acceptance remains failed, and resume remains unverified.
The full repository suite remains excluded by the scoped CLI plan.

Verified source SHA-256 after the bounded-join fix:

- `cli.py`: `600376a38abacd5b665dd3294d8d8dbafab9de733733508c2199902cab82b6f1`.
- `tests/cli/test_tui_hangup_exit.py`: `3e67ae672bbfb3e010c0dad08819e65ecc0bfaae3dfb78e3bf547f2b44d0588a`.
- `tests/hermes_cli/test_suppress_eio_on_interrupt.py`: `23dc7279b2abd29bbe9acf203b616c0b34b3af6f7b65fa5a205b964805490fcd`.
