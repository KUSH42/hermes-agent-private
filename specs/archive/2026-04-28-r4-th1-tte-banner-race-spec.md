# Round-4 tmux Audit Fix — R4-T-H1 TTE startup banner worker / OutputPanel.compose race

**Status:** IMPLEMENTED
**Date:** 2026-04-28
**Branch base:** `feat/textual-migration`
**Addresses:** Round-4 live-audit finding R4-T-H1 (`/home/xush/.hermes/2026-04-28-live-audit-findings-r4.md`). First finding caught by the new tmux real-PTY harness; invisible to Pilot because `HermesApp.run_test()` bypasses the CLI banner-worker entry path.
**Test file:** `tests/tui/test_tte_banner_race.py`
**Estimated tests:** 5

---

## Summary

`Cli._play_tte_in_output_panel` is invoked from a daemon startup thread and calls `app.call_from_thread(_drain_latest)`. The `_drain_latest` async function does `app.query_one(StartupBannerWidget)` to find the pre-mounted target. On cold mount under a real PTY, the daemon thread wins the race against `OutputPanel.compose()`: the widget hasn't yet been mounted, `query_one` raises `NoMatches`, and the call site logs at WARNING with a 12-frame traceback.

R4 captured **two** `NoMatches` warnings within 3 ms of each other at boot, plus one `CancelledError` 3 s later mid-animation when the post-mount future got cancelled while the producer was still queuing frames. Together they spam **108 lines into `errors.log` per cold mount**.

The expectation in the existing docstring is correct ("StartupBannerWidget is pre-mounted in OutputPanel.compose() so it is always queryable — no runtime mount needed") — but the assumption holds only after `compose()` has run. The producer thread races that. Fix: synchronize the producer against a `threading.Event` set when `StartupBannerWidget` enters its `on_mount`. Drop the WARNING to DEBUG when fired pre-event (banner not yet ready is a normal startup race, recovered by the wait-then-retry below).

This is the same defect class as round-1 H-2 (`LiveLineWidget` pre-engine race): a known-handled startup race emitting at WARNING, polluting the operator triage feed.

---

## R4-T-H1 — TTE worker queries `StartupBannerWidget` before `OutputPanel.compose()` runs

### Problem

**Files:**
- `cli.py:3477-3534` (`_play_tte_in_output_panel` worker)
- `cli.py:3505-3509` (`query_one(StartupBannerWidget)` + `WARNING` swallow with `exc_info=True`)
- `cli.py:3565` (`except Exception as exc: logger.warning("TTE frame error: %s", ...)` — catches the `CancelledError` mid-frame)
- `hermes_cli/tui/widgets/__init__.py:355-362` (`OutputPanel.compose` — yields `StartupBannerWidget` first)
- `hermes_cli/tui/widgets/__init__.py:662-685` (`StartupBannerWidget` definition — has no `on_mount` today)

**R4 evidence (tmux pass, 108-line boot spam, errors.log):**

```
08:06:11,053 WARNING cli: TTE: StartupBannerWidget not found:
  No nodes match 'StartupBannerWidget' on _HermesScreen(id='_default')
  Traceback (most recent call last):
    ... 12 frames rooted in linux_driver._sigcont_application
        → start_application_mode → asyncio.get_running_loop()
        → RuntimeError: no running event loop → handled-then-re-raised
          as NoMatches from _drain_latest

08:06:11,056 WARNING cli: TTE: StartupBannerWidget not found: ... (identical traceback)

08:06:13,972 WARNING cli: TTE frame error:
  concurrent.futures._base.CancelledError
  ... (frame queue draining against an app whose call_from_thread future got cancelled)
```

**Race chain:**

