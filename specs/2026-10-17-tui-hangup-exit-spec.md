# CLI — TUI Exit on Terminal Hangup Spec

**Status:** DRAFT
**Implementation:** not started <!-- not started | partial | complete -->
**Acceptance:** unverified <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-17
**Branch base:** `dev`
**Source revision:** `45d31f20fc9` (Textual 8.2.8, CPython 3.11.13 in `venv/`)
**Concept owners:** none. Process lifecycle on signals has no concept document; the change is local to `cli.py` and needs no shared contract.
**Addresses:** STE-T8 finding 6 ([live-terminal.md](stream-effects-verification/live-terminal.md#findings-outside-the-effect-pipeline))
**Test file:** `tests/cli/test_tui_hangup_exit.py`
**Estimated tests:** 4

---

## Summary

When the terminal closes, the Textual TUI process can stay alive indefinitely. On 2026-10-17,
4 of 15 hangups (`tmux kill-session`) left a hermes process running, each holding 175–353 MB.
The leaked processes filled host memory until the kernel OOM killer ran. This spec makes the TUI
exit cleanly on SIGHUP and SIGTERM, and adds a time limit that ends the process if the clean exit
does not finish.

## Scope and owners

In scope: `_signal_handler` inside `HermesCLI.run()` (`cli.py:17568-17640`) on the Textual path.

Out of scope: the prompt_toolkit fallback branch (`cli.py:17630-17639`, unchanged), single-query
mode `_signal_handler_q` (`cli.py:18303`), and `hermes update` hangup protection.

---

## HUP-1 — Ask Textual to exit instead of raising KeyboardInterrupt

### Problem

`run()` registers `_signal_handler` for SIGTERM and SIGHUP (`cli.py:17643-17646`) before the
Textual app runs (`cli.py:17778`). The handler looks for a prompt_toolkit app. On the Textual path,
`get_app_or_none()` returns `None`, so the handler falls through to:

```python
            raise KeyboardInterrupt()  # fallback for non-prompt_toolkit contexts
```

The exception starts in whatever frame the main thread runs, inside Textual's asyncio loop.
Textual stops its driver only in the `finally` block of `_process_messages`
(`textual/app.py:3495-3514`). The driver's input thread is not a daemon thread
(`textual/drivers/linux_driver.py:295`), so if the driver does not stop, interpreter shutdown
waits for that thread forever.

Evidence (fact): a `faulthandler` dump of a leaked process shows the main thread in
`threading._shutdown` (`threading.py:1590`) and two `textual-input` threads in
`selectors.select`; every Hermes-owned thread is a daemon thread. The startup banner first failed
with `OSError: [Errno 5] Input/output error`. Inference, not yet proven: the KeyboardInterrupt
skips or breaks the driver cleanup. HUP-2 bounds the exit time even if this inference is wrong.

### Fix

Add a module-level function in `cli.py` and call it from `_signal_handler` immediately before the
prompt_toolkit `try` block (`cli.py:17630`):

```python
def _request_tui_exit_on_signal(signum: int) -> bool:
    """HUP-1: ask a running Textual app to exit; True when an exit was scheduled."""
    app = _hermes_app
    loop = getattr(app, "_loop", None) if app is not None else None  # set by App.run_async
    if loop is None:
        return False
    _start_signal_exit_watchdog(signum)
    loop.call_soon_threadsafe(app.exit)
    return True
```

```python
            if _request_tui_exit_on_signal(signum):
                return  # Textual unwinds normally and stops its driver
```

`App.exit()` runs on the event loop, so Textual's `finally` block stops the driver and joins the
input thread. The existing interrupt and grace window above the new call stay unchanged.

### Behavior table

| Signal | App state | Expected |
|---|---|---|
| SIGHUP or SIGTERM | Textual app running (`_loop` set) | `app.exit()` scheduled; no KeyboardInterrupt; process exits |
| SIGHUP or SIGTERM | Textual app not started or finished (`_loop` is `None`) | Existing prompt_toolkit branch, then `KeyboardInterrupt` |
| SIGHUP or SIGTERM | Agent running | Existing `agent.interrupt()` and grace sleep first, then the row above |

### Acceptance criteria

- **HUP-1-AC1.** Precondition: `_hermes_app` is a stub whose `_loop` records calls. Action: call
  `_request_tui_exit_on_signal(signal.SIGHUP)`. Result: returns `True`, `call_soon_threadsafe`
  received `app.exit`, and the watchdog thread started. With `_loop = None` it returns `False`
  and schedules nothing. Verification: unit tests in the test file.
- **HUP-1-AC2.** Precondition: real `hermes` in tmux (`TERM=tmux-256color`, 80×24, Linux),
  scratch `HERMES_HOME`, STE-T8 fake server. Action: `tmux kill-session` 20 times in each phase:
  3 s after launch, at the idle prompt, and while a response streams. Result: the hermes PID is
  gone within 2 s in 60 of 60 hangups, with no "forcing exit" log line. Fails on any survivor or
  on a forced exit. Verification: tmux procedure; record the script and PIDs in this spec.

### Tests (2)

- `test_hup1_running_tui_schedules_exit` — a running app gets `exit` scheduled and no
  KeyboardInterrupt is raised; a raised interrupt can leave the non-daemon input thread alive.
- `test_hup1_no_tui_loop_falls_back` — without a running loop the function returns `False`; the
  prompt_toolkit path must keep its behavior.

---

## HUP-2 — Bound the exit time after a hangup

### Problem

If the clean exit blocks (for example, a write to the closed terminal), nothing ends the
process. Python joins non-daemon threads in `threading._shutdown` before it runs `atexit`
handlers, so `_run_cleanup` (`cli.py:1029`) never runs in the stuck state either.

### Fix

```python
_SIGNAL_EXIT_GRACE_S = 5.0  # time for a clean Textual exit after SIGHUP/SIGTERM


def _start_signal_exit_watchdog(signum: int) -> None:
    """HUP-2: end the process if the clean exit does not finish in time."""
    def _watch() -> None:
        time.sleep(_SIGNAL_EXIT_GRACE_S)
        logger.error("Still running %.1f s after signal %s; forcing exit", _SIGNAL_EXIT_GRACE_S, signum)
        _run_cleanup()
        os._exit(128 + signum)

    threading.Thread(target=_watch, name="signal-exit-watchdog", daemon=True).start()
```

The thread is a daemon thread, so a clean exit ends it. `_run_cleanup` returns at once if
`atexit` already ran it (`_cleanup_done`).

### Acceptance criteria

- **HUP-2-AC1.** Precondition: `time.sleep`, `_run_cleanup`, and `os._exit` patched. Action:
  start the watchdog for SIGHUP and join it. Result: `_run_cleanup` is called once, then
  `os._exit(129)`, and an ERROR record names the signal. Verification: unit test.
- **HUP-2-AC2.** Precondition: the HUP-1 path patched to skip `app.exit` (simulated stuck exit)
  in a real tmux session. Action: `tmux kill-session`. Result: the PID is gone within 7 s and
  the log has the "forcing exit" line. Verification: tmux procedure, recorded here.

### Tests (2)

- `test_hup2_watchdog_runs_cleanup_then_exits` — cleanup runs before `os._exit(129)`; a stuck
  process must still release terminals, browsers, and MCP servers.
- `test_hup2_watchdog_thread_is_daemon` — the watchdog cannot itself keep the process alive.

---

## Implementation order

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| HUP-T1 | HUP-1-AC1, HUP-2-AC1 | None | Add the four unit tests; confirm they fail on `45d31f20fc9` (names missing). | pending | `scripts/run_tests.sh tests/cli/test_tui_hangup_exit.py`; 4 fail. | Not run; spec is DRAFT. |
| HUP-T2 | HUP-1-AC1, HUP-2-AC1 | HUP-T1 | Add both functions and the handler call. | pending | Same command; 4 pass. `tests/cli/` and `tests/hermes_cli/test_suppress_eio_on_interrupt.py` show no new failures against baseline. | Not run. |
| HUP-T3 | HUP-1-AC2, HUP-2-AC2 | HUP-T2 | tmux hangup procedure. | pending | 60 of 60 exit within 2 s; forced case exits within 7 s. | Not run; must not overlap a running STE-T8 matrix. |

## Verification evidence

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| HUP-1-AC1 | unverified | Not run | Not recorded | Unit tests. | No evidence yet. | Run HUP-T1, HUP-T2. |
| HUP-1-AC2 | unverified | Not run | Not recorded | tmux hangups. | Defect: 4 of 15 hangups leaked on `ce5e94a5540`/`e2df3682372` (live-terminal.md finding 6). | Run HUP-T3. |
| HUP-2-AC1 | unverified | Not run | Not recorded | Unit test. | No evidence yet. | Run HUP-T2. |
| HUP-2-AC2 | unverified | Not run | Not recorded | tmux forced case. | No evidence yet. | Run HUP-T3. |

## Rollout and recovery

No durable data format changes. A forced exit (HUP-2) skips Python finalizers other than
`_run_cleanup`; it happens only 5 s after SIGHUP or SIGTERM. Unverified: whether every
completed turn is in `state.db` at that point. HUP-T3 must reopen the forced-exit session with
`hermes --resume` and check that its last completed turn is present. Recovery: revert the two
functions and the handler call.

## Open decisions

1. Confirm the 5 s grace. A larger value delays freeing memory after a closed terminal; a smaller
   value can cut a slow but clean MCP shutdown.

---

## Test file layout

```python
# tests/cli/test_tui_hangup_exit.py

class TestHUP1RequestExit: ...     # 2 tests
class TestHUP2ExitWatchdog: ...    # 2 tests
# Total: 4 tests
```
