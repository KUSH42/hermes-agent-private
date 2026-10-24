# SET verification evidence

SET-1-AC1, SET-1-AC2, and SET-2-AC1 pass. The tested source is base
`bc67931a571` plus this task's SET implementation and tests on `dev`.
The environment is Linux, Python 3.11.13, and the repository venv.
[Motion concept](../../docs/motion-concept.md) BANNER, M-2, and M-3 retain
policy ownership; this task changes producer lifetime only.

## Criterion evidence

Each criterion has direct checks and its stated limit.

| Criterion | Result | Evidence |
| --- | --- | --- |
| SET-1-AC1 | passed | Five named inline tests in `tests/tui/test_tte_playback_lifecycle.py` pass in the bounded verification. Mounted A/B barriers reject a blocked old frame and old cleanup; a queued stale drain preserves B's frame and event. Setup failures log tracebacks and acknowledge only their producer. |
| SET-1-AC2 | passed | The 100-cycle stop/unmount test passes again after adding a live-thread baseline assertion. Stop-to-exit stays below 100 ms; frame payload and live `tte-` threads return to baseline. The bounded-slot test retains one frame and one pending drain while production advances. |
| SET-2-AC1 | passed | Three named suspended tests pass, including repeated cancellation, timeout while blocked, failure, and mounted HermesApp shutdown. The extra runner test passes three stop checkpoints and verifies iterator close, terminal restoration, and wrapper-exit order. Real PTY evidence below passes both sizes. |

The inline path uses explicit threads because Textual can cancel a queued
worker before its producer body starts. Events distinguish caller completion
from producer exit. A blocked third-party `next` has no finite exit promise;
tests retain ownership until the controlled runner returns. No thread is
force-killed. This limitation remains outside SET's finite acceptance bound.

## Terminal procedure and results

Run the standalone controller from the repository with a fresh result path.
It creates a real PTY, starts Textual with the Unix driver, runs real TTE,
and sends keyboard input after restoration.

```bash
PYTHONPATH=. venv/bin/python specs/stream-effects-verification/tte_terminal_probe.py --output /tmp/set-terminal-new.json
```

[Structured results](tte-terminal.json) record UTC timestamps, Linux,
Python 3.11.13, and `xterm-256color`. At 80×24 and 160×48, two cycles each
cover repeated cancel, successful replacement, and runner failure. Each
playback resumes the driver exactly once. Cancellation-to-restoration is
8.759–9.165 ms. There are zero animation writes after driver resume.
Input reaches the Input widget, the cursor-show sequence appears, and all
saved terminal flags restore. [80×24 capture](tte-terminal-80x24.ansi.gz) and
[160×48 capture](tte-terminal-160x48.ansi.gz) preserve the terminal output.
The failure case deliberately raises a synthetic exception during a real
terminal write; IO logs its traceback and resumes the driver.

The first controller attempt reached restoration but timed out because
Input consumed the test key before the app's key handler. The controller
now checks `Input.Changed` and records its failure output. Exact timestamps for the successful run are in the structured results.
This probe tests SET terminal ownership, not SEA-3's combined performance.

## Regression checks and limits

[Regression summary](set-sen-regression-summary.txt) records the bounded
baseline and post-change result. The exact final command is below.

```bash
scripts/run_tests.sh tests/tui/test_tte_runner.py tests/tui/test_tte_banner_race.py tests/tui/test_startup_tte_pipeline.py tests/tui/test_tte_widget_rapid_replay.py tests/tui/test_tte_playback_lifecycle.py tests/tui/test_nameplate.py tests/tui/test_frame_scheduler.py tests/tui/test_invariants.py -q
```

Baseline: 117 passed, 9 failed, zero skips. Post-change: 376 passed,
12 failed, zero skips. Nine failures match baseline node IDs exactly;
they are three `TestRunEffectSkinGradient` fixtures and six startup-pipeline
fixtures. They remain unchanged. Three new failures require recognized
exception annotations. Only comments change to fix them. Focused checks
for `TestIL8ExceptHandling::test_no_silent_swallows_in_owner_paths`,
`TestILEX1::test_il_ex_1_no_silent_swallow`, and
`test_ilex_2_no_untagged_swallows` pass; the specificity check also passes.
No third bounded run occurs. All 11 SET cases and four SEN cases pass in
the broad run. The strengthened retention check passes separately.
The default full suite is excluded because it includes the prohibited whole
TUI suite; no production readiness claim follows from this bounded result.

Existing best-effort catches remain in `app.py`, `app_utils.py`,
`services/io.py`, `tte_runner.py`, and `widgets/nameplate.py`.
They cover teardown, optional imports, missing widgets, palette fallback,
and refresh fan-out. This task does not change those adjacent paths.
Every new catch logs a traceback or states its expected completion behavior.
No dependency, durable data, gateway, or deployment changes occur.
Recovery reverts the widget, runner/wrapper signatures, IO barrier, and app
hook together. A permanently blocked iterator requires a separate process
isolation design; graceful exit continues to wait for that iterator.