1. `cli.show_banner_with_startup_effect(tui=True)` runs on the daemon startup thread.
2. It calls `self._play_startup_text_effect(tui=True)` which spawns the TTE worker (`_play_tte_in_output_panel`) and immediately starts queueing frames via `_queue_frame`.
3. `_queue_frame` schedules `_drain_latest` via `app.call_from_thread`. The first scheduled call lands on the event loop.
4. `_drain_latest` runs `app.query_one(StartupBannerWidget)`. If `OutputPanel.compose()` hasn't run yet, the widget is not in the DOM. `query_one` raises `NoMatches`.
5. The `except Exception` at `cli.py:3505-3509` logs at **WARNING** with `exc_info=True`. The widget *will* exist a few ms later, but the worker has already produced two frames before then, each emitting one warning.
6. After mount completes, `_drain_latest` succeeds for subsequent frames. But the lifetime of the `call_from_thread` future returned by step 3 is finite; if it gets cancelled (e.g. by app teardown of the pre-mount queue), the catch at `cli.py:3565` logs the `CancelledError` at WARNING.

**Why Pilot missed it:** `HermesApp.run_test()` enters via the Pilot harness which bypasses `cli.py`'s banner-worker entry. The CLI banner-play code path is reachable only via the binary entry point.

**Independent rule violation:** the `WARNING` emission at `cli.py:3508` for a known-recovered race violates the same operator-triage-feed rule that round-1 H-2 fixed for `LiveLineWidget`. Even if the race were impossible to remove, this WARN should be DEBUG.

### Fix

Two coordinated changes:

**(1) `hermes_cli/tui/widgets/__init__.py:662-685`** — give `StartupBannerWidget` an `on_mount` that sets a module-level `threading.Event`:

`threading` is not currently imported in this file (the existing `"threading.Event | None"` annotations are string-quoted). Add `import threading as _threading` to the **top-level imports section** (after `import time`, before the `from contextlib` / `from dataclasses` block at ~line 34). Then add `STARTUP_BANNER_READY` at module level immediately before the `StartupBannerWidget` class definition (~line 662):

```python
# Top-of-file imports section (after `import time`):
import threading as _threading

# Module-level constant (just before StartupBannerWidget class, ~line 662):
# Set when StartupBannerWidget mounts. Producer threads (the CLI TTE worker)
# wait on this before assuming query_one() will succeed.
STARTUP_BANNER_READY = _threading.Event()


class StartupBannerWidget(Static):
    """Lightweight inline startup banner host inside OutputPanel.

    Used for startup TTE frames so animation doesn't go through
    ``CopyableRichLog.clear()+write()`` on every frame.
    """

    DEFAULT_CSS = """
    StartupBannerWidget {
        height: auto;
        width: auto;
        min-width: 100%;
        overflow-x: hidden;
        margin: 1 0 0 0;
    }
    """

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(Text(""), **kwargs)

    def on_mount(self) -> None:
        STARTUP_BANNER_READY.set()

    def set_frame(self, rich_text: Text) -> None:
        self.update(rich_text)
```

**Reset on app teardown** — also clear the event when the widget unmounts so a hot-reload / second App instance starts from a clean state:

```python
    def on_unmount(self) -> None:
        STARTUP_BANNER_READY.clear()
```

**(2) `cli.py:3477-3534`** — in `_play_tte_in_output_panel`, wait for the event before the first `_queue_frame`. Drop the inner WARNING to DEBUG (the wait below makes it pre-mount-only and recovered by definition). Replace the bare `except Exception:` swallow body with a narrowed catch.

Replace lines 3477-3534 (showing the changed top):

