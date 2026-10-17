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
**Estimated tests:** 6 new, 6 changed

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

Inference, not proven: the KeyboardInterrupt skips or breaks the driver cleanup. HUP-2 bounds the
exit time even if this inference is wrong.

### Fix

Move the body of `_signal_handler` into a module-level function; the closure keeps only the call:

```python
        def _signal_handler(signum, frame):
            _handle_shutdown_signal(self, signum)
```

`_handle_shutdown_signal(cli, signum)` keeps the existing docstring, the guarded `logger.debug`,
the agent interrupt with the `HERMES_SIGTERM_GRACE` sleep, the prompt_toolkit branch, and the
final `raise KeyboardInterrupt()`, in that order, with `self` renamed to `cli`. It adds two calls:

1. First statement: if `_hermes_app` is not `None` and its `_loop` is not `None`, call
   `_start_signal_exit_watchdog(signum)` (HUP-2). The watchdog therefore counts from the signal,
   not from the end of the grace sleep.
2. After the grace sleep, before the prompt_toolkit `try`: `if _request_tui_exit_on_signal(): return`.

```python
def _request_tui_exit_on_signal() -> bool:
    """HUP-1: ask a running Textual app to exit; True when an exit was scheduled."""
    app = _hermes_app
    loop = getattr(app, "_loop", None) if app is not None else None
    if loop is None:
        return False
    loop.call_soon_threadsafe(app.exit)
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
| SIGHUP or SIGTERM | No Textual app (`_hermes_app` or its `_loop` is `None`) | No watchdog; existing prompt_toolkit branch, then `KeyboardInterrupt` |
| Second signal | Exit already scheduled | `app.exit()` scheduled again (harmless); no second watchdog (HUP-2) |

### Acceptance criteria

- **HUP-1-AC1.** Precondition: `cli._hermes_app` is a stub whose `_loop.call_soon_threadsafe` is
  a recorder; `_start_signal_exit_watchdog` is patched with a recorder; `HERMES_SIGTERM_GRACE=0`.
  Action: call `_handle_shutdown_signal(stub_cli, signal.SIGHUP)`. Result: the call returns
  without raising, the loop recorder received `app.exit`, and the watchdog recorder received
  `signal.SIGHUP`. With `_loop = None` the call raises `KeyboardInterrupt` and neither recorder
  is called. Verification: unit tests.
- **HUP-1-AC2.** Precondition: real `hermes` in tmux (`TERM=tmux-256color`, 80×24, Linux),
  scratch `HERMES_HOME`, STE-T8 fake server. Action: `tmux kill-session` 20 times in each of three
  phases: 3 s after launch, at the idle prompt, and while a response streams. After each hangup,
  copy `_TUI_LOG_PATH` (`cli.py:17912`; opened with `mode="w"`, so the next launch erases it)
  before the next launch. Result: the hermes PID is gone within 2 s at the idle prompt, within
  `HERMES_SIGTERM_GRACE` + 2 s while streaming, and within `_SIGNAL_EXIT_GRACE_S` +
  `_SIGNAL_CLEANUP_LIMIT_S` + 1 s after launch, in 60 of 60 hangups. The idle and streaming phases
  have no "forcing exit" log line; the launch phase records how many it has. Verification: tmux
  procedure; record the script, PIDs, and log copies in this spec.

### Tests (3)

- `test_hup1_running_tui_schedules_exit_without_interrupt` — a running app gets `exit` scheduled
  and the handler returns; a raised interrupt can leave the non-daemon input thread alive.
- `test_hup1_watchdog_starts_before_grace` — with an agent running and `HERMES_SIGTERM_GRACE=0.2`
  (`time.sleep` patched to record), the watchdog recorder is called before the grace sleep; the
  time limit must count from the signal.
- `test_hup1_no_tui_loop_raises_keyboard_interrupt` — without a running loop the handler raises
  `KeyboardInterrupt` and starts no watchdog; the prompt_toolkit fallback must keep its behavior.

---

## HUP-2 — Bound the exit time after a signal

### Problem

If the clean exit blocks, nothing ends the process. Python joins non-daemon threads in
`threading._shutdown` before it runs `atexit` handlers, so `_run_cleanup` (`cli.py:1029`) never
runs in the stuck state. `_run_cleanup` itself has no overall limit: `shutdown_mcp_servers()`
waits up to 15 s (`tools/mcp_tool.py:3498`), and the session-finalize hook and
`shutdown_memory_provider()` have no timeout.

### Fix

```python
_SIGNAL_EXIT_GRACE_S = 5.0     # clean Textual exit time after SIGHUP/SIGTERM
_SIGNAL_CLEANUP_LIMIT_S = 3.0  # forced exit waits this long for _run_cleanup
_signal_exit_watchdog: "threading.Thread | None" = None


