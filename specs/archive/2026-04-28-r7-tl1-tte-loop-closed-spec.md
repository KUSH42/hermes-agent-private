# CLI — R7-T-L1 TTE frame producer "Event loop is closed" teardown noise

**Status:** IMPLEMENTED
**Date:** 2026-04-28
**Branch base:** `feat/textual-migration`
**Addresses:** R7-T-L1 (live audit findings round 7, tmux pass — flow 3 teardown)
**Test file:** `tests/tui/test_cli_tte.py` (extend existing if present, else create)
**Estimated tests:** 2

---

## Summary

Round-7 tmux flow 3 captured one `WARNING cli: TTE frame error: Event loop is
closed` + full traceback in `errors.log` during fast cold-mount-cycle
teardown. The TTE frame producer (running on a daemon thread) queues a frame
*after* `TmuxDriver.__exit__` closed the asyncio loop. The existing
`except concurrent.futures.CancelledError` clause at `cli.py:3582` already
recognizes this teardown-race class and demotes it to DEBUG, but the
adjacent `RuntimeError("Event loop is closed")` raised by
`asyncio.BaseEventLoop._check_closed()` falls through to the broad
`except Exception` at `cli.py:3589` which emits WARNING + traceback.

Symmetric exit-side cousin of R4-T-H1 (which fixed the entry-side banner
mount race). Fix: extend the narrow cancellation-class clause to also catch
`RuntimeError` raised by a closed loop, demote to DEBUG. Operator triage
benefits — `errors.log` returns to 0 bytes through cold-mount-cycle teardown.

---

## R7-T-L1 — Demote `Event loop is closed` from WARNING to DEBUG

### Problem

**File:** `cli.py:3582-3590`

```python
# current
except concurrent.futures.CancelledError:
    # Recovered race: app teardown cancelled an in-flight call_from_thread
    # future while the producer was still queueing frames. No data loss —
    # the static banner write at the end is gated on rendered_any.
    # Note: concurrent.futures.CancelledError != asyncio.CancelledError;
    # call_from_thread wraps cancellation via concurrent.futures.Future.
    logger.debug("TTE frame producer cancelled at teardown", exc_info=True)
except Exception as exc:
    logger.warning("TTE frame error: %s", exc, exc_info=True)
```

When `TmuxDriver.__exit__` (or any fast app teardown) closes the asyncio
loop while the producer thread is mid-`iter_frames` loop, the next
`_queue_frame(rich_frame)` call invokes
`app.call_from_thread(_drain_latest)` which calls
`asyncio.run_coroutine_threadsafe(...)` →
`loop.call_soon_threadsafe(callback)` → `loop._check_closed()` →
`RuntimeError("Event loop is closed")`. This is not a real bug — the frame
is correctly abandoned because the app is going away — but the broad
`except Exception` clause routes it to WARNING + traceback.

**Evidence (R7 errors.log.tmux):**

```
2026-04-28 09:00:23,797 WARNING cli: TTE frame error: Event loop is closed
Traceback (most recent call last):
  File "cli.py", line 3573, in _play_tte_in_output_panel
    _queue_frame(rich_frame)
  File "cli.py", line 3550, in _queue_frame
    app.call_from_thread(_drain_latest)
  File "textual/app.py", line 1803, in call_from_thread
    future: Future[CallThreadReturnType] = asyncio.run_coroutine_threadsafe(...)
  File "asyncio/tasks.py", line 936, in run_coroutine_threadsafe
    loop.call_soon_threadsafe(callback)
  File "asyncio/base_events.py", line 807, in call_soon_threadsafe
    self._check_closed()
RuntimeError: Event loop is closed
```

### Fix

**File:** `cli.py:3582-3590`

Extend the narrow clause to also catch `RuntimeError` matching the
closed-loop signature, demote to DEBUG. Keep the broad `except Exception`
in place for any genuinely unexpected error.

```python
except concurrent.futures.CancelledError:
    # Recovered race: app teardown cancelled an in-flight call_from_thread
    # future while the producer was still queueing frames. No data loss —
    # the static banner write at the end is gated on rendered_any.
    # Note: concurrent.futures.CancelledError != asyncio.CancelledError;
    # call_from_thread wraps cancellation via concurrent.futures.Future.
    logger.debug("TTE frame producer cancelled at teardown", exc_info=True)
except RuntimeError as exc:
    # Symmetric teardown race (R7-T-L1): app closed the asyncio loop before
    # the producer thread finished iter_frames; call_from_thread →
    # run_coroutine_threadsafe → call_soon_threadsafe → _check_closed
    # raises RuntimeError("Event loop is closed"). Frame is abandoned by
    # design — same recovery semantics as the CancelledError sibling.
    if "Event loop is closed" in str(exc):
        logger.debug("TTE frame producer hit closed loop at teardown", exc_info=True)
    else:
        logger.warning("TTE frame error: %s", exc, exc_info=True)
except Exception as exc:
    logger.warning("TTE frame error: %s", exc, exc_info=True)
```