```python
def _play_tte_in_output_panel(
    self, effect_name: str, plain_hero: str, params: dict
) -> bool:
    import threading as _threading
    from rich.text import Text

    app = _hermes_app
    if app is None:
        return False

    # Block until OutputPanel.compose has mounted StartupBannerWidget.
    # Bounded wait: if the banner never mounts (e.g. fallback non-TUI path
    # routed here in error), give up quietly rather than hang the daemon.
    from hermes_cli.tui.widgets import STARTUP_BANNER_READY
    if not STARTUP_BANNER_READY.wait(timeout=2.0):
        logger.debug(
            "TTE: StartupBannerWidget did not mount within 2s; "
            "skipping animation (no-op)"
        )
        return False

    from hermes_cli.tui.tte_runner import iter_frames
    MAX_FRAMES = 3000
    MAX_WALL_S = 30.0
    rendered_any = False
    state_lock = _threading.Lock()
    latest_frame: Text | None = None
    update_in_flight = False
    template = self._build_startup_banner_template(plain_hero)

    async def _drain_latest() -> None:
        import asyncio as _asyncio
        nonlocal latest_frame, update_in_flight
        from hermes_cli.tui.widgets import StartupBannerWidget
        try:
            widget = app.query_one(StartupBannerWidget)
        except NoMatches:
            # Banner unmounted between event set and frame drain (e.g. teardown).
            # Recovered: producer's next call will hit the timeout above.
            logger.debug("TTE: StartupBannerWidget vanished mid-stream", exc_info=True)
            with state_lock:
                update_in_flight = False
            return
        while True:
            with state_lock:
                frame = latest_frame
                latest_frame = None
                if frame is None:
                    update_in_flight = False
                    return
            widget.set_frame(frame)
            await _asyncio.sleep(1.0 / 60)

    # ... _queue_frame and the producer loop unchanged below ...
```

`NoMatches` import: cli.py uses **local (function-scoped) imports** for all Textual symbols — there are no module-level Textual imports. Add `NoMatches` as a local import inside `_drain_latest`, alongside the existing `from hermes_cli.tui.widgets import StartupBannerWidget`:

```python
from textual.css.query import NoMatches
from hermes_cli.tui.widgets import StartupBannerWidget
```

**(3) `cli.py:3565`** — narrow the `except Exception` for the producer frame loop. `CancelledError` is the only known recoverable failure mode (worker still queueing while `call_from_thread` future is cancelled at teardown). Log it at DEBUG with an explicit comment; keep generic `Exception` at WARNING for genuine surprises.

```python
# was:
except Exception as exc:
    logger.warning("TTE frame error: %s", exc, exc_info=True)

# becomes:
except concurrent.futures.CancelledError:
    # Recovered race: app teardown cancelled an in-flight call_from_thread
    # future while the producer was still queueing frames. No data loss —
    # the static banner write at the end is gated on rendered_any.
    logger.debug("TTE frame producer cancelled at teardown", exc_info=True)
except Exception as exc:
    logger.warning("TTE frame error: %s", exc, exc_info=True)
```

`concurrent.futures.CancelledError` import: cli.py already has `import threading` at line 57 but no `import concurrent.futures`. Add it immediately after `import threading` at line 57:

```python
import threading
import concurrent.futures  # add this line
```

**Note:** `concurrent.futures.CancelledError` and `asyncio.CancelledError` are **two distinct exception classes** in Python 3.8+. The `call_from_thread` return value is a `concurrent.futures.Future`; when that future is cancelled, the worker thread sees `concurrent.futures.CancelledError` (visible as `concurrent.futures._base.CancelledError` in tracebacks — confirmed by R4 evidence). Do not confuse with `asyncio.CancelledError`.

### Why not "pre-mount higher in the DOM"?

Round-4 finding's fix sketch suggested an alternative: pre-mount `StartupBannerWidget` somewhere lifted above `OutputPanel.compose()`. Rejected:

- The widget belongs in `OutputPanel` for layout reasons (margin, width, scroll context). Lifting it would create a second composition path with its own bugs.
- The race window is small (~3 ms in R4 evidence). A bounded `Event.wait(2.0)` covers it without touching DOM topology.
- Other DOM-mount races are imaginable (engine-attach, theme-load); standardize on the `threading.Event` pattern instead of moving widgets around.

### Behavior table