def _start_signal_exit_watchdog(signum: int) -> threading.Thread:
    """HUP-2: end the process if the clean exit does not finish in time. One per process."""
    global _signal_exit_watchdog
    if _signal_exit_watchdog is not None:
        return _signal_exit_watchdog

    def _watch() -> None:
        time.sleep(_SIGNAL_EXIT_GRACE_S)
        logger.error("Still running %.1f s after signal %s; forcing exit", _SIGNAL_EXIT_GRACE_S, signum)
        cleanup = threading.Thread(target=_run_cleanup, name="signal-exit-cleanup", daemon=True)
        cleanup.start()
        cleanup.join(_SIGNAL_CLEANUP_LIMIT_S)
        os._exit(128 + signum)

    _signal_exit_watchdog = threading.Thread(target=_watch, name="signal-exit-watchdog", daemon=True)
    _signal_exit_watchdog.start()
    return _signal_exit_watchdog
```

Both threads are daemon threads, so a clean exit ends them. The signal handler runs on the main
thread only, so the started-flag check needs no lock. `_run_cleanup` returns at once if `atexit`
already ran it (`_cleanup_done`). Decision (2026-10-17): 5 s grace and 3 s cleanup limit; a slow
MCP shutdown is cut after 3 s only in the stuck case, where it would otherwise never run.

### Acceptance criteria

- **HUP-2-AC1.** Precondition: `time.sleep`, `_run_cleanup`, and `os._exit` patched with
  recorders; `_signal_exit_watchdog` reset to `None`. Action: start the watchdog for SIGHUP and
  join the returned thread. Result: `_run_cleanup` is called once, then `os._exit(129)`, and an
  ERROR record names the signal. With `_run_cleanup` patched to block on an unset event,
  `os._exit(129)` is still called after `_SIGNAL_CLEANUP_LIMIT_S` (patched to 0.1).
  Verification: unit tests.
- **HUP-2-AC2.** Precondition: real `hermes` in tmux as in HUP-1-AC2, launched with
  `PYTHONPATH=specs/tui-hangup-verification/stuck_exit` (a test-only `sitecustomize.py` that
  replaces `textual.app.App.exit` with a no-op, so the clean exit never happens). Action:
  `tmux kill-session` 5 times at the idle prompt. Result: the PID is gone within
  `_SIGNAL_EXIT_GRACE_S` + `_SIGNAL_CLEANUP_LIMIT_S` + 1 s each time, and the copied
  `_TUI_LOG_PATH` has the "forcing exit" line. Verification: tmux procedure, recorded here.

### Tests (3)

- `test_hup2_watchdog_runs_cleanup_then_exits` — cleanup runs before `os._exit(129)`; a stuck
  process must still release terminals, browsers, and MCP servers.
- `test_hup2_blocked_cleanup_still_exits` — a cleanup that never returns cannot keep the process
  alive past the limit.
- `test_hup2_second_signal_reuses_watchdog` — a second call returns the same daemon thread; two
  watchdogs could run `_run_cleanup` at the same time.

---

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
result; the module comment's contract becomes "with no Textual app, the handler raises
KeyboardInterrupt (and nothing else)".

### Acceptance criteria

- **HUP-3-AC1.** The six tests pass against the real handler, and
  `grep -n "_make_signal_handler" tests/` prints nothing. Verification: test run and grep.

---

## Implementation order

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| HUP-T1 | HUP-1-AC1, HUP-2-AC1, HUP-3-AC1 | None | Add the six new tests; change the six HUP-3 tests. | pending | `scripts/run_tests.sh tests/cli/test_tui_hangup_exit.py tests/hermes_cli/test_suppress_eio_on_interrupt.py` before HUP-T2: new tests and the six changed tests fail (names missing). | Not run. |
| HUP-T2 | HUP-1-AC1, HUP-2-AC1, HUP-3-AC1 | HUP-T1 | Add the three functions and constants; reduce the closure to the call. | pending | Same command: all pass. Baseline and final run of `tests/cli/` show no new failures. | Not run. |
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
class TestHUP1RequestExit: ...     # 3 tests
class TestHUP2ExitWatchdog: ...    # 3 tests
# tests/hermes_cli/test_suppress_eio_on_interrupt.py
class TestSignalHandlerLoggingRace: ...  # 6 tests, changed (HUP-3)
# Total: 6 new, 6 changed
```
