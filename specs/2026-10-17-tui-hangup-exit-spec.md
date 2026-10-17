# CLI — TUI Exit on Terminal Hangup Spec

**Status:** IMPLEMENTED
**Implementation:** complete <!-- not started | partial | complete -->
**Acceptance:** failed <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-17
**Branch base:** `dev`
**Source revision:** `5f6af5036f0` (Textual 8.2.8, CPython 3.11.13 in `venv/`)
**Concept owners:** none. Process lifecycle on signals has no concept document; the change is local to `cli.py` and needs no shared contract.
**Addresses:** STE-T8 finding 6 ([live-terminal.md](stream-effects-verification/live-terminal.md#findings-outside-the-effect-pipeline))
**Test file:** `tests/cli/test_tui_hangup_exit.py` (new); `tests/hermes_cli/test_suppress_eio_on_interrupt.py` (changed)
**Estimated tests:** 13 new, 6 changed

---

## Summary

When the terminal closes, the Textual TUI process can stay alive indefinitely. STE-T8 finding 6
records the leaks, the revisions, and the thread dump. The leaked processes filled host memory
until the kernel OOM killer ran. This spec makes the TUI exit cleanly on SIGHUP and SIGTERM, and
adds a time limit that ends the process if the clean exit does not finish.

## Scope and owners

In scope: `_signal_handler` inside `HermesCLI.run()` (`cli.py:17568-17640`), and the test copy of
that handler, `_make_signal_handler` (`tests/hermes_cli/test_suppress_eio_on_interrupt.py:138-159`).
The copy duplicates the handler rule (engineering rule 15) and has drifted from it; HUP-3 replaces
it with calls to the real handler.

Out of scope: the prompt_toolkit branch (`cli.py:17630-17639`; behavior unchanged, code moves),
single-query mode `_signal_handler_q` (`cli.py:18303`), and `hermes update` hangup protection.

---

## HUP-1 — Ask Textual to exit instead of raising KeyboardInterrupt

### Problem

`run()` registers `_signal_handler` for SIGTERM and SIGHUP (`cli.py:17643-17646`) before the
Textual app runs (`cli.py:17778`). On the Textual path `get_app_or_none()` returns `None`, so the
handler ends with `raise KeyboardInterrupt()` (`cli.py:17640`). The exception starts in whatever
frame the main thread runs, inside Textual's asyncio loop. Textual stops its driver only in the
`finally` block of `App._process_messages` (`textual/app.py:3495-3514`), and the driver's input
thread is a non-daemon thread (`textual/drivers/linux_driver.py:295`). If the driver does not
stop, interpreter shutdown waits for that thread forever (finding 6).

Inference, not proven: the KeyboardInterrupt skips or breaks the driver cleanup.
`run()` clears `_hermes_app` in its `finally` block (`cli.py:17825`), and
Textual clears `App._loop` after shutdown (`textual/app.py:2303`). HUP-2
bounds the exit time even after both references are cleared.

### Fix

Move the body of `_signal_handler` into a module-level function; the closure keeps only the call:

```python
        def _signal_handler(signum, frame):
            _handle_shutdown_signal(self, signum)
```

Define `_shutdown_signal_lock = threading.Lock()` at module scope. In
`_handle_shutdown_signal(cli, signum)`, acquire it with `blocking=False`
before any other work. If acquisition fails, return immediately: the outer
handler already owns shutdown. Enclose the complete handler body in
`try/finally` and release the lock in `finally`. A signal during watchdog
construction must not enter logging, grace sleep, or fallback and interrupt
the outer startup. Do not use a blocking lock or `RLock`.

Inside this guard, `_handle_shutdown_signal(cli, signum)` keeps the existing docstring, the guarded `logger.debug`,
the agent interrupt with the `HERMES_SIGTERM_GRACE` sleep, the prompt_toolkit branch, and the
final `raise KeyboardInterrupt()`, in that order, with `self` renamed to `cli`.
Replace the docstring's "bare ``try/except``" wording with the current behavior:
logging failures print their traceback to stderr. It adds two calls:

1. First statement inside the guarded body: if `_tui_run_started` is true, call
   `_start_signal_exit_watchdog(signum)` (HUP-2). Define this module flag
   as false; set it immediately before `_tui_app.run()` (`cli.py:17778`),
   and never clear it. The watchdog counts from the signal, including
   signals during interpreter shutdown after the app references are cleared.
2. After the grace sleep, before the prompt_toolkit `try`: `if _request_tui_exit_on_signal(): return`.

```python
def _request_tui_exit_on_signal() -> bool:
    """HUP-1: ask a running Textual app to exit; True when an exit was scheduled."""
    app = _hermes_app
    loop = getattr(app, "_loop", None) if app is not None else None
    if loop is None:
        return False
    try:
        loop.call_soon_threadsafe(app.exit)
    except Exception:
        logger.error("Textual exit scheduling failed", exc_info=True)
        return False
    return True
```

The function reads Textual's `App._loop`, not `HermesApp._event_loop`: `_loop` is set in
`App.run_async` before mount and cleared after `_shutdown`, while `_event_loop` is set only in
`HermesApp.on_mount` (`hermes_cli/tui/app.py:986`) and never cleared. `App.exit()` posts
`ExitApp`, so Textual's `finally` block stops the driver and joins the input thread.

### Behavior table

| Signal arrives | App state | Expected |
|---|---|---|
| SIGHUP or SIGTERM | Textual app running (`_loop` set) | Watchdog started, `app.exit()` scheduled, no KeyboardInterrupt |
| SIGHUP or SIGTERM | Textual app running, agent running | Watchdog started, agent interrupted, grace sleep, then the row above |
| SIGHUP or SIGTERM | Textual app suspended (`App.suspend`, for example the TTE effect in `services/io.py:409`) | Same as the first row. `ExitApp` is processed after the suspend block returns; if that takes longer than `_SIGNAL_EXIT_GRACE_S`, HUP-2 ends the process |
| SIGHUP or SIGTERM | Textual has started, but app references are cleared or scheduling fails | Watchdog started; existing prompt_toolkit fallback, then `KeyboardInterrupt` if no exit is scheduled |
| SIGHUP or SIGTERM | Textual has never started (`_tui_run_started` false) | No watchdog; existing prompt_toolkit fallback, then `KeyboardInterrupt` |
| Second signal | Exit already scheduled | `app.exit()` scheduled again (harmless); no second watchdog (HUP-2) |

### Acceptance criteria

- **HUP-1-AC1.** Precondition: `cli._hermes_app` is a stub whose `_loop.call_soon_threadsafe` is
  a recorder; `_tui_run_started=True`; `_start_signal_exit_watchdog` is
  patched with a recorder; `HERMES_SIGTERM_GRACE=0`.
  Action: call `_handle_shutdown_signal(stub_cli, signal.SIGHUP)`. Result: the call returns
  without raising, the loop recorder received `app.exit`, and the watchdog recorder received
  `signal.SIGHUP`. With `_loop = None` or `_hermes_app = None`, the call
  raises `KeyboardInterrupt` after starting the watchdog. When
  `_tui_run_started=False` and no app exists, neither recorder is called.
  When scheduling raises `RuntimeError`, the error has a traceback log,
  and the fallback runs. Verification: unit tests.
- **HUP-1-AC2.** Precondition: real `hermes` in tmux (`TERM=tmux-256color`, 80×24, Linux),
  scratch `HERMES_HOME` with `mcp_servers: {}` in its `config.yaml`,
  STE-T8 fake server, and `HERMES_SIGTERM_GRACE` unset (default 1.5 s).
  No other Hermes TUI or STE-T8 matrix runs during this procedure:
  `_TUI_LOG_PATH` uses `Path.home()` regardless of `HERMES_HOME`. Action: `tmux kill-session` 20 times in each of three
  phases: 3 s after launch, at the idle prompt, and while a response streams. After each hangup,
  copy `_TUI_LOG_PATH` (`cli.py:17912`; opened with `mode="w"`, so the next launch erases it)
  before the next launch. Result: the hermes PID is gone within 2 s at the idle prompt, within
  `HERMES_SIGTERM_GRACE` + 2 s while streaming, and within `_SIGNAL_EXIT_GRACE_S` +
  `_SIGNAL_CLEANUP_LIMIT_S` + 1 s after launch, in 60 of 60 hangups. The idle and streaming phases
  have no "forcing exit" log line; the launch phase records how many it has. Verification: tmux
  procedure; record the script, PIDs, and log copies in this spec.

### Tests (5)

- `test_hup1_running_tui_schedules_exit_without_interrupt` — a running app gets `exit` scheduled
  and the handler returns; a raised interrupt can leave the non-daemon input thread alive.
- `test_hup1_watchdog_starts_before_grace` — with an agent running and `HERMES_SIGTERM_GRACE=0.2`
  (`time.sleep` patched to record), the watchdog recorder is called before the grace sleep; the
  time limit must count from the signal.
- `test_hup1_no_tui_loop_raises_keyboard_interrupt` — after Textual has
  started, a missing loop or app still starts the watchdog before the
  interrupt; cleared references must not disable the exit limit.
- `test_hup1_never_started_tui_preserves_fallback` — before Textual starts,
  no app means no watchdog and the existing fallback remains active.
- `test_hup1_scheduling_failure_logs_and_falls_back` — a closed loop raises
  `RuntimeError`; the helper returns false with a traceback log, and the
  handler reaches its fallback.

---

## HUP-2 — Bound the exit time after a signal

### Problem

If the clean exit blocks, nothing ends the process. Python joins non-daemon threads in
`threading._shutdown` before it runs `atexit` handlers, so `_run_cleanup` (`cli.py:1029`) never
runs in the stuck state. `_run_cleanup` itself has no overall limit: `shutdown_mcp_servers()`
waits up to 15 s (`tools/mcp_tool.py:3498`), and the session-finalize hook and
`shutdown_memory_provider()` have no timeout. `_cleanup_done` becomes true
before cleanup starts (`cli.py:1034`); it does not prove cleanup finished.

### Fix

```python
_SIGNAL_EXIT_GRACE_S = 5.0     # clean Textual exit time after SIGHUP/SIGTERM
_SIGNAL_CLEANUP_LIMIT_S = 3.0  # forced exit waits this long for _run_cleanup
_signal_exit_watchdog: "threading.Thread | None" = None
_cleanup_finished = threading.Event()


def _start_signal_exit_watchdog(signum: int) -> threading.Thread:
    """HUP-2: end the process if the clean exit does not finish in time. One per process."""
    global _signal_exit_watchdog
    def _watch() -> None:
        time.sleep(_SIGNAL_EXIT_GRACE_S)
        def _cleanup_and_log() -> None:
            try:
                logger.error("Still running %.1f s after signal %s; forcing exit", _SIGNAL_EXIT_GRACE_S, signum)
            except Exception:
                # Logging can fail during shutdown; keep the traceback off the logger.
                traceback.print_exc()
            finally:
                _run_cleanup()

        try:
            deadline = time.monotonic() + _SIGNAL_CLEANUP_LIMIT_S
            cleanup = threading.Thread(target=_cleanup_and_log, name="signal-exit-cleanup", daemon=True)
            cleanup.start()
            cleanup.join(max(0.0, deadline - time.monotonic()))
            _cleanup_finished.wait(max(0.0, deadline - time.monotonic()))
        finally:
            os._exit(128 + signum)

    if _signal_exit_watchdog is None:
        _signal_exit_watchdog = threading.Thread(
            target=_watch, name="signal-exit-watchdog", daemon=True
        )
        _signal_exit_watchdog.start()
    return _signal_exit_watchdog
```

Wrap the existing `_run_cleanup` body after its `_cleanup_done` guard
in `try/finally`; set `_cleanup_finished` in that `finally`. A second
caller that finds `_cleanup_done` true returns without setting the event.
The event therefore means cleanup finished, even when `atexit` started it.
Logging runs only on the cleanup thread; a blocked or failed logger cannot
block the watchdog past the cleanup limit. The watchdog first joins that
thread, then waits for actual cleanup completion. Both waits share one
monotonic deadline. Joining prevents a pre-set completion event from
skipping the healthy logging worker. The event wait still covers cleanup
that another caller started before the watchdog. The watchdog's `finally`
guarantees forced exit even if starting the cleanup thread fails. Both threads are daemon threads, so a clean exit
ends them. The signal
handler runs on the main thread only. HUP-1's nonblocking guard prevents
nested Python signal handlers from interrupting construction, publication,
and start. Sequential calls reuse the published watchdog. Masking signals
on the main thread alone is insufficient: another unmasked thread can
receive a process signal and queue a Python callback on the main thread.
Decision (2026-10-17): 5 s grace, then at most 3 s waiting for cleanup to
finish. After that wait, force exit even if cleanup remains blocked. This
limit also applies when cleanup started before the watchdog woke.

### Acceptance criteria

- **HUP-2-AC1.** Precondition: `time.sleep`, `_run_cleanup`, and `os._exit` patched with
  recorders; `_signal_exit_watchdog` reset to `None`. Action: start the watchdog for SIGHUP and
  join the returned thread. Result: `_run_cleanup` is called once, then `os._exit(129)`, and an
  ERROR record names the signal. With `_run_cleanup` patched to block on an unset event,
  `os._exit(129)` is still called after `_SIGNAL_CLEANUP_LIMIT_S` (patched
  to 0.1). Each cleanup stub sets `_cleanup_finished` only when it finishes;
  reset the event between cases. When `_cleanup_done=True` and the event
  is unset, the watchdog still waits for completion or the timeout.
  Also run the watchdog with `logger.error` raising and with it blocked
  on an unset event; forced exit still occurs within the cleanup limit.
  When `_cleanup_finished` is already set, use a logger recorder that
  signals entry and blocks on a release event. After logger entry, require
  that forced exit has not occurred during a 0.02 s observation interval.
  Release the logger before the cleanup limit, join both watchdog and
  logging threads, and require that the forcing-log record precedes
  `os._exit(129)`. Release every blocked thread in `finally`. The existing
  permanently blocked logger case must still exit within the same shared
  cleanup limit, including both waits.
  Separately call the real `_run_cleanup` with resource operations patched:
  the event is set after normal return and after a propagated `SystemExit`.
  While the first caller blocks inside a resource operation, a duplicate
  call returns without setting the event; release and join the first
  caller, then assert the event is set. Restore all global guards and
  release every blocked test thread in `finally`. In an isolated subprocess,
  start an unmasked worker before installing the handler. Wrap watchdog
  `threading.Thread` construction to deliver SIGHUP to that worker once
  (`signal.pthread_kill`). The registered handler calls the real
  `_handle_shutdown_signal` with a stub app loop and zero agent grace.
  Record nested handler entry, constructed threads, started threads, and
  app-exit scheduling. Require actual nested handler entry before outer
  construction completes, exactly one watchdog start, and exactly one
  app-exit scheduling call. The nested handler returns without fallback.
  Patch watchdog sleep and forced exit so this test cannot exit the runner;
  bound the subprocess timeout and release and join its worker in `finally`.
  Verification: unit tests.
- **HUP-2-AC2.** Precondition: real `hermes` in tmux as in HUP-1-AC2, launched with
  `PYTHONPATH=specs/tui-hangup-verification/stuck_exit` (a test-only `sitecustomize.py` that
  starts a non-daemon thread blocked on an unset `threading.Event`, so
  interpreter shutdown cannot finish). Keep `App.exit` unchanged: Textual
  can also exit through its panic path. Action:
  `tmux kill-session` 5 times at the idle prompt. Result: the PID is gone within
  `_SIGNAL_EXIT_GRACE_S` + `_SIGNAL_CLEANUP_LIMIT_S` + 1 s each time, and the copied
  `_TUI_LOG_PATH` has the "forcing exit" line. Verification: tmux procedure, recorded here.

### Tests (8)

- `test_hup2_signal_during_construction_reuses_watchdog` — an isolated
  subprocess with an unmasked worker delivers SIGHUP during construction;
  nested handler entry must leave the outer watchdog startup intact.
- `test_hup2_completed_cleanup_waits_for_log_before_exit` — with completion
  already set, a logger that enters and blocks must prevent early exit.
  After release, its forcing record precedes exit. A completed cleanup
  must not let `os._exit` race the logging worker.
- `test_hup2_watchdog_runs_cleanup_then_exits` — cleanup runs before
  `os._exit(129)` when logging works; parametrized failed and blocked
  logging cases still reach forced exit. Shutdown logging must not disable
  the process limit.
- `test_hup2_blocked_cleanup_still_exits` — a cleanup that never returns cannot keep the process
  alive past the limit.
- `test_hup2_already_started_cleanup_waits_for_completion` — with
  `_cleanup_done=True` and an unset completion event, the watchdog waits
  until completion or the limit; starting cleanup must not imply completion.
- `test_hup2_second_signal_reuses_watchdog` — a second call returns the same daemon thread; two
  watchdogs could run `_run_cleanup` at the same time.

---

- `test_hup2_real_cleanup_sets_finished_after_work` — normal and exceptional
  exits from the real cleanup set the completion event after resource work.
- `test_hup2_duplicate_cleanup_does_not_claim_completion` — while the first
  real cleanup blocks, its duplicate leaves the event unset; only the
  first caller's completion sets it.

## HUP-3 — Test the real handler

### Problem

`_make_signal_handler` (`tests/hermes_cli/test_suppress_eio_on_interrupt.py:138-159`) rebuilds the
handler instead of calling it. It already differs from `cli.py` (`except Exception: pass` instead
of `traceback.print_exc()`, no grace sleep, no prompt_toolkit branch), and it cannot see HUP-1.

### Fix

Delete `_make_signal_handler`. In the six `TestSignalHandlerLoggingRace` tests, call
`cli._handle_shutdown_signal(stub_cli, signum)` with `cli.logger` patched to the test's logger,
`cli._hermes_app` patched to `None`, `HERMES_SIGTERM_GRACE=0`, and a stub whose `agent` and
`_agent_running` come from the test's former `agent_state`. Each test keeps its name and expected
result; patch `_tui_run_started=False` and make `get_app_or_none` return
`None` so the fallback is deterministic. Replace both the module comment's
"bare ``try/except Exception: pass``" sentence and its contract: logging
failures print their traceback to stderr; without a Textual or
prompt_toolkit app, the handler raises `KeyboardInterrupt` after ordinary
logging failures (`Exception`). Logger `BaseException` subclasses, including
`SystemExit`, propagate unchanged; keep
`test_base_exception_from_logger_is_not_swallowed` as that check.

### Acceptance criteria

- **HUP-3-AC1.** The six tests pass against the real handler, and
  `grep -n "_make_signal_handler" tests/` prints nothing. Verification: test run and grep.

---

## Implementation order

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| HUP-T0 | HUP-1-AC1, HUP-2-AC1, HUP-3-AC1 | None | Record the unchanged baseline. | complete | `scripts/run_tests.sh tests/cli/ tests/hermes_cli/test_suppress_eio_on_interrupt.py`: record every failure ID before changing tests or code. | `specs/tui-hangup-verification/baseline.log`: 76 failed, 926 passed; unchanged baseline at `c48b8da41a50`. |
| HUP-T1 | HUP-1-AC1, HUP-2-AC1, HUP-3-AC1 | HUP-T0 | Add the thirteen new tests; change the six HUP-3 tests. | complete | `scripts/run_tests.sh tests/cli/test_tui_hangup_exit.py tests/hermes_cli/test_suppress_eio_on_interrupt.py` before the initial HUP-T2: new tests and the six changed tests fail (names missing). Before the reopened HUP-T2: the completed-cleanup logging regression fails against the completion-only wait. | Initial red evidence: `specs/tui-hangup-verification/red.log` (7 failed, 9 passed, 16 setup errors). Thirteen new methods exist. `pass7-red.log` proves the completed-cleanup regression fails before the fix; `pass7-green.log` proves it passes afterward. |
| HUP-T2 | HUP-1-AC1, HUP-2-AC1, HUP-3-AC1 | HUP-T1 | Add the three functions, constants, lifecycle flag, and completion event; reduce the closure to the call. Reopen: fix completed-cleanup logging order with one shared monotonic deadline. | complete | Same command: all pass. Final run of the HUP-T0 command shows no new failures. Run each added or changed test alone between baseline and final runs. | Initial 23 HUP cases pass; live forced-01 exposes an early-exit logging race. Pass 7 approves the amendment; the regression passes with the bounded join and remaining event wait. `pass7-hup.log`: 33 passed. Broad regression and live limits remain in the evidence index. |
| HUP-T3 | HUP-1-AC2, HUP-2-AC2 | HUP-T2 | Add `specs/tui-hangup-verification/` (procedure script and stuck-exit probe); run it. | in-progress | 60 of 60 hangups within the limits; 5 of 5 forced exits within the limit; one completed turn preserved on resume. | 60 clean-path trials pass. Forced-01 exits in 5.026 s but lacks the required log; resume remains unverified. Preserve clean evidence. The user defers five forced retries and resume on 2026-10-17; run them when live verification resumes. |

## Verification evidence

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| HUP-1-AC1 | passed | `c48b8da41a50` with HUP code and tests in the worktree | CPython 3.11.13; pytest 9.0.2; four workers | Each added or changed method alone; final CLI command. | [Automated evidence](tui-hangup-verification/SUMMARY.md). | Full repository suite excluded by this CLI plan; live criteria remain pending. |
| HUP-1-AC2 | passed | `c48b8da41a50` with HUP worktree changes | Linux, tmux-256color, 80×24, scratch profiles, fake server | 20 launch, 20 idle, 20 confirmed streaming hangups. | Raw evidence under ignored `tui-hangup-verification/runs/`; all 60 pass without forcing. | Initial streaming prerequisite was invalid; settled prompt-echo trials replace it. |
| HUP-2-AC1 | passed | `709737d0064` plus the bounded-join worktree patch | CPython 3.11.13; pytest 9.0.2 | Initial methods pass individually. | [Automated evidence](tui-hangup-verification/SUMMARY.md). | Pass 7 approves the shared-deadline fix. The regression fails before the fix and passes afterward; `pass7-hup.log` records 33 passing cases. Live forcing and resume remain deferred. |
| HUP-2-AC2 | failed | `c48b8da41a50` with initial HUP worktree changes | Linux, tmux, non-daemon stuck-thread probe | First forced trial after a completed synthetic turn. | `tui-hangup-verification/runs/forced-echo-verified/forced-01/result.json`: exit 5.026 s; no forcing line in any log. | The logging-order fix passes unit checks. Five forced trials and resume recovery are deferred by the user; no replacement live evidence exists. |
| HUP-3-AC1 | passed | `c48b8da41a50` with HUP code and tests in the worktree | CPython 3.11.13; pytest 9.0.2; four workers | Each added or changed method alone; final CLI command. | [Automated evidence](tui-hangup-verification/SUMMARY.md). | Full repository suite excluded by this CLI plan; live criteria remain pending. |

## Rollout and recovery

No durable data format changes. A forced exit (HUP-2) skips Python finalizers other than
`_run_cleanup`, and only after `_SIGNAL_EXIT_GRACE_S`. Unverified: whether every completed turn is
in `state.db` at that point. HUP-T3 must reopen one forced-exit session with `hermes --resume` and
check that its last completed turn is present. Recovery: revert the commit.

## Open decisions

None.

## Change control

If an `APPROVED` or `IMPLEMENTED` spec changes required behavior, set `Status` back to `DRAFT`
and follow the "Change control" section of `docs/spec-template.md`.

---

## Test file layout

```python
# tests/cli/test_tui_hangup_exit.py
class TestHUP1RequestExit: ...     # 5 tests
class TestHUP2ExitWatchdog: ...    # 8 tests
# tests/hermes_cli/test_suppress_eio_on_interrupt.py
class TestSignalHandlerLoggingRace: ...  # 6 tests, changed (HUP-3)
# Total: 13 new, 6 changed
```

## Review record

Pass 1 fixed 14 findings in the preceding session. Pass 2 returned seven
findings (2 HIGH, 3 MEDIUM, 2 LOW); all seven are applied on 2026-10-17.
The fixes preserve the exit limit after Textual clears its references,
wait for actual cleanup completion, use a non-daemon stuck-exit probe,
log scheduling failures, run the baseline before test edits, isolate the
shared TUI log, and correct both logging comments. No finding is rejected.
Pass 3 reports 1 HIGH, 1 MEDIUM, and 0 LOW findings; both are applied.
Logging moves to the cleanup thread, so the watchdog reaches forced exit
even if logging blocks or raises. Tests now exercise the real cleanup
completion event, including a duplicate caller and an exceptional exit.
No finding is rejected. Pass 4 completed its source checks before the
user stopped the session; the reviewer delivered its final report for
this handover. It reports 2 HIGH, 0 MEDIUM, and 0 LOW findings. Both HIGH
findings are applied on 2026-10-17:

1. The guard at lines 171–193 permits signal re-entry during thread
   construction, before `_signal_exit_watchdog` is published. Main-thread
   execution alone cannot guarantee one watchdog. Protect construction,
   publication, and start against signal re-entry, and add a regression
   test. The reviewer suggests blocking SIGHUP and SIGTERM over that
   section and restoring the signal mask in `finally`.
2. HUP-3's "KeyboardInterrupt and nothing else" contract conflicts with
   preserving `test_base_exception_from_logger_is_not_swallowed`, which
   expects `SystemExit`. Limit the logging-failure contract to `Exception`
   and state that `BaseException` propagates.

The watchdog starter now masks both shutdown signals across its guarded
startup and restores the mask in `finally`; the subprocess regression
checks pending signal delivery during construction. HUP-3 now limits the
fallback contract to ordinary logging exceptions and preserves
`BaseException` propagation. Next: run fresh pass 5. Initial passes used:
4 of 10. No finding is rejected. Runtime acceptance remains unverified.
The reviewed spec has 347 lines before this handover record.

Pass 5 reports 1 HIGH, 0 MEDIUM, and 0 LOW findings. The HIGH is applied:
main-thread signal masking is replaced by a nonblocking guard around the
complete shutdown handler. The regression now requires an existing
unmasked worker and actual Python handler re-entry during construction.
No finding is rejected. Next: fresh pass 6 over this fix and shared
shutdown contracts. Initial passes used: 5 of 10. Status stays DRAFT;
implementation has not started and acceptance remains unverified.

Pass 6 reports 0 HIGH, 0 MEDIUM, and 0 LOW findings in the last fix and
shared shutdown contracts. No finding is rejected. Review closes at 6 of
10 initial passes; Status is APPROVED. Implementation has not started;
acceptance remains unverified.

## Implementation checkpoint

Pass 7 reports 0 HIGH, 0 MEDIUM, and 0 LOW findings in the bounded-join
amendment and shared shutdown contracts. No finding is rejected. Review
closes at 7 of 10 initial passes; Status is APPROVED. The reviewed file
has 465 lines before this record. Runtime acceptance remains failed until
new evidence replaces the failed forced trial.

2026-10-17T06:21:52Z: HUP-T0 through HUP-T2 are complete.
The baseline has 76 failures; the final CLI run has 84 failures. All 23 HUP
parameter cases pass. A two-test reproduction fails identically against
current and unchanged CLI source, proving the stream module-cache defect
predates HUP. HUP-T3 is prepared but waits for serialized live execution.
No live acceptance or recovery claim is made before its evidence exists.

## Live defect and reopened implementation

The 60 clean-path hangups pass on 2026-10-17. An initial streaming attempt
has no fake-server POST and is an invalid readiness attempt, not a
shutdown trial. The verified streaming procedure waits two seconds after
the first prompt paint, checks the synthetic prompt echo, then submits.
A settle-only retry is stopped before acceptance and remains excluded.

The first forced trial ends its PID after 5.026 s but has no forcing record
in the copied TUI log or any scratch-profile log. `HermesCLI.run` calls
`_run_cleanup` in its `finally`, so `_cleanup_finished` is already set.
The watchdog starts the new logging worker, observes the pre-set event,
and calls `os._exit` before the worker records its forcing message.
This is a runtime ordering defect, not a wrong evidence-log location.

HUP-T2 is reopened. The fix joins the new worker and waits for original
cleanup using the remaining time from one monotonic deadline. A new
regression covers a pre-set completion event and a temporarily blocked
logger. The existing permanently blocked logger case retains the total
cleanup limit. HUP-2-AC2 remains failed and resume recovery remains
unverified until corrected runtime evidence exists. The spec returns to
DRAFT for fresh pass 7; production and tests do not change before approval.

Handover stop: the user stops implementation and live verification before
pass 7. Production and tests retain the initial HUP implementation. The
bounded-join fix exists only in this DRAFT spec. No owned process remains.
The exact trial ledger and current limits are in
[tui-hangup-verification/SUMMARY.md](tui-hangup-verification/SUMMARY.md).

## Continuation after pass 7

The user authorizes one additional broad CLI run and defers live trials
on 2026-10-17. Eight active Hermes processes prevent isolation of the
shared TUI log; this continuation leaves those processes running.
The completed-cleanup logging regression fails before the fix and passes
afterward. The watchdog joins its worker, then waits for cleanup within
one monotonic deadline. All 33 cases in both HUP test files pass.
The broad CLI command records 933 passed, 87 failed, and one warning.
The evidence index owns failure comparison and focused results. No full
repository suite runs; no broad rerun follows this authorized run.
HUP-T3 remains in progress, and acceptance remains failed because the
failed live forcing record has no replacement and resume is unverified.
The isolated stream module passes all 34 cases, supporting the recorded
import-isolation cause. Code and tests are complete; the continuation
commit records Status IMPLEMENTED separately from failed acceptance.