| Scenario | Before | After |
|----------|--------|-------|
| Cold mount, daemon thread reaches `_play_tte_in_output_panel` before `OutputPanel.compose()` | 2× WARNING with 12-frame traceback in `errors.log`; 1× WARNING `CancelledError` ~3 s later; 108 total lines per boot | producer waits ≤2 s for `STARTUP_BANNER_READY`; first `_queue_frame` runs only after widget mounts; zero `errors.log` entries |
| Cold mount where `OutputPanel.compose()` runs first (warm cache, fast disk) | 0 WARNINGs (already correct) | producer waits 0 ms (event already set); 0 WARNINGs (unchanged behavior) |
| Banner never mounts (e.g. non-TUI fallback misroutes here) | infinite frame loop spamming `_queue_frame` against a missing widget; 60+ WARNINGs | one DEBUG log, return `False`, no frames queued, no spam |
| App teardown cancels `call_from_thread` future mid-animation | WARNING `TTE frame error: CancelledError` with traceback | DEBUG `TTE frame producer cancelled at teardown` with traceback; no `errors.log` entry |
| Banner widget unmounted mid-stream (theoretical — DOM mutation during animation) | WARNING `StartupBannerWidget not found` per frame | DEBUG once per drain call; producer exits cleanly |
| Hot-reload / second App instance after teardown | `STARTUP_BANNER_READY` still set from prior process; potential incorrect early `query_one` | `on_unmount` clears the event; second instance waits correctly |

### Tests (5) — `tests/tui/test_tte_banner_race.py`

**Test isolation fixture (required):** `STARTUP_BANNER_READY` is module-level state. Add an `autouse=True` session-scoped or function-scoped fixture that calls `STARTUP_BANNER_READY.clear()` in teardown to prevent event state from leaking between tests:

```python
import pytest
from hermes_cli.tui.widgets import STARTUP_BANNER_READY

@pytest.fixture(autouse=True)
def reset_startup_banner_event():
    STARTUP_BANNER_READY.clear()
    yield
    STARTUP_BANNER_READY.clear()
```

- `test_startup_banner_sets_event_on_mount` — instantiate `StartupBannerWidget` under a minimal `App(App)` host; assert `STARTUP_BANNER_READY.is_set() is False` before mount; await mount; assert `is_set() is True`.
- `test_startup_banner_clears_event_on_unmount` — same setup; await mount; await unmount; assert `is_set() is False`.
- `test_play_tte_returns_false_when_banner_never_mounts` — patch `hermes_cli.tui.widgets.STARTUP_BANNER_READY` with a mock whose `.wait()` returns `False`; patch `cli._hermes_app` with a non-None mock; instantiate a minimal `Cli`-like object and call `_play_tte_in_output_panel(effect_name='matrix', plain_hero='test', params={})`; assert returns `False`; patch `cli.logger`; assert one DEBUG call matching `"did not mount within 2s"`; assert zero WARNING calls.
- `test_drain_latest_logs_debug_on_NoMatches` — mock `app.query_one` to raise `NoMatches`; extract `_drain_latest` from a call to `_play_tte_in_output_panel` by patching `STARTUP_BANNER_READY.wait` to return `True` and `_queue_frame` to capture the first coroutine; `asyncio.run` the coroutine; patch `cli.logger`; assert exactly one DEBUG call matching `"vanished mid-stream"` and zero WARNING calls.
- `test_frame_loop_swallows_CancelledError_at_debug` — patch `hermes_cli.tui.tte_runner.iter_frames` to yield one frame then raise `concurrent.futures.CancelledError`; patch `STARTUP_BANNER_READY.wait` to return `True`; patch `app.call_from_thread` to no-op; call `_play_tte_in_output_panel`; assert `logger.debug` called with `"cancelled at teardown"`; assert `logger.warning` NOT called for that path; assert return value is `True` (one frame was produced before cancellation, so `rendered_any` is `True`).

---

## Implementation order

