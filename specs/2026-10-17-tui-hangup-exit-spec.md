# CLI — TUI Exit on Terminal Hangup Spec

**Status:** DRAFT
**Implementation:** not started <!-- not started | partial | complete -->
**Acceptance:** unverified <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-17
**Branch base:** `dev`
**Source revision:** `5f6af5036f0` (Textual 8.2.8, CPython 3.11.13 in `venv/`)
**Concept owners:** none. Process lifecycle on signals has no concept document; the change is local to `cli.py` and needs no shared contract.
**Addresses:** STE-T8 finding 6 ([live-terminal.md](stream-effects-verification/live-terminal.md#findings-outside-the-effect-pipeline))
**Test file:** `tests/cli/test_tui_hangup_exit.py` (new); `tests/hermes_cli/test_suppress_eio_on_interrupt.py` (changed)
**Estimated tests:** 11 new, 6 changed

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

`_handle_shutdown_signal(cli, signum)` keeps the existing docstring, the guarded `logger.debug`,
the agent interrupt with the `HERMES_SIGTERM_GRACE` sleep, the prompt_toolkit branch, and the
final `raise KeyboardInterrupt()`, in that order, with `self` renamed to `cli`.
Replace the docstring's "bare ``try/except``" wording with the current behavior:
logging failures print their traceback to stderr. It adds two calls:

1. First statement: if `_tui_run_started` is true, call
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
    if _signal_exit_watchdog is not None:
        return _signal_exit_watchdog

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
            cleanup = threading.Thread(target=_cleanup_and_log, name="signal-exit-cleanup", daemon=True)
            cleanup.start()
            _cleanup_finished.wait(_SIGNAL_CLEANUP_LIMIT_S)
        finally:
            os._exit(128 + signum)

    _signal_exit_watchdog = threading.Thread(target=_watch, name="signal-exit-watchdog", daemon=True)
    _signal_exit_watchdog.start()
    return _signal_exit_watchdog
```

Wrap the existing `_run_cleanup` body after its `_cleanup_done` guard
in `try/finally`; set `_cleanup_finished` in that `finally`. A second
caller that finds `_cleanup_done` true returns without setting the event.
The event therefore means cleanup finished, even when `atexit` started it.
Logging runs only on the cleanup thread; a blocked or failed logger cannot
block the watchdog. Its `finally` guarantees forced exit even if starting
the cleanup thread fails. Both threads are daemon threads, so a clean exit
ends them. The signal
handler runs on the main thread only, so the watchdog guard needs no lock.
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
  Separately call the real `_run_cleanup` with resource operations patched:
  the event is set after normal return and after a propagated `SystemExit`.
  While the first caller blocks inside a resource operation, a duplicate
  call returns without setting the event; release and join the first
  caller, then assert the event is set. Restore all global guards and
  release every blocked test thread in `finally`. Verification: unit tests.
- **HUP-2-AC2.** Precondition: real `hermes` in tmux as in HUP-1-AC2, launched with
  `PYTHONPATH=specs/tui-hangup-verification/stuck_exit` (a test-only `sitecustomize.py` that
  starts a non-daemon thread blocked on an unset `threading.Event`, so
  interpreter shutdown cannot finish). Keep `App.exit` unchanged: Textual
  can also exit through its panic path. Action:
  `tmux kill-session` 5 times at the idle prompt. Result: the PID is gone within
  `_SIGNAL_EXIT_GRACE_S` + `_SIGNAL_CLEANUP_LIMIT_S` + 1 s each time, and the copied
  `_TUI_LOG_PATH` has the "forcing exit" line. Verification: tmux procedure, recorded here.

### Tests (6)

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
prompt_toolkit app, the handler raises `KeyboardInterrupt` and nothing else.

### Acceptance criteria

- **HUP-3-AC1.** The six tests pass against the real handler, and
  `grep -n "_make_signal_handler" tests/` prints nothing. Verification: test run and grep.

---

## Implementation order

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| HUP-T0 | HUP-1-AC1, HUP-2-AC1, HUP-3-AC1 | None | Record the unchanged baseline. | pending | `scripts/run_tests.sh tests/cli/ tests/hermes_cli/test_suppress_eio_on_interrupt.py`: record every failure ID before changing tests or code. | Not run. |
| HUP-T1 | HUP-1-AC1, HUP-2-AC1, HUP-3-AC1 | HUP-T0 | Add the eleven new tests; change the six HUP-3 tests. | pending | `scripts/run_tests.sh tests/cli/test_tui_hangup_exit.py tests/hermes_cli/test_suppress_eio_on_interrupt.py` before HUP-T2: new tests and the six changed tests fail (names missing). | Not run. |
| HUP-T2 | HUP-1-AC1, HUP-2-AC1, HUP-3-AC1 | HUP-T1 | Add the three functions, constants, lifecycle flag, and completion event; reduce the closure to the call. | pending | Same command: all pass. Final run of the HUP-T0 command shows no new failures. Run each added or changed test alone between baseline and final runs. | Not run. |
| HUP-T3 | HUP-1-AC2, HUP-2-AC2 | HUP-T2 | Add `specs/tui-hangup-verification/` (procedure script and stuck-exit probe); run it. | pending | 60 of 60 hangups within the limits; 5 of 5 forced exits within the limit. | Not run; must not overlap a running STE-T8 matrix. |

## Verification evidence

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| HUP-1-AC1 | unverified | Not run | Not recorded | Unit tests. | No evidence yet. | Run HUP-T1, HUP-T2. |
| HUP-1-AC2 | unverified | Not run | Not recorded | tmux hangups. | Defect recorded in live-terminal.md finding 6. | Run HUP-T3. |
| HUP-2-AC1 | unverified | Not run | Not recorded | Unit tests. | No evidence yet. | Run HUP-T2. |
| HUP-2-AC2 | unverified | Not run | Not recorded | tmux forced case. | No evidence yet. | Run HUP-T3. |
| HUP-3-AC1 | unverified | Not run | Not recorded | Test run and grep. | No evidence yet. | Run HUP-T2. |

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
class TestHUP2ExitWatchdog: ...    # 6 tests
# tests/hermes_cli/test_suppress_eio_on_interrupt.py
class TestSignalHandlerLoggingRace: ...  # 6 tests, changed (HUP-3)
# Total: 11 new, 6 changed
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
findings remain unapplied:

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

Next: apply both HIGH fixes, then run fresh pass 5. Initial passes used:
4 of 10. No finding is rejected. Runtime acceptance remains unverified.
The reviewed spec has 347 lines before this handover record.
