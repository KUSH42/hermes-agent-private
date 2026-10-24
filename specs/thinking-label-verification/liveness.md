# Thinking label acceptance

TLL-1-AC4 passes. Runtime checks use the real `venv/bin/hermes` entry and an
isolated home. Eight unrelated automated baseline failures remain; the final
bounded run has one additional fixture failure corrected by a focused test.

The successful run starts at `2026-10-17T06:24:44.005686Z` on Linux
`6.8.0-146-generic-x86_64-with-glibc2.39`, Python `3.11.13`, and
`tmux-256color` at 160 columns by 40 rows. The source is `c48b8da41a5` with
approved TLL, composer key order, and hangup changes in the working tree.
The run uses a fake model server with a 3-second initial delay, reasoning
visible, and the default 12 Hz thinking rate. No other tests or Hermes
processes run during this measurement.

Run `venv/bin/python specs/thinking-label-verification/live_probe.py` from
the repository root. The probe waits for startup, requires the synthetic
prompt to appear before Enter, then samples `tmux capture-pane -p` every
50 ms. The probe stops its own terminal session and fake server afterward.

| Observation | Seconds after submission |
| --- | --- |
| First visible connecting label | 0.550796 |
| First visible reasoning token | 4.105814 |
| Connecting label disappears | 4.105814 |

The label disappears before 5 seconds and within 0.5 seconds of visible
reasoning. The last two observations share one sample, so this result does
not resolve their order within that 50 ms interval.

After measurement, the probe changes only scratch-home placement and cleanup:
future runs use a temporary directory outside the repository and remove it.
That housekeeping change is not rerun during the hangup measurement.

[Result](live-result.json) stores the assertions and environment.
[Samples](live-samples.jsonl) store every captured pane and monotonic offset.
[Probe](live_probe.py) records the procedure. The server log is empty because
this fake server disables request logging.

The two earlier attempts do not prove runtime acceptance:

- Attempt 1 sends input during startup. No prompt echo, connecting label,
  or reasoning appears. The probe now waits 2 seconds after initial prompt
  paint and requires prompt echo before Enter. Evidence:
  `live-result-attempt1.json`, `live-samples-attempt1.jsonl`, and
  `live-server-attempt1.log`.
- Attempt 2 submits a prompt with reasoning hidden. The label falls back
  after 5 seconds; visible reasoning never appears. The minimal fixture
  omitted `display.show_reasoning: true`. Evidence:
  `live-result-attempt2.json`, `live-samples-attempt2.jsonl`, and
  `live-server-attempt2.log`.

The two configuration owners have different defaults: `cli.py` sets
`show_reasoning=False`; `hermes_cli/config.py` sets it to `True`. The CLI
consumer follows `cli.py`. This drift is outside TLL and remains unchanged.
The successful fixture explicitly enables reasoning to meet AC4's
precondition. The existing external harness inherits the display config;
this probe uses a minimal scratch config instead.

Automated evidence is separate from the terminal measurement:

| Check | Observed result |
| --- | --- |
| `baseline.log` | 13 failed, 526 passed |
| `stubs.log` | Five repaired baseline tests pass |
| `focused-verified.log` | 10 focused cases pass |
| `mutation-running-tool.log` | Expected failure without running-tool refresh |
| `final.log` | 9 failed, 539 passed |
| `standalone-verified.log` | New final-run fixture failure passes after correction |
| `ruff-baseline.log`, `ruff-final.log` | 36 existing errors in each |

The eight unchanged baseline failures cover three `test_stream_ux` cases
(banner removal and both resize cases) and five `test_screenshot_audit`
cases (auto height, both completion legend cases, session copy, and model
switching). No tests are skipped. No third bounded run occurs after the
standalone fixture correction. `git diff --check` passes. The new test and
probe pass `ruff check --select=F841,F821,F811` before the final fixture
corrections; no production code changes after the bounded run.