1. **Widget event first** — add `import threading as _threading` to top-level imports; add `STARTUP_BANNER_READY`, `on_mount`, `on_unmount` in `hermes_cli/tui/widgets/__init__.py`. Independent of cli.py changes; safe to land alone (event is just set, nothing reads it yet).
2. **CLI worker second** — add `import concurrent.futures` after `import threading` at cli.py line 57; add the `wait(timeout=2.0)` gate (with local `from hermes_cli.tui.widgets import STARTUP_BANNER_READY`); narrow `_drain_latest`'s catch to `except NoMatches` (with local `from textual.css.query import NoMatches`); narrow the frame loop catch to `except concurrent.futures.CancelledError`. Also update the docstring at `cli.py:3480` that incorrectly states the widget is "always queryable — no runtime mount needed"; replace with: "A threading.Event gate (STARTUP_BANNER_READY) ensures the producer thread waits for compose() to complete before querying."
3. **Tests last** — write all 5; run targeted: `pytest tests/tui/test_tte_banner_race.py -x`.

Single commit recommended (one logical fix surface): `fix(tui): R4-T-H1 sync TTE worker against StartupBannerWidget mount`.

---

## Out of scope

- Lifting `StartupBannerWidget` higher in the DOM topology — see "Why not" above.
- Generalizing the `Event` pattern into a reusable `WidgetReadyGate` helper — premature; one site uses it today. Revisit if a third widget needs the same pattern.
- Verifying every other `app.query_one` call site under daemon-thread access — separate audit. R4 evidence pinpoints `_drain_latest` as the only racing site in the cold-mount path.
- The `_render_startup_banner_text` write at `cli.py:3613` — uses the same `query_one` pattern but only fires after TTE completes (not during boot), so the race window doesn't apply. If it ever races (e.g. tte disabled but banner still drawn), it surfaces as a separate finding.

## Risk

- **2-second timeout under slow boots**: typical `OutputPanel.compose` runs in <50 ms (R4 evidence: 25 ms cold mount + 3 ms race window). 2 s is 40× margin. If a degraded environment exceeds it, the timeout returns `False` and the daemon proceeds without animation — graceful degradation, not a crash. The DEBUG log records it.
- **Daemon thread holding `STARTUP_BANNER_READY.wait` blocks teardown**: `wait(timeout=2.0)` returns within 2 s regardless of state. Daemon is short-lived after the wait either way; teardown is unaffected.
- **`CancelledError` narrowing might miss a real bug**: the `Exception` clause below it still catches anything that isn't `CancelledError` and logs at WARNING. Net safer than the current bare `Exception` catch.
- **Existing `query_one` `except Exception` becomes `except NoMatches`**: more specific. A different exception class (e.g. `RuntimeError` from `start_application_mode`) would now propagate. R4 evidence shows the only thing this catch ever sees is `NoMatches` raised from `_drain_latest`'s lookup. If a different exception ever surfaces, it'd be a real bug worth a traceback at the call site rather than this swallow.

## Cross-references

- Audit: `/home/xush/.hermes/2026-04-28-live-audit-findings-r4.md` §R4-T-H1
- Round-1 spec (analogous race fix for `LiveLineWidget`): `~/.hermes/2026-04-28-h1-h2-fix-spec.md` §H-2
- Streaming Exception Sweep memory: `~/.claude/projects/-home-xush--hermes-hermes-agent/memory/project_streaming_exception_sweep.md` (H4 origin — same pattern: pre-mount race, recovered, but emitted at WARNING)
- tmux audit reference: `~/.claude/skills/tui-development/references/tmux-audit.md` (the harness that caught this)
- Related: `cli.py:3318` (`_play_tte_in_output_panel` call site in `_play_startup_text_effect`)

## Frame impact

None. `cli.py` worker entry + a single widget `on_mount`/`on_unmount` pair. No `docs/concept.md` clauses touched. No axis-bus, renderer registry, density resolver, feedback contract, or invariant test changes. Frame-frozen-safe (active freeze 2026-04-27 → 2026-05-11).