The string check on `str(exc)` is intentional: only the closed-loop variant
is a known teardown race. Any other `RuntimeError` (e.g. a real bug raised
inside `iter_frames`) routes to WARNING via the else branch — preserving
the existing diagnostic signal.

### Behavior table

| Exception | Old severity | New severity | Reason |
|-----------|--------------|--------------|--------|
| `concurrent.futures.CancelledError` | DEBUG | DEBUG | unchanged — existing clause |
| `RuntimeError("Event loop is closed")` | **WARNING + traceback** | **DEBUG + traceback** | known teardown race; frame abandoned by design |
| `RuntimeError("<other message>")` | WARNING + traceback | WARNING + traceback | could be a real bug — keep loud |
| Any other `Exception` | WARNING + traceback | WARNING + traceback | unchanged — broad fallback |

### Tests (2)

Both tests target the producer-side exception handling. Use a stub
`app.call_from_thread` that raises the relevant exception and assert the
log severity. No real Textual app, no Pilot, no full TTE run needed — just
exercise the except block.

- `test_runtime_error_event_loop_closed_demoted_to_debug` — patch
  `app.call_from_thread` to raise `RuntimeError("Event loop is closed")`;
  invoke the producer iteration; assert `caplog` has zero
  `WARNING`-level records and ≥1 `DEBUG`-level record matching `"closed
  loop at teardown"`. Mirrors the R7 captured artifact.

- `test_runtime_error_other_message_still_warning` — patch
  `app.call_from_thread` to raise `RuntimeError("something else broke")`;
  assert `caplog` has ≥1 `WARNING`-level record with the original
  formatting (`"TTE frame error: %s"` → `"TTE frame error: something
  else broke"`). Confirms the string-match guard preserves loudness for
  unknown RuntimeErrors.

If `tests/tui/test_cli_tte.py` does not exist yet, create it with these 2
tests under a `TestTteProducerTeardown` class. Otherwise extend the
existing module.

---

## Implementation order

Single-issue spec — no ordering required.

---

## Test file layout

```python
# tests/tui/test_cli_tte.py — new or extension

class TestTteProducerTeardown:
    def test_runtime_error_event_loop_closed_demoted_to_debug(self, caplog): ...
    def test_runtime_error_other_message_still_warning(self, caplog): ...
# Total: 2 tests
```

Tests use `caplog` + a stub `app.call_from_thread` callable that raises
the target exception. Producer logic is invoked synchronously by
constructing the relevant section of `_play_tte_in_output_panel` (or
factoring the except-handling into a small helper if the inline test is
awkward — implementer's call).

---

## Risk + scope

- **Concept-doc orthogonal.** TTE producer is `cli.py`-side, not on the
  tool-block owner-paths list. Concept-doc v3.6 freeze respected.
- **Invariant gates orthogonal.** IL-1..IL-8 are tool-block invariants.
- **Pilot regression risk: zero.** Pilot bypasses `_play_tte_in_output_panel`
  entirely (Pilot pass artifacts confirm).
- **Diagnostic signal preserved.** Real RuntimeErrors from `iter_frames`
  or any other producer bug still emit WARNING + traceback via the else
  branch and the broad `except Exception` fallback.
- **String-match guard.** Anchor on `"Event loop is closed"` substring
  (the canonical CPython message). If a future Python version changes the
  message, the bug returns to WARNING — fail-loud, not fail-silent.
  Project exception-handling rule satisfied: explicit comment explains
  the swallow narrow.
- **tmux verification.** After fix lands, re-run round-7 flow 3 and
  confirm `errors.log` is 0 bytes through teardown. This is the round-8
  audit's R7-T-L1 verification row.

## Memory hygiene (post-implement)

After commit lands:

- Update `~/.claude/skills/tui-development/SKILL.md` changelog: "TTE
  producer thread teardown can hit `RuntimeError('Event loop is closed')`
  via `app.call_from_thread` → `run_coroutine_threadsafe`; this is a
  benign teardown race symmetric to `CancelledError` and should DEBUG, not
  WARN. Pattern applies to any daemon-thread worker that calls
  `call_from_thread` past app teardown."
- Append to `~/.claude/skills/tui-development/references/reference_textual_impl_gotchas.md`:
  "`call_from_thread` raises `RuntimeError('Event loop is closed')` (not
  `CancelledError`) when the loop has finished closing — narrow your
  except clauses to handle both signatures."
- Add memory project entry `project_r7_tl1_tte_loop_closed.md` with
  status IMPLEMENTED + commit hash; index entry in `MEMORY.md`.
